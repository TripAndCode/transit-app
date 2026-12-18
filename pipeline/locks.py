"""Cross-process coordination via a Postgres advisory lock.

Two lock domains, distinguished by what the caller is about to write:

1. Whole-job ingest + analyze (``try_lock_ingest_analyze``). analyze() must
   not run twice concurrently for the same agency's Postgres agg_* tables
   (each run does DELETE FROM agg_* WHERE agency_id=... then re-INSERTs the
   same PKs in its own transaction -- two concurrent runs for the same agency
   hit a unique-violation once the winner commits, not a harmless no-op), and
   ingest must not double-insert the same ClickHouse poll (insert_updates'
   intra-batch dedup and ingest_live's recent_file_name_exists guard only
   protect within one process's own batch, not across two processes racing
   the same feed).

2. One agency's `updates` rows (``agency_ingest_lock`` for a holder that
   blocks for the duration of its work, and ``try_lock_agency_ingest`` for a
   caller that wants the same key with no wait at all -- a sibling, not a
   layer beneath it; each issues its own acquire).
   Held by promotion (pipeline/promote.py) around its copy from
   `updates_live` into `updates`, by archive ingest (pipeline.ingest.ingest)
   for the whole of its run, which can replace a promoted day
   (pipeline.archive_replace), by analyze() for the whole of its own
   run, and by `gtfs_pipeline.py restamp_archive --apply` for every agency
   it moves, under domain 1, across its rewrite of the whole table, and by
   `gtfs_pipeline.py prune-updates` (pipeline.retention.prune_updates) for
   every agency with rows in a month it may drop, under domain 1, from
   reading the agencies' ledgers until its last drop. The realtime writers
   (collector push, `ingest_live`) write `updates_live`, which analyze never
   reads, and take no per-agency key.
   This is analyze's own exclusion against promotion's copy landing
   mid-run, independent of whether a caller also holds domain 1. Current
   callers hold both: the cron sweep and the standalone poller's daily step
   (pipeline.poller) each take domain 1 once around their whole per-agency
   loop. Inside it, promotion and analyze each still take domain 2 per
   agency, as does the poller step's archive ingest; the sweep's
   `ingest_live` takes none. Domain 1 alone cannot stand in for domain 2.

Domain 2 covers analyze() as well as promotion's copy precisely BECAUSE
Postgres keeps single-argument and two-argument advisory locks in separate
spaces: holding domain 1 does not exclude a domain-2 write, so analyze() has
to take the agency's domain-2 key itself to get that exclusion back. It needs
it. analyze() reads `updates` from ClickHouse more than once per run at
different times -- the deduped fact slice is loaded into a TEMP TABLE early,
while agg_feed_health's raw per-date counts are a separate, later query -- and
promotion's copy landing between those two reads writes a ledger that is NEWER
than the aggregates it certifies. _dates_needing_rebuild compares that ledger
against the live count, finds them equal, and never re-lists the date, so the
other incremental tables stay permanently short those rows. Per-agency
exclusion, not the ledger, is what makes this safe; the ledger cannot detect
the one case that would need it to.

Do not narrow domain 2 back to promotion's copy alone: that reopens the skew
above by removing analyze's own exclusion. Do not rely on domain 1 alone to
provide it either, even for a caller that already holds domain 1 for its own
reasons: the two locks occupy separate advisory-lock spaces, so holding one
never grants the other's exclusion.

Best-effort, not job-level atomicity: a shell loop (scripts/fetch_and_ingest.sh,
the archive ingest in docs/deploy-railway.md) invokes load_static/ingest/analyze
as separate per-agency CLI processes, each independently acquiring and
releasing this lock -- so a cron poke can still land *between* two of those
per-agency commands and run its own full ingest+analyze in the gap. Callers
must treat a lock miss on a single-agency command as ordinary, self-healing
contention (see gtfs_pipeline.py's _lock_or_skip_agency, EX_TEMPFAIL) rather
than a fatal error, since aborting the shell loop over it would skip every
agency after the collision -- worse than the race this lock prevents. The
whole-fleet commands (analyze_all, ingest_live) that nothing shell-loops over
still fail loudly on a miss (_lock_or_exit) per their own documented
contract. Closing the interleave gap fully would need a lock held for an
entire multi-command job, not per CLI invocation; accepted as a known
trade-off rather than solved here.

Also does not cover pipeline/static_loader.py's load_static(): its
DELETE+re-INSERT of static_stop_times etc. is one committed transaction, so
Postgres's READ COMMITTED isolation already keeps a concurrent analyze()
from seeing a half-replaced table -- the accepted residual is that analyze()
may read a static schedule version that is about to be superseded mid-run,
not table corruption.
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager

from psycopg2.extensions import TRANSACTION_STATUS_INERROR

# Arbitrary, fixed -- only needs to be distinct from every other advisory
# lock key this codebase takes. Reused as the first argument of the
# two-argument per-agency key so both domains stay traceable to one constant;
# the argument count, not the value, is what keeps them in separate lock
# spaces.
INGEST_ANALYZE_LOCK_KEY = 72710001

# First argument of the two-argument key ``(this, agency_id)`` an admin
# request holds, transaction-scoped, while it checks that the agency has no
# run in flight and opens a new one -- so two presses arriving together cannot
# both see "nothing running". It guards only that check-then-insert, never the
# work, and so must not share a key with the per-agency lock above: analyze
# holds that one for its whole run, and a press would wait for it.
AGENCY_RUN_REQUEST_LOCK_KEY = 72710002

# Held, transaction-scoped, by a rebuild of the places table
# (pipeline.stop_places), which reads every agency's stops: two rebuilds
# committing in turn must not each write what the other read.
STOP_PLACES_LOCK_KEY = 72710003


def try_lock_ingest_analyze_timed(conn) -> tuple[bool, int]:
    """:func:`try_lock_ingest_analyze`, plus what the attempt cost in ms.

    The acquire is non-blocking, so this is the round trip to Postgres and
    NOT time spent queueing behind the holder -- there is no queue. It is
    stored on the pipeline_runs row of a displaced job (pipeline/runs.py) so a
    run that did no work still records what finding that out cost; reading it
    as "how long this job waited for the lock" would overstate it.
    """
    started = time.monotonic()
    got = try_lock_ingest_analyze(conn)
    return got, round((time.monotonic() - started) * 1000)


def try_lock_ingest_analyze(conn) -> bool:
    """Non-blocking acquire. Returns False if another process already holds it.

    Session-level (pg_try_advisory_lock, not the transaction-scoped
    pg_advisory_xact_lock): the lock must hold across every transaction the
    caller runs while holding it, not just one, and it must release on its
    own if the holding process dies without a chance to clean up (SIGKILL,
    OOM, a killed cron pod) -- Postgres releases every session-level
    advisory lock a session holds when that session's connection ends, so
    there is nothing for a caller to explicitly unlock; closing `conn` is
    sufficient and is the only supported way to release it here. `conn`'s
    autocommit setting doesn't matter -- callers use both (api/routers/
    internal.py acquires under autocommit=True; gtfs_pipeline.py's
    commands under the default autocommit=False) and the lock is
    session-, not transaction-, scoped either way.
    """
    with conn.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock(%s)", (INGEST_ANALYZE_LOCK_KEY,))
        return cur.fetchone()[0]


def try_lock_agency_ingest(conn, agency_id: int) -> bool:
    """Non-blocking acquire of one agency's `updates` lock.

    An instant answer with no wait at all, for a caller that can afford to
    walk away from the work outright rather than wait any bounded amount for
    it; the blocking form is `agency_ingest_lock`. No production caller
    takes this form today; `tests/pipeline/test_locks.py` uses it to pin the
    per-agency key's semantics, which is what keeps it honest.
    Same session-level semantics and release-by-closing-`conn` contract as
    try_lock_ingest_analyze; only the scope differs.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT pg_try_advisory_lock(%s, %s)",
            (INGEST_ANALYZE_LOCK_KEY, agency_id),
        )
        return cur.fetchone()[0]


@contextmanager
def agency_ingest_lock(conn, agency_id: int) -> Iterator[None]:
    """Hold one agency's `updates` lock for the duration of the block.

    Blocking, unlike try_lock_agency_ingest, and released on the way out
    rather than at connection close -- both because of who calls it.
    analyze() cannot skip an agency just because promotion is mid-flight (the
    result would be an agency that goes unanalyzed for a reason invisible in
    its output), and one long-lived connection analyzes every agency in turn,
    so a lock left to connection teardown would still be held for agency N
    while N+1..last are processed, well past the point this key's exclusion
    is still needed for agency N.

    Waiting cannot deadlock. Promotion, archive ingest and analyze take one
    agency's key at a time, never nesting, while holding at most
    INGEST_ANALYZE_LOCK_KEY's single-argument lock, which no holder of this
    key waits on. The restamp and the `updates` prune are the holders of
    several keys: each takes them in ascending agency_id while holding that
    single-argument lock, so no other holder of several keys can be running
    and no cycle can form. A load_static that remaps a timetable version name
    takes one agency's key to clear its archive-joined tables' states
    (pipeline.static_archive), holding no other lock and no open transaction,
    so it only waits out that agency's analyze, archive ingest or promotion.
    """
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_lock(%s, %s)", (INGEST_ANALYZE_LOCK_KEY, agency_id))
    try:
        yield
    finally:
        # A statement that failed inside the block leaves the transaction
        # aborted, and an aborted transaction refuses every statement, the
        # unlock included: that failure would replace the block's own error
        # and keep the lock until the connection closes. The block has already
        # lost its transaction, so rolling it back costs nothing.
        if conn.get_transaction_status() == TRANSACTION_STATUS_INERROR:
            conn.rollback()
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(%s, %s)", (INGEST_ANALYZE_LOCK_KEY, agency_id))


def held_pipeline_locks(conn) -> int:
    """How many pipeline locks this session holds: the ingest+analyze lock
    and each agency's `updates` lock it has acquired. A job that holds them
    across a long ClickHouse rewrite checks this before its swap, since a
    session lost meanwhile has released every lock."""
    with conn.cursor() as cur:
        # A one-key lock lists as (classid 0, objid key, objsubid 1); a
        # two-key one as (classid first key, objid second, objsubid 2).
        cur.execute(
            "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND granted AND pid = pg_backend_pid()"
            " AND ((objsubid = 1 AND classid = 0 AND objid = %s) OR (objsubid = 2 AND classid = %s))",
            (INGEST_ANALYZE_LOCK_KEY, INGEST_ANALYZE_LOCK_KEY),
        )
        return cur.fetchone()[0]

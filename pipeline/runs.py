"""One row per pipeline job, so the control board can show what actually ran.

``pipeline_runs`` records ingest, promotion, analyze, weather, static-load
and RT coverage-probe jobs from both entry points -- the CLI
(``gtfs_pipeline.py``) and the cron fallback endpoint -- and the `updates`
retention prune, which only the CLI runs. It records the jobs that never did
any work because another process held the ingest/analyze advisory lock too. A run that
was skipped is the most interesting row on the board: it is the only
evidence that a scheduled job was displaced, and nothing else in the system
keeps it.

Two properties the helpers here exist to guarantee:

**Bookkeeping never breaks the job.** Every statement is wrapped: a schema
that predates this table, a revoked grant, or a connection that has gone away
costs the run its row and nothing else. The pipeline's output is the product;
the timeline is commentary on it.

**The row outlives the work's own transaction.** ``analyze()`` rolls its
transaction back before re-raising, and ``ingest()`` can leave a failed one
behind, so a row written inside the work's transaction would be erased
exactly in the failure case the board most needs to show. Each write here
therefore commits by itself, and the failure path rolls the work's aborted
transaction back first so the error row is writable at all.

That commit is also why the connection passed in must be at a point where
committing is safe -- i.e. before the work starts or after it has finished
and already committed or rolled back its own transaction. Every call site
sits on such a boundary.
"""

from __future__ import annotations

import json
import logging
import traceback
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterator

from pipeline.locks import INGEST_ANALYZE_LOCK_KEY
from pipeline.url_guard import redact_urls_in_text

logger = logging.getLogger(__name__)

#: Mirrors the ``kind`` CHECK constraint. Validated before the statement is
#: built so a typo fails here, where the caller's stack still says which job
#: it was, rather than as a constraint violation swallowed by the guard below.
RUN_KINDS: tuple[str, ...] = (
    "ingest",
    "promote",
    "analyze",
    "weather",
    "static",
    "update",
    "probe",
    "retention",
    "places",
)

#: Mirrors the ``status`` CHECK constraint. ``unchanged`` closes a job that
#: ran and found nothing newer to do (a timetable check that loaded no zip).
RUN_STATUSES: tuple[str, ...] = ("running", "ok", "skipped", "error", "unchanged")

#: A stored error is a human-readable marker on a timeline bar, not a log
#: replacement -- the traceback itself goes to the logger. Bounded so one
#: pathological exception cannot grow a row without limit.
MAX_ERROR_CHARS = 2000

_INSERT_RUN_SQL = """
    INSERT INTO pipeline_runs (kind, agency_id, started_at, status, lock_wait_ms, requested_by, parent_run_id)
    VALUES (%s, %s, now(), %s, %s, %s, %s)
    RETURNING run_id
"""

_FINISH_RUN_SQL = """
    UPDATE pipeline_runs
    SET status = %s, finished_at = now(), rows = %s, error = %s
    WHERE run_id = %s
"""

_RECORD_REBUILD_HEADLINE_SQL = "UPDATE pipeline_runs SET rebuild_headline = %s::jsonb WHERE run_id = %s"

#: The job kinds that run holding the ingest/analyze advisory lock
#: (pipeline/locks.py). The lock is session-level, so it dies with the process
#: that took it: while it is held, its holder is alive and may still be the
#: one working on an old ``running`` row of one of these kinds. An ``update``
#: umbrella spends most of its life inside the ingest + analyze sweep, so it
#: is spared on the same terms as the steps it is waiting on.
LOCKED_RUN_KINDS: tuple[str, ...] = ("ingest", "promote", "analyze", "update", "retention")

#: Closes rows whose process died before it could. ``finished_at`` is the
#: reap moment rather than the cutoff: the row records when the run was given
#: up on, and the cutoff only decides which rows qualify. A row of a locked
#: kind is left alone while the lock is held (``pg_locks`` names a one-bigint
#: key by its high and low halves, with ``objsubid = 1``).
_REAP_ABANDONED_SQL = """
    UPDATE pipeline_runs
    SET status = 'error', error = 'abandoned', finished_at = %s
    WHERE status = 'running' AND finished_at IS NULL AND started_at < %s
      AND NOT (
          kind = ANY(%s)
          AND EXISTS (
              SELECT 1 FROM pg_locks
              WHERE locktype = 'advisory' AND granted
                AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
                AND classid = %s AND objid = %s AND objsubid = 1
          )
      )
"""

#: How long a ``running`` row is left alone before it is treated as
#: abandoned, since reaping a run that is still working would replace a true
#: bar with a false error. A full rebuild can hold the lock for hours, which
#: is why a locked kind is also spared past this age for as long as the lock
#: is held -- that spare is keyed on the lock, not on the row's own process,
#: so it closes at the first reap that lands while the lock is next free, not
#: within this age. For an unlocked kind, this age is the one bound: the row
#: closes at the first reap once it is older than this.
DEFAULT_REAP_AGE = timedelta(hours=2)


@dataclass
class RunHandle:
    """The mutable half of :func:`record_run`: what the job reports about itself.

    Set ``rows`` inside the block when the job returns one; left ``None`` the
    column stays NULL, which the board reads as "this job kind has no row
    count", not as zero rows. ``status`` is what a block that exits normally
    closes with: ``ok``, or ``unchanged`` for a job that found nothing newer
    to do, or ``error`` with ``error`` saying why, for a job whose work
    returned but whose result failed a check. ``rebuild_headline`` is an
    analyze run's headline before and after a rebuild
    (:mod:`pipeline.rebuild_headline`), when it made one.
    """

    run_id: int | None
    rows: int | None = None
    status: str = "ok"
    error: str | None = None
    rebuild_headline: dict | None = None


def _rollback(conn) -> None:
    """Clear an aborted transaction so the next statement can run at all.

    Never raises: this is called on paths that are already handling a
    failure, and a connection too broken to roll back is also too broken to
    record anything.
    """
    try:
        conn.rollback()
    except Exception:
        logger.debug("pipeline_runs: rollback failed", exc_info=True)


def start_run(
    conn,
    kind: str,
    agency_id: int | None = None,
    requested_by: int | None = None,
    lock_wait_ms: int | None = None,
    status: str = "running",
    parent_run_id: int | None = None,
) -> int | None:
    """Open a run row and return its id, or ``None`` if it could not be written.

    ``status`` is ``running`` for a job about to start; a job that never
    started -- one displaced by the advisory lock -- is recorded whole here
    instead, as ``skipped``, since it has no later moment to be finished at.

    ``parent_run_id`` makes this row a step of an operator's umbrella run,
    which is how the admin pages read that run step by step.
    """
    if kind not in RUN_KINDS:
        raise ValueError(f"unknown run kind {kind!r}")
    if status not in RUN_STATUSES:
        raise ValueError(f"unknown run status {status!r}")
    try:
        with conn.cursor() as cur:
            cur.execute(_INSERT_RUN_SQL, (kind, agency_id, status, lock_wait_ms, requested_by, parent_run_id))
            row = cur.fetchone()
        conn.commit()
        return row[0] if row else None
    except Exception:
        logger.warning("pipeline_runs: could not record the start of a %s run", kind, exc_info=True)
        _rollback(conn)
        return None


def finish_run(
    conn,
    run_id: int | None,
    status: str,
    rows: int | None = None,
    error: str | None = None,
) -> None:
    """Close a run row. A ``run_id`` of ``None`` -- an unrecordable start --
    is a no-op, so call sites need no second guard of their own."""
    if run_id is None:
        return
    if status not in RUN_STATUSES:
        raise ValueError(f"unknown run status {status!r}")
    try:
        with conn.cursor() as cur:
            cur.execute(_FINISH_RUN_SQL, (status, rows, error[:MAX_ERROR_CHARS] if error else None, run_id))
        conn.commit()
    except Exception:
        logger.warning("pipeline_runs: could not record the end of run %s", run_id, exc_info=True)
        _rollback(conn)


def record_rebuild_headline(conn, run_id: int | None, headline: dict) -> None:
    """Store *headline* on its run. A statement of its own, after the row is
    closed, so a document that cannot be written costs only itself and never
    the run's status."""
    if run_id is None:
        return
    try:
        with conn.cursor() as cur:
            cur.execute(_RECORD_REBUILD_HEADLINE_SQL, (json.dumps(headline), run_id))
        conn.commit()
    except Exception:
        logger.warning("pipeline_runs: could not record the rebuild headline of run %s", run_id, exc_info=True)
        _rollback(conn)


@contextmanager
def record_run(
    conn,
    kind: str,
    agency_id: int | None = None,
    requested_by: int | None = None,
    parent_run_id: int | None = None,
) -> Iterator[RunHandle]:
    """Bracket one job with its run row: ``running``, then the status the
    caller left on the handle (``ok`` by default, ``unchanged`` for a check
    that found nothing newer) when the block exits normally, or ``error``
    when it raises.

    The exception is always re-raised -- every caller's own failure handling
    (the per-agency loops' log-and-continue, the single-agency commands'
    propagate-and-exit) stays exactly as it was.
    """
    handle = RunHandle(
        run_id=start_run(conn, kind, agency_id=agency_id, requested_by=requested_by, parent_run_id=parent_run_id)
    )
    try:
        yield handle
    except BaseException as exc:
        # The work may have left its transaction aborted; the error row is
        # only writable once that is cleared.
        _rollback(conn)
        finish_run(conn, handle.run_id, "error", rows=handle.rows, error=_describe(exc))
        raise
    finish_run(conn, handle.run_id, handle.status, rows=handle.rows, error=handle.error)
    if handle.rebuild_headline is not None:
        record_rebuild_headline(conn, handle.run_id, handle.rebuild_headline)


def reap_abandoned_runs(conn, *, older_than: timedelta = DEFAULT_REAP_AGE, now: datetime | None = None) -> int:
    """Close rows no process is left to close, and return how many.

    A worker killed mid-job (SIGKILL, OOM, a redeploy) never reaches
    :func:`finish_run`, so its row stays ``running`` with a NULL
    ``finished_at`` forever. The board draws that as a bar with no end, which
    is indistinguishable from work genuinely still in flight -- the one thing
    an operator reads this timeline to tell apart.

    Like every other write here, a failure costs the sweep and nothing else:
    an environment whose schema predates the table reports zero reaped.
    """
    now = now or datetime.now(timezone.utc)
    try:
        with conn.cursor() as cur:
            cur.execute(
                _REAP_ABANDONED_SQL,
                (
                    now,
                    now - older_than,
                    list(LOCKED_RUN_KINDS),
                    INGEST_ANALYZE_LOCK_KEY >> 32,
                    INGEST_ANALYZE_LOCK_KEY & 0xFFFFFFFF,
                ),
            )
            reaped = cur.rowcount
        conn.commit()
        if reaped:
            logger.warning("pipeline_runs: closed %d run(s) left open by a process that died", reaped)
        return reaped or 0
    except Exception:
        logger.warning("pipeline_runs: could not reap abandoned runs", exc_info=True)
        _rollback(conn)
        return 0


def reap_abandoned_runs_best_effort(db_url: str | None, *, older_than: timedelta = DEFAULT_REAP_AGE) -> int:
    """:func:`reap_abandoned_runs` on a connection of its own, never raising.

    The callers that want this -- API startup and the control board -- hold
    an asyncpg connection, not a psycopg2 one, and run it off the request
    path. A short dedicated connection keeps the statement in one place
    instead of growing a second dialect of it.
    """
    if not db_url:
        logger.warning("pipeline_runs: no database URL; skipping the abandoned-run sweep")
        return 0
    import psycopg2

    try:
        conn = psycopg2.connect(db_url)
    except Exception:
        logger.warning("pipeline_runs: could not connect to reap abandoned runs", exc_info=True)
        return 0
    try:
        return reap_abandoned_runs(conn, older_than=older_than)
    finally:
        conn.close()


def _describe(exc: BaseException) -> str:
    """The exception's type and message -- the one line a timeline bar can
    show. The traceback stays with the caller's own logging.

    Redacted first: a feed fetch's failure quotes the URL it was given, and
    that URL routinely carries an API key. The row is read by every operator
    with the board open and outlives the job, so the credential must not
    reach it.
    """
    return redact_urls_in_text("".join(traceback.format_exception_only(type(exc), exc)).strip())

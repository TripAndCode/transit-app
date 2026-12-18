#!/usr/bin/env python3
"""Thin CLI wrapper for the GTFS pipeline jobs."""

import argparse
import logging
import os
import sys
from typing import NoReturn
from urllib.parse import urlsplit

import psycopg2

from pipeline import runs as pipeline_runs
from pipeline.db import DEFAULT_DATABASE_URL
from pipeline.locks import try_lock_ingest_analyze_timed
from pipeline.retention import (
    ADMIN_AUDIT_RETENTION_DAYS,
    PERSONAL_DATA_RETENTION_MONTHS,
    PIPELINE_RUNS_RETENTION_DAYS,
    QUERY_LOG_RETENTION_DAYS,
    UPDATES_RETENTION_DAYS,
    personal_data_prune_sql,
    prune_admin_audit_sql,
    prune_pipeline_runs_sql,
    prune_query_log_sql,
)

logger = logging.getLogger(__name__)

DATABASE_URL = os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL

# sysexits.h EX_TEMPFAIL -- distinct from a genuine failure's exit(1), so a
# per-agency shell loop (scripts/fetch_and_ingest.sh, the archive ingest in
# docs/deploy-railway.md) can tell "will resolve on the next scheduled run" (the lock
# busy, or an archive ingest that left a day unsettled) apart from "broken" and
# `continue` to the next agency instead of aborting the whole remaining loop
# under `set -euo pipefail`.
EX_TEMPFAIL = 75

# sysexits.h EX_DATAERR -- `ingest --strict` finished but skipped files, so
# its caller must not count the input as done.
EX_DATAERR = 65

# sysexits.h EX_CONFIG -- ingest or ingest_live refused an agency for having
# no timetable loaded, before reading or fetching anything for it, and nothing
# else failed. Only an operator loading one heals it, so a shell loop skips
# just that agency and a poller keeps its pace, while the run still fails.
EX_CONFIG = 78

# Shared by every all-agencies loop below (analyze-all, check-aggs, ingest-live)
# so a test can assert against the query as actually executed, not a hand-typed
# copy that would stay green if the real filter were ever reverted.
ACTIVE_AGENCY_IDS_SQL = "SELECT agency_id FROM agencies WHERE deleted_at IS NULL ORDER BY agency_id"


def describe_target(url: str) -> str:
    """Render *url*'s host, port and database name, never its credentials.

    Safe to log and to put in an error message. A password can only appear in
    the userinfo half, before the ``@`` — libpq reads a netloc with no ``@`` as
    a hostspec, so ``postgresql://admin:54321/db`` connects to host ``admin``
    on port 54321 and holds no credential at all. Everything read here is taken
    from the hostspec alone; the userinfo half is dropped rather than masked,
    so neither the password nor its length leaks.

    Never raises. This runs before the connection is attempted, so anything it
    raised would pre-empt the driver's own error — and the driver's is the
    better one, because it names what is wrong with the URL.
    """
    try:
        parsed = urlsplit(url)
    except ValueError:
        # `urlsplit` itself rejects some malformed netlocs before we ever get
        # to parse anything — an unencoded literal `[` or `]`, which an
        # ordinary password can contain, trips its IPv6-bracket check. Strip
        # credentials by hand instead, using the same "everything up to the
        # last `@`" boundary rule as the parsed path below.
        _, _, rest = url.rpartition("@")
        return rest or "?"
    _, _, hostspec = parsed.netloc.rpartition("@")
    host = parsed.hostname or "?"
    try:
        port = f":{parsed.port}" if parsed.port is not None else ""
    except ValueError:
        # `.port` raises rather than returning None when the substring is not
        # an in-range integer. Echo it as written: it is part of the hostspec,
        # and the driver's own "invalid integer value" error quotes the same
        # text, so withholding it here would hide nothing and cost the one
        # detail that makes a typo'd port obvious in the log.
        _, _, raw = hostspec.rpartition(":")
        port = f":{raw}"
    return f"{host}{port}/{parsed.path.lstrip('/') or '?'}"


# Whether the target database holds this schema. Resolved through `search_path`
# like every other unqualified reference in this codebase, so it answers the
# question the commands themselves will ask a moment later.
SCHEMA_PROBE_SQL = "SELECT to_regclass('agencies') IS NOT NULL"


def _log_target() -> None:
    """Record which database this run connected to.

    Logged on success, not only on failure: these jobs write, and which
    database they wrote to is the first thing anyone reconstructing a run
    needs — and the hardest to recover afterwards.
    """
    logger.info(f"database: {describe_target(DATABASE_URL)}")


def _wrong_target_error() -> SystemExit:
    """The shared "this is not a transit database" failure.

    Built in one place because two connection stacks enforce it: the psycopg2
    commands through :func:`_get_conn` and the asyncpg ones through
    :func:`guard_async_conn`. One message with two bindings cannot drift the
    way two copies would.
    """
    return SystemExit(
        f"DATABASE_URL points at {describe_target(DATABASE_URL)}, which has no "
        "`agencies` table, so it is not a migrated transit database. Check the "
        "port and database name, then run `migrate up` if it really is meant to "
        "be a fresh one."
    )


async def guard_async_conn(conn) -> None:
    """Apply the wrong-target guard to an already-open asyncpg connection.

    The asyncpg-backed commands cannot borrow :func:`_get_conn`, so they share
    the probe and the message instead. Called after connecting rather than
    before, because the probe is a query.
    """
    if not await conn.fetchval(SCHEMA_PROBE_SQL):
        raise _wrong_target_error()


def _get_conn(require_schema: bool = True):
    _log_target()
    conn = psycopg2.connect(DATABASE_URL)
    # Pin JST so any Postgres-side date cast agrees with the civil day the API
    # reads under (api/main pins Asia/Tokyo; tests too); the server default is
    # UTC. The aggregates themselves are filed by service date in ClickHouse
    # (pipeline.service_day), independent of this session setting.
    # Committed up front (autocommit) so it survives analyze's txn rollback.
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("SET TIME ZONE 'Asia/Tokyo'")
    conn.autocommit = False
    # These commands write, and DATABASE_URL is a port on localhost in
    # development, so a stale or wrong value points at whatever else happens
    # to be listening — another project's database, or the throwaway test one.
    # Left unchecked the first symptom is an UndefinedTable traceback that
    # names the missing table but not the database it was missing from, which
    # is the one fact needed to see that the target is wrong.
    if require_schema:
        with conn.cursor() as cur:
            cur.execute(SCHEMA_PROBE_SQL)
            found = cur.fetchone()[0]
        if not found:
            conn.close()
            raise _wrong_target_error()
    return conn


def _record_displaced(conn, kind: str, agency_id: int | None, lock_wait_ms: int) -> None:
    """Leave a `skipped` pipeline_runs row for a job the lock turned away.

    The whole reason this table exists: a displaced job produces no data and
    therefore no other trace, so without this row a fleet losing every other
    scheduled run looks exactly like a healthy one on the control board.
    Best-effort like every other write in pipeline/runs.py -- it never changes
    the exit code the caller is about to take.
    """
    pipeline_runs.start_run(conn, kind, agency_id=agency_id, status="skipped", lock_wait_ms=lock_wait_ms)


def _lock_or_skip_agency(conn, cmd: str, kind: str, agency_id: int | None = None) -> None:
    """Exit(EX_TEMPFAIL) if another ingest/analyze process holds the lock.

    For `ingest` and `analyze` -- the single-agency commands
    scripts/fetch_and_ingest.sh and the archive ingest in docs/deploy-railway.md
    both invoke inside a per-agency `for` loop. EX_TEMPFAIL (not exit 1) lets
    that loop distinguish transient, self-healing contention from a genuine
    failure and skip just this agency this run, instead of the whole
    remaining loop aborting under `set -euo pipefail`.
    """
    got, lock_wait_ms = try_lock_ingest_analyze_timed(conn)
    if got:
        return
    logger.warning("%s: another ingest/analyze process is already running; skipping this agency this run.", cmd)
    _record_displaced(conn, kind, agency_id, lock_wait_ms)
    conn.close()
    sys.exit(EX_TEMPFAIL)


def _lock_or_exit(conn, cmd: str, kind: str) -> None:
    """Exit(1) if another ingest/analyze process holds the lock.

    For `analyze_all`, `ingest_live` and `prune-updates` -- the whole-fleet
    commands that no shell script loops over (docs/deploy-railway.md calls
    each exactly once, after -- not inside -- the per-agency `ingest` loop),
    so the abort-risk that justifies skipping in _lock_or_skip_agency doesn't
    apply here. They fail loudly instead: a whole-fleet run that silently did
    nothing would read as a clean run.
    """
    got, lock_wait_ms = try_lock_ingest_analyze_timed(conn)
    if got:
        return
    logger.error("%s: another ingest/analyze process is already running; refusing to start.", cmd)
    _record_displaced(conn, kind, None, lock_wait_ms)
    conn.close()
    sys.exit(1)


def _args_agency_id(args) -> int | None:
    """The agency the command was asked for, before the DB is consulted.

    The lock is taken (and a displaced run recorded) before `_require_agency`
    can infer a sole agency from the database, so a skipped run knows only
    what the caller named. `None` means "not named", not "every agency".
    """
    raw = getattr(args, "agency_id", None)
    return int(raw) if raw else None


def _require_agency(args, conn) -> int:
    """Return agency_id from args or infer it when there is exactly one agency.

    Exits with a helpful message if no agencies exist or the choice is ambiguous.
    """
    if args.agency_id:
        return int(args.agency_id)
    with conn.cursor() as cur:
        cur.execute("SELECT agency_id, agency_name FROM agencies WHERE deleted_at IS NULL ORDER BY agency_id")
        agencies = cur.fetchall()
    if not agencies:
        logger.info("No agencies found. Add one first:")
        logger.info("  python gtfs_pipeline.py add_agency --name 'Agency Name' --feed-url 'http://...'")
        sys.exit(1)
    if len(agencies) == 1:
        return agencies[0][0]
    logger.info("Multiple agencies found. Specify --agency-id:")
    for aid, name in agencies:
        logger.info(f"  {aid}: {name}")
    sys.exit(1)


def cmd_add_agency(args):
    """Add an agency. With ``--static-url``, probe the feed against the
    timetable first (``pipeline.feed_probe``) and add it only when the probe
    accepts it; without, insert the row as given, with no strategies."""
    if args.static_url is None:
        _add_agency_unprobed(args)
        return
    _add_agency_probed(args)


def _add_agency_unprobed(args) -> None:
    conn = _get_conn()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url, static_url) VALUES (%s, %s, %s) RETURNING agency_id",
            (args.name, args.feed_url, args.static_url),
        )
        aid = cur.fetchone()[0]
    conn.commit()
    logger.info(f"Added agency {aid}: {args.name}")
    logger.warning(
        "It has no ingest strategy, so its feed is read as aomori_regex. Pass --static-url to probe the feed "
        "and choose the strategies instead."
    )
    conn.close()


def _add_agency_probed(args) -> None:
    import pathlib

    from pipeline import feed_probe
    from pipeline.clickhouse import get_client
    from pipeline.poller import configured_interval_sec
    from pipeline.static_fetcher import DEFAULT_STATIC_DEST
    from pipeline.url_guard import redact_url

    seconds = feed_probe.DEFAULT_PROBE_SECONDS if args.probe_seconds is None else args.probe_seconds
    interval = configured_interval_sec()
    logger.info(f"add_agency: probing {redact_url(args.feed_url)} for {seconds:.0f}s, every {interval:.0f}s")
    conn = _get_conn()
    try:
        result = feed_probe.onboard(
            conn,
            DATABASE_URL,
            args.feed_url,
            args.static_url,
            dest_dir=pathlib.Path(DEFAULT_STATIC_DEST),
            ch_client=get_client,
            dry_run=args.dry_run,
            name=args.name,
            seconds=seconds,
            interval=interval,
            accept_empty=args.accept_empty,
        )
    finally:
        conn.close()
    sys.stdout.write("\n".join(feed_probe.report_lines(result.outcome)) + "\n")
    accepted = result.outcome.decision.accepted
    if args.dry_run:
        logger.info("add_agency: dry run; nothing was written.")
        sys.exit(0 if accepted else 1)
    if result.store_error is not None:
        logger.error(f"add_agency: nothing was added: the stores cannot take a timetable load ({result.store_error}).")
        sys.exit(1)
    if result.agency_id is None:
        logger.error("add_agency: nothing was added.")
        sys.exit(1)
    if result.load_error is not None:
        logger.error(
            f"add_agency: agency {result.agency_id} was added, but its timetable did not load "
            f"({result.load_error}). Until it does, ingest refuses the agency; load it with "
            f"`refresh-static --agency-id {result.agency_id}`."
        )
        sys.exit(1)
    sys.stdout.write(
        f"agency_id: {result.agency_id}\n"
        "Next: the poller picks the agency up on its next cycle.\n"
        "Live shows its trips within minutes.\n"
        "Pulse and Reports show a day only after that JST day has closed.\n"
    )


def cmd_seed_agencies(args):
    """Idempotently upsert every row of a CSV into the agencies table.

    Columns: agency_id (optional), agency_name, feed_url, static_url,
    trip_id_pattern, ingest_strategy, static_strategy. Empty strings become
    NULL for every optional column.

    A row with an ``agency_id`` is keyed on it: the same CSV always yields
    the same ids, and an edited feed_url updates that agency in place. The
    primary key is never rewritten, because child tables reference it
    without ON UPDATE CASCADE. A row whose feed_url (UNIQUE) already belongs
    to a different agency_id, or whose agency_id or feed_url an earlier row
    of the same CSV already used, is refused, and the whole seed is rolled
    back.
    A row without an ``agency_id`` is keyed on feed_url and takes the next
    sequence value. Every explicit-id row is written first and the sequence
    is then realigned to ``MAX(agency_id)``, so a no-id row can never take an
    id that an explicit row of the same CSV would then overwrite.
    """
    import csv

    path = args.csv
    explicit_rows: list[tuple] = []
    sequenced_rows: list[tuple] = []
    feed_by_explicit_id: dict[int, str] = {}
    row_label_by_feed: dict[str, str] = {}
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            name = row["agency_name"].strip()
            feed = row["feed_url"].strip()
            if not name or not feed:
                continue  # skip blank/comment lines
            values = (
                name,
                feed,
                (row.get("static_url") or "").strip() or None,
                (row.get("trip_id_pattern") or "").strip() or None,
                (row.get("ingest_strategy") or "").strip() or None,
                (row.get("static_strategy") or "").strip() or None,
            )
            aid_raw = (row.get("agency_id") or "").strip()
            row_label = f"agency_id {int(aid_raw)}" if aid_raw.isdigit() else "no agency_id"
            if feed in row_label_by_feed:
                logger.error(
                    f"seed_agencies: {path} lists feed_url {feed} twice, on a row with "
                    f"{row_label_by_feed[feed]} and a row with {row_label}; nothing was written. "
                    "Keep one row per feed_url."
                )
                sys.exit(1)
            row_label_by_feed[feed] = row_label
            if aid_raw.isdigit():
                explicit_id = int(aid_raw)
                if explicit_id in feed_by_explicit_id:
                    logger.error(
                        f"seed_agencies: {path} lists agency_id {explicit_id} twice, with feed_url "
                        f"{feed_by_explicit_id[explicit_id]} and {feed}; nothing was written. "
                        "Give each agency its own agency_id."
                    )
                    sys.exit(1)
                feed_by_explicit_id[explicit_id] = feed
                explicit_rows.append((explicit_id, *values))
            else:
                sequenced_rows.append(values)

    conn = _get_conn()
    inserted = updated = 0

    def _count(aid, was_inserted, name):
        nonlocal inserted, updated
        if was_inserted:
            inserted += 1
            logger.info(f"  + agency {aid}: {name}")
        else:
            updated += 1
            logger.info(f"  ~ agency {aid}: {name} (updated)")

    with conn.cursor() as cur:
        for explicit_id, name, feed, *rest in explicit_rows:
            cur.execute(
                "SELECT agency_id FROM agencies WHERE feed_url = %s AND agency_id <> %s",
                (feed, explicit_id),
            )
            holder = cur.fetchone()
            if holder is not None:
                logger.error(
                    f"seed_agencies: {path} gives agency_id {explicit_id} the feed_url {feed}, "
                    f"which agency_id {holder[0]} already holds; nothing was written. "
                    "Point one of them at a different feed_url, or keep the existing agency_id."
                )
                conn.rollback()
                conn.close()
                sys.exit(1)
            cur.execute(
                """
                INSERT INTO agencies (
                    agency_id, agency_name, feed_url, static_url,
                    trip_id_pattern, ingest_strategy, static_strategy
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (agency_id) DO UPDATE SET
                    feed_url = EXCLUDED.feed_url,
                    agency_name = EXCLUDED.agency_name,
                    static_url = EXCLUDED.static_url,
                    trip_id_pattern = EXCLUDED.trip_id_pattern,
                    ingest_strategy = EXCLUDED.ingest_strategy,
                    static_strategy = EXCLUDED.static_strategy
                RETURNING agency_id, (xmax = 0) AS inserted
                """,
                (explicit_id, name, feed, *rest),
            )
            aid, was_inserted = cur.fetchone()
            _count(aid, was_inserted, name)
        cur.execute(
            "SELECT setval('agencies_agency_id_seq', GREATEST((SELECT COALESCE(MAX(agency_id), 0) FROM agencies), 1))"
        )
        for values in sequenced_rows:
            cur.execute(
                """
                INSERT INTO agencies (
                    agency_name, feed_url, static_url,
                    trip_id_pattern, ingest_strategy, static_strategy
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (feed_url) DO UPDATE SET
                    agency_name = EXCLUDED.agency_name,
                    static_url = EXCLUDED.static_url,
                    trip_id_pattern = EXCLUDED.trip_id_pattern,
                    ingest_strategy = EXCLUDED.ingest_strategy,
                    static_strategy = EXCLUDED.static_strategy
                RETURNING agency_id, (xmax = 0) AS inserted
                """,
                values,
            )
            aid, was_inserted = cur.fetchone()
            _count(aid, was_inserted, values[0])
    conn.commit()
    conn.close()
    logger.info(f"Seeded {inserted} new + {updated} updated from {path}")


def cmd_ingest(args):
    """Run the archive ingest pipeline for one agency.

    A skipped file is logged and the run still exits 0, which a per-agency
    shell loop relies on; ``--strict`` exits EX_DATAERR instead. An agency
    refused for having no timetable loaded exits EX_CONFIG. A day the run
    could not leave with one source exits EX_TEMPFAIL, after the rest of the
    agency's work: the run is recorded as failed, and the next run settles
    the day, so the loop moves on to the next agency.
    """
    from pipeline.archive_replace import ReplacementIncomplete
    from pipeline.clickhouse import get_client
    from pipeline.ingest import IngestIncomplete, StaticTimetableMissing, ingest

    conn = _get_conn()
    _lock_or_skip_agency(conn, "ingest", "ingest", _args_agency_id(args))
    agency_id = _require_agency(args, conn)
    ch_client = get_client()
    try:
        with pipeline_runs.record_run(conn, "ingest", agency_id=agency_id) as run:
            try:
                run.rows = ingest(args.folder, agency_id, conn, ch_client, strict=args.strict)
            except IngestIncomplete as exc:
                run.rows = exc.n_inserted
                raise
    except IngestIncomplete:
        conn.close()
        sys.exit(EX_DATAERR)
    except ReplacementIncomplete as exc:
        logger.error("ingest: %s", exc)
        conn.close()
        sys.exit(EX_TEMPFAIL)
    except StaticTimetableMissing as exc:
        _exit_no_timetable(conn, exc)
    conn.close()


def _exit_no_timetable(conn, exc) -> NoReturn:
    """Exit EX_CONFIG for an agency ingest refused, naming the step to run.
    Its run row already holds the same reason."""
    logger.error("ingest: %s", exc)
    conn.close()
    sys.exit(EX_CONFIG)


def cmd_load_static(args):
    """Load a GTFS static zip into the database for one agency."""
    from pipeline.clickhouse import get_client
    from pipeline.static_loader import load_static

    conn = _get_conn()
    agency_id = _require_agency(args, conn)
    with pipeline_runs.record_run(conn, "static", agency_id=agency_id):
        load_static(args.path, agency_id, conn, ch_client=get_client())
    conn.close()


def cmd_refresh_static(args):
    """Conditionally fetch and load static GTFS via each agency's static_strategy."""
    import pathlib

    from pipeline.clickhouse import get_client
    from pipeline.static_fetcher import refresh_all, refresh_static_recorded

    conn = _get_conn()
    ch = get_client()
    dest = pathlib.Path(args.dest)
    if args.agency_id:
        result = refresh_static_recorded(int(args.agency_id), conn, dest, force=args.force, ch_client=ch)
        if result is None:
            logger.info("No change.")
    else:
        n, total, failed = refresh_all(conn, dest, force=args.force, ch_client=ch)
        conn.close()
        if failed:
            logger.error(f"refresh-static: {len(failed)} of {total} agencies failed: {failed}")
            sys.exit(1)
        logger.info(f"Refreshed {n} agencies.")
        return
    conn.close()


def cmd_analyze(args):
    """Run the analysis pass for one agency. ``--full`` rebuilds every date
    instead of only the ones the ledger sees changed."""
    from pipeline.analyze import analyze, mark_for_full_rebuild
    from pipeline.clickhouse import ANALYZE_SEND_RECEIVE_TIMEOUT_SEC, get_client

    conn = _get_conn()
    _lock_or_skip_agency(conn, "analyze", "analyze", _args_agency_id(args))
    agency_id = _require_agency(args, conn)
    if args.full:
        mark_for_full_rebuild(conn, [agency_id])
    ch_client = get_client(send_receive_timeout=ANALYZE_SEND_RECEIVE_TIMEOUT_SEC)
    with pipeline_runs.record_run(conn, "analyze", agency_id=agency_id) as run:
        run.rebuild_headline = analyze(agency_id, conn, ch_client, db_url=DATABASE_URL)
    conn.close()


def cmd_analyze_all(args):
    """Analyze every agency; report all failures and exit nonzero if any failed.

    Run-all-then-report: one agency raising does not abort the others, so a
    single run surfaces every failure at once. Each agency is analyzed
    incrementally, rebuilding only the dates its ledger sees changed;
    ``--full`` rebuilds every date of every agency instead.
    """
    from pipeline.analyze import analyze, mark_for_full_rebuild
    from pipeline.clickhouse import ANALYZE_SEND_RECEIVE_TIMEOUT_SEC, get_client

    conn = _get_conn()
    _lock_or_exit(conn, "analyze-all", "analyze")
    ch_client = get_client(send_receive_timeout=ANALYZE_SEND_RECEIVE_TIMEOUT_SEC)
    with conn.cursor() as cur:
        cur.execute(ACTIVE_AGENCY_IDS_SQL)
        agency_ids = [r[0] for r in cur.fetchall()]
    if not agency_ids:
        logger.info("No agencies found.")
        conn.close()
        return
    if args.full:
        mark_for_full_rebuild(conn, agency_ids)
    failed = []
    for aid in agency_ids:
        try:
            logger.info(f"--- analyze agency_id={aid} ---")
            with pipeline_runs.record_run(conn, "analyze", agency_id=aid) as run:
                run.rebuild_headline = analyze(aid, conn, ch_client, db_url=DATABASE_URL)
        except Exception:
            logger.exception(f"analyze failed for agency {aid}")
            failed.append(aid)
    conn.close()
    if failed:
        logger.error(f"analyze-all: {len(failed)} of {len(agency_ids)} agencies failed: {failed}")
        sys.exit(1)
    logger.info(f"analyze-all: all {len(agency_ids)} agencies analyzed.")


def cmd_rebuild_places(args):
    """Rebuild the places over every live agency's stops now, rather than at
    the next analyze run; ``--force`` rewrites them even when neither the
    stops nor the rule moved."""
    from pipeline import stop_places

    conn = _get_conn()
    rewritten = stop_places.rebuild(conn, force=args.force)
    conn.commit()
    conn.close()
    logger.info("rebuild_places: rewritten." if rewritten else "rebuild_places: stops unchanged, nothing written.")


def cmd_restamp_archive(args):
    """Restamp archive-ingested `updates` rows with the time archive ingest
    assigns today (pipeline.restamp_archive). Prints the plan and writes
    nothing unless --apply."""
    from contextlib import ExitStack

    from pipeline.analyze import mark_for_full_rebuild
    from pipeline.clickhouse import ch_conn_kwargs, get_client
    from pipeline.locks import agency_ingest_lock, held_pipeline_locks, try_lock_ingest_analyze
    from pipeline.restamp_archive import (
        BACKUP_TABLE,
        interrupted_run,
        leftover_exists,
        leftover_guidance,
        plan_restamp,
        preflight,
        restamp_archive_rows,
        settle_interrupted_run,
    )

    def next_steps(refused: int = 0):
        logger.info(f"The rows as they were are in {BACKUP_TABLE}.")
        if refused:
            logger.info(
                f"{refused} rows left out as ingest would are only there, until an archive ingest re-reads their files."
            )
        logger.info("Next: analyze_all (rebuilds every date of the agencies moved), then check_aggs;")
        logger.info(f"drop {BACKUP_TABLE} once the aggregates are right.")

    def still_locked():
        # The copy leaves `conn` idle for its whole length; a session lost
        # meanwhile has released every lock, so the swap must not go ahead.
        assert conn is not None
        if held_pipeline_locks(conn) < 1 + len(moved):
            raise RuntimeError("the pipeline lock was lost during the copy; nothing was swapped")

    ch_client = get_client()
    conn = None
    try:
        if args.apply:
            conn = _get_conn()
            # Held until `conn` closes: no ingest, promotion or analyze writes
            # `updates`, or reads it across the swap, while the run is open.
            if not try_lock_ingest_analyze(conn):
                logger.error("restamp_archive: an ingest or analyze job holds the pipeline lock; rerun once it ends.")
                sys.exit(1)
        if leftover_exists(ch_client):
            logger.error(leftover_guidance(ch_client))
            sys.exit(1)
        if args.apply:
            # Settled before planning: once its swap is done, an interrupted
            # run's `updates` reads as nothing to move.
            if settle_interrupted_run(ch_client):
                logger.info("finished an interrupted restamp.")
                next_steps()
        elif interrupted_run(ch_client):
            logger.warning("an earlier --apply run stopped partway; --apply finishes it first.")
        plan = plan_restamp(ch_client)
        for p in plan:
            logger.info(
                f"agency {p.agency_id}: {p.rows_to_move} of {p.archive_rows} archive rows move "
                f"({p.min_shift_sec}s to {p.max_shift_sec}s), {p.rows_refused} left out as ingest would; "
                f"{p.unreadable_names} under names the rule cannot read"
            )
        moved = [p.agency_id for p in plan if p.rows_to_move or p.rows_refused]
        if not args.apply:
            logger.info("dry run: nothing written. Rerun with --apply.")
            return
        if not moved:
            logger.info("nothing to move.")
            return
        preflight(ch_client)
        kw = ch_conn_kwargs()
        logger.info(f"restamping {kw['database']} on {kw['host']}:{kw['port']}")
        with ExitStack() as held:
            for agency_id in moved:
                held.enter_context(agency_ingest_lock(conn, agency_id))
            # Marked first: a mark lost after the swap would never be redone,
            # since the rerun finds nothing left to move. A swap that then
            # fails costs only a rebuild that was not needed.
            mark_for_full_rebuild(conn, moved)
            restamp_archive_rows(ch_client, agencies=moved, before_swap=still_locked)
        logger.info("restamped.")
        next_steps(sum(p.rows_refused for p in plan))
    finally:
        if conn is not None:
            conn.close()


def cmd_check_aggs(args):
    """Report agencies whose aggregates lag their newest completed day, and
    list the analyzed days whose rows came mostly from the live path.

    Exits nonzero if any agency is stale — the post-merge / monitoring guard.
    A live-sourced day is listed but does not fail it: it is history the
    archive has yet to replace, not a stale aggregate. Nor does a day holding
    both sources, though analyze counts it twice: dev's upgrade runs this
    check with no sanctioned way to settle one, and the next archive ingest
    whose folder reaches the day settles it: to its archive when that folder
    covers it, else to its live copy.
    """
    from pipeline.clickhouse import get_client
    from pipeline.freshness import check_agg_freshness, day_ranges, live_sourced_days, two_source_days

    conn = _get_conn()
    with conn.cursor() as cur:
        cur.execute(ACTIVE_AGENCY_IDS_SQL)
        agency_ids = [r[0] for r in cur.fetchall()]
    ch_client = get_client()
    stale = check_agg_freshness(conn, ch_client, agency_ids)
    live = live_sourced_days(conn, agency_ids)
    both = two_source_days(conn, ch_client, agency_ids)
    conn.close()
    for days in live:
        final = f"; {days.final} more on or before its retention floor are final" if days.final else ""
        listed = f": {day_ranges(days.open)}" if days.open else ""
        logger.warning(f"LIVE-SOURCED agency {days.agency_id}: {len(days.open)} day(s){listed}{final}")
    for agency_id, mixed in both.items():
        logger.warning(
            f"TWO SOURCES agency {agency_id}: {day_ranges(mixed)} hold archive and live rows at once, which analyze "
            "counts twice; the next archive ingest whose folder reaches the day settles it: to its archive when "
            "that folder covers it, else to its live copy"
        )
    for s in stale:
        logger.error(
            f"STALE agency {s.agency_id}: aggs cover {s.agg_max_day}, live completed through {s.live_max_completed_day}"
        )
    if stale:
        sys.exit(1)
    logger.info(f"check-aggs: all {len(agency_ids)} agencies fresh.")


def cmd_check_migrations(args):
    """Report migrations on disk not applied to the DB; nonzero exit if any behind."""
    from db.migrate import pending_migrations

    # Reports "everything is pending" against a database that has no schema
    # yet, which is a legitimate thing to ask before migrating one.
    conn = _get_conn(require_schema=False)
    pending = pending_migrations(conn)
    conn.close()
    if pending:
        logger.error(f"schema behind: {len(pending)} migration(s) not applied: {pending}")
        sys.exit(1)
    logger.info("schema up to date.")


def _delivery_conn():
    """The run's connection, opened before the delivery switch is read: the
    switch can be on through an admin override only the database holds, and
    an unreachable database must fail the run rather than read as off."""
    try:
        return _get_conn()
    except psycopg2.OperationalError as exc:
        logger.error(f"delivery: the database could not be reached ({type(exc).__name__}); nothing was sent")
        sys.exit(1)


def _delivery_switched_on(conn) -> bool:
    """The delivery switch, read on the run's connection. A read that fails
    fails the run: the switch may be on, or off, through an override only
    the database holds."""
    from pipeline.delivery.run import delivery_enabled

    try:
        return delivery_enabled(conn)
    except Exception as exc:
        logger.error(f"delivery: the switch could not be read ({type(exc).__name__}); nothing was sent")
        sys.exit(1)


def cmd_digest(args):
    """Print the daily digest for one completed day (default: yesterday JST),
    and send it to each channel ``--to`` names once the delivery switch is on.
    A day not yet settled for the channels still owed it exits EX_TEMPFAIL."""
    from datetime import date, timedelta
    from zoneinfo import ZoneInfo

    from pipeline.delivery.channels import DIGEST_TO_ENV, DeliveryConfigError
    from pipeline.delivery.ledger import already_sent
    from pipeline.delivery.run import DELIVERY_FLAG, deliver, digest_unsettled, now_utc, resolve_targets
    from pipeline.digest.build import build_digest
    from pipeline.digest.render import digest_subject, render_digest
    from pipeline.service_day import service_date_of

    sinks = list(dict.fromkeys(args.to or ["stdout"]))
    remote = [s for s in sinks if s != "stdout"]
    conn = _delivery_conn()
    try:
        if remote and not _delivery_switched_on(conn):
            logger.warning(f"delivery: {DELIVERY_FLAG} is off; nothing is sent to {', '.join(remote)}")
            remote = []
            if "stdout" not in sinks:
                return
        try:
            targets = resolve_targets(remote, DIGEST_TO_ENV, os.environ)
        except DeliveryConfigError as exc:
            logger.error(f"delivery: {exc}")
            sys.exit(2)
        now = now_utc()
        if args.day:
            target_day = date.fromisoformat(args.day)
        else:
            target_day = now.astimezone(ZoneInfo("Asia/Tokyo")).date() - timedelta(days=1)
        day = target_day.isoformat()
        pending = [t for t in targets if not already_sent(conn, "digest", day, args.locale, t.channel)]
        if targets and not pending:
            logger.info(f"delivery: digest {day} ({args.locale}) was already sent to every channel")
            if "stdout" not in sinks:
                return
        data = build_digest(conn, target_day)
        text = render_digest(data, args.locale)
        if "stdout" in sinks:
            sys.stdout.write(text)
        if not pending:
            return
        # The service day, not the calendar's: until 04:00 JST yesterday's
        # service is still running.
        unsettled = digest_unsettled(data, service_date_of(now), final=args.final)
        if unsettled is not None:
            hint = "" if args.final else "; the day's --final run sends it as it stands"
            logger.error(f"delivery: digest {day} is not settled ({unsettled}); nothing was sent{hint}")
            sys.exit(EX_TEMPFAIL)
        failures = deliver(
            conn,
            pending,
            kind="digest",
            period=day,
            scope=args.locale,
            subject=digest_subject(data, args.locale),
            text=text,
        )
    finally:
        conn.close()
    if failures:
        sys.exit(1)


def _deliver_council_month(conn, agency_id: int, first, last, today, locale: str, targets) -> tuple[int, bool]:
    """Send one agency's council report for the month unless it is sent,
    unobserved or not yet settled: how many failures that counts, and whether
    it waits for the month to settle."""
    import asyncio

    from pipeline.delivery.council import (
        CouncilReportBusy,
        CouncilReportError,
        has_observations,
        month_sources,
        render_council_report,
        settle_by,
    )
    from pipeline.delivery.ledger import already_sent
    from pipeline.delivery.run import deliver

    period = f"{first:%Y-%m}"
    scope = f"agency {agency_id} {locale}"
    label = f"council_report {period} ({scope})"
    if already_sent(conn, "council_report", period, scope, "email"):
        logger.info(f"delivery: {label} was already sent; not sent again")
        return 0, False
    if not has_observations(conn, agency_id, first, last):
        logger.info(f"delivery: {label} has no observations; not sent")
        return 0, False
    sources = month_sources(conn, agency_id, first, last)
    if not sources.settled and today < settle_by(last):
        logger.warning(
            f"delivery: {label} is not settled: {last} is not yet read from the archive; nothing was sent, "
            f"and from {settle_by(last)} it is sent as it stands"
        )
        return 0, True
    try:
        report = asyncio.run(
            render_council_report(
                DATABASE_URL, agency_id, first, last, locale, provisional_days=sources.provisional_days
            )
        )
    except CouncilReportBusy as exc:
        logger.warning(f"delivery: {label}: {exc}; nothing was sent")
        return 0, True
    except CouncilReportError as exc:
        logger.error(f"delivery: {exc}")
        return 1, False
    failures = deliver(
        conn,
        targets,
        kind="council_report",
        period=period,
        scope=scope,
        subject=report.subject,
        text=report.body,
        attachments=[report.attachment],
        snapshot_id=report.snapshot_id,
    )
    return failures, False


def cmd_deliver_council_report(args):
    """Email each agency's council summary for one closed calendar month
    (default: the previous month in Japan time), once per agency, month and
    language. Exits 1 when a report failed, else EX_TEMPFAIL when one waits
    for its month to settle."""
    from api.range import jst_today
    from pipeline.delivery.channels import COUNCIL_TO_ENV, DeliveryConfigError
    from pipeline.delivery.council import month_bounds, previous_month
    from pipeline.delivery.run import DELIVERY_FLAG, resolve_targets

    conn = _delivery_conn()
    failures = 0
    unsettled = 0
    try:
        if not _delivery_switched_on(conn):
            logger.warning(f"delivery: {DELIVERY_FLAG} is off; no council report is sent")
            return
        try:
            targets = resolve_targets(["email"], COUNCIL_TO_ENV, os.environ)
        except DeliveryConfigError as exc:
            logger.error(f"delivery: {exc}")
            sys.exit(2)
        today = jst_today()
        try:
            first, last = month_bounds(args.month) if args.month else previous_month(today)
        except ValueError:
            logger.error(f"delivery: --month {args.month!r} is not YYYY-MM")
            sys.exit(2)
        if last >= today:
            logger.error(f"delivery: {first:%Y-%m} is not a closed month in Japan time; nothing was sent")
            sys.exit(2)
        with conn.cursor() as cur:
            cur.execute("SELECT agency_id FROM agencies WHERE deleted_at IS NULL ORDER BY agency_id")
            agency_ids = [r[0] for r in cur.fetchall()]
        conn.rollback()
        if args.agency_id:
            unknown = sorted(set(args.agency_id) - set(agency_ids))
            if unknown:
                logger.error(f"delivery: no such agency: {unknown}")
                sys.exit(2)
            agency_ids = [a for a in agency_ids if a in set(args.agency_id)]
        for agency_id in agency_ids:
            # One agency's failure, a database error included, is counted
            # once and leaves the others to be sent.
            try:
                failed, waits = _deliver_council_month(conn, agency_id, first, last, today, args.locale, targets)
            except Exception as exc:
                failed, waits = 1, False
                conn.rollback()
                logger.error(f"delivery: the council report for agency {agency_id} failed ({type(exc).__name__})")
            failures += failed
            unsettled += waits
    finally:
        conn.close()
    if failures:
        sys.exit(1)
    if unsettled:
        sys.exit(EX_TEMPFAIL)


def cmd_ingest_live(args):
    """Fetch and ingest the live GTFS-RT feed for one or all agencies.

    All-agencies branch: run-all-then-report, matching cmd_analyze_all — one
    agency raising (network timeout, a rejected feed_url, a malformed
    trip_id_pattern regex) does not abort the others, so a single scheduled
    run surfaces every failure instead of silently skipping every agency
    after the first one that errors. ingest_live() has no internal
    rollback-on-error of its own (unlike analyze()), so the connection is
    rolled back here before continuing to the next agency.

    An agency refused for having no timetable loaded is not a failure here:
    it is logged without a traceback and, when nothing else failed, the run
    exits EX_CONFIG rather than 1, so a polling loop does not back off from
    feeds that are fine.
    """
    from pipeline.clickhouse import get_client
    from pipeline.ingest import StaticTimetableMissing, ingest_live

    conn = _get_conn()
    _lock_or_exit(conn, "ingest-live", "ingest")
    ch_client = get_client()
    if args.agency_id is not None:
        try:
            with pipeline_runs.record_run(conn, "ingest", agency_id=int(args.agency_id)) as run:
                run.rows = ingest_live(int(args.agency_id), conn, ch_client)
        except StaticTimetableMissing as exc:
            _exit_no_timetable(conn, exc)
        conn.close()
        return

    with conn.cursor() as cur:
        cur.execute(ACTIVE_AGENCY_IDS_SQL)
        agency_ids = [r[0] for r in cur.fetchall()]
    if not agency_ids:
        logger.info("No agencies found.")
        conn.close()
        return
    failed = []
    no_timetable = []
    for aid in agency_ids:
        try:
            logger.info(f"--- Ingesting agency_id={aid} ---")
            with pipeline_runs.record_run(conn, "ingest", agency_id=aid) as run:
                run.rows = ingest_live(aid, conn, ch_client)
        except StaticTimetableMissing as exc:
            logger.error(f"ingest-live: {exc}")
            conn.rollback()
            no_timetable.append(aid)
        except Exception:
            logger.exception(f"ingest-live failed for agency {aid}")
            conn.rollback()
            failed.append(aid)
    conn.close()
    if no_timetable:
        logger.error(f"ingest-live: {len(no_timetable)} agencies have no timetable loaded: {no_timetable}")
    if failed:
        logger.error(f"ingest-live: {len(failed)} of {len(agency_ids)} agencies failed: {failed}")
        sys.exit(1)
    if no_timetable:
        sys.exit(EX_CONFIG)
    logger.info(f"ingest-live: all {len(agency_ids)} agencies ingested.")


def cmd_poll(args):
    """Run the standalone GTFS-RT poller until SIGTERM (pipeline.poller)."""
    import pathlib
    import threading

    from pipeline.poller import Poller, configured_heartbeat, configured_interval_sec, install_stop_handlers

    interval = args.interval or configured_interval_sec()
    archive_dir = pathlib.Path(args.archive_dir or os.environ.get("POLLER_ARCHIVE_DIR") or "archive")
    if os.environ.get("OBJECT_STORE_BUCKET"):
        logger.warning("poll: OBJECT_STORE_BUCKET is set, but the poller keeps its tarballs on %s only", archive_dir)
    stop = threading.Event()
    install_stop_handlers(stop)
    Poller(archive_dir, interval_sec=interval, heartbeat=configured_heartbeat(), stop=stop).run()


def cmd_migrate(args) -> list[str]:
    """Apply or roll back schema migrations. Returns the versions an `up` applied."""
    from db.migrate import DestructiveMigrationError, allowed_destructive_ups, migrate_down, migrate_up

    # The one command whose whole purpose is a database that does not have the
    # schema yet, so it cannot require one.
    conn = _get_conn(require_schema=False)
    try:
        if args.direction == "up":
            return migrate_up(conn, allow_destructive=allowed_destructive_ups(args.allow_destructive_up))
        migrate_down(args.target, conn, force_destructive=args.force_destructive)
        return []
    except DestructiveMigrationError as refused:
        sys.exit(f"migrate {args.direction}: {refused}")
    finally:
        conn.close()


def cmd_schema_up(args):
    """Bring both stores' schemas up to date: `migrate up` for Postgres, then
    the ClickHouse schema (db.clickhouse.bootstrap), then record the release
    (pipeline.deploys). What a deployment runs before it starts."""
    from db.clickhouse.bootstrap import apply_schema
    from pipeline.clickhouse import get_client
    from pipeline.deploys import record_deploy, release_sha

    applied = cmd_migrate(argparse.Namespace(direction="up", allow_destructive_up=args.allow_destructive_up))
    client = get_client()
    try:
        apply_schema(client)
    finally:
        client.close()
    record_deploy(lambda: _get_conn(require_schema=False), release_sha(), applied)


def cmd_prune_query_log(args):
    """Delete ask_query_log rows older than the retention window (default 90 days)."""
    import asyncio

    import asyncpg

    days = int(args.days)

    async def run():
        """Async body executed via asyncio.run()."""
        _log_target()
        conn = await asyncpg.connect(DATABASE_URL)
        try:
            await guard_async_conn(conn)
            result = await conn.execute(prune_query_log_sql(days))
            logger.info(f"prune_query_log: {result}")
        finally:
            await conn.close()

    asyncio.run(run())


def cmd_prune_pipeline_runs(args):
    """Delete pipeline_runs rows older than the retention window (default 90 days)."""
    import asyncio

    import asyncpg

    days = int(args.days)

    async def run():
        """Async body executed via asyncio.run()."""
        _log_target()
        conn = await asyncpg.connect(DATABASE_URL)
        try:
            await guard_async_conn(conn)
            result = await conn.execute(prune_pipeline_runs_sql(days))
            logger.info(f"prune_pipeline_runs: {result}")
        finally:
            await conn.close()

    asyncio.run(run())


def cmd_prune_admin_audit(args):
    """Delete admin_audit rows older than the retention window (default 400 days)."""
    import asyncio

    import asyncpg

    days = int(args.days)

    async def run():
        """Async body executed via asyncio.run()."""
        _log_target()
        conn = await asyncpg.connect(DATABASE_URL)
        try:
            await guard_async_conn(conn)
            result = await conn.execute(prune_admin_audit_sql(days))
            logger.info(f"prune_admin_audit: {result}")
        finally:
            await conn.close()

    asyncio.run(run())


def cmd_prune_personal_data(args):
    """Delete personal data past the privacy policy's retention (usage counts, login history, expired sessions)."""
    import asyncio

    import asyncpg

    months = int(args.months)

    async def run():
        """Async body executed via asyncio.run()."""
        _log_target()
        conn = await asyncpg.connect(DATABASE_URL)
        try:
            await guard_async_conn(conn)
            for sql in personal_data_prune_sql(months):
                result = await conn.execute(sql)
                logger.info(f"prune_personal_data: {sql.split()[2]}: {result}")
        finally:
            await conn.close()

    asyncio.run(run())


def cmd_prune_updates(args):
    """Drop the ClickHouse `updates` months past the horizon whose aggregates
    are complete, raising each affected agency's retention floor
    (pipeline.retention.prune_updates). Drops only while updates_prune_enabled
    is on; ``--dry-run`` lists what a run would drop and what it keeps,
    whatever the switch says."""
    from pipeline.clickhouse import get_client
    from pipeline.retention import prune_updates

    conn = _get_conn()
    try:
        result = prune_updates(
            conn,
            get_client(),
            acquire=lambda: _lock_or_exit(conn, "prune-updates", "retention"),
            days=int(args.days),
            dry_run=args.dry_run,
        )
    finally:
        conn.close()
    if not result.enabled and not args.dry_run:
        return
    drop = "would drop" if args.dry_run else "dropped"
    for verdict in result.verdicts:
        partition = verdict.partition
        if verdict.held_by is None:
            agencies = ", ".join(map(str, partition.agency_ids))
            logger.info(
                f"prune_updates: {drop} {partition.partition_id} ({partition.rows} rows, {partition.bytes} bytes); "
                f"agencies {agencies} keep their aggregates before {verdict.floor.isoformat()} as final"
            )
        else:
            logger.info(f"prune_updates: keeping {partition.partition_id}: {verdict.held_by}")
    if not result.verdicts:
        logger.info(f"prune_updates: no partition is past the {int(args.days)}-day horizon")


def cmd_ingest_weather(args):
    """Fetch observed daily weather for every configured representative station."""
    from pipeline.weather import PUBLICATION_WINDOW_DAYS, ingest_weather

    days = PUBLICATION_WINDOW_DAYS if args.days is None else int(args.days)
    conn = _get_conn()
    try:
        # Fleet-wide, not per-agency: the pass covers every configured
        # station, and several agencies may share one.
        with pipeline_runs.record_run(conn, "weather") as run:
            written, considered, failed = ingest_weather(conn, days=days)
            run.rows = written
    finally:
        conn.close()
    if failed:
        logger.error(f"ingest_weather: {len(failed)} station(s) failed: {failed}")
        sys.exit(1)
    logger.info(f"ingest_weather: wrote {written} station-day(s) of {considered} examined.")


def cmd_reprobe_rt_coverage(args):
    """Re-probe every agency whose RT field-coverage verdict is missing,
    refuted or about to lapse, during its service hours.

    A poll too thin to count is not a failure: the next day's run tries
    again. An agency whose probe closes ``error`` (the cases are listed in
    ``pipeline.rt_coverage_reprobe``'s module docstring) fails the command,
    so a scheduler that pages on a nonzero exit hears about it."""
    from pipeline import rt_coverage_reprobe

    conn = _get_conn()
    try:
        outcome = rt_coverage_reprobe.reprobe_due_agencies(conn, DATABASE_URL)
    finally:
        conn.close()
    if not (outcome.recorded or outcome.skipped or outcome.failed):
        logger.info("reprobe_rt_coverage: nothing due in service hours")
        return
    logger.info(
        f"reprobe_rt_coverage: recorded {len(outcome.recorded)} agency(ies) {outcome.recorded}, "
        f"skipped {len(outcome.skipped)} {outcome.skipped}, failed {len(outcome.failed)} {outcome.failed}"
    )
    if outcome.failed:
        sys.exit(1)


def cmd_ingest_alerts(args):
    """Read every agency's Service Alerts feed once (`pipeline.service_alerts`).
    A feed that fails is logged and fails the command after the others ran."""
    from pipeline.service_alerts import ingest_all_alerts

    conn = _get_conn()
    try:
        outcome = ingest_all_alerts(conn)
    finally:
        conn.close()
    logger.info(f"ingest_alerts: stored {sum(outcome.stored.values())} alert(s) for {len(outcome.stored)} agency(ies)")
    if outcome.failed:
        logger.error(f"ingest_alerts: {len(outcome.failed)} agency(ies) failed: {outcome.failed}")
        sys.exit(1)


def cmd_ingest_ml(args):
    """Pull the ML workbench's latest published forecast, its weekly evaluation summaries and live scorecards,
    and the daily GTFS-RT validator summaries from R2 (transit-ml) into Postgres.

    Operator-run, so it fails loudly: the cron sweep's copy of this step logs
    and carries on, which would turn a wrong token into a silent "0 rows"."""
    from pipeline import ml_evaluation_ingest, ml_forecast_ingest, rt_validation_ingest

    try:
        s3, bucket = ml_forecast_ingest.s3_client_from_env()
    except ml_forecast_ingest.StoreNotConfigured as exc:
        logger.error(f"ingest_ml: ML store {exc}")
        sys.exit(2)
    conn = _get_conn()
    try:
        forecast = ml_forecast_ingest.load_forecast(conn, s3, bucket)
        evaluations = ml_evaluation_ingest.load_evaluations(conn, s3, bucket)
        live = ml_evaluation_ingest.load_live_evaluations(conn, s3, bucket)
        validation = rt_validation_ingest.load_validation(conn, s3, bucket)
    except (
        ml_forecast_ingest.ForecastReadError,
        ml_forecast_ingest.ForecastWriteError,
        ml_evaluation_ingest.EvaluationReadError,
        ml_evaluation_ingest.EvaluationWriteError,
        rt_validation_ingest.ValidationReadError,
        rt_validation_ingest.ValidationWriteError,
    ) as exc:
        logger.error(f"ingest_ml: {type(exc).__name__}: {exc}")
        sys.exit(1)
    finally:
        conn.close()
    if forecast.prefix is None:
        logger.info("ingest_ml: no forecast has been published yet")
    else:
        logger.info(f"ingest_ml: upserted {forecast.rows} row(s) from {forecast.prefix}")
    if evaluations.listed == 0:
        logger.info("ingest_ml: no evaluation summary has been published yet")
    else:
        logger.info(f"ingest_ml: upserted {evaluations.upserted} evaluation summary(ies)")
    if evaluations.skipped:
        logger.warning(f"ingest_ml: skipped unreadable or unsupported summaries: {', '.join(evaluations.skipped)}")
    if live.listed == 0:
        logger.info("ingest_ml: no live scorecard has been published yet")
    else:
        logger.info(f"ingest_ml: upserted {live.upserted} live scorecard(s)")
    if live.skipped:
        logger.warning(f"ingest_ml: skipped unreadable or unsupported live scorecards: {', '.join(live.skipped)}")
    if validation.listed == 0:
        logger.info("ingest_ml: no validator summary has been published yet")
    else:
        logger.info(f"ingest_ml: upserted {validation.upserted} validator summary(ies) of {validation.fetched} fetched")
    # Untrusted and malformed keys need fixing at their source; an unknown
    # agency's keys are history waiting for it, picked up once it is added.
    for reason in (rt_validation_ingest.UNTRUSTED, rt_validation_ingest.MALFORMED):
        if validation.skipped.get(reason):
            logger.warning(
                f"ingest_ml: skipped validator summaries ({reason}): {', '.join(validation.skipped[reason])}"
            )
    if unknown := validation.skipped.get(rt_validation_ingest.UNKNOWN_AGENCY):
        logger.warning(f"ingest_ml: {len(unknown)} validator summary key(s) name an agency not in this database")


def main():
    """Parse CLI arguments and dispatch to the appropriate command handler."""
    from pipeline.static_fetcher import DEFAULT_STATIC_DEST

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description="GTFS pipeline CLI")
    sub = parser.add_subparsers(dest="command")

    p_add = sub.add_parser(
        "add_agency",
        help="Probe a GTFS-RT feed against its static zip and add it with the strategies the probe chooses",
    )
    p_add.add_argument("--feed-url", required=True)
    p_add.add_argument(
        "--static-url",
        default=None,
        help="GTFS static zip; given, the feed is probed first. Without it, --name is required and the row is "
        "added with no strategies",
    )
    p_add.add_argument("--name", default=None, help="default: the static zip's agency.txt name")
    p_add.add_argument(
        "--probe-seconds",
        type=float,
        default=None,
        help="how long to poll the feed (default 120), once every $POLL_INTERVAL_SEC, else 60, seconds",
    )
    p_add.add_argument("--accept-empty", action="store_true", help="add a feed that sent nothing during the probe")
    p_add.add_argument("--dry-run", action="store_true", help="probe and report; write nothing")

    p_seed = sub.add_parser("seed_agencies", help="Upsert agencies from a CSV (idempotent)")
    p_seed.add_argument("csv", help="Path to agencies CSV (default: ./agencies.csv)", nargs="?", default="agencies.csv")

    p_ingest = sub.add_parser("ingest")
    p_ingest.add_argument("folder")
    p_ingest.add_argument("--agency-id", default=None)
    p_ingest.add_argument("--strict", action="store_true", help=f"exit {EX_DATAERR} if any file was skipped, not 0")

    p_static = sub.add_parser("load_static")
    p_static.add_argument("path")
    p_static.add_argument("--agency-id", default=None)

    p_refresh = sub.add_parser(
        "refresh-static",
        help="Conditionally fetch + load static GTFS via the agency's static_strategy",
    )
    p_refresh.add_argument("--agency-id", default=None, help="Specific agency (default: all configured)")
    p_refresh.add_argument("--dest", default=DEFAULT_STATIC_DEST, help="Local destination directory for fetched zips")
    p_refresh.add_argument(
        "--force",
        action="store_true",
        help=(
            "Reload even when the source reports nothing newer than the zip that last loaded, "
            "e.g. to fill a column a migration added to the static tables. An agency with no "
            "timetable loaded is always reloaded this way"
        ),
    )

    full_help = "Rebuild every date, not only the ones whose row counts changed"
    p_analyze = sub.add_parser("analyze")
    p_analyze.add_argument("--agency-id", default=None)
    p_analyze.add_argument("--full", action="store_true", help=full_help)

    p_analyze_all = sub.add_parser("analyze_all", help="Analyze every agency; nonzero exit if any fails")
    p_analyze_all.add_argument("--full", action="store_true", help=full_help)
    sub.add_parser("check_aggs", help="Report agencies with stale aggregates; nonzero exit if any")
    p_places = sub.add_parser("rebuild_places", help="Rebuild the cross-operator places from every agency's stops")
    p_places.add_argument("--force", action="store_true", help="Rewrite them even when the stops did not move")
    p_restamp = sub.add_parser(
        "restamp_archive", help="Restamp archive-ingested updates rows with the time archive ingest assigns today"
    )
    p_restamp.add_argument("--apply", action="store_true", help="Write the restamp (default: print the plan only)")
    sub.add_parser("check_migrations", help="Report unapplied migrations; nonzero exit if the DB schema is behind")

    p_digest = sub.add_parser("digest", help="Print the daily network-health digest (Markdown)")
    p_digest.add_argument("--day", default=None, help="Target day YYYY-MM-DD (default: yesterday JST)")
    p_digest.add_argument("--locale", default="ja", choices=["ja", "en"])
    p_digest.add_argument(
        "--final",
        action="store_true",
        help="The day's last run: send even when an agency's figures are missing or stale, labelled as such "
        "(without it, such a day is not sent)",
    )
    p_digest.add_argument(
        "--to",
        action="append",
        choices=["stdout", "slack", "email"],
        help="Where the digest goes; repeat for several (default: stdout). slack and email need "
        "scheduled_delivery_enabled on and their DELIVERY_* settings",
    )

    p_council = sub.add_parser(
        "deliver-council-report",
        help="Email each agency's council summary for a month to $DELIVERY_COUNCIL_EMAIL_TO, once",
    )
    p_council.add_argument("--month", default=None, help="YYYY-MM (default: the previous month, Japan time)")
    p_council.add_argument("--locale", default="ja", choices=["ja", "en"])
    p_council.add_argument(
        "--agency-id", type=int, action="append", default=[], help="Only this agency; repeatable (default: all)"
    )

    p_live = sub.add_parser("ingest_live", help="Fetch and ingest live GTFS-RT from each agency's feed_url")
    p_live.add_argument("--agency-id", required=False, default=None, help="Agency ID to ingest (default: all agencies)")

    p_schema = sub.add_parser("schema-up", help="migrate up, then apply the ClickHouse schema")
    p_schema.add_argument(
        "--allow-destructive-up",
        action="append",
        default=[],
        metavar="VERSION",
        help="as for `migrate up`",
    )

    p_poll = sub.add_parser("poll", help="Poll every enabled agency's GTFS-RT feed, archive it and ingest it")
    p_poll.add_argument("--archive-dir", default=None, help="default: $POLLER_ARCHIVE_DIR, else ./archive")
    p_poll.add_argument("--interval", type=float, default=None, help="seconds; default: $POLL_INTERVAL_SEC, else 60")

    p_migrate = sub.add_parser("migrate", help="Apply or roll back schema migrations")
    p_migrate.add_argument("direction", choices=["up", "down"], nargs="?", default="up")
    p_migrate.add_argument(
        "--target",
        default=None,
        help="Roll back to (not including) this version, e.g. --target 0002",
    )
    p_migrate.add_argument(
        "--force-destructive",
        action="store_true",
        help="Allow rolling back a down migration marked `-- DESTRUCTIVE`, or one that loses data below a "
        "retention floor (see db/migrations/README.md)",
    )
    p_migrate.add_argument(
        "--allow-destructive-up",
        action="append",
        default=[],
        metavar="VERSION",
        help="the owner's go-ahead for a pending up migration that loses data below this database's retention "
        "floor; also read from MIGRATE_ALLOW_DESTRUCTIVE_UP=V1,V2",
    )

    p_prune = sub.add_parser("prune_query_log", help="Delete ask_query_log rows older than N days")
    p_prune.add_argument("--days", type=int, default=QUERY_LOG_RETENTION_DAYS)

    p_prune_runs = sub.add_parser("prune-pipeline-runs", help="Delete pipeline_runs rows older than N days")
    p_prune_runs.add_argument("--days", type=int, default=PIPELINE_RUNS_RETENTION_DAYS)

    p_prune_audit = sub.add_parser("prune-admin-audit", help="Delete admin_audit rows older than N days")
    p_prune_audit.add_argument("--days", type=int, default=ADMIN_AUDIT_RETENTION_DAYS)

    p_prune_personal = sub.add_parser(
        "prune-personal-data", help="Delete usage counts and login history older than N months, and expired sessions"
    )
    p_prune_personal.add_argument("--months", type=int, default=PERSONAL_DATA_RETENTION_MONTHS)

    p_prune_updates = sub.add_parser(
        "prune-updates",
        help="Drop ClickHouse `updates` months past the horizon whose aggregates are complete "
        "(off unless updates_prune_enabled is on)",
    )
    p_prune_updates.add_argument("--days", type=int, default=UPDATES_RETENTION_DAYS)
    p_prune_updates.add_argument(
        "--dry-run", action="store_true", help="List what a run would drop and keep; write nothing"
    )

    p_weather = sub.add_parser(
        "ingest_weather",
        help="Fetch observed daily weather for each agency's representative station",
    )
    p_weather.add_argument(
        "--days",
        type=int,
        default=None,
        help=(
            "How many whole days back from yesterday to cover (default and maximum: the "
            "source's publication window, since a day past it is unfetchable). Today is never "
            "fetched -- a day in progress cannot be aggregated whole"
        ),
    )
    sub.add_parser("ingest_alerts", help="Read each agency's GTFS-RT Service Alerts feed (its alerts_url) once")
    sub.add_parser("ingest_ml", help="Pull the latest published ML forecast from R2 into Postgres")
    sub.add_parser(
        "reprobe_rt_coverage",
        help="Re-probe each agency whose RT field-coverage verdict is missing, refuted or about to lapse",
    )

    args = parser.parse_args()
    if args.command == "add_agency":
        if args.static_url is None:
            if not args.name:
                p_add.error("--name is required without --static-url")
            if args.dry_run or args.accept_empty or args.probe_seconds is not None:
                p_add.error("--probe-seconds, --accept-empty and --dry-run need --static-url")
        if args.probe_seconds is not None and args.probe_seconds < 0:
            p_add.error("--probe-seconds must be >= 0")
        cmd_add_agency(args)
    elif args.command == "seed_agencies":
        cmd_seed_agencies(args)
    elif args.command == "ingest":
        cmd_ingest(args)
    elif args.command == "load_static":
        cmd_load_static(args)
    elif args.command == "analyze":
        cmd_analyze(args)
    elif args.command == "analyze_all":
        cmd_analyze_all(args)
    elif args.command == "check_aggs":
        cmd_check_aggs(args)
    elif args.command == "rebuild_places":
        cmd_rebuild_places(args)
    elif args.command == "restamp_archive":
        cmd_restamp_archive(args)
    elif args.command == "check_migrations":
        cmd_check_migrations(args)
    elif args.command == "digest":
        cmd_digest(args)
    elif args.command == "deliver-council-report":
        cmd_deliver_council_report(args)
    elif args.command == "ingest_live":
        cmd_ingest_live(args)
    elif args.command == "refresh-static":
        cmd_refresh_static(args)
    elif args.command == "schema-up":
        cmd_schema_up(args)
    elif args.command == "poll":
        cmd_poll(args)
    elif args.command == "migrate":
        cmd_migrate(args)
    elif args.command == "prune_query_log":
        cmd_prune_query_log(args)
    elif args.command == "prune-pipeline-runs":
        cmd_prune_pipeline_runs(args)
    elif args.command == "prune-admin-audit":
        cmd_prune_admin_audit(args)
    elif args.command == "prune-personal-data":
        cmd_prune_personal_data(args)
    elif args.command == "prune-updates":
        cmd_prune_updates(args)
    elif args.command == "ingest_weather":
        cmd_ingest_weather(args)
    elif args.command == "ingest_ml":
        cmd_ingest_ml(args)
    elif args.command == "ingest_alerts":
        cmd_ingest_alerts(args)
    elif args.command == "reprobe_rt_coverage":
        cmd_reprobe_rt_coverage(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()

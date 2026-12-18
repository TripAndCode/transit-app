"""GTFS-RT ingest router.

Looks up the ingest strategy for an agency and delegates pb decoding to it.
The router owns: file iteration (tarballs + loose .pb), captured_at
derivation, dedup against the updates table, and bulk INSERT.
"""

import logging
import pathlib
import re
import struct
import tarfile
import zlib
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Iterator
from zoneinfo import ZoneInfo

import psycopg2
from clickhouse_connect.driver.exceptions import DataError
from psycopg2.extensions import TRANSACTION_STATUS_INTRANS

from pipeline import archive_replace
from pipeline.clickhouse import (
    LIVE_TABLE,
    days_with_source,
    distinct_file_names,
    insert_updates,
    jst_date,
    recent_file_name_exists,
)
from pipeline.db import _static_loaded
from pipeline.locks import agency_ingest_lock
from pipeline.retention import retention_floor
from pipeline.strategies import get_ingest_strategy

# archive_captured_at is used below; the private helpers are back-compat
# re-exports that existing tests import from here.
from pipeline.strategies._pb import _dec, _fields, _read_ld, _read_varint, _ts, archive_captured_at  # noqa: F401
from pipeline.strategies.aomori_regex import (
    _TRIP_RE_DEFAULT,
    parse_trip_id,
)
from pipeline.url_guard import redact_url, redact_urls_in_text, safe_urlopen

logger = logging.getLogger(__name__)

_JST = ZoneInfo("Asia/Tokyo")

# Flush a ClickHouse insert after accumulating this many rows across files —
# large enough that per-insert's fixed overhead is amortized across
# thousands of rows instead of dozens (one insert per source file makes a
# large backfill dominated by per-insert overhead rather than actual CPU
# work), small enough to keep a single flush's memory footprint and latency
# modest even for a dense agency's file.
_BATCH_ROWS = 20_000

# YYYYMMDD path segment (e.g. tar member dir or .pb parent dir). Used to
# derive captured_at when the filename alone doesn't carry the date.
_DATE_DIR_RE = re.compile(r"\d{8}")


# Bytes that do not decode fail the same way however often they are read.
_UNDECODABLE = (IndexError, ValueError, struct.error, UnicodeDecodeError)
# So does an archive that cannot be unpacked, and a value either store
# refuses as data.
_PERMANENT = (*_UNDECODABLE, tarfile.TarError, EOFError, zlib.error, DataError, psycopg2.DataError)


@dataclass
class IngestReport:
    """Why the files an archive ingest left unstored failed.

    A transient failure (I/O, a store's error) is one a later run over the
    same file can get past: it records the UTC day the file's archive name
    carries in ``transient_days``, or counts it in ``transient_unplaced``
    when the name carries none. A permanent one (see ``_PERMANENT``) is only
    counted, since reading the file again cannot help.
    """

    transient_days: set[date] = field(default_factory=set)
    transient_unplaced: int = 0
    permanent: int = 0
    # The first transient failure on each day, as `<type>: <message>`.
    errors: dict[date, str] = field(default_factory=dict)

    def record(self, exc: BaseException, utc_day: str | None) -> None:
        if isinstance(exc, _PERMANENT):
            self.permanent += 1
            return
        try:
            day = datetime.strptime(utc_day or "", "%Y%m%d").date()
        except ValueError:
            self.transient_unplaced += 1
            return
        self.transient_days.add(day)
        self.errors.setdefault(day, redact_urls_in_text(f"{type(exc).__name__}: {exc}")[:300])


def _key_day(file_key: str) -> str | None:
    head, sep, _ = file_key.partition("/")
    return head if sep else None


def _date_dir(name: str) -> str:
    """Return *name* if it is a YYYYMMDD token, otherwise ``""``."""
    return name if _DATE_DIR_RE.fullmatch(name) else ""


def _jst_day(stamp: str) -> date:
    """The JST day a captured_at ISO stamp falls on: the day its rows will
    occupy in `updates`."""
    return datetime.fromisoformat(stamp).astimezone(_JST).date()


def _archive_since(tarballs: list[pathlib.Path], pb_loose: list[pathlib.Path]) -> date | None:
    """The earliest JST calendar day *any* file in this folder can be stamped
    with, or ``None`` when that cannot be established for every one of them.

    Bounds the already-ingested skip-list (`distinct_file_names`) to the span
    the folder actually covers, instead of reading the agency's whole history
    to answer a question about a few days. A file whose rows fall before the
    bound would read as new and be ingested twice, so anything that cannot be
    placed from the names alone collapses the answer to ``None``: a tarball
    with no date in its stem (its members fall back to their own inner
    directories, unreadable without opening the archive), a loose ``.pb``
    with no date directory (its captured_at falls back to ``now()``), or a
    token that is eight digits but not a date.

    A tarball member's own YYYYMMDD directory still overrides its tarball's
    stem, so a member can be stamped earlier than this bound — :func:`ingest`
    watches for that and drops the bound rather than trusting it.
    """
    tokens = []
    for tgz in tarballs:
        m = _DATE_DIR_RE.search(tgz.stem)
        if m is None:
            return None
        tokens.append(m.group(0))
    for path in pb_loose:
        token = _date_dir(path.parent.name)
        if not token:
            return None
        tokens.append(token)
    if not tokens:
        return None
    try:
        return min(datetime.strptime(t, "%Y%m%d").date() for t in tokens)
    except ValueError:
        return None


@contextmanager
def _savepoint(cur, name: str) -> Iterator[None]:
    """Run one file's Postgres work as a SAVEPOINT, so its failure leaves the
    transaction usable for the files after it.

    That work is only reads: the strategy's lookups (static_join's timetable
    probes, aomori_regex's trip_id pattern). Parsed rows go to ClickHouse
    through ``_flush``, outside any savepoint, so no rollback here can
    discard an ingested row. But a lookup that fails aborts the whole
    transaction, and every later statement on ``conn`` would then fail with
    "current transaction is aborted" until it ended. ``ROLLBACK TO
    SAVEPOINT`` clears that state for just this file, and the exception is
    re-raised for the caller's own try/except to log and count. A failure
    that never reached Postgres (a corrupt tar member, a decode error) rolls
    back a savepoint with nothing to undo.

    RELEASE is issued on both paths because ``ROLLBACK TO SAVEPOINT`` does
    not destroy the savepoint itself; without it, the next file's same-named
    ``SAVEPOINT`` would nest inside the still-live one instead of replacing
    it.
    """
    cur.execute(f"SAVEPOINT {name}")
    try:
        yield
    except Exception:
        cur.execute(f"ROLLBACK TO SAVEPOINT {name}")
        raise
    finally:
        cur.execute(f"RELEASE SAVEPOINT {name}")


def _resolve_strategy_name(agency_id: int, conn) -> str:
    """Return the ingest strategy name for an agency, falling back to aomori_regex."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT ingest_strategy FROM agencies WHERE agency_id = %s",
            (agency_id,),
        )
        row = cur.fetchone()
    if row and row[0]:
        return row[0]
    return "aomori_regex"  # back-compat for un-migrated agencies


def parse_pb(
    raw: bytes,
    captured_at: str,
    file_name: str,
    pattern: re.Pattern | None = None,
) -> list:
    """Legacy-shape parser behind the Aomori golden fixture, called only by
    tests/ask_eval/test_aomori_regression.py and scripts/capture_aomori_golden.py.

    Returns the legacy 12-tuple shape:
      (file_name, captured_at, trip_id, service, sched, route,
       stop_seq, stop_id, arr_delay, arr_time, dep_delay, dep_time)

    Note: the live ingest path never calls this function. New code should
    call the strategy module directly.
    """
    from pipeline.strategies._pb import _dec as _d
    from pipeline.strategies._pb import _fields as _f

    pat = pattern or _TRIP_RE_DEFAULT
    rows: list[tuple] = []
    try:
        top = _f(raw)
    except Exception:
        return rows
    for ent_bytes in top.get(2, []):
        ent = _f(ent_bytes)
        if 3 not in ent:
            continue
        tu = _f(ent[3][0])
        trip_id = None
        if 1 in tu:
            trip = _f(tu[1][0])
            if 1 in trip:
                trip_id = _d(trip[1][0])
        if not trip_id:
            continue
        parsed = parse_trip_id(trip_id, pattern=pat)
        if parsed is None:
            continue
        service = parsed.get("service")
        hour = parsed.get("hour", "")
        minute = parsed.get("minute", "")
        sched = f"{hour.zfill(2)}:{minute.zfill(2)}" if hour and minute else None
        route = parsed.get("route")
        for stu_bytes in tu.get(2, []):
            stu = _f(stu_bytes)
            stop_seq = stu.get(1, [None])[0]
            stop_id = None
            if 4 in stu:
                stop_id = _d(stu[4][0])
            arr_delay = arr_time = dep_delay = dep_time = None
            if 2 in stu:
                arr = _f(stu[2][0])
                arr_delay = arr.get(1, [None])[0]
                arr_time = arr.get(2, [None])[0]
            if 3 in stu:
                dep = _f(stu[3][0])
                dep_delay = dep.get(1, [None])[0]
                dep_time = dep.get(2, [None])[0]
            rows.append(
                (
                    file_name,
                    captured_at,
                    trip_id,
                    service,
                    sched,
                    route,
                    stop_seq,
                    stop_id,
                    arr_delay,
                    arr_time,
                    dep_delay,
                    dep_time,
                )
            )
    return rows


class PayloadDecodeError(ValueError):
    """The payload's own bytes could not be decoded as GTFS-RT. A fault of
    whoever sent it, which retrying the same bytes cannot cure."""


class StaticTimetableMissing(Exception):
    """The agency's ingest strategy takes each row's schedule from the static
    timetable, and the agency has none loaded. Raised before anything is read
    or written, so the same input ingests once an operator loads it.

    Not a ValueError: ingest_live_payload reads one of those from parsing as
    bytes that can never decode, and these can."""

    def __init__(self, agency_id: int, strategy_name: str):
        super().__init__(
            f"agency {agency_id} uses the {strategy_name} ingest strategy and has no timetable loaded; "
            f"load it first (gtfs_pipeline.py refresh-static --agency-id {agency_id}, or load_static)"
        )
        self.agency_id = agency_id
        self.strategy_name = strategy_name


def require_timetable(agency_id: int, conn, strategy_name: str | None = None) -> str:
    """Return the agency's ingest strategy name (resolved unless given),
    raising StaticTimetableMissing when that strategy needs a timetable the
    agency does not have loaded (REQUIRES_STATIC_TIMETABLE in
    pipeline.strategies). A caller that fetches a feed runs it first, so a
    refused agency costs no network round trip."""
    if strategy_name is None:
        strategy_name = _resolve_strategy_name(agency_id, conn)
    strategy = get_ingest_strategy(strategy_name)
    if getattr(strategy, "REQUIRES_STATIC_TIMETABLE", False) and not _static_loaded(conn, agency_id):
        raise StaticTimetableMissing(agency_id, strategy_name)
    return strategy_name


class IngestIncomplete(Exception):
    """An archive ingest that skipped files. Their rows are not in ClickHouse,
    and the next run retries them: the skip-list holds only files whose rows
    landed."""

    def __init__(self, n_inserted: int, n_errors: int):
        super().__init__(f"{n_errors} files skipped due to parse or insert errors ({n_inserted} rows inserted)")
        self.n_inserted = n_inserted
        self.n_errors = n_errors


def ingest(
    folder: str,
    agency_id: int,
    conn,
    ch_client,
    *,
    now: datetime | None = None,
    strict: bool = False,
    report: IngestReport | None = None,
) -> int:
    """Ingest all .pb files from tarballs and loose files in folder.

    Dispatches to the agency's ingest strategy. Returns the number of rows
    actually written to ClickHouse (post intra-batch dedup; a failed batch
    contributes 0). A file that fails to parse or insert is logged, skipped
    and counted; with *strict*, any such skip raises :class:`IngestIncomplete`
    once every other file is in, for a caller that must not count a partial
    ingest as done.

    Writes closed JST days only, as of *now*. A collector names and tars its
    archives by UTC day, so one archive runs to 09:00 JST the next day and
    its last members can land on a day that has not ended yet; those are
    left unmarked for a later run, which reads them once their day closes.

    A day promotion already stored from the live path is refused, unless
    the folder holds its complete archive: then the archive's rows replace
    the live ones (pipeline.archive_replace). The whole run holds the
    agency's `updates` lock, which analyze takes too, so analyze never reads
    a day between the two while the run lasts. A run that dies between them
    leaves the day with both sources; the next run whose folder reaches near
    that day settles it: to its archive when that folder covers it, else to
    its live copy. A day this run cannot settle raises
    :class:`pipeline.archive_replace.ReplacementIncomplete` once every other
    day is settled, unless *strict* raises :class:`IngestIncomplete` first.

    Raises :class:`StaticTimetableMissing`, having read and marked nothing,
    when the agency's strategy needs a timetable it does not have loaded.

    A caller that passes *report* learns why each skipped file failed
    (:class:`IngestReport`), so it can tell a file worth reading again from
    one that never will be.
    """
    strategy_name = require_timetable(agency_id, conn)
    try:
        with agency_ingest_lock(conn, agency_id):
            return _ingest_folder(
                folder,
                agency_id,
                conn,
                ch_client,
                strategy_name,
                now=now,
                strict=strict,
                report=report if report is not None else IngestReport(),
            )
    finally:
        # The unlock opens a transaction; the run reads only, so it ends here.
        if conn.get_transaction_status() == TRANSACTION_STATUS_INTRANS:
            conn.commit()


def _ingest_folder(
    folder: str,
    agency_id: int,
    conn,
    ch_client,
    strategy_name: str,
    *,
    now: datetime | None,
    strict: bool,
    report: IngestReport,
) -> int:
    strategy = get_ingest_strategy(strategy_name)
    cache_class = getattr(strategy, "TimetableCache", None)
    parse_options = {"cache": cache_class(agency_id)} if cache_class is not None else {}

    root = pathlib.Path(folder)
    n_errors = 0
    n_inserted = 0

    tarballs = sorted(root.glob("*.tar.gz")) + sorted(root.glob("*.tgz"))
    pb_loose = sorted(root.rglob("*.pb"))

    # The skip-list only has to cover the span this folder can be stamped
    # with; unbounded it reads the agency's whole history to do it. See
    # _archive_since for when a bound may be claimed at all, and
    # _widen_skip_list for the one case that revokes it after the fact.
    since = _archive_since(tarballs, pb_loose)
    done = distinct_file_names(ch_client, agency_id, since=since)

    # This run's own files reach `done` only via _flush() (every _BATCH_ROWS rows),
    # so a file buffered but not yet flushed is invisible to any dedup check
    # against `done` alone. `seen` closes that gap: every file key is added
    # to it the instant it's buffered (added to pending_files), not once it's
    # flushed, so the same run can never buffer the same key twice - even
    # across two tarballs, or between the tarball loop and the loose-.pb
    # loop. Seeded from `done` so files already ingested in a PRIOR run are
    # still skipped from the very first check.
    #
    # `seen` and `done` deliberately diverge on a failed flush: a failing
    # file stays in `seen` (so it isn't re-buffered later in THIS run -
    # re-parsing it again would just duplicate the failure accounting, not
    # help) but is absent from `done` (so the NEXT ingest() run, which
    # recomputes `done` fresh from ClickHouse, retries it - a file is marked
    # `done` only in the operation that inserted its rows). _flush() retries a
    # batch that fails with a DataError file-by-file, so this divergence is
    # scoped to just the file(s) that actually failed on retry, not every file
    # that shared the batch with them; any other insert failure leaves the
    # whole batch out of `done`.
    seen = set(done)

    def _widen_skip_list() -> None:
        """Re-read the skip-list unbounded, because a file turned up that the
        bound cannot place.

        `_archive_since` reads tarball stems, but a member's own YYYYMMDD
        directory wins over its tarball's stem, so a member can be stamped
        before the bound — and for that member a bounded skip-list proves
        nothing, while treating it as new would duplicate its rows. One
        unbounded re-read restores the full list; both sets only ever gain
        names that really are already ingested, so widening can never cause a
        file to be skipped that should have been read.
        """
        nonlocal since
        if since is None:
            return
        since = None
        logger.info("  archive member predates the folder's date range; re-reading the full skip-list")
        full = distinct_file_names(ch_client, agency_id)
        done.update(full)
        seen.update(full)

    today = jst_date(now or datetime.now(timezone.utc))
    unclosed: set[date] = set()
    promoted: dict[date, bool] = {}
    floor = retention_floor(conn, agency_id)
    utc_days = archive_replace.tarball_days(tarballs)
    covered = archive_replace.covered_days(utc_days, today)
    replacing = archive_replace.candidates(ch_client, agency_id, covered, floor)
    # The JST day each admitted file's rows land on.
    stamped: dict[str, date] = {}
    # Every member name the folder holds, stored, refused or already in the
    # skip-list alike: settle counts a push whose member is among them as
    # archived (pipeline.archive_replace).
    read_members: set[str] = {f"{_date_dir(p.parent.name)}/{p.name}" for p in pb_loose}
    # The days a failed file could have held rows of: none of them is replaced.
    failed_days: set[date] = set()

    # A member is refused, and left unmarked, when its rows would land on a
    # JST day that has not closed, or on a day already holding rows promoted
    # from the live path that this folder cannot replace: a day in `updates`
    # has one source, so it is not stored a second time under the archive's
    # file names.
    def _refused(stamp: str, file_key: str) -> bool:
        day = _jst_day(stamp)
        if day >= today:
            if day not in unclosed:
                unclosed.add(day)
                logger.info(f"  {day} has not closed yet; its archive files wait for a later run")
            return True
        if day not in replacing:
            if day not in promoted:
                promoted[day] = bool(days_with_source(ch_client, agency_id, {day}, live_sourced=True))
                if promoted[day]:
                    logger.warning(
                        f"  {day} already holds promoted live rows and this folder lacks its complete archive; "
                        "its archive files are skipped"
                    )
            if promoted[day]:
                return True
        stamped[file_key] = day
        return False

    def _failed(file_key: str | None, utc_day: str | None) -> None:
        """Record the days a failed file could hold rows of: the one it was
        stamped on, else both JST days its UTC day directory spans. With
        neither known, every day this run would replace."""
        if file_key in stamped:
            failed_days.add(stamped[file_key])
            return
        if utc_day is None:
            failed_days.update(replacing)
            return
        try:
            day = datetime.strptime(utc_day, "%Y%m%d").date()
        except ValueError:
            failed_days.update(replacing)
            return
        failed_days.update({day, day + timedelta(days=1)})

    # Rows accumulate here across BOTH the tarball loop and the loose-.pb
    # loop below (shared, not reset between them) and are flushed to
    # ClickHouse in one INSERT per _BATCH_ROWS-sized batch instead of one
    # per source file (see _BATCH_ROWS for why).
    #
    # Crash-safety invariant, held at batch grain: a file's rows are only ever
    # marked `done` in the exact
    # same operation that successfully inserted them. If the whole-batch
    # insert_updates call raises a clickhouse_connect DataError — a
    # client-side columnar serialization failure (e.g. a None in a
    # non-Nullable column, see db/clickhouse/schema.sql's stop_sequence/
    # trip_id) that provably never reached the server, so retrying is safe
    # — _flush() retries file-by-file (see below) so only
    # the actually-offending file(s), not every file that happened to share
    # a batch with them, end up uncounted/undone.
    #
    # Any OTHER exception (connection drop, timeout, server-side error) is
    # NOT retried per-file; the whole batch is discarded instead: such a
    # failure is either systemic (in which case hundreds of doomed per-file
    # HTTP inserts would just hammer an already-struggling
    # server) or, worse, may have actually committed server-side despite the
    # client raising (e.g. a read timeout after the request body was fully
    # sent) — in which case a per-file retry would silently re-insert and
    # permanently duplicate every "good" file's rows. Whole-batch discard is
    # safe here because the next run's distinct_file_names() re-check would
    # skip any file that DID actually land, and re-buffer any that didn't.
    pending_rows: list[tuple] = []
    pending_files: list[str] = []
    # Parallel to pending_files: how many of pending_rows' trailing rows
    # belong to the file at the same index. Lets a failed whole-batch insert
    # be retried file-by-file by slicing pending_rows back into the pieces
    # each file contributed, without re-parsing anything.
    pending_counts: list[int] = []

    def _buffer_parsed(file_key: str, rows: list) -> None:
        """Buffer one successfully-parsed file's rows for the next _flush(),
        triggering an early flush once _BATCH_ROWS is reached. Identical
        sequence shared by the tarball-member loop and the loose-.pb loop
        below — both call this immediately after a successful parse_feed()."""
        pending_rows.extend(rows)
        pending_files.append(file_key)
        pending_counts.append(len(rows))
        seen.add(file_key)
        if len(pending_rows) >= _BATCH_ROWS:
            _flush()

    def _flush() -> None:
        nonlocal n_inserted, n_errors
        # Guard on pending_FILES, not pending_rows: a source file can
        # legitimately parse to zero rows (e.g. no trip_id in this feed
        # matches the agency's pattern), so an all-zero-row leftover batch
        # must still run through insert_updates ([] is a harmless no-op
        # returning 0 — see pipeline/clickhouse.py) and get its files
        # marked `done`, not be silently abandoned because pending_rows
        # alone happened to be empty.
        if not pending_files:
            return
        try:
            try:
                n_inserted += insert_updates(ch_client, agency_id, pending_rows)
                done.update(pending_files)
            except DataError as e:
                # Client-side columnar serialization failure — the insert
                # provably never reached the server (0 rows land in any
                # case, confirmed empirically across batch sizes), so it's
                # safe to narrow the retry to just the file(s) actually
                # carrying the bad row.
                logger.error(
                    f"  [ERROR] batch insert of {len(pending_files)} files failed with a "
                    f"DataError, retrying file-by-file: {e}"
                )
                offset = 0
                for file_name, n_rows in zip(pending_files, pending_counts, strict=True):
                    file_rows = pending_rows[offset : offset + n_rows]
                    offset += n_rows
                    if not file_rows:
                        # Zero-row file — nothing to insert, so nothing can
                        # fail; mark done same as the happy path would have.
                        done.add(file_name)
                        continue
                    try:
                        n_inserted += insert_updates(ch_client, agency_id, file_rows)
                        done.add(file_name)
                    except Exception as e2:
                        _failed(file_name, None)
                        report.record(e2, _key_day(file_name))
                        # Broad catch is safe here (unlike the top-level gate
                        # above): this is a single one-shot attempt per file,
                        # never itself retried, so there's no risk of
                        # duplicating an already-committed insert — whatever
                        # exception type, the file just stays un-done and is
                        # picked up again (idempotently) next run.
                        logger.error(f"  [ERROR] inserting {file_name}: {e2}")
                        n_errors += 1
            except Exception as e:
                # NOT a DataError — connection drop, timeout, server-side
                # failure, etc. Do not retry per-file: the failure may be
                # systemic (retrying ~hundreds of files individually would
                # just hammer an already-struggling server) or the batch may
                # have actually committed server-side despite the client
                # raising, in which case a per-file retry would duplicate
                # every "good" file's rows. Discard the whole batch; the next run's
                # distinct_file_names() re-check safely skips whatever
                # actually landed and re-buffers whatever didn't.
                logger.error(f"  [ERROR] inserting batch of {len(pending_files)} files: {e}")
                n_errors += len(pending_files)
                for file_name in pending_files:
                    _failed(file_name, None)
                    report.record(e, _key_day(file_name))
        finally:
            pending_rows.clear()
            pending_files.clear()
            pending_counts.clear()

    decoder = getattr(strategy, "RT_DECODER", None)
    logger.info(
        f"Found {len(tarballs)} tar.gz, {len(pb_loose)} loose .pb (strategy={strategy_name}"
        + (f", decoder={decoder})" if decoder else ")")
    )

    with conn.cursor() as cur:
        for i, tgz in enumerate(tarballs, 1):
            date_m = re.search(r"(\d{8})", tgz.stem)
            date_dir = date_m.group(1) if date_m else ""
            logger.info(f"[{i}/{len(tarballs)}] {tgz.name}")
            try:
                with tarfile.open(tgz, "r:gz") as tf:
                    members = []
                    for m in tf.getmembers():
                        if not m.name.endswith(".pb"):
                            continue
                        pb_name = pathlib.Path(m.name).name
                        inner_dir = pathlib.Path(m.name).parent.name
                        d = _date_dir(inner_dir) or date_dir
                        members.append((m, pb_name, d))
                    read_members.update(f"{d}/{pb}" for _, pb, d in members)
                    # Checked before `seen` is consulted, not after: a member
                    # stamped before the bound is exactly the one a bounded
                    # skip-list cannot speak for.
                    if since is not None and any(d < since.strftime("%Y%m%d") for _, _, d in members):
                        _widen_skip_list()
                    new = [(m, pb, d) for m, pb, d in members if f"{d}/{pb}" not in seen]
                    logger.info(f"  {len(members)} pb files, {len(new)} new")
                    for j, (member, pb_name, d) in enumerate(new):
                        # One member per savepoint, so a member whose lookup
                        # fails leaves the next member's lookups usable.
                        # extractfile() can raise on a corrupt member, so it
                        # sits inside the same try; the outer try covers
                        # tar-wide failures. The savepoint guards Postgres
                        # only: parsed rows are buffered, and _flush() inserts
                        # them into ClickHouse and marks them done in batches.
                        try:
                            with _savepoint(cur, "tar_member"):
                                fobj = tf.extractfile(member)
                                if fobj is None:  # non-file member (dir/special)
                                    continue
                                raw = fobj.read()
                                ts = archive_captured_at(raw, d, pb_name)
                                if _refused(ts, f"{d}/{pb_name}"):
                                    continue
                                rows = strategy.parse_feed(raw, ts, f"{d}/{pb_name}", agency_id, conn, **parse_options)
                        except Exception as e:
                            logger.error(f"  [ERROR] {pb_name}: {e}")
                            n_errors += 1
                            _failed(f"{d}/{pb_name}", d or None)
                            report.record(e, d or None)
                            continue
                        _buffer_parsed(f"{d}/{pb_name}", rows)
                        if j % 300 == 0 and j > 0:
                            # Persists nothing (the lookups only read). Ending
                            # the transaction releases the ACCESS SHARE lock
                            # each lookup holds on agencies and static_*, so a
                            # queued ACCESS EXCLUSIVE (a migration's ALTER,
                            # TRUNCATE or DROP), and every query behind it,
                            # waits a few hundred files at most, not the run.
                            conn.commit()
                            logger.info(f"    {j}/{len(new)}...")
            except Exception as e:
                logger.error(f"  [ERROR] {e}")
                n_errors += 1
                _failed(None, date_dir or None)
                report.record(e, date_dir or None)
                conn.rollback()
            conn.commit()

        # Flush the tarball members' buffer, even under _BATCH_ROWS, so `done`
        # matches what this run has persisted at the loop boundary.
        _flush()

        new_pb = [p for p in pb_loose if f"{_date_dir(p.parent.name)}/{p.name}" not in seen]
        if new_pb:
            logger.info(f"\n{len(new_pb)} loose .pb files")
            for j, path in enumerate(new_pb, 1):
                d = _date_dir(path.parent.name)
                # One file per savepoint, its rows buffered for _flush(); the
                # batches are shared with the tarball members, so `done` only
                # advances once a batch is persisted.
                try:
                    with _savepoint(cur, "pb_file"):
                        raw = path.read_bytes()
                        ts = archive_captured_at(raw, d, path.name)
                        if _refused(ts, f"{d}/{path.name}"):
                            continue
                        rows = strategy.parse_feed(raw, ts, f"{d}/{path.name}", agency_id, conn, **parse_options)
                except Exception as e:
                    logger.error(f"  [ERROR] {path.name}: {e}")
                    n_errors += 1
                    _failed(f"{d}/{path.name}", d or None)
                    report.record(e, d or None)
                    continue
                _buffer_parsed(f"{d}/{path.name}", rows)
                if j % 500 == 0:
                    # Releases the lookups' ACCESS SHARE locks.
                    conn.commit()
                    logger.info(f"  {j}/{len(new_pb)}")
        conn.commit()

    # Flush whatever's left in the buffer — without this, up to
    # _BATCH_ROWS - 1 rows from the tail of a run would never be persisted
    # or marked `done` at all.
    _flush()

    # A day left holding both sources by a run that died before settling it
    # goes back to its live copy here, in the first run whose folder reaches
    # near it, unless this run's folder covers it.
    span = {d for u in utc_days for d in (u, u + timedelta(days=1))} | set(stamped.values())
    residue_failure: list[str] = []
    try:
        unfinished = archive_replace.residue(ch_client, agency_id, span, floor, today) - replacing
    except Exception as exc:
        logger.exception("  could not look for days an earlier run left with both sources")
        residue_failure.append(f"looking for unfinished days: {type(exc).__name__}: {exc}")
        unfinished = set()
    rolled_back, unsettled = archive_replace.settle_all(
        ch_client, agency_id, replacing, unfinished, read=read_members, failed=failed_days
    )
    unsettled = residue_failure + unsettled
    # The rows rolled back can include an earlier run's, on an unfinished day.
    n_inserted = max(0, n_inserted - rolled_back)

    if n_errors:
        logger.warning(f"Skipped {n_errors} files due to parse or insert errors — see log above for detail")
    if rolled_back:
        logger.warning(f"Rolled back {rolled_back} archive rows of days that keep their live copy")
    logger.info(f"\nDone: {n_inserted} new rows inserted")
    if unsettled:
        logger.error(f"Left {len(unsettled)} day(s) holding both sources: {'; '.join(unsettled)}")
    if strict and n_errors:
        raise IngestIncomplete(n_inserted, n_errors)
    if unsettled:
        raise archive_replace.ReplacementIncomplete(
            f"agency {agency_id}: days left unsettled, holding both sources: {'; '.join(unsettled)}"
        )
    return n_inserted


def ingest_live(agency_id: int, conn, ch_client) -> int:
    """Fetch the agency's GTFS-RT feed_url and ingest it live, refusing an
    agency with no timetable its strategy needs before the fetch."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT feed_url FROM agencies WHERE agency_id = %s",
            (agency_id,),
        )
        row = cur.fetchone()
    if row is None or not row[0]:
        raise ValueError(f"No feed_url configured for agency_id={agency_id!r}")
    feed_url = row[0]
    strategy_name = require_timetable(agency_id, conn)

    logger.info(f"Fetching live feed from {redact_url(feed_url)} (strategy={strategy_name})")
    with safe_urlopen(feed_url, timeout=30) as resp:
        raw = resp.read()

    captured_at = datetime.now(timezone.utc).isoformat()
    file_name = f"live_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"

    # `file_name` is second-granularity, so two invocations within the same
    # second — a double cron poke, or a retried BackgroundTask (the cron
    # endpoint's worker, api/routers/internal.py) — would otherwise insert
    # the same poll twice with no guard: unlike ingest(), this path has no
    # done/seen check at all, and ClickHouse has no unique constraint or
    # ON CONFLICT to absorb the duplicate. A bounded single-file check
    # (not distinct_file_names' unbounded full-partition scan, which would
    # be wasteful to pay on every ~30s poll) mirrors ingest()'s file-level
    # idempotency at this path's much smaller grain.
    return ingest_live_payload(agency_id, raw, captured_at, file_name, conn, ch_client, strategy_name=strategy_name)


def ingest_live_payload(
    agency_id: int,
    raw: bytes,
    captured_at: str,
    file_name: str,
    conn,
    ch_client,
    strategy_name: str | None = None,
) -> int:
    """Decode and store one already-fetched GTFS-RT payload.

    Writes `updates_live`: every realtime path (collector push, `ingest_live`,
    `/delays/refresh`) lands here and nowhere else, and `updates` receives the
    day from promotion once it closes.

    This common path is used by direct-feed pulls and the Oracle collector
    push path. ``file_name`` is the collector's durable source identity, so a
    retry after a network timeout is idempotent within a short lookup window.
    ``strategy_name`` lets a caller that already resolved it (``ingest_live``)
    skip a second identical lookup; callers without it (the collector push
    path) get it resolved here.

    Raises :class:`StaticTimetableMissing` before parsing when the agency's
    strategy needs a timetable it does not have loaded.
    """
    strategy_name = require_timetable(agency_id, conn, strategy_name)
    strategy = get_ingest_strategy(strategy_name)
    since = datetime.now(timezone.utc) - timedelta(minutes=10)
    if recent_file_name_exists(ch_client, agency_id, file_name, since, table=LIVE_TABLE):
        logger.info("Skipping duplicate live payload: %s", file_name)
        return 0

    try:
        rows = strategy.parse_feed(raw, captured_at, file_name, agency_id, conn)
    except _UNDECODABLE as exc:
        raise PayloadDecodeError(f"{file_name}: {type(exc).__name__}: {exc}") from exc
    n_inserted = insert_updates(ch_client, agency_id, rows, table=LIVE_TABLE)
    conn.commit()
    logger.info("Done: %s rows inserted (live payload)", n_inserted)
    return n_inserted

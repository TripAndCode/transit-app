"""Materialise per-agency aggregation tables from the `updates` fact table.

Called by `gtfs_pipeline.py analyze` after ingestion. Each run rebuilds
incrementally: a ledger of per-date source-row counts decides which dates
changed, and each table's own fingerprint (agg_table_state, see `_plan`)
decides when that table is rebuilt in full instead, along with the tables
computed from it. Only the changed dates' rows are otherwise purged and
recomputed in the date-keyed tables; whole-history tables are rebuilt as a
unit when their source changed. Everything happens in one transaction, so
re-running is idempotent and a crash mid-run rolls back to the prior snapshot.
The ledger's blind spot (see `_dates_needing_rebuild`) is recovered only by a
deliberate full rebuild (`analyze --full`).

No run, full or incremental, purges or rebuilds a date before the agency's
retention floor (`pipeline.retention.retention_floor`, which says why).
`_above_floor` is the one place that enforces it, on every scope a run builds.

The tables in `pipeline.ch_aggregates.COPIED_TABLES` are computed and stored in
ClickHouse: the date-keyed ones rebuilt in whole months, the whole-history ones
finalized from ClickHouse-only internal tables. Each run copies what it rebuilt into
the Postgres table of the same name, which is what the API reads
(`_rebuild_ch_aggregates`).

Aggregation tables produced:
- agg_route_stats      — overall delay stats per route/service_type
- agg_route_hour       — delay by scheduled departure time
- agg_route_hour_dow   — delay by day-of-week × scheduled hour (Forecast heatmap)
- agg_daily_trend      — per-day delay averages for trend queries
- agg_route_daily      — per-route, per-day summary (backs route_exists and
  latest_data_date; range-scoped reports). today/route-summary's own figures
  come live from `updates_live`, not from this table.
- agg_route_daily_dist — per-day delay distribution (powers range-scoped reports
  and today/route-summary's same-day-type baseline)
- agg_hour_daily       — per-day, per-hour-of-day delay (Overview peak-hour-by-DOW)
- agg_route_band_daily — per-route, per-day, per-time-band delay (a time-band Overview)
- agg_stop_daily       — per-stop, per-day delay (powers the heatmap)
- agg_stop_routes      — routes serving each stop (heatmap labels)
- agg_route_stop_daily — per-route-per-stop, per-day delay (route-filtered heatmap)
- agg_stop_hour_daily  — per-stop, per-day, per-service-day-hour departures and on-time counts
  (the supply map's stop panel)
- agg_stop_departures_daily — per-stop, per-day departures in time order with their delays
  (the supply map's stop panel's waits)
- agg_feed_health      — per-day row counts (every row, those with a delay, and every row by ingest
  source) and implausible-delay count; doubles as the incremental ledger
- agg_service_delivered_daily — per-day, per-route non-executed trip count (executed-vs-planned rate;
  static_join agencies only)
- agg_route_headway    — scheduled-headway median + high-frequency classification + scheduled mean-wait
  per route (static GTFS only)
- agg_route_headway_daily — per-day reconstructed ACTUAL headway median + sufficient statistics for
  excess-wait/CoV/long-gap pooling (static_join agencies only)
- agg_route_daily_dwell_run — per-day dwell/running-time distribution (decomposition view; static_join agencies only)
- agg_route_segment_runtime — per-day running time per timetable segment and time band (static_join agencies only)
- agg_schedule_revision_daily — per-day dominant static_version_id (schedule-revision boundary markers)
- agg_stop_supply_days / agg_stop_supply_hourly — per timetable version in force, the typical day of each
  day type and each stop's planned departures per hour on it (pipeline/stop_supply.py)
- agg_static_version_summary — per-static-version planned trip count / vehicle-km (UPSERT-only; see its own
  section below for why it's exempt from the wipe-and-rewrite loop every other table here follows)
- feed_quality_monthly — per-month feed-quality scorecard (pipeline/feed_quality.py)
- agg_meta             — last analyze() time per agency (forensic)
- agg_table_state      — each table's fingerprint, which decides when the next run rebuilds it in full

Each run also saves the day's planned trips into planned_trips_daily (`analyze`
below), which is history no run rebuilds, not an aggregate.

None of the builders below gate a group out at insert time by its sample
count, however thin. Every row carries its own `samples` column instead, so a
low-sample row still exists for a reader to weight, pool across a coarser
grain, or flag as low-confidence (see api.triage.LOW_CONFIDENCE_SAMPLES) —
rather than silently vanishing below some insert-time threshold that varies
table to table.

agg_route_stats / agg_route_hour / agg_route_hour_dow /
agg_daily_trend / agg_route_daily / agg_hour_daily each carry a
`sum_delay_sec` column alongside their pre-rounded `avg_min` (or, for
agg_route_daily, `avg_delay_sec`) — the exact SUM(dep_delay) in seconds
behind that mean. A reader pooling MULTIPLE rows of one of these tables must
divide SUM(sum_delay_sec) / SUM(samples) once, at the end, rather than
re-weighting the already-rounded avg_min/avg_delay_sec (SUM(avg_min *
samples) / SUM(samples)) — the latter pools a mean of ROUNDED per-row
values, which is not the same as the true pooled mean over the underlying
raw observations. The same rule covers these six tables,
agg_route_daily_dist, agg_route_band_daily and agg_stop_hour_daily, which carry
`sum_delay_sec` with no rounded mean beside it.

agg_daily_trend and agg_route_band_daily additionally carry `sum_late_sec`, the exact
SUM(GREATEST(dep_delay, 0)) behind each row — a clamped TOTAL, not a mean, so
a reader pooling multiple rows sums it directly (no division). A route's
total lateness contribution must be computed by summing this per-observation
clamped value, never by clamping an already-pooled avg_min/sum_delay_sec to
zero first: a day (or route) whose trips mix early and late running can
average out to near zero, which would silently zero out that day's real
lateness contribution instead of counting it.
"""

import io
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import NamedTuple

import psycopg2.extras

from pipeline import (
    agg_registry,
    agg_sql,
    ch_aggregates,
    feed_quality,
    rebuild_headline,
    refiled,
    retention,
    static_archive,
    static_headways,
    stop_places,
    stop_supply,
)
from pipeline.agg_registry import ArchivedInput, Kind, Timetable
from pipeline.clickhouse import max_captured_at as ch_max_captured_at
from pipeline.db import MAX_PLAUSIBLE_DELAY_SEC, _static_loaded, build_stop_visits_ch_sql
from pipeline.headways import daily_headway_rows, dominant_contents, pool_daily_gaps, schedules, thresholds
from pipeline.locks import agency_ingest_lock
from pipeline.planned_trips import capture_planned_trips
from pipeline.service_day import filed_dates_reached, service_date_ch, service_day_start_utc
from pipeline.static_archive import Stamp
from pipeline.static_content import static_parts as _static_parts
from pipeline.strategies.static_join import RT_INGEST_STRATEGIES, VERSION_STAMPING_STRATEGIES

logger = logging.getLogger(__name__)

# The logic version of the single agency-wide fingerprint analyze recorded in
# agg_meta.static_fingerprint before each table had its own (agg_table_state).
# An agency's first run under per-table state compares it there to seed the
# states without a rebuild; every run then clears that column, so the
# comparison can match only once.
_LEGACY_LOGIC_VERSION = 7

# Each table's registry version when per-table state replaced the agency-wide
# fingerprint: what a legacy match vouches for. Seeding records these, so a
# table bumped since, or registered since, still rebuilds on the agency's first
# run under per-table state. Frozen; never update it with a bump.
_SEED_VERSIONS: dict[str, int] = dict.fromkeys(
    (
        "agg_daily_trend",
        "agg_feed_health",
        "agg_hour_daily",
        "agg_route_daily",
        "agg_route_daily_dist",
        "agg_route_daily_dwell_run",
        "agg_route_headway",
        "agg_route_headway_daily",
        "agg_route_hour",
        "agg_route_hour_dow",
        "agg_route_stats",
        "agg_route_stop_daily",
        "agg_schedule_revision_daily",
        "agg_service_delivered_daily",
        "agg_stop_daily",
        "agg_stop_routes",
        "route_delay_counts",
        "stop_route_days",
    ),
    1,
)

# The service date of an observation, by which _ledger_counts groups raw
# `updates` rows (`pipeline.service_day`).
_SERVICE_DATE = service_date_ch()


# The stop visits of the dates being rebuilt are materialised into a Postgres
# TEMP TABLE, _analyze_visits (see analyze()), for agg_route_daily_dwell_run and
# agg_route_segment_runtime, the Postgres builders that pair RT arrivals and
# departures with each visit's own archived timetable, and only for an agency
# they run for. The visits are resolved in ClickHouse
# (build_stop_visits_ch_sql, the `updates` fact table's home) and streamed into
# the temp table, so no builder here reads `updates` row by row. They carry
# arrival-only visits, so they are not the departure dedup: the departure-derived
# tables (pipeline/ch_aggregates.py) run build_dedup_ch_sql in ClickHouse, or read
# `updates` whole where a table needs rows the dedup's delay filter drops.
#
# The slice keeps NULL-service rows (notably agency 9, 広島バス). NULL service is
# coalesced to '' where it must fit a NOT NULL column; the endpoints map it back.
# The aggregates spanning all of history are finalized in ClickHouse from its
# internal tables, so no slice of the whole history is loaded here.

# Order matters only for log/diff determinism; FK independence means
# DELETE order has no semantic effect.
_AGG_TABLES_ORDERED = (
    "agg_route_stats",
    "agg_route_hour",
    "agg_route_hour_dow",
    "agg_daily_trend",
    "agg_route_daily",
    "agg_route_daily_dist",
    "agg_hour_daily",
    "agg_route_band_daily",
    "agg_stop_daily",
    "agg_stop_routes",
    "agg_route_stop_daily",
    "agg_stop_hour_daily",
    "agg_stop_departures_daily",
    "agg_feed_health",
    "agg_service_delivered_daily",
    "agg_route_headway",
    "agg_route_headway_daily",
    "agg_route_daily_dwell_run",
    "agg_route_segment_runtime",
    "agg_schedule_revision_daily",
    stop_supply.DAYS_TABLE,
    stop_supply.TABLE,
)
_VALID_AGG_TABLES = frozenset(_AGG_TABLES_ORDERED)

# The tables built from _analyze_visits.
_VISITS_TABLES = ("agg_route_daily_dwell_run", "agg_route_segment_runtime")
# _analyze_visits' columns, in the order build_stop_visits_ch_sql(join_schedule=True) selects them.
VISITS_COLUMNS = (
    "route_code text, service_type text, scheduled_time time, "
    "trip_id text, date date, stop_sequence int, dep_delay int, arr_delay int, "
    "dep_observed boolean, sched_arrival_time text, sched_departure_time text, "
    "sched_stop_id text, sched_prev_stop_sequence int, sched_prev_stop_id text, "
    "sched_prev_departure_time text, sched_is_last boolean"
)

# Aggregates rebuilt only for the dates whose source rows changed: a listed
# table's purge and build are both date-restricted, so the staleness signal must
# cover all it reads (see _dates_needing_rebuild). Each is keyed by `date`, so the
# purge removes exactly what is rebuilt, and the ledger's total_rows counts
# delay-less rows too. The ClickHouse-computed tables among them (_CH_AGG_TABLES)
# are rebuilt by _rebuild_ch_aggregates instead, which recomputes those dates and
# purges their Postgres copy by whole month, through the same (agency_id, date) key.
_INCREMENTAL_AGG_TABLES = frozenset(
    {
        "agg_daily_trend",
        "agg_feed_health",
        "agg_hour_daily",
        "agg_route_band_daily",
        "agg_route_daily",
        "agg_route_daily_dist",
        "agg_route_daily_dwell_run",
        "agg_route_headway_daily",
        "agg_route_segment_runtime",
        "agg_route_stop_daily",
        "agg_schedule_revision_daily",
        "agg_service_delivered_daily",
        "agg_stop_daily",
        "agg_stop_departures_daily",
        "agg_stop_hour_daily",
    }
)
# agg_static_version_summary is NOT in _AGG_TABLES_ORDERED: it is UPSERTed
# (never wiped) so a past static-feed version's planned-trip-count/vehicle-km
# survives `static_loader.load_static()` overwriting the raw static_* tables
# on the next reload (db/migrations/0037_agg_static_version_summary.up.sql).

# Aggregates built from the static schedule alone. agg_route_headway reads
# only columns in pipeline.static_content.STATIC_DEPENDENCY_COLUMNS, plus
# constants its registry version covers (e.g. its HIGH_FREQUENCY_HEADWAY_SEC
# threshold) -- so while its fingerprint matches, a rebuild would produce what
# already stands. The stop supply tables keep rows per archived version, and
# stop_supply.rebuild adds and drops versions on a run that leaves them standing.
_STATIC_ONLY_AGG_TABLES = frozenset({"agg_route_headway", stop_supply.DAYS_TABLE, stop_supply.TABLE})

# What a table whose scope is [] may leave standing: a date-scoped table with
# no date of its own to rebuild, or a static-only table whose fingerprint, and
# so its whole input, is unchanged. The exception is the Timetable.VERSIONS
# tables, whose builder still runs to add, drop or rebuild versions; only the
# purge is skipped.
_NOOP_SKIPPABLE_AGG_TABLES = _INCREMENTAL_AGG_TABLES | _STATIC_ONLY_AGG_TABLES

# Computed and stored in ClickHouse (pipeline/ch_aggregates.py). Their Postgres
# rows are a copy, written only by _copy_ch_aggregate, which purges what it
# replaces, so the purge loop in _analyze_locked leaves them alone.
_CH_AGG_TABLES = frozenset(ch_aggregates.COPIED_TABLES)

# ── Step timing ──────────────────────────────────────────────────────────
# Deliberately not `pipeline.perf`: that registry is in-process and read back
# through the API's /debug snapshot, which nothing does for a batch job that
# exits. analyze's observability channel is its own log, so these land as
# INFO lines plus one sorted summary per agency.
#
# `build` (the GROUP BY) and `insert` (writing the result) are timed
# separately on purpose: they answer different questions. The build cost is
# what moving an aggregate to ClickHouse would remove; the insert cost stays
# wherever the aggregate is computed. Where a builder fuses both into one
# `INSERT ... SELECT`, the label says `build+insert` rather than attributing
# the whole statement to either side.
#
# Timing lives inside the shared primitives (`_insert_agg`, `_ch_query`,
# `_build_and_insert`, `_stream_copy`) rather than at each call site, so an aggregate cannot
# be added without being measured. The builders that bypass those primitives
# — a fused `INSERT ... SELECT`, or a hand-rolled `execute_values` — still
# wrap themselves, which is why the summary reports measured-vs-wall-clock
# coverage: an unmeasured step shows up as a gap instead of silently making
# every other step's share look larger than it is.
_step_ms: dict[str, float] = {}


def _add_step(label: str, ms: float) -> None:
    """Accumulate a duration measured by hand.

    For the two phases of a streamed transfer, which interleave: nesting
    :func:`_step` inside itself would count the inner phase twice and push the
    summary's measured total past the wall clock, destroying the coverage
    figure. Timing each phase separately and adding it here keeps the
    labels disjoint.
    """
    _step_ms[label] = _step_ms.get(label, 0.0) + ms


@contextmanager
def _step(label: str) -> Iterator[None]:
    t0 = time.perf_counter()
    try:
        yield
    finally:
        _add_step(label, (time.perf_counter() - t0) * 1000)


def _copy_field(value) -> str:
    """Render one value for ``COPY ... FROM STDIN`` in its default TEXT format.

    TEXT, not CSV: in CSV an unquoted empty field *is* NULL, so an empty
    string and NULL become indistinguishable. TEXT spells NULL ``\\N`` and
    leaves an empty string empty, which keeps the temp table's contents
    identical to what row-wise inserts produced.

    A naive datetime from ClickHouse means UTC (clickhouse-connect's default
    tz_mode is ``naive_utc``), and this is where that has to be made explicit:
    written without an offset, Postgres reads it in the session's timezone,
    which every real analyze() caller pins to Asia/Tokyo — landing the row
    nine hours early. Writing the offset also removes the need to rebuild each
    row as a tz-aware tuple before handing it to the driver.

    A list, which is how an Array column arrives, is written as a Postgres array
    literal; its elements are numbers, which need no quoting.
    """
    if value is None:
        return "\\N"
    if isinstance(value, datetime):
        return value.isoformat() + ("+00:00" if value.tzinfo is None else "")
    if isinstance(value, list):
        return "{" + ",".join("NULL" if item is None else str(item) for item in value) + "}"
    text = str(value)
    if "\\" in text or "\t" in text or "\n" in text or "\r" in text:
        text = text.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")
    return text


def _ch_query(label: str, ch_client, sql: str, parameters: dict):
    """Run a ClickHouse query under a timing label.

    The aggregates sourced straight from ClickHouse are the ones a migration
    would touch first, so their scan cost has to be visible next to the
    Postgres GROUP BYs rather than hidden in the caller.
    """
    with _step(label):
        return ch_client.query(sql, parameters=parameters)


def _log_step_summary(agency_id: int, wall_ms: float) -> None:
    """Log a header with the totals, then one line per step, slowest first."""
    if not _step_ms:
        return
    measured = sum(_step_ms.values())
    covered = measured / wall_ms * 100 if wall_ms else 0
    logger.info(
        f"step timing for agency {agency_id}: {wall_ms / 1000:.1f}s wall, "
        f"{measured / 1000:.1f}s measured ({covered:.0f}% covered)"
    )
    for label, ms in sorted(_step_ms.items(), key=lambda kv: kv[1], reverse=True):
        share = ms / wall_ms * 100 if wall_ms else 0
        logger.info(f"    {ms / 1000:7.2f}s  {share:5.1f}%  {label}")


def _run_query(sql: str, params: dict, conn) -> list:
    """Execute *sql* with *params* via psycopg2 and return all rows."""
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def _insert_agg(table: str, col_names: list, rows: list, conn) -> None:
    """Bulk-INSERT *rows* into *table* in the current transaction.

    Caller guarantees the table is empty for the agency_id being
    materialised. No commit — `analyze` controls the transaction so the
    DELETE + INSERTs land atomically.
    """
    if table not in _VALID_AGG_TABLES:
        raise ValueError(f"Unknown aggregation table: {table!r}")
    if not rows:
        return
    col_list = ", ".join(col_names)
    placeholders = ", ".join(["%s"] * len(col_names))
    sql = f"INSERT INTO {table} ({col_list}) VALUES ({placeholders})"
    with _step(f"{table}: insert"), conn.cursor() as cur:
        psycopg2.extras.execute_batch(cur, sql, rows)


def _build_and_insert(sql: str, table: str, col_names: list, p: dict, conn, rebuild_dates: list | None = None) -> None:
    """Run *sql*, insert the result into *table*, and log the row count.

    Shared by the query/dedup/rank-style aggregate builders below, which all
    follow the same run-then-insert-then-log shape.

    A caller passing *rebuild_dates* gets :func:`_nothing_to_rebuild`'s skip,
    the same one :func:`_ch_build_and_insert` applies. A caller omitting it
    always builds.
    """
    if _nothing_to_rebuild(table, rebuild_dates):
        logger.info(f"  {table}: unchanged, not rebuilt")
        return
    with _step(f"{table}: build"):
        rows = _run_query(sql, p, conn)
    _insert_agg(table, col_names, rows, conn)  # times itself
    logger.info(f"  {table}: {len(rows)} rows")


def _insert_visits_table(
    builder: Callable[..., str], table: str, col_names: list, p: dict, conn, rebuild_dates: list | None
) -> None:
    """Build *table* from `_analyze_visits` as one INSERT ... SELECT, so its rows
    never leave Postgres: a full rebuild spans the agency's whole history.

    *builder* reads only *rebuild_dates* (every date for None), which is
    exactly what the purge deleted: the temp table holds the union of the
    dates every visits table rebuilds."""
    if _nothing_to_rebuild(table, rebuild_dates):
        logger.info(f"  {table}: unchanged, not rebuilt")
        return
    if table not in _VALID_AGG_TABLES:
        raise ValueError(f"Unknown aggregation table: {table!r}")
    params = p if rebuild_dates is None else {**p, "rebuild_dates": rebuild_dates}
    with _step(f"{table}: build+insert"), conn.cursor() as cur:
        cur.execute(f"INSERT INTO {table} ({', '.join(col_names)}) {builder(scoped=rebuild_dates is not None)}", params)
        inserted = cur.rowcount
    logger.info(f"  {table}: {inserted} rows")


def _visits_scope(scopes: list[list | None]) -> list | None:
    """The dates `_analyze_visits` loads for tables with these scopes: every
    date when any rebuilds in full, else the union of theirs."""
    if any(scope is None for scope in scopes):
        return None
    return sorted({day for scope in scopes for day in scope or ()})


def _legacy_fingerprint(ingest_strategy: str | None, static_parts: list[str]) -> str:
    """The agency-wide fingerprint the retired scheme recorded in agg_meta."""
    return "|".join(
        [
            f"logic:{_LEGACY_LOGIC_VERSION}",
            f"clamp:{MAX_PLAUSIBLE_DELAY_SEC}",
            f"strategy:{ingest_strategy}",
            *static_parts,
        ]
    )


def table_fingerprints(
    ingest_strategy: str | None,
    has_static: bool,
    static_parts: list[str],
    versions: dict[str, int] | None = None,
) -> dict[str, str]:
    """Each registered table's fingerprint.

    Its registry version stands for its builder; the plausibility clamp for the
    rows each date was aggregated from, since moving it changes them without
    adding or removing a row; the ingest strategy for whether the RT-field
    aggregates are built at all; each of its `versions_from` tables' version.

    A table built from the loaded timetable (Timetable.LOADED) carries that
    timetable's content, "none" without one, so gaining, losing or replacing a
    schedule crosses it. An archive-joined table (Timetable.ARCHIVED) carries
    only whether one is loaded: each row joins its own timetable, so a new one
    changes no built row, while a first one still reaches the dates ingested
    before it. Where the ingest stamps no version, its rows all join the loaded
    timetable, so the archive-joined tables carry its content too.

    *versions*, when given, replaces each table's registry version, and a table
    it does not name is left out.
    """
    content = "|".join(static_parts) if has_static else "none"
    stamped = ingest_strategy in VERSION_STAMPING_STRATEGIES
    fingerprints = {}
    for name, table in agg_registry.TABLES.items():
        if versions is not None and name not in versions:
            continue
        version = table.version if versions is None else versions[name]
        fingerprint = f"v{version}|clamp:{MAX_PLAUSIBLE_DELAY_SEC}|strategy:{ingest_strategy}"
        for source in table.versions_from:
            source_version = agg_registry.TABLES[source].version
            if versions is not None and source in versions:
                source_version = versions[source]
            fingerprint += f"|{source}:v{source_version}"
        if table.timetable is Timetable.LOADED or (table.timetable is Timetable.ARCHIVED and not stamped):
            fingerprint += f"|static:{content}"
        elif table.timetable is Timetable.ARCHIVED:
            fingerprint += f"|static:{'loaded' if has_static else 'none'}"
        fingerprints[name] = fingerprint
    return fingerprints


# The tables whose fingerprint carried the loaded timetable's content before
# the archive-joined tables stopped reading it, and that format: a stored
# fingerprint equal to it with today's timetable is current, so the change of
# format rebuilds nothing. Frozen; removable once no agg_table_state row
# still holds a fingerprint in this format.
_PARTS_FINGERPRINT_TABLES = frozenset(
    {
        "agg_route_headway",
        "agg_route_headway_daily",
        "agg_route_daily_dwell_run",
        "agg_stop_daily",
        "agg_route_stop_daily",
        "stop_route_days",
        "agg_stop_routes",
    }
)


def _parts_fingerprints(ingest_strategy: str | None, has_static: bool, static_parts: list[str]) -> dict[str, str]:
    """Each table's fingerprint in the format _PARTS_FINGERPRINT_TABLES were stored under."""
    timetable = "|".join(static_parts) if has_static else "none"
    return {
        name: f"v{table.version}|clamp:{MAX_PLAUSIBLE_DELAY_SEC}|strategy:{ingest_strategy}"
        + (f"|static:{timetable}" if name in _PARTS_FINGERPRINT_TABLES else "")
        for name, table in agg_registry.TABLES.items()
    }


# A row that joins the loaded timetable: the version name it is filed under
# (static_archive.IN_FORCE_STEM_SQL, '' for none) is none of {stems}, the names
# the archive maps (static_archive.JOIN_CONTENT_SQL). A version in force is
# always a mapped name, so only a row of a date with none in force can.
_FOLLOWS_THE_LOADED_TIMETABLE = "NOT has({stems:Array(String)}, " + static_archive.IN_FORCE_STEM_SQL + ")"
# The service date each row is filed under, which the dates these plan
# queries return are dates of, as the aggregates they scope are.
_FILED_DATE_U = static_archive.FILED_DATE_SQL


def _dates_following_the_loaded_timetable(
    agency_id: int, ch_client, stems: list[str], join: static_archive.ScheduleJoin
) -> list:
    """The service dates holding any of the agency's rows filed under a version
    name none of *stems*, the names the archive maps: those rows join the
    loaded timetable (static_archive.JOIN_CONTENT_SQL)."""
    result = _ch_query(
        "plan: dates following the loaded timetable",
        ch_client,
        "SELECT DISTINCT " + _FILED_DATE_U + " AS date FROM updates AS u WHERE u.agency_id = {agency_id:UInt16} "
        "AND " + _FOLLOWS_THE_LOADED_TIMETABLE + " ORDER BY date",
        {"agency_id": agency_id, "stems": stems, **join.force_params()},
    )
    return [row[0] for row in result.result_rows]


def _loaded_content_of(fingerprint: str | None) -> str | None:
    """The archive key of the timetable a LOADED table's *fingerprint* was
    recorded with: table_fingerprints carries its parts after `|static:`, the
    archive keys them by static_archive.content_hash. None for no timetable or
    no fingerprint."""
    if fingerprint is None or "|static:" not in fingerprint:
        return None
    parts = fingerprint.split("|static:", 1)[1]
    return None if parts == "none" else static_archive.content_hash(parts.split("|"))


def _dates_of_changed_trips(
    agency_id: int, ch_client, join: static_archive.ScheduleJoin, before: str, after: str
) -> list:
    """The service dates holding any of the agency's rows that follow the loaded
    timetable (filed under a version name the archive does not map) on a trip
    whose archived stop times differ between *before* and *after*."""
    result = _ch_query(
        "plan: dates of changed trips",
        ch_client,
        "SELECT DISTINCT " + _FILED_DATE_U + " AS date FROM updates AS u WHERE u.agency_id = {agency_id:UInt16} "
        "AND " + _FOLLOWS_THE_LOADED_TIMETABLE + " "
        "AND u.trip_id IN " + static_archive.changed_trips_sql() + " ORDER BY date",
        {"agency_id": agency_id, "stems": join.stems, "before": before, "after": after, **join.force_params()},
    )
    return [row[0] for row in result.result_rows]


def _dates_of_changed_medians(
    agency_id: int, conn, ch_client, join: static_archive.ScheduleJoin, before: str | None
) -> list:
    """The service dates holding any of the agency's rows whose long-gap
    threshold can come from the loaded timetable (headways.thresholds: a
    version name mapping to no content with kept medians) on a route whose
    kept headways, the median or the sums its high-frequency test and
    scheduled wait read, differ between *before* and the loaded timetable;
    every such date when either keeps no medians."""
    after = join.current
    contents = {*join.hashes, after, *([before] if before else [])} - {""}
    medians = static_headways.route_headways(conn, agency_id, contents)
    kept = {content for content, _route in medians}
    stems = [stem for stem, content in zip(join.stems, join.hashes, strict=True) if content in kept]
    if before not in kept or after not in kept:
        logger.info("  a timetable keeps no medians: every following date rebuilds its daily headways")
        return _dates_following_the_loaded_timetable(agency_id, ch_client, stems, join)
    routes = static_headways.changed_routes(medians, before, after)
    logger.info(f"  {len(routes)} route(s) changed their kept headways")
    if not routes:
        return []
    result = _ch_query(
        "plan: dates of changed medians",
        ch_client,
        "SELECT DISTINCT " + _FILED_DATE_U + " AS date FROM updates AS u WHERE u.agency_id = {agency_id:UInt16} "
        "AND " + _FOLLOWS_THE_LOADED_TIMETABLE + " "
        "AND u.route_code IN {routes:Array(String)} ORDER BY date",
        {"agency_id": agency_id, "stems": stems, "routes": routes, **join.force_params()},
    )
    return [row[0] for row in result.result_rows]


def _dates_the_move_reaches(
    agency_id: int, conn, ch_client, join: static_archive.ScheduleJoin, before: str | None
) -> dict[ArchivedInput, list]:
    """By what each archive-joined table reads, the dates whose rows follow the
    loaded timetable (join.current) and read something of it that differs from
    *before*, the timetable they were last built against. Where *before*
    cannot be compared, every date holding such a row."""
    after = join.current
    if before == after:
        return {archived_input: [] for archived_input in ArchivedInput}
    if before is not None and static_archive.is_archived(ch_client, agency_id, before):
        stop_times = _dates_of_changed_trips(agency_id, ch_client, join, before, after)
    else:
        logger.info("  the timetable last built against is not archived: every following date rebuilds")
        stop_times = _dates_following_the_loaded_timetable(agency_id, ch_client, join.stems, join)
    medians = _dates_of_changed_medians(agency_id, conn, ch_client, join, before)
    return {ArchivedInput.STOP_TIMES: stop_times, ArchivedInput.MEDIANS: medians}


def _ledger_counts(agency_id: int, ch_client, floor: date | None = None) -> dict:
    """Each service date's (raw_samples, total_rows, live_rows) as ClickHouse
    holds them now, from *floor* on when given."""
    live = _ch_query(
        "plan: per-date ledger",
        ch_client,
        agg_sql.LEDGER_COUNTS_CH_SQL,
        {
            "agency_id": agency_id,
            "after": agg_sql.EARLIEST_CAPTURE if floor is None else service_day_start_utc(floor),
            "before": agg_sql.LATEST_CAPTURE,
        },
    )
    return {row[0]: (row[1], row[2], row[3]) for row in live.result_rows}


def _dates_needing_rebuild(agency_id: int, conn, ch_client, floor: date | None = None) -> list | None:
    """The service dates whose aggregates no longer match their sources.

    ``None`` means every date, which is what a first run or a missing ledger
    resolves to.

    A row's service date (:mod:`pipeline.service_day`) is fixed by the
    observation itself, so a date's aggregates can only go stale when rows land
    in it — and ``agg_feed_health`` already records, per date, how many rows
    that date held when it was last built. Comparing that ledger against the
    same counts in ClickHouse names exactly the dates that moved, in both
    directions: a date the ledger has and ClickHouse no longer does is listed
    too, so the caller's purge clears aggregate rows whose source is gone. The
    ledger counts a row on its capture's service date, so the dates a moved
    date's rows file a stop event under besides it are listed with it
    (:func:`_dates_filed_from`).

    Deliberately not "the last N days". A collector outage followed by a
    backlog ingest writes rows whose dates are weeks old, and any fixed window
    would leave those aggregates silently wrong. This asks what changed rather
    than when.

    Two counts per date, compared as a pair: ``raw_samples`` (rows carrying
    a ``dep_delay``) and ``total_rows`` (every row). The second is what lets
    the aggregates drawn from delay-less rows — cancellations and skipped
    stops, ``static_version_id``, a stop's route coverage — trust the
    ledger: an ingest made up entirely of delay-less rows leaves
    ``raw_samples`` unmoved while changing exactly those tables. A stored row
    whose ``total_rows`` is NULL predates that column and resolves to a full
    rebuild, the same way a missing ledger does.

    A changed builder or timetable is not the ledger's business: each table's
    own fingerprint covers it (agg_table_state, :func:`table_fingerprints`).

    A date whose rows changed source is listed too, with both its neighbours,
    which the rows it lost may have filed under, even when its two counts held:
    archive ingest replacing a promoted day (pipeline.archive_replace) can keep
    them. A stored ``live_rows`` that is NULL predates the column and is taken
    to match.

    One blind spot survives: the ledger compares per-date row COUNTS, so a
    date whose rows were replaced by exactly as many different rows from the
    same source reads as unchanged and keeps its stale aggregates, and
    ``check_aggs``, which
    compares only each agency's newest day, cannot see it either. Only a
    deliberate full rebuild recovers from that: ``gtfs_pipeline.py analyze
    --full`` / ``analyze_all --full`` (``make analyze-all FULL=1``), which
    calls :func:`mark_for_full_rebuild` first.

    With a retention floor (:func:`pipeline.retention.retention_floor`), only
    the dates from it on are compared, and none before it is returned. The
    rows the prune dropped were captured before the floor's filed span, so
    no date from the floor on was filed from them. The other direction is
    still open: a change on the floor date itself lends to the day before it
    (:func:`_dates_filed_from`), a final date, which is why the result is
    clamped as well, and why _above_floor clamps every scope again.
    """
    # The Postgres read comes first, so a run with no ledger at all never pays
    # for a full-history remote scan to be told so. A first run is exactly the
    # run that can least afford one; _plan skips this call altogether when
    # every table rebuilds in full anyway.
    with conn.cursor() as cur:
        cur.execute(
            "SELECT date, raw_samples, total_rows, live_rows FROM agg_feed_health WHERE agency_id = %s", (agency_id,)
        )
        ledger = cur.fetchall()
    stored = {d: (raw, total) for d, raw, total, _live in ledger}
    stored_live = {d: live for d, _raw, _total, live in ledger}
    if not stored:
        return None
    if floor is not None:
        stored = {day: counts for day, counts in stored.items() if day >= floor}
    if any(total is None for _, total in stored.values()):
        logger.info("  incremental: ledger predates total_rows; rebuilding every date")
        return None

    held = _ledger_counts(agency_id, ch_client, floor)
    live_counts = {d: (raw, total) for d, (raw, total, _live) in held.items()}

    stale = {d for d, counts in live_counts.items() if stored.get(d) != counts}
    stale |= {d for d in stored if d not in live_counts}
    swapped = {
        d
        for d, (_raw, _total, live) in held.items()
        if d in stored and d not in stale and stored_live.get(d) is not None and stored_live[d] != live
    }
    changed = stale | swapped | {d + timedelta(days=step) for d in swapped for step in (-1, 1)}
    changed |= _dates_filed_from(agency_id, ch_client, stale, stored, live_counts)
    return sorted(day for day in changed if floor is None or day >= floor)


def _dates_filed_from(agency_id: int, ch_client, stale: set, stored: dict, live_counts: dict) -> set:
    """The service dates besides *stale* that a stop event of rows captured on
    a stale date can be filed under (static_archive.FILED_DATE_SQL).

    The ledger counts rows by their capture's service date, while a stop event
    near the cutover is filed under its trip's, the day before or after. A date
    whose rows grew lends to the dates its rows are filed under now. One that
    lost rows may have lent the rows it lost, which are gone, so it lends to
    both neighbours.
    """
    shrunk = {
        day
        for day in stale
        if day not in live_counts
        or (day in stored and any(now < before for now, before in zip(live_counts[day], stored[day], strict=True)))
    }
    lent = {day + timedelta(days=step) for day in shrunk for step in (-1, 1)}
    grown = sorted(stale - shrunk)
    if grown:
        clauses: list[str] = []
        params: dict = {"agency_id": agency_id}
        for i, day in enumerate(grown):
            clauses.append(f"(u.captured_at >= {{from_{i}:DateTime64}} AND u.captured_at < {{to_{i}:DateTime64}})")
            params[f"from_{i}"] = service_day_start_utc(day)
            params[f"to_{i}"] = service_day_start_utc(day + timedelta(days=1))
        result = _ch_query(
            "plan: dates filed from changed dates",
            ch_client,
            "SELECT DISTINCT " + _FILED_DATE_U + " AS date FROM updates AS u WHERE u.agency_id = {agency_id:UInt16} "
            f"AND ({' OR '.join(clauses)}) AND {_FILED_DATE_U} != {service_date_ch('u.captured_at')}",
            params,
        )
        lent |= {row[0] for row in result.result_rows}
    return lent - stale


def mark_for_full_rebuild(conn, agency_ids: list[int]) -> None:
    """Make each agency's next analyze rebuild every table in full.

    For a change the per-date ledger cannot see: rows moved between service
    dates, where a date whose moves in and out cancel keeps its count. Deleting
    the agency's table states makes every table new to the next run, and the
    cleared agg_meta fingerprint keeps that run from seeding them back. The
    stored aggregates stay readable until the rebuild.
    """
    with conn.cursor() as cur:
        cur.execute("DELETE FROM agg_table_state WHERE agency_id = ANY(%s)", (agency_ids,))
        cur.execute("UPDATE agg_meta SET static_fingerprint = NULL WHERE agency_id = ANY(%s)", (agency_ids,))
    conn.commit()


def _stored_fingerprints(conn, agency_id: int, legacy: str, seed: dict[str, str]) -> dict[str, str]:
    """The fingerprints the agency's tables were last built under.

    An agency last analyzed under the retired agency-wide fingerprint has none
    here. When its agg_meta still records the fingerprint that scheme would
    compute now, its tables were built by the builders of the switch, so each
    is seeded with *seed*, its fingerprint at the switch (_SEED_VERSIONS); a
    table bumped since then still differs and rebuilds. A run under per-table
    state clears that column, so an agency that loses its states afterwards
    rebuilds.
    """
    with conn.cursor() as cur:
        cur.execute("SELECT table_name, fingerprint FROM agg_table_state WHERE agency_id = %s", (agency_id,))
        stored = dict(cur.fetchall())
        if stored:
            return stored
        cur.execute("SELECT static_fingerprint FROM agg_meta WHERE agency_id = %s", (agency_id,))
        meta = cur.fetchone()
    if meta is not None and meta[0] == legacy:
        logger.info("  table state: seeded from the agency-wide fingerprint")
        return dict(seed)
    return {}


def _record_fingerprints(conn, agency_id: int, current: dict[str, str], rebuilt: set[str]) -> None:
    """Record each table's fingerprint, and as its built_at the time this run
    rewrote it: a table in *rebuilt*, or one new to the agency. A table the run
    left standing keeps its built_at, which is therefore when its rows last
    changed. A report stamps that time beside rows it may have cached
    (pipeline.reports.definition.stamp_build), so a run that changes nothing
    must not move it."""
    rows = sorted(current.items())
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agg_table_state (agency_id, table_name, fingerprint) VALUES "
            + ", ".join(["(%s, %s, %s)"] * len(rows))
            + " ON CONFLICT (agency_id, table_name) DO UPDATE SET fingerprint = EXCLUDED.fingerprint, "
            "built_at = CASE WHEN agg_table_state.table_name = ANY(%s) THEN clock_timestamp() "
            "ELSE agg_table_state.built_at END",
            [value for name, fingerprint in rows for value in (agency_id, name, fingerprint)] + [sorted(rebuilt)],
        )


class Plan(NamedTuple):
    current: dict[str, str]
    scopes: dict[str, list | None]
    content_key: str | None  # the loaded timetable's archive key, None with none loaded
    # The version map, with the versions in force for an agency whose ingest
    # stamps each row's version (VERSION_STAMPING_STRATEGIES).
    join: static_archive.ScheduleJoin
    # Why each table rebuilt in full is (agg_registry.table_scopes).
    reasons: dict[str, str]
    floor: date | None  # the agency's retention floor (pipeline.retention.retention_floor)


# The versions in force each run built against (db/migrations/0090).
IN_FORCE_TABLE = "agg_timetable_in_force"


def _span(scope: list | None) -> tuple | None:
    """The first and last of *scope*'s dates, which bound the versions in force
    its reads bind (ScheduleJoin.force_params); None for every date."""
    return (min(scope), max(scope)) if scope else None


def _in_force_at(segments: list[tuple], day) -> tuple[str, str] | None:
    return next(((stem, content) for first, last, stem, content in segments if first <= day <= last), None)


def _dates_in_force_moved(agency_id: int, conn, join: static_archive.ScheduleJoin) -> list:
    """The service dates already built whose version in force, or its content,
    is not the one the last run recorded (IN_FORCE_TABLE): a timetable loaded
    after days it covers, or a span recorded for one, refiles them."""
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT first_day, last_day, static_version_id, content_hash FROM {IN_FORCE_TABLE} WHERE agency_id = %s",
            (agency_id,),
        )
        built = cur.fetchall()
        cur.execute("SELECT date FROM agg_feed_health WHERE agency_id = %s", (agency_id,))
        dates = [row[0] for row in cur.fetchall()]
    now = join.in_force()
    return sorted(day for day in dates if _in_force_at(built, day) != _in_force_at(now, day))


def _record_in_force(conn, agency_id: int, join: static_archive.ScheduleJoin) -> None:
    """Record the versions in force this run built against, in its transaction."""
    with conn.cursor() as cur:
        cur.execute(f"DELETE FROM {IN_FORCE_TABLE} WHERE agency_id = %s", (agency_id,))
        segments = join.in_force()
        if segments:
            psycopg2.extras.execute_values(
                cur,
                f"INSERT INTO {IN_FORCE_TABLE} (agency_id, first_day, last_day, static_version_id, content_hash) "
                "VALUES %s",
                [(agency_id, *segment) for segment in segments],
            )


def _plan(agency_id: int, conn, ch_client, has_static: bool, ingest_strategy: str | None) -> Plan:
    """What this run rebuilds of each table, and the fingerprints it records.

    Read before the transaction opens: the ledger and the stored fingerprints
    must describe the aggregates that survived the last run, so a rollback of
    this one leaves the next run reaching the same answer. The timetable is read
    once, here, and the fingerprints recorded at the end reuse it: load_static
    swaps it outside the agency lock (pipeline/locks.py), so a second read could
    describe a timetable the run never built against. Reading once, first, can
    only err toward recording an older timetable, which makes the next run
    rebuild the tables that read it, the safe direction.
    """
    static_parts = _static_parts(agency_id, conn, has_static)
    # Both stores are checked before anything is built: the run records the
    # versions in force only at its end, after a rebuild that can take hours.
    static_archive.require_tables(ch_client)
    refiled.require_tables(ch_client)
    with conn.cursor() as cur:
        for required in (IN_FORCE_TABLE, retention.PRUNED_TABLE):
            cur.execute("SELECT to_regclass(%s)", (required,))
            if cur.fetchone()[0] is None:
                raise RuntimeError(f"Postgres has no {required}; run `make migrate`")
    floor = retention.retention_floor(conn, agency_id)
    static_archive.require_mirror(conn)
    content_key = None
    if has_static:
        # A backstop for a timetable loaded before the archive existed:
        # load_static archives only the timetable it replaces.
        content_key = static_archive.archive_loaded(conn, ch_client, agency_id, static_parts)
        if content_key is None and static_archive.stop_time_count(static_parts):
            # The stop tables join the archive, so building them now would drop
            # every row that falls back to the loaded timetable.
            raise RuntimeError(f"agency {agency_id}'s loaded timetable is not archived; run analyze again")
        if content_key and ingest_strategy in RT_INGEST_STRATEGIES:
            # Only the daily headways read them, and only such an agency builds those.
            if static_headways.record_route_headways(conn, agency_id, content_key, static_parts):
                # Committed now, as a property of the timetable rather than of
                # this run: held open through the run, their row locks would
                # make a concurrent load_static recording the same timetable
                # wait for the whole analyze. The agency lock is session-level,
                # so this commit keeps it.
                conn.commit()
    legacy = _legacy_fingerprint(ingest_strategy, static_parts)
    current = table_fingerprints(ingest_strategy, has_static, static_parts)
    seed = table_fingerprints(ingest_strategy, has_static, static_parts, _SEED_VERSIONS)
    stored = _stored_fingerprints(conn, agency_id, legacy, seed)
    previous = _parts_fingerprints(ingest_strategy, has_static, static_parts)
    carried = [name for name in current if stored.get(name) == previous[name] != current[name]]
    if carried:
        stored.update({name: current[name] for name in carried})
        logger.info(f"  table state: {len(carried)} fingerprint(s) carried over to the archive-joined format")
    # With no table's fingerprint matching, every table goes in full whatever
    # the ledger says, so its full-history scan is skipped.
    if any(stored.get(name) == fingerprint for name, fingerprint in current.items()):
        ledger = _dates_needing_rebuild(agency_id, conn, ch_client, floor)
    else:
        ledger = []
    stamped = ingest_strategy in VERSION_STAMPING_STRATEGIES
    join = static_archive.schedule_join(ch_client, agency_id, content_key, by_service_date=stamped)
    extra: dict[str, list] = {}
    loaded = [name for name, table in agg_registry.TABLES.items() if table.timetable is Timetable.LOADED]
    archived = [name for name, table in agg_registry.TABLES.items() if table.timetable is Timetable.ARCHIVED]
    loaded_moved = any(stored.get(name) != current[name] for name in loaded)
    if (
        ledger is not None
        and stamped
        and loaded_moved
        # One rebuilt in full takes every date anyway.
        and any(stored.get(name) == current[name] for name in archived)
    ):
        # A row whose version name the archive does not map (none was stamped,
        # its trip not being in the timetable loaded then, or its timetable was
        # replaced before the archive kept it) joins the loaded timetable, as
        # does, for the daily headways' threshold, a row whose content keeps no
        # medians; a new one rebuilds its date where what the row reads changed.
        before = _loaded_content_of(next((stored[name] for name in loaded if name in stored), None))
        reached = _dates_the_move_reaches(agency_id, conn, ch_client, join, before)
        for archived_input, dates in reached.items():
            if dates:
                logger.info(
                    f"  {len(dates)} date(s) of rows following the loaded timetable read its changed "
                    f"{archived_input.value}"
                )
        extra = {
            name: reached[table.archived_input]
            for name, table in agg_registry.TABLES.items()
            if table.archived_input is not None
        }
    if ledger is not None and stamped:
        moved = _dates_in_force_moved(agency_id, conn, join)
        if moved:
            logger.info(f"  {len(moved)} date(s) moved to another version in force")
            for name, table in agg_registry.TABLES.items():
                if table.in_force:
                    extra[name] = sorted({*extra.get(name, []), *moved})
    if floor is not None:
        extra = {name: [day for day in dates if day >= floor] for name, dates in extra.items()}
    scopes, reasons = agg_registry.table_scopes(current, stored, ledger, extra)
    for name in sorted(scopes):
        scope = scopes[name]
        if scope is None:
            described = f"every date ({reasons[name]})"
        elif scope == []:
            described = "unchanged"
        else:
            described = f"{len(scope)} date(s)"
        logger.info(f"  scope {name}: {described}")
    return Plan(current, scopes, content_key, join, reasons, floor)


def _date_filter(rebuild_dates: list | None, agency_id: int, *, filed: bool = True) -> tuple[str, dict]:
    """A WHERE suffix restricting a builder to *rebuild_dates*, with the
    parameters it needs.

    *filed* selects the rows of the stop events filed under those dates
    (ch_aggregates.days_where, on `u.` columns), for a builder keyed on the
    stop event's day; otherwise the rows captured on them, for one counting
    readings. ``None`` yields an empty suffix, so a full rebuild runs the query
    these builders always ran. The predicates name raw columns rather than a
    date alias: ClickHouse substitutes a SELECT-list alias into WHERE, which
    turns a filter over an aliased aggregate into an illegal one (see
    ``build_dedup_ch_sql``'s docstring, which hit this).
    """
    params: dict = {"agency_id": agency_id}
    if rebuild_dates is None:
        return "", params
    if filed:
        where, scoped = ch_aggregates.days_where(rebuild_dates)
        return f" AND ({where})", {**params, **scoped}
    params["rebuild_dates"] = rebuild_dates
    return f" AND {service_date_ch('captured_at')} IN {{rebuild_dates:Array(Date)}}", params


def _nothing_to_rebuild(table: str, rebuild_dates: list | None) -> bool:
    """True when no date changed and *table* already holds what a rebuild would produce.

    The run where nothing changed is the common one, and without this the
    query still goes to ClickHouse carrying an empty date list — costing a
    round trip, and for the headway scan a good deal more, to be told what the
    ledger already established.

    Membership in :data:`_NOOP_SKIPPABLE_AGG_TABLES` is what makes the answer
    safe, and it binds the purge as well as the build: a table whose build is
    skipped must not have its rows deleted, or the run empties it. The
    Timetable.VERSIONS tables are skipped by the purge only: stop_supply.rebuild
    runs on every run and changes only the versions that moved.
    """
    return rebuild_dates == [] and table in _NOOP_SKIPPABLE_AGG_TABLES


def _stream_copy(
    cur, ch_client, ch_sql: str, parameters: dict, target: str, *, scan_label: str, load_label: str
) -> int:
    """Stream *ch_sql*'s rows out of ClickHouse into ``COPY {target} FROM STDIN``; return how many.

    `query_row_block_stream` (not `query`) so the result is never held in memory
    whole. `.query()` buffers the ENTIRE result as a Python list (`result_rows`)
    before returning it — one live copy of a set that can scale with the agency's
    total row count. Streaming yields one block at a time, so peak memory is
    bounded by one block, and each block is written to Postgres before the next
    is fetched.

    COPY, not row-wise INSERT: bulk-loading the same rows measures several times
    faster. `_copy_field` owns the encoding, including the UTC offset that
    otherwise has to be put back on every timestamp before the driver sees it.

    The load is timed directly and the scan taken as the remainder, rather than
    timing both: the query runs inside the stream's own __enter__, so measuring
    only the time between yielded blocks would leave that — the bulk of a large
    scan — out of the summary entirely. Deriving one from the whole elapsed span
    keeps the two labels summing to it exactly.
    """
    transfer_start = time.perf_counter()
    load_ms = 0.0
    copied = 0
    with ch_client.query_row_block_stream(ch_sql, parameters=parameters) as stream:
        for block in stream:
            if not block:
                continue
            t0 = time.perf_counter()
            buf = io.StringIO()
            for row in block:
                buf.write("\t".join(_copy_field(v) for v in row))
                buf.write("\n")
            buf.seek(0)
            cur.copy_expert(f"COPY {target} FROM STDIN", buf)
            copied += len(block)
            load_ms += (time.perf_counter() - t0) * 1000
    transfer_ms = (time.perf_counter() - transfer_start) * 1000
    _add_step(scan_label, transfer_ms - load_ms)
    _add_step(load_label, load_ms)
    return copied


def _load_temp_table(
    cur,
    ch_client,
    *,
    table: str,
    columns: str,
    reads: list[tuple[str, dict]],
    label: str,
    load: bool = True,
) -> None:
    """Materialise a deduped ClickHouse slice into a Postgres TEMP TABLE, from
    each of *reads* (its SQL and parameters) in turn.

    ON COMMIT DROP ties the table's lifetime to the caller's transaction,
    which is safe for the per-agency analyze loop on one connection; ANALYZE
    gives the planner stats for the downstream GROUP BYs, which it otherwise
    sizes at a few thousand rows however many the table actually holds.

    *columns* must list the table's columns in the order each read's SELECT
    list projects them; the SQL builder's docstring states the order it
    guarantees and which optional columns land where.

    ``load=False`` creates the table and skips the scan, for the caller whose
    filter it already knows selects nothing — the table still has to exist,
    because the builders reading it are unconditional.
    """
    cur.execute(f"DROP TABLE IF EXISTS {table}")
    cur.execute(f"CREATE TEMP TABLE {table} ({columns}) ON COMMIT DROP")
    for ch_sql, parameters in reads if load else []:
        _stream_copy(
            cur,
            ch_client,
            ch_sql,
            parameters,
            table,
            scan_label=f"{label}: ClickHouse scan",
            load_label=f"{label}: COPY into TEMP",
        )
    with _step(f"{label}: ANALYZE TEMP"):
        cur.execute(f"ANALYZE {table}")


def _ch_build_and_insert(
    table: str,
    cols: str,
    agency_id: int,
    ch_client,
    sql: str,
    parameters: dict,
    conn,
    rebuild_dates: list | None = None,
) -> None:
    """Aggregate in ClickHouse, then bulk-load the per-day result.

    The counterpart to :func:`_build_and_insert` for the aggregates that need
    no static JOIN: the whole build is one remote GROUP BY, and its small
    result is prepended with agency_id and pushed straight into Postgres.
    Sharing the shape is what keeps this family's timing structural — a new
    aggregate cannot join it without being measured.

    ``execute_values``, not :func:`_insert_agg`'s ``execute_batch``: these
    results are one row per day, so a single multi-row VALUES statement beats
    batching individual ones.
    """
    if table not in _VALID_AGG_TABLES:
        raise ValueError(f"Unknown aggregation table: {table!r}")
    if _nothing_to_rebuild(table, rebuild_dates):
        logger.info(f"  {table}: unchanged, not rebuilt")
        return
    result = _ch_query(f"{table}: build", ch_client, sql, parameters)
    rows = [(agency_id, *r) for r in result.result_rows]
    if rows:
        with _step(f"{table}: insert"), conn.cursor() as cur:
            psycopg2.extras.execute_values(cur, f"INSERT INTO {table} {cols} VALUES %s", rows)
    # len(rows), not cur.rowcount: when ClickHouse returns nothing, no
    # statement runs on the cursor, so rowcount is psycopg2's "nothing
    # executed" sentinel -1 — misleading in the one operational log line
    # that confirms this builder ran.
    logger.info(f"  {table}: {len(rows)} rows")


def _ch_agg_scopes(
    agency_id: int, conn, ch_client, scopes: dict[str, list | None], floor: date | None = None
) -> dict[str, list | None]:
    """The dates each ClickHouse-computed table recomputes: its own scope
    (:func:`agg_registry.table_scopes`), or None for all of them.

    A table whose ClickHouse rows don't add up to its Postgres copy is rebuilt
    whole, whatever its scope says. That covers the first run after a table
    moves to ClickHouse, which starts it empty, and a run after one whose
    ClickHouse swap landed but whose Postgres transaction rolled back. Only that
    table goes whole: the rest keep their scopes, so moving a table never
    forces a full rebuild of the agency. Comparing the two stores, rather than
    asking whether ClickHouse holds any row, keeps an agency whose data yields no
    rows for a table from rebuilding it on every run.

    With a retention *floor*, a dated table's stores are compared from the
    floor on, the months a rebuild repairs: below it, a disagreement is
    final, and a table moved to ClickHouse keeps its history before the
    floor in Postgres alone.

    An internal table has no Postgres copy, so its figure is compared with its
    ch_aggregates.REFERENCES table's instead. A whole-history table is rebuilt whole
    when its own scope is None, when any month of its internal table is rebuilt,
    or when its own two stores disagree, and left standing otherwise.

    It first checks that ClickHouse has every such table, so a store that
    predates one stops the run before anything is written.
    """
    missing = ch_aggregates.missing_tables(ch_client)
    if missing:
        raise RuntimeError(f"ClickHouse has no {', '.join(missing)}; apply the schema with `make ch-bootstrap`")
    result: dict[str, list | None] = {}
    for table in ch_aggregates.TABLES:
        if scopes[table] is None:
            result[table] = None
            continue
        agree = _stores_agree(table, agency_id, conn, ch_client, floor)
        if not agree:
            logger.info(f"  {table}: ClickHouse and Postgres disagree; rebuilding every month")
        result[table] = scopes[table] if agree else None
    for internal in ch_aggregates.REFERENCES:
        if scopes[internal] is None:
            result[internal] = None
            continue
        agree = _reference_agrees(internal, agency_id, conn, ch_client)
        if not agree:
            logger.info(
                f"  {internal}: figures differ from {ch_aggregates.REFERENCES[internal][0]}; recounting every month"
            )
        result[internal] = scopes[internal] if agree else None
    for table in ch_aggregates.WHOLE_HISTORY_TABLES:
        if scopes[table] is None or result[ch_aggregates.whole_history_source(table)] != []:
            result[table] = None
            continue
        result[table] = [] if _stores_agree(table, agency_id, conn, ch_client, floor) else None
    return result


def _stores_agree(table: str, agency_id: int, conn, ch_client, floor: date | None) -> bool:
    """Whether *table*'s ClickHouse rows add up to its Postgres copy: a dated
    table's from *floor* on when given, a whole-history table's whole."""
    since = floor if table in ch_aggregates.TABLES else None
    with _step(f"{table}: compare stores"):
        return ch_aggregates.totals(ch_client, table, agency_id, None, since=since) == _pg_totals(
            conn, table, agency_id, None, since=since
        )


def _reference_agrees(internal: str, agency_id: int, conn, ch_client) -> bool:
    """Whether *internal*'s figure matches its REFERENCES table's, over the
    agency's whole history. A retention floor needs no narrower comparison:
    no run rebuilds or drops a month of an internal table before the floor
    (`swap` touches only the months a run rebuilds), and the prune holds an
    agency whose figures disagree (store_disagreements), so a difference found
    here lies from the floor on, where recounting from the floor repairs it."""
    reference, _, pg_expression = ch_aggregates.REFERENCES[internal]
    with _step(f"{internal}: compare stores"):
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT coalesce({pg_expression}, 0)::bigint FROM {reference} WHERE agency_id = %s", (agency_id,)
            )
            expected = int(cur.fetchone()[0])
        return ch_aggregates.reference_figure(ch_client, internal, agency_id) == expected


def store_disagreements(agency_id: int, conn, ch_client, floor: date | None) -> list[str]:
    """The ClickHouse aggregates of the agency whose figures a run's store
    check (:func:`_ch_agg_scopes`) finds off, compared as it compares them."""
    tables = [
        table
        for table in (*ch_aggregates.TABLES, *ch_aggregates.WHOLE_HISTORY_TABLES)
        if not _stores_agree(table, agency_id, conn, ch_client, floor)
    ]
    return tables + [
        internal for internal in ch_aggregates.REFERENCES if not _reference_agrees(internal, agency_id, conn, ch_client)
    ]


class Unapplied(NamedTuple):
    """What a run of analyze would still apply to the agency's built dates."""

    tables: list[str]  # those whose recorded fingerprint is not the one a run would build under now
    moved: list  # the built dates whose version in force moved since (_dates_in_force_moved)


def unapplied(agency_id: int, conn, ch_client) -> Unapplied:
    """The timetable and builder changes the agency's aggregates do not
    reflect yet, read as _plan reads them, without archiving anything."""
    has_static = _static_loaded(conn, agency_id)
    with conn.cursor() as cur:
        cur.execute("SELECT ingest_strategy FROM agencies WHERE agency_id = %s", (agency_id,))
        row = cur.fetchone()
        ingest_strategy = row[0] if row else None
        cur.execute("SELECT table_name, fingerprint FROM agg_table_state WHERE agency_id = %s", (agency_id,))
        stored = dict(cur.fetchall())
    current = table_fingerprints(ingest_strategy, has_static, _static_parts(agency_id, conn, has_static))
    tables = sorted(name for name, fingerprint in current.items() if stored.get(name) != fingerprint)
    moved: list = []
    if ingest_strategy in VERSION_STAMPING_STRATEGIES:
        # The versions in force do not depend on the loaded timetable's key.
        join = static_archive.schedule_join(ch_client, agency_id, None, by_service_date=True)
        moved = _dates_in_force_moved(agency_id, conn, join)
    return Unapplied(tables, moved)


def _pg_totals(
    conn, table: str, agency_id: int, months: list[int] | None, since: date | None = None
) -> tuple[int, int, int]:
    """`ch_aggregates.totals` for the Postgres copy. *months* is None or non-empty."""
    where = "agency_id = %s"
    params: list = [agency_id]
    if months is not None:
        bounds = [ch_aggregates.month_bounds(month) for month in months]
        where += " AND (" + " OR ".join(["(date >= %s AND date < %s)"] * len(bounds)) + ")"
        params += [day for pair in bounds for day in pair]
    if since is not None:
        where += " AND date >= %s"
        params.append(since)
    (_, first), (_, second) = ch_aggregates.store_figures(table)
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT count(*), coalesce({first}, 0)::bigint, coalesce({second}, 0)::bigint FROM {table} WHERE {where}",
            params,
        )
        count, one, two = cur.fetchone()
    return int(count), int(one), int(two)


def _copy_ch_aggregate(table: str, agency_id: int, scope: list[int] | None, conn, ch_client) -> None:
    """Replace the agency's Postgres rows of *table* with ClickHouse's, over the
    months in *scope*, or every row of the agency when it is None.

    With a retention floor, *scope* starts at or after it, and the floor is a
    month's first day (pipeline.retention.retention_floor), so the purge never
    reaches a final row.

    A full rebuild purges the whole agency rather than the months ClickHouse
    holds, so a Postgres row in a month ClickHouse never had goes too. The copy is
    then checked against ClickHouse, and a mismatch raises, which rolls the run's
    Postgres transaction back.
    """
    with _step(f"{table}: purge Postgres copy"), conn.cursor() as cur:
        if scope is None:
            cur.execute(f"DELETE FROM {table} WHERE agency_id = %s", (agency_id,))
        else:
            for month in scope:
                cur.execute(
                    f"DELETE FROM {table} WHERE agency_id = %s AND date >= %s AND date < %s",
                    (agency_id, *ch_aggregates.month_bounds(month)),
                )
    sql, params = ch_aggregates.rows_sql(table, agency_id, scope)
    with conn.cursor() as cur:
        copied = _stream_copy(
            cur,
            ch_client,
            sql,
            params,
            f"{table} ({', '.join(ch_aggregates.COLUMNS[table])})",
            scan_label=f"{table}: ClickHouse read",
            load_label=f"{table}: COPY into Postgres",
        )
    if table == "agg_stop_routes":
        with _step(f"{table}: order route lists"), conn.cursor() as cur:
            cur.execute(agg_sql.STOP_ROUTES_ORDER_SQL, (agency_id,))
    with _step(f"{table}: verify copy"):
        expected = ch_aggregates.totals(ch_client, table, agency_id, scope)
        actual = _pg_totals(conn, table, agency_id, scope)
    if actual != expected:
        raise RuntimeError(
            f"{table}: Postgres copy {actual} does not match ClickHouse {expected} for agency {agency_id}"
        )
    logger.info(f"  {table}: {copied} rows")


def _rebuild_ch_aggregates(
    agency_id: int,
    conn,
    ch_client,
    scopes: dict[str, list | None],
    join: static_archive.ScheduleJoin,
    refit: set | None = None,
) -> None:
    """Rebuild the ClickHouse-computed tables, then copy them into Postgres.

    Every build finishes before any swap, so a failed build leaves every table as
    it stood, and the swaps run back to back. A swap is not undone if the
    Postgres transaction rolls back afterwards. The ledger rolls back with it, so
    the next run rebuilds the same months, and _ch_agg_scopes rebuilds whole a
    table whose two stores no longer agree.

    The agency's work tables are dropped however the builds end. A process that
    dies can't do that, so ch_aggregates.build drops its own before starting.

    The whole-history tables are finalized from their internal tables after every
    monthly build and before any swap, so they read the months just rebuilt from
    those tables' work tables; an internal table itself is never copied.

    *join* is the run's schedule join, which the static-joined tables need, and
    with it the versions in force the tables file their rows under; *refit*
    is the dates whose rows read their schedule from the archive
    (ch_aggregates.stamp_for).
    """
    monthly = {t: c for t, c in scopes.items() if t in ch_aggregates.MONTHLY_TABLES and c != []}
    whole = [t for t in ch_aggregates.WHOLE_HISTORY_TABLES if t in scopes and scopes[t] != []]
    for table in scopes:
        if table not in monthly and table not in whole:
            logger.info(f"  {table}: unchanged, not rebuilt")
    if not monthly and not whole:
        return
    months: dict[str, list[int]] = {}
    try:
        with _step("ClickHouse months"):
            for table, changed in monthly.items():
                months[table] = ch_aggregates.months_for(ch_client, table, agency_id, changed)
        if monthly:
            ch_aggregates.build(
                ch_client,
                agency_id,
                {table: ch_aggregates.Rebuild(months[table], changed) for table, changed in monthly.items()},
                _step,
                join,
                refit,
            )
        if whole:
            recounted = {t: months[t] for t in ch_aggregates.INTERNAL_TABLES if t in months}
            ch_aggregates.build_whole_history(ch_client, agency_id, whole, recounted, _step)
        for table in monthly:
            with _step(f"{table}: ClickHouse swap"):
                ch_aggregates.swap(ch_client, table, agency_id, months[table])
        for table in whole:
            with _step(f"{table}: ClickHouse swap"):
                ch_aggregates.swap_whole_history(ch_client, table, agency_id)
    finally:
        try:
            ch_aggregates.drop_work_tables(ch_client, agency_id)
        except Exception:
            logger.exception(f"  could not drop agency {agency_id}'s ClickHouse work tables")
    for table, changed in monthly.items():
        if table in ch_aggregates.TABLES:
            _copy_ch_aggregate(table, agency_id, None if changed is None else months[table], conn, ch_client)
    for table in whole:
        _copy_ch_aggregate(table, agency_id, None, conn, ch_client)


def _refile(
    agency_id: int, ch_client, join: static_archive.ScheduleJoin, scopes: dict[str, list | None]
) -> tuple[static_archive.ScheduleJoin, set]:
    """The refiled dates the run reads (_refit_dates), with *join* naming
    their rows as written (pipeline.refiled.refresh): a date whose latest
    write still serves a read keeps it, and every other is written now, so
    every read of them takes those rows and only a write joins the archive.
    The run's other dates whose rows were written are written off: none of
    their rows is refiled any more."""
    if not join.force:
        return join, set()
    considered, refit = _refit_dates(agency_id, ch_client, join, scopes)
    with _step("refiled rows: write"):
        join = refiled.refresh(ch_client, agency_id, join, refit)
        refiled.write_off(ch_client, agency_id, considered, keep=refit)
    return join, refit


def _refit_dates(
    agency_id: int, ch_client, join: static_archive.ScheduleJoin, scopes: dict[str, list | None]
) -> tuple[list | None, set]:
    """The dates the run rebuilds of the tables filed under the version in
    force (None for every date), and those of them that hold a row whose
    schedule comes from the archive (static_archive.refit_dates): a read of
    none of them files its rows without the archive join."""
    filed = [
        scope
        for name, scope in scopes.items()
        if agg_registry.TABLES[name].in_force and agg_registry.TABLES[name].kind is Kind.DATED
    ]
    where: str = "1"
    params: dict = {}
    between = None
    days: list | None = None
    if all(scope is not None for scope in filed):
        days = sorted({day for scope in filed for day in scope or ()})
        if not days:
            return days, set()
        where, params = ch_aggregates.days_where(days)
        between = (days[0], days[-1])
    with _step("plan: dates read from the schedule archive"):
        dates = static_archive.refit_dates(ch_client, agency_id, where, params, join, between)
    if dates:
        logger.info(f"  {len(dates)} date(s) hold rows ingested against another timetable than the one in force")
    return days, dates


class _Read(NamedTuple):
    """One read of a scan that reads `updates` in a single query per read."""

    where: str  # a predicate on `u.` columns
    params: dict
    stamp: Stamp  # how it files its rows (ch_aggregates.stamp_for)
    between: tuple | None  # the dates it reaches, which bound its versions in force


def _reads(agency_id: int, ch_client, join: static_archive.ScheduleJoin, refit: set, scope: list | None) -> list:
    """The reads a scan of *scope*'s dates (None for every date) is made of.

    With versions in force, one per month of service date, as
    ch_aggregates.build reads, so each binds only the versions in force over
    its own dates (ScheduleJoin.force_params) and a REFIT read loads only their
    schedules; a scan of the agency's whole history would otherwise load every
    version's at once. Without, one read of the whole scope. The predicates
    range on captured_at, which prunes on the sort key.
    """
    if not join.force:
        where, params = ch_aggregates.days_where(scope) if scope is not None else ("1", {})
        return [_Read(where, params, Stamp.INGESTED, None)]
    months = ch_aggregates.source_months(ch_client, agency_id) if scope is None else ch_aggregates.months_of(scope)
    reads = []
    for month in months:
        days = None if scope is None else [day for day in scope if day.year * 100 + day.month == month]
        where, params = ch_aggregates.month_where(month) if days is None else ch_aggregates.days_where(days)
        first, last = ch_aggregates.month_span(month, days)
        dates = days or [first + timedelta(days=i) for i in range((last - first).days + 1)]
        reads.append(_Read(where, params, ch_aggregates.stamp_for(join, refit, dates), (first, last)))
    return reads


def _newest_date(agency_id: int, conn, ch_client) -> date | None:
    """The newest date a full rebuild of the agency could purge or build:
    the newest any of its dated tables stores, in either store, or the latest
    its newest `updates` row can be filed under."""
    newest: list[date | None] = []
    with conn.cursor() as cur:
        for table in _INCREMENTAL_AGG_TABLES:
            cur.execute(f"SELECT max(date) FROM {table} WHERE agency_id = %s", (agency_id,))
            newest.append(cur.fetchone()[0])
    for table in ch_aggregates.MONTHLY_TABLES:
        rows = ch_client.query(
            f"SELECT maxOrNull(date) FROM {table} WHERE agency_id = {{agency_id:Int32}}",
            parameters={"agency_id": agency_id},
        ).result_rows
        newest.append(rows[0][0])
    captured = ch_max_captured_at(ch_client, agency_id)
    if captured is not None:
        newest.append(filed_dates_reached(captured, captured + timedelta(microseconds=1))[1])
    return max((day for day in newest if day is not None), default=None)


def _above_floor(
    agency_id: int,
    conn,
    ch_client,
    floor: date,
    scopes: dict[str, list | None],
    ch_scopes: dict[str, list | None],
) -> tuple[dict[str, list | None], dict[str, list | None]]:
    """*scopes* and *ch_scopes* with no date before *floor* in any dated
    table's scope, the internal tables' included. A dated table rebuilt in full
    (None) takes every date from the floor to the newest the agency holds
    instead, so its purge and build both stop at the floor. Every scope a run
    builds passes through here, so this, not where a scope's dates came from,
    keeps the dates before the floor final. The whole-history tables keep their
    scopes: they are finalized from the internal tables, whose months before
    the floor stand. The scorecard applies the floor to its own months
    (feed_quality.rebuild)."""

    def dated(name: str) -> bool:
        return agg_registry.TABLES[name].kind is Kind.DATED and name != feed_quality.TABLE

    every: list[date] = []
    if any(scope is None and dated(name) for name, scope in {**scopes, **ch_scopes}.items()):
        newest = _newest_date(agency_id, conn, ch_client)
        if newest is not None and newest >= floor:
            every = [floor + timedelta(days=i) for i in range((newest - floor).days + 1)]

    def floored(name: str, scope: list | None) -> list | None:
        if not dated(name):
            return scope
        if scope is None:
            return list(every)
        return [day for day in scope if day >= floor]

    logger.info(f"  retention floor {floor.isoformat()}: earlier dates are final (pipeline.retention.retention_floor)")
    return (
        {name: floored(name, scope) for name, scope in scopes.items()},
        {name: floored(name, scope) for name, scope in ch_scopes.items()},
    )


def analyze(agency_id: int, conn, ch_client, *, db_url: str | None = None) -> dict | None:
    """Compute and materialise all aggregation tables for *agency_id*.

    Holds this agency's `updates` lock for the whole run. That is load-bearing,
    not defensive: the body below reads `updates` from ClickHouse at more than
    one point in time (the deduped slice into a TEMP TABLE up front,
    agg_feed_health's raw per-date counts in their own later query), so a
    concurrent append for this agency could otherwise be absent from the
    aggregates while present in the ledger that decides whether they need
    rebuilding. pipeline/locks.py's docstring owns why that skew is
    undetectable afterwards; the lock is what keeps every read in one run
    seeing one set of rows.

    First it saves the planned trips of the days before today that the
    loaded timetable covers (`pipeline.planned_trips`), committed on its own
    rather than with the run's transaction, which spans the whole rebuild.
    Today is left to the loaded timetable until it is over. A failed capture
    is logged and the run goes on.

    With *db_url*, the database *conn* is connected to, a run that rebuilds
    history because a method version or fingerprint moved returns the
    agency's headline before and after it (:mod:`pipeline.rebuild_headline`),
    for its pipeline_runs row. Every other run returns None.

    Once the run has committed, the places are brought to every agency's
    stops (:func:`pipeline.stop_places.refresh`), in a transaction of their
    own: the screens read them beside the aggregates analyze builds, and a
    run whose stops did not move leaves them untouched.
    """
    capture_planned_trips(conn, agency_id)
    with agency_ingest_lock(conn, agency_id):
        headline = _analyze_locked(agency_id, conn, ch_client, db_url)
    stop_places.refresh(conn)
    return headline


def _analyze_locked(agency_id: int, conn, ch_client, db_url: str | None) -> dict | None:
    """Purges and rebuilds this agency's agg_* rows for the dates the ledger
    marks as changed (everything, on a full rebuild), skipping whole-history
    tables when nothing changed, all in one transaction. A crash mid-run rolls
    back to the prior snapshot so the agency is never observed empty.
    Re-running is idempotent — same inputs produce the same final state.

    *ch_client* is the ClickHouse client used to fetch the deduped fact
    slice (the `updates` fact table lives in ClickHouse), which every
    Postgres builder below reads from a TEMP TABLE. The ClickHouse-computed
    tables read `updates` there directly (`_rebuild_ch_aggregates`).

    Call analyze(), never this directly: it assumes the agency's lock is
    already held for the duration.
    """
    _step_ms.clear()  # per-agency, so analyze-all reports each agency separately
    wall_t0 = time.perf_counter()
    p = {"agency_id": agency_id, "max_delay": MAX_PLAUSIBLE_DELAY_SEC}
    # Resolved BEFORE the txn opens: _static_loaded calls conn.rollback() in
    # its UndefinedTable branch, which would silently wipe our DELETE + partial
    # INSERTs if it fired mid-run. Hoisting the probe keeps analyze's
    # transactional shape clean.
    has_static = _static_loaded(conn, agency_id)
    # Read before the txn, like has_static: _plan reads the stored fingerprints
    # and the ledger this run is about to overwrite.
    with conn.cursor() as cur:
        cur.execute("SELECT ingest_strategy FROM agencies WHERE agency_id = %s", (agency_id,))
        strategy_row = cur.fetchone()
    ingest_strategy = strategy_row[0] if strategy_row else None
    plan = _plan(agency_id, conn, ch_client, has_static, ingest_strategy)
    scopes = plan.scopes
    floor = plan.floor
    ch_scopes = _ch_agg_scopes(agency_id, conn, ch_client, scopes, floor)
    # A whole rebuild of either copy the scorecard reads, which _ch_agg_scopes
    # can decide beyond the plan, reaches every month of it. Decided before
    # _above_floor, which turns those Nones into date lists; the scorecard
    # applies the floor to its months itself.
    quality_scope = scopes[feed_quality.TABLE]
    if any(ch_scopes.get(name, quality_scope) is None for name in ("agg_route_daily", "agg_route_daily_dist")):
        quality_scope = None
    if floor is not None:
        scopes, ch_scopes = _above_floor(agency_id, conn, ch_client, floor, scopes, ch_scopes)
    before = None
    if db_url is not None and rebuild_headline.is_rebuild(plan.reasons):
        before = rebuild_headline.read_before(db_url, agency_id)
    try:
        # ── Purge stale rows for this agency ─────────────────────────────
        # Scoped for the incremental tables, whole for the rest, skipped for
        # whatever this run is not going to rebuild and for _CH_AGG_TABLES. The
        # scope must match what each table's build below produces; see
        # _INCREMENTAL_AGG_TABLES and _NOOP_SKIPPABLE_AGG_TABLES for why the
        # two cannot diverge.
        with _step("purge: DELETE prior rows"), conn.cursor() as cur:
            for tbl in _AGG_TABLES_ORDERED:
                scope = scopes[tbl]
                if tbl in _CH_AGG_TABLES or _nothing_to_rebuild(tbl, scope):
                    continue
                if scope is None or tbl not in _INCREMENTAL_AGG_TABLES:
                    cur.execute(f"DELETE FROM {tbl} WHERE agency_id = %s", (agency_id,))
                elif scope:
                    cur.execute(
                        f"DELETE FROM {tbl} WHERE agency_id = %s AND date = ANY(%s)",
                        (agency_id, scope),
                    )

        # ── Materialise the stop visits ──────────────────────────────────
        # Every column, NULL-service rows included, for only the dates being rebuilt.
        # _VISITS_TABLES are the only readers, so an agency they are not built
        # for gets the empty table without the scan.
        builds_visit_tables = has_static and ingest_strategy in RT_INGEST_STRATEGIES
        visits_scope = _visits_scope([scopes[name] for name in _VISITS_TABLES])
        scans_visits = builds_visit_tables and visits_scope != []
        join, refit = _refile(agency_id, ch_client, plan.join, {**scopes, **ch_scopes})
        visit_reads = []
        for read in _reads(agency_id, ch_client, join, refit, visits_scope) if scans_visits else []:
            stems = ch_aggregates.version_names(
                ch_client, agency_id, read.where, read.params, join, read.stamp, read.between
            )
            visit_reads.append(
                (
                    build_stop_visits_ch_sql(extra_where=read.where, join_schedule=True, stamp=read.stamp),
                    {"agency_id": agency_id, **read.params, **join.params(stems, read.between)},
                )
            )
        with conn.cursor() as cur:
            _load_temp_table(
                cur,
                ch_client,
                table="_analyze_visits",
                columns=VISITS_COLUMNS,
                reads=visit_reads,
                # An empty rebuild list selects no rows at all, so the scan is
                # skipped rather than asked to prove it — the run where nothing
                # changed is the common one.
                load=scans_visits,
                label="visits",
            )

        # ── agg_feed_health (per-day data-quality signal and rebuild ledger) ──
        # Per-day raw observation count (raw_samples: rows carrying a
        # dep_delay), how many of those were implausible (frozen/stale
        # TripUpdate spikes, |dep_delay| > MAX_PLAUSIBLE_DELAY_SEC — the same
        # rows the dedup clamp drops), and every row of the date (total_rows).
        # Persisted (not just logged) so the app can surface a feed-health
        # banner, and read back by _dates_needing_rebuild as the ledger that
        # decides which dates the next run rebuilds — which is why total_rows
        # exists: it lets the ledger see delay-less rows too. A date whose rows
        # all lack a dep_delay therefore has a row here with raw_samples = 0;
        # every reader that divides by raw_samples treats zero as "nothing
        # measurable" (see pipeline/health.py, api/agency_diagnostics.py).
        # archive_rows and live_rows split total_rows by ingest source, for the
        # definition stamp's per-day source
        # (pipeline.reports.definition.stamp_build); _dates_needing_rebuild
        # reads live_rows to see a day whose rows changed source.
        # Agency-wide — does NOT require static data, so it runs outside the
        # has_static block. Pure aggregation (no static-table JOIN), so it
        # queries ClickHouse directly and bulk-loads the small per-day result
        # into Postgres. Each reading counts on its own capture's service date
        # (pipeline.service_day), never a bare toDate(), unlike the stop-event
        # aggregates, which file a stop event under its trip's day; the rebuild
        # ledger reads these counts keyed by capture (_dates_needing_rebuild).
        where, params = _date_filter(scopes["agg_feed_health"], agency_id, filed=False)
        _ch_build_and_insert(
            "agg_feed_health",
            "(agency_id, date, raw_samples, clamp_count, total_rows, archive_rows, live_rows)",
            agency_id,
            ch_client,
            agg_sql.feed_health_ch_sql(where),
            {**params, "max_delay": p["max_delay"]},
            conn,
            scopes["agg_feed_health"],
        )
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COALESCE(SUM(clamp_count), 0) FROM agg_feed_health WHERE agency_id = %(agency_id)s",
                p,
            )
            clamped = cur.fetchone()[0]
            if clamped:
                logger.info(
                    f"  delay clamp: excluded {clamped} implausible observation(s) (|delay| > {p['max_delay']}s)"
                )

        # The dedup load keeps rows with no route_code. Each route-keyed builder
        # below filters `route_code IS NOT NULL` in its own query instead: a NULL
        # key would otherwise abort the whole-agency transaction.
        if has_static:
            # ── agg_route_headway (scheduled-headway classification) ─────
            # Supports classifying routes by scheduled frequency for later
            # filtering. Derived purely from the static GTFS schedule
            # (static_stop_times/static_trips/
            # static_routes), independent of any RT history -- unlike
            # agg_route_headway_daily below, this needs no ingest_strategy
            # gate; every agency with a static feed loaded (has_static) gets
            # a row for every route_code its schedule resolves to.
            _build_and_insert(
                agg_sql.route_headway_sql(),
                "agg_route_headway",
                [
                    "agency_id",
                    "route_code",
                    "scheduled_headway_median_sec",
                    "scheduled_samples",
                    "is_high_frequency",
                ],
                p,
                conn,
                scopes["agg_route_headway"],
            )

        # ── agg_service_delivered_daily (per-day, per-route non-executed trip count) ──
        # Powers pipeline.reports.service_delivered's executed/planned ratio,
        # for an agency and for each of its routes, without a live per-request
        # ClickHouse scan over `updates`. Independent of has_static above (a
        # static schedule loaded only matters to the READ side's planned_trips
        # count) -- pure aggregation queried directly against ClickHouse, same
        # shape as agg_feed_health.
        #
        # Only feeds confirmed to send schedule_relationship_trip/_stop
        # populate this table (today: the static_join ingest strategy;
        # aomori_regex always leaves both columns NULL) -- an agency on any
        # other ingest_strategy is skipped entirely (zero rows here), which the
        # read path tells apart by agencies.ingest_strategy, checked first.
        # For a feed that can carry the status, row presence is the read
        # path's evidence that the feed reports cancellations at all: no row
        # in its look-back reads "not available", never a 100% that measured
        # nothing.
        # Materialization here is gated on ingest_strategy alone, not on the
        # per-agency probe verdicts in rt_field_coverage_probes (see
        # pipeline.strategies.static_join.rt_field_coverage_gap)
        # -- sharing an ingest strategy does not by itself prove a given agency's
        # feed actually populates these fields. Today this is safe because every
        # reader of this table (pipeline.reports.service_delivered) re-applies
        # that confirmed-agency gate before returning data; any new
        # direct reader of agg_service_delivered_daily must do the same or it
        # will treat an unconfirmed agency's rows as trustworthy.
        if ingest_strategy in RT_INGEST_STRATEGIES:
            where, params = _date_filter(scopes["agg_service_delivered_daily"], agency_id)
            _ch_build_and_insert(
                "agg_service_delivered_daily",
                "(agency_id, date, route_code, non_executed_trips)",
                agency_id,
                ch_client,
                agg_sql.service_delivered_ch_sql(where),
                params,
                conn,
                scopes["agg_service_delivered_daily"],
            )
        else:
            logger.info("  agg_service_delivered_daily: 0 rows (ingest_strategy != static_join)")

        # ── agg_schedule_revision_daily (per-day dominant static_version_id) ──
        # Powers pipeline.reports.schedule_revision's boundary-date detection
        # so a metric change coinciding with a timetable revision isn't
        # misread as a service-quality change. Independent of ingest_strategy
        # (unlike agg_service_delivered_daily) -- any agency whose strategy
        # joins static data at all (today: static_join) can populate this;
        # an agency that never does (aomori_regex) or a day ingested before
        # rows carried a version simply has every row's static_version_id NULL, which
        # the inner GROUP BY collapses to its own NULL-keyed group -- the
        # outer HAVING drops that group's day entirely rather than inserting
        # a NULL-version row, since a NULL isn't a "version" a boundary can
        # be drawn against.
        where, params = _date_filter(scopes["agg_schedule_revision_daily"], agency_id)
        _ch_build_and_insert(
            "agg_schedule_revision_daily",
            "(agency_id, date, static_version_id)",
            agency_id,
            ch_client,
            agg_sql.schedule_revision_ch_sql(where, Stamp.IN_FORCE if join.force else Stamp.INGESTED),
            {**params, **join.params(between=_span(scopes["agg_schedule_revision_daily"]))},
            conn,
            scopes["agg_schedule_revision_daily"],
        )

        # ── agg_route_daily_dwell_run (per-day dwell/running-time distribution) ──
        # Requires BOTH a static schedule (arrival_time/departure_time come
        # from static_stop_times, which `has_static` alone confirms rows
        # exist for) AND an ingest strategy confirmed to send `arr_delay`
        # (today: static_join; the `ingest_strategy` read before the
        # transaction) -- either missing means zero rows here, same
        # "row presence is not the availability signal, ingest_strategy is"
        # convention as agg_service_delivered_daily. Same read-side-only caveat
        # applies: sharing ingest_strategy doesn't imply confirmed field
        # coverage, so pipeline.reports.dwell_run's reader additionally
        # requires a live rt_field_coverage_probes verdict before trusting
        # these rows.
        if builds_visit_tables:
            _insert_visits_table(
                agg_sql.dwell_run_sql,
                "agg_route_daily_dwell_run",
                [
                    "agency_id",
                    "date",
                    "route_code",
                    "service_type",
                    "dwell_samples",
                    "dwell_sum_sec",
                    "hist_dwell",
                    "run_samples",
                    "run_sum_sec",
                    "hist_run",
                ],
                p,
                conn,
                scopes["agg_route_daily_dwell_run"],
            )
        else:
            logger.info("  agg_route_daily_dwell_run: 0 rows (needs static schedule + ingest_strategy=static_join)")

        # ── agg_route_segment_runtime (running time per timetable segment) ──
        # Built for every agency with a static schedule and an ingest strategy
        # in RT_INGEST_STRATEGIES; its reader (pipeline.reports.segment_runtime)
        # also requires the agency's live rt_field_coverage_probes verdict.
        if builds_visit_tables:
            _insert_visits_table(
                agg_sql.segment_runtime_sql,
                "agg_route_segment_runtime",
                [
                    "agency_id",
                    "date",
                    "route_code",
                    "from_stop_id",
                    "to_stop_id",
                    "time_band",
                    "to_stop_sequence",
                    "run_sec",
                    "scheduled_samples",
                    "scheduled_sum_sec",
                    "hold_eligible",
                    "holds",
                    "terminal_arrivals",
                    "terminal_early",
                ],
                p,
                conn,
                scopes["agg_route_segment_runtime"],
            )
        else:
            logger.info("  agg_route_segment_runtime: 0 rows (needs static schedule + ingest_strategy=static_join)")

        # ── agg_route_headway_daily (per-day reconstructed ACTUAL headway) ──
        # Supports a later excess-wait-time computation (actual vs. scheduled
        # headway). Pooled at the physical stop level, from ClickHouse
        # `updates.stop_id` (see pipeline/headways.py's module docstring for
        # why the physical stop is the correct grouping for pooling across
        # trips), so -- like agg_service_delivered_daily above -- only an
        # ingest strategy that CAN populate stop_id (today: static_join;
        # aomori_regex always leaves it NULL) gets any rows here. Skipped
        # entirely (zero rows) for any other ingest_strategy, same "row
        # presence is not the availability signal, ingest_strategy is"
        # convention as agg_service_delivered_daily. Same read-side-only
        # caveat applies: sharing ingest_strategy doesn't imply confirmed
        # field coverage, so pipeline.reports.headway_quality's reader
        # additionally requires a live rt_field_coverage_probes verdict
        # before trusting these rows.
        headway_scope = scopes["agg_route_headway_daily"]
        if _nothing_to_rebuild("agg_route_headway_daily", headway_scope):
            # The heaviest of the incremental ClickHouse scans, so the run where
            # nothing changed is exactly the one worth not paying for.
            logger.info("  agg_route_headway_daily: unchanged, not rebuilt")
        elif ingest_strategy in RT_INGEST_STRATEGIES:
            # Cardinality is bounded by routes × stops × days, not by raw
            # observation count, so the scan is fetched as one block
            # (ch_client.query(), not the streaming reader _analyze_visits needs).
            headway_events: list = []
            for read in _reads(agency_id, ch_client, join, refit, headway_scope):
                result = _ch_query(
                    "agg_route_headway_daily: ClickHouse scan",
                    ch_client,
                    agg_sql.route_headway_daily_ch_sql(f" AND ({read.where})", read.stamp),
                    {
                        "agency_id": agency_id,
                        **read.params,
                        **join.params(between=read.between),
                    },
                )
                # Each row is one (route, stop, service date), which no read splits.
                headway_events.extend(result.result_rows)
            # Timed apart from the ClickHouse scan above: this is the one
            # aggregate whose build is partly Python, so moving it would mean
            # expressing reconstruct_headways in SQL, not just relocating a
            # GROUP BY. Knowing how much of its cost is here decides that.
            with _step("agg_route_headway_daily: reconstruct in Python"):
                pooled = pool_daily_gaps(headway_events)
            # Each (route, date) is judged by the scheduled headways of its
            # dominant timetable (the one most of its events were filed
            # under), kept per archived timetable by pipeline.static_headways:
            # its long gaps against that median, its high-frequency test and
            # scheduled wait by the same timetable. A timetable with no kept
            # headways measures long gaps against the loaded one's median but
            # judges nothing else (headways.schedules).
            with _step("agg_route_headway_daily: reconstruct in Python"):
                dominant = dominant_contents(headway_events, join.content_of())
            kept = static_headways.route_headways(conn, agency_id, {*dominant.values(), join.current})
            kept_contents = {content for content, _route in kept}
            not_kept = sum(1 for content in dominant.values() if content not in kept_contents)
            if not_kept:
                logger.info(
                    f"  agg_route_headway_daily: {not_kept} route-day(s) not judged, their own timetable keeping "
                    "no scheduled headways; their long gaps are measured against the loaded timetable's medians"
                )

            # Same label as the pooling above — `_step` accumulates, so the
            # summary reports one figure for this aggregate's Python build.
            with _step("agg_route_headway_daily: reconstruct in Python"):
                headway_rows = daily_headway_rows(
                    agency_id, pooled, thresholds(dominant, kept, join.current), schedules(dominant, kept)
                )
            _insert_agg(
                "agg_route_headway_daily",
                [
                    "agency_id",
                    "route_code",
                    "date",
                    "actual_headway_median_sec",
                    "actual_samples",
                    "actual_headway_sum_sec",
                    "actual_headway_sumsq_sec2",
                    "long_gap_count",
                    "scheduled_headway_median_sec",
                    "is_high_frequency",
                    "scheduled_headway_sum_sec",
                    "scheduled_headway_sumsq_sec2",
                    "bunched_count",
                    "bunching_judged",
                ],
                headway_rows,
                conn,
            )
            logger.info(f"  agg_route_headway_daily: {len(headway_rows)} rows")
        else:
            logger.info("  agg_route_headway_daily: 0 rows (ingest_strategy != static_join)")
        # ── agg_static_version_summary (per-static-version planned trip count / vehicle-km) ──
        # UPSERTed only for the CURRENTLY loaded static_version_id. This table
        # is deliberately exempt from the wipe-and-rewrite
        # loop every other agg_* table follows: a past version's row must
        # survive `static_loader.load_static()` overwriting the raw
        # static_trips/static_shapes rows on its next reload, or a
        # schedule-revision boundary could never be explained by a real
        # before/after change in planned trips/vehicle-km.
        #
        # trip_count is a plain COUNT of static_trips rows (mirrors
        # trips.txt) — deliberately NOT scaled by the calendar's service
        # days (unlike pipeline.reports.service_delivered's date-range
        # planned_trips): this table describes the schedule DEFINITION
        # itself, comparable across versions independent of any date range.
        # vehicle_km sums each trip's shape length (via PostGIS geography,
        # so units are correct on a sphere, not planar degrees); the length is
        # computed once per shape and joined to every trip that runs it, since
        # a schedule has far more trips than shapes. A trip whose shape_id
        # doesn't resolve in static_shapes is excluded from the SUM
        # (undercounts rather than aborting), and the whole figure is NULL
        # (not 0) when this agency has no shapes loaded for any trip at all:
        # NULL reads as "not computable", never as zero planned distance.
        if has_static:
            with conn.cursor() as cur:
                cur.execute(
                    agg_sql.STATIC_VERSION_SUMMARY_SQL,
                    p,
                )
                version_row = cur.fetchone()
            static_version_id, trip_count, trips_with_shape, vehicle_km = version_row or (None, 0, 0, None)
            # No backfill: a trip row inserted before migration 0036 and not
            # reloaded since (load_static stamps every row it writes) has a
            # NULL static_version_id, and MAX(...) over an all-NULL column is
            # NULL — there is no version key to upsert a row under, so this
            # agency simply gets no row here yet, same "not available until a
            # real value exists" convention as every other nullable
            # static_version_id column.
            if static_version_id is not None:
                with _step("agg_static_version_summary: upsert"), conn.cursor() as cur:
                    cur.execute(
                        agg_sql.STATIC_VERSION_SUMMARY_UPSERT_SQL,
                        (agency_id, static_version_id, trip_count, vehicle_km),
                    )
                logger.info(
                    f"  agg_static_version_summary: version={static_version_id} trip_count={trip_count} "
                    f"vehicle_km={vehicle_km} ({trips_with_shape}/{trip_count} trips shaped)"
                )
            else:
                logger.info("  agg_static_version_summary: 0 rows (static_version_id not populated)")
        else:
            logger.info("  agg_static_version_summary: 0 rows (no static schedule loaded)")

        # ── agg_stop_supply_days / agg_stop_supply_hourly ──
        # From the archive alone, whatever is loaded now or ingested: every
        # version in force keeps its rows, and a version new since the last run
        # is added on a run that otherwise leaves the tables standing.
        with _step(f"{stop_supply.TABLE}: build"):
            supply_full = scopes[stop_supply.TABLE] is None or scopes[stop_supply.DAYS_TABLE] is None
            supply_rewritten = stop_supply.rebuild(conn, ch_client, agency_id, full=supply_full)

        # ── ClickHouse-computed aggregates (pipeline/ch_aggregates.py) ──
        # After every Postgres builder but the scorecard, which reads their
        # copy, so one that fails above leaves ClickHouse untouched too.
        _rebuild_ch_aggregates(agency_id, conn, ch_client, ch_scopes, join, refit)

        # ── feed_quality_monthly (per-month feed-quality scorecard) ──
        # After the ClickHouse tables, whose agg_route_daily and
        # agg_route_daily_dist copies it reads, and agg_feed_health above.
        with _step(f"{feed_quality.TABLE}: build"):
            quality_rewritten = feed_quality.rebuild(
                agency_id, ingest_strategy, quality_scope, feed_quality.last_closed_day(), conn, ch_client, floor
            )

        # ── agg_meta: record of this build ───────────────────────────────
        # Upserted (not in the DELETE/rebuild loop) — one row per agency.
        # `analyzed_at` is `clock_timestamp()`, not `now()`: completion time,
        # not transaction start — the board compares it to the civil day, and
        # this transaction can span hours, long enough for a finished run to
        # be stamped with the previous day and read as stale.
        # `analyzed_at`/`max_updates_captured_at` are audit only: the freshness
        # gate derives staleness from the aggs themselves, so they answer just
        # "when was this agency last analyzed". The table states ARE
        # load-bearing — the next run compares them to decide each table's
        # scope (see _plan) — and they commit with the aggregates they describe,
        # so a rolled-back run leaves the previous ones standing.
        # `static_fingerprint` is cleared: it held the retired agency-wide
        # value, which seeds an agency's table states only on its first run
        # under them (see _stored_fingerprints).
        with _step("agg_meta: max_captured_at"):
            max_cap = ch_max_captured_at(ch_client, agency_id)
        with _step("agg_meta: upsert"), conn.cursor() as cur:
            # ch_scopes is what the ClickHouse tables actually rebuilt, which
            # can be more than the plan's scope when their two stores disagree.
            rewritten = {name for name, scope in {**scopes, **ch_scopes}.items() if scope != []}
            # Its months are built as their windows grow, not only for a changed date.
            if quality_rewritten:
                rewritten.add(feed_quality.TABLE)
            else:
                rewritten.discard(feed_quality.TABLE)
            if supply_rewritten:
                rewritten |= {stop_supply.DAYS_TABLE, stop_supply.TABLE}
            _record_fingerprints(conn, agency_id, plan.current, rewritten)
            _record_in_force(conn, agency_id, join)
            cur.execute(
                "INSERT INTO agg_meta (agency_id, analyzed_at, max_updates_captured_at, static_fingerprint) "
                "VALUES (%s, clock_timestamp(), %s, %s) "
                "ON CONFLICT (agency_id) DO UPDATE SET "
                "analyzed_at = EXCLUDED.analyzed_at, "
                "max_updates_captured_at = EXCLUDED.max_updates_captured_at, "
                "static_fingerprint = EXCLUDED.static_fingerprint",
                (agency_id, max_cap, None),
            )

        conn.commit()
        _log_step_summary(agency_id, (time.perf_counter() - wall_t0) * 1000)
        logger.info("Analysis complete.")
    except Exception:
        conn.rollback()
        # The analyze-all caller logs the traceback and moves to the next
        # agency, whose own run clears the registry; a single-agency run just
        # propagates. Either way the partial timing is lost unless it is
        # logged here, and a run that dies in a slow step is exactly when
        # knowing which step that was matters most.
        _log_step_summary(agency_id, (time.perf_counter() - wall_t0) * 1000)
        raise
    return None if before is None else rebuild_headline.read_after(before)

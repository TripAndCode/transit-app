"""Map-tab endpoints.

Four resources back the Map tab:

- ``GET /delays/live``: each current trip's latest reported stop and delay.
- ``GET /today/service-hours``: the first departure and last arrival the
  loaded timetable plans for the service day in progress.
- ``GET /route-shape``: ordered stop sequence for one route plus, when
  the agency has loaded GTFS ``shapes.txt``, a real road-shape
  ``geometry`` field. Falls back to ``geometry: null`` so the frontend
  can draw a stop-coordinate polyline as a graceful degrade.
- ``GET /delays/heatmap``: per-stop average delay GeoJSON, scoped by
  the user's range / DOW / time-band filter. Stops are grouped by the
  ``stop_clusters`` table (``stop_name`` plus actual spatial proximity,
  precomputed at static-load time by :mod:`pipeline.stop_clusters`) so
  inbound/outbound platforms of the same logical stop merge into one circle.

The heatmap and route-shape endpoints honor :class:`~api.range.RangeCtx`
so the displayed colors match what compute_ranking et al. show under
the same filter.
"""

import asyncio
import logging
import os
import pathlib
import re
import subprocess
import time
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date as CalendarDate
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg
from clickhouse_connect.driver.asyncclient import AsyncClient
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from api.clickhouse import max_captured_at, table_holding
from api.deps import get_agency, get_agency_range_ctx, get_ch, get_conn, get_locale
from api.middleware.ratelimit import DEFAULT_LIMIT, limiter, user_key
from api.range import (
    MAX_RANGE_DAYS,
    RangeCtx,
    TimeBand,
    build_agg_stop_filter,
    clamp_range_ctx,
    ctx_payload,
    current_service_date,
    jst_today,
    parse_iso_date,
    time_band_clause_ch_for,
)
from api.scope_applied import ALL_SIX, scope_applied
from api.security import csrf_guard
from api.triage import COHORT_LOW_CONFIDENCE_SAMPLES, LOW_CONFIDENCE_SAMPLES, classify_route
from pipeline import retained_reads
from pipeline.cache import async_lru_cache
from pipeline.clickhouse import LIVE_TABLE, UPDATES_TABLE, checked_table
from pipeline.day_types import DayTypes, load_day_types
from pipeline.db import (
    build_dedup_ch_sql,
    departure_ch,
    latest_departure_ch,
    observation_filter_ch,
    stop_event_filter_ch,
)
from pipeline.histogram import N_BUCKETS, percentile_from_hist
from pipeline.live_filing import Filing, filing
from pipeline.recorded_floor import retention_floor_async
from pipeline.reports.map import compute_route_shape, route_exists
from pipeline.reports.timeline import ALLOWED_STEP_MINUTES, compute_delay_timeline, playback_day_for
from pipeline.retained_reads import RangeNotRetained
from pipeline.service_day import (
    clock_to_sec,
    filed_between_ch,
    service_date_of,
    service_day_offset,
    service_day_start_utc,
)
from pipeline.service_hours import load_service_hours
from pipeline.static_archive import Stamp, observation_rows

_log = logging.getLogger(__name__)

_JST = ZoneInfo("Asia/Tokyo")

router = APIRouter(prefix="/api/{agency_id}", tags=["map"])

_ROUTE_SHAPE_SCOPE = scope_applied(*ALL_SIX)
# Route trips draws one day it chooses itself, for the scope's one selected
# route; of the rest, only the band applies.
_ROUTE_TRIPS_SCOPE = scope_applied("time_band", "routes")


def _ingest_live_agency(agency_id: int) -> int:
    """Fetch one agency's current GTFS-RT data and write it to `updates_live`.

    This runs in a worker thread because both the feed fetch and the pipeline
    clients are synchronous. The Postgres advisory lock prevents a manual
    refresh from racing the scheduled ingest/analyze job. Local development
    prefers the Oracle collector's newest loose protobuf; environments without
    the local-dev SSH transport fall back to the agency's live feed URL.
    Either pull waits until the agency is known to have the timetable its
    ingest strategy needs.
    """
    import psycopg2

    from pipeline.clickhouse import get_client
    from pipeline.ingest import ingest_live, ingest_live_payload, require_timetable
    from pipeline.locks import try_lock_ingest_analyze

    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        raise RuntimeError("DATABASE_URL is not configured")

    conn = None
    ch_client = None
    try:
        conn = psycopg2.connect(db_url)
        if not try_lock_ingest_analyze(conn):
            raise HTTPException(status_code=409, detail="A data refresh is already in progress")
        require_timetable(agency_id, conn)
        ch_client = get_client()
        oracle_host = os.environ.get("ORACLE_HOST")
        oracle_user = os.environ.get("ORACLE_USER", "opc")
        oracle_key = os.environ.get("ORACLE_SSH_KEY_PATH")
        collector_data_dir = os.environ.get("COLLECTOR_DATA_DIR")
        if oracle_host and oracle_key and collector_data_dir and pathlib.Path(oracle_key).is_file():
            remote_dir = f"{collector_data_dir.rstrip('/')}/{agency_id}/rt"
            find_cmd = f"find {remote_dir!r} -type f -name 'TripUpdate_*.pb' -printf '%T@ %p\\n' | sort -nr | head -1"
            ssh_opts = [
                "-4",
                "-o",
                "BatchMode=yes",
                "-o",
                "ConnectTimeout=5",
                "-o",
                "StrictHostKeyChecking=no",
                "-i",
                oracle_key,
            ]
            latest_record = subprocess.run(
                ["ssh", *ssh_opts, f"{oracle_user}@{oracle_host}", find_cmd],
                check=True,
                capture_output=True,
                text=True,
                timeout=15,
            ).stdout.strip()
            try:
                mtime_text, latest = latest_record.split(" ", 1)
                captured_at = datetime.fromtimestamp(float(mtime_text), timezone.utc)
            except (ValueError, TypeError, OverflowError) as exc:
                raise RuntimeError("Oracle collector returned an invalid live-file timestamp") from exc
            match = re.fullmatch(r".*/(\d{8})/(TripUpdate_\d{6}\.pb)", latest)
            if not match:
                raise RuntimeError(f"Oracle collector has no usable live file for agency {agency_id}")
            raw = subprocess.run(
                ["ssh", *ssh_opts, f"{oracle_user}@{oracle_host}", "cat", "--", latest],
                check=True,
                capture_output=True,
                timeout=15,
            ).stdout
            # The collector's own push names this poll `oracle/<day>/<file>` from
            # the same on-disk path, so ingest_live_payload's check-then-insert
            # over the last 10 minutes of captured_at absorbs a sequential
            # second arrival of the same file_name. If this SSH pull and the
            # collector's own push overlap in flight, both can still insert;
            # analyze's argMax dedup on captured_at absorbs that duplicate.
            return ingest_live_payload(
                agency_id,
                raw,
                captured_at.isoformat(),
                f"oracle/{match.group(1)}/{match.group(2)}",
                conn,
                ch_client,
            )
        return ingest_live(agency_id, conn, ch_client)
    finally:
        if conn is not None:
            conn.close()
        if ch_client is not None:
            ch_client.close()


def _as_utc(dt: datetime | None) -> datetime | None:
    """Attach UTC tzinfo to a ClickHouse-returned naive datetime.

    ClickHouse's `updates.captured_at` is `DateTime64(0, 'UTC')`, but
    clickhouse-connect returns naive `datetime` objects for it (unlike
    asyncpg, which always returned a tz-aware value for the old
    `timestamptz` column). Every value that flows into a JSON response must
    be normalized here so `.isoformat()` keeps emitting the `+00:00`
    suffix — dropping it would silently change the wire format (and risks
    JS `new Date(...)` on the frontend misreading the string as local time).
    """
    if dt is None or dt.tzinfo is not None:
        return dt
    return dt.replace(tzinfo=timezone.utc)


def _round_half_up_int(x: float) -> int:
    """Round to the nearest int, half away from zero — matches Postgres's
    ``ROUND(x::numeric, 0)``, not Python's banker's-rounding ``round()``
    (see the repo's existing ``pipeline/reports/rankings.py::_avg_min`` for
    the same care applied to a different call site)."""
    return int(Decimal(str(x)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


async def _latest_route_observation(
    conn: asyncpg.Connection, ch: AsyncClient, agency_id: int, route_code: str
) -> datetime | None:
    """Existence precheck + 30-day-bounded latest-observation probe.

    Shared by ``route_trips`` and ``route_stop_profile``, which both need
    "does this route exist, and if so what's its most recent observation
    within the last 30 days" before doing any further work. Returns None if
    the route has never been analyzed (see :func:`route_exists`) or has no
    ClickHouse observations within 30 days of the agency's own latest
    activity (anchored to the agency's own data, not wall-clock "now", so
    it's meaningful against replayed/old data too — a route with zero
    observations in that window still correctly resolves to None, even if
    it was active further in the past).

    Probes `updates_live` first, so a route running today answers from
    today, then `updates`, so one that is not answers from its latest
    closed day.

    The Postgres precheck comes first because the date bound alone does not
    make a miss cheap: route_code sits behind captured_at in the ClickHouse
    sort key, so proving a route has no rows in the window still reads the
    agency's whole window.

    Each table is asked first of its polls as stored, which the sort key
    answers at once when the route has one. Only on a miss is it asked of
    the filed polls (`pipeline.live_filing`), so a route whose polls carry
    none of their own is found where filing names it; deciding how to file
    the window scans all of it, as the miss already did. Filing gives a
    route only to a poll with none, so a poll that has the route as stored
    has it filed too. A later poll only filing gives the route can then be
    passed over for an earlier one stored with it, which moves the day read,
    never what it shows: the trips and the stop profile file their own rows.
    """
    if not await route_exists(conn, agency_id, route_code):
        return None
    # The window is anchored on the agency's own data, not named by the
    # request, so a stalled agency's would reach before its retention floor:
    # it starts no earlier than the floor's second day, whose captures, with
    # the day either side they can file under, are all retained.
    floor = await retention_floor_async(conn, agency_id)
    for table in (LIVE_TABLE, UPDATES_TABLE):
        agency_latest = await max_captured_at(ch, agency_id, table=table)
        if agency_latest is None:
            continue
        bound = agency_latest - timedelta(days=30)
        if floor is not None:
            bound = max(bound, service_day_start_utc(floor + timedelta(days=1)))
            if bound > agency_latest:
                continue
        params = {"agency_id": agency_id, "route": route_code, "bound": bound}
        result = await ch.query(_latest_route_observation_sql(table, Stamp.INGESTED), parameters=params)
        if not result.result_rows:
            try:
                filed = await _live_filing(conn, ch, agency_id, bound, agency_latest, table=table)
            except RangeNotRetained:
                # A prune raised the floor after it was read above: the
                # window the request never named now reaches below it.
                continue
            if filed.stamp.refiles:
                result = await ch.query(
                    _latest_route_observation_sql(table, filed.stamp), parameters={**params, **filed.params}
                )
        if result.result_rows:
            return _as_utc(result.result_rows[0][0])
    return None


def _latest_route_observation_sql(table: str, stamp: Stamp) -> str:
    """The latest capture of the route bound as `route` since `bound` in
    *table*, each poll filed under *stamp*. Refitting can give a poll with no
    route this one, so a read that refiles (Stamp.refiles) also reads those and tests the route on
    the filed poll."""
    if not stamp.refiles:
        return (
            f"SELECT captured_at FROM {checked_table(table)} "
            "WHERE agency_id = {agency_id:UInt16} AND route_code = {route:String} "
            "  AND captured_at >= {bound:DateTime64} "
            "ORDER BY captured_at DESC LIMIT 1"
        )
    raw = (
        "u.agency_id = {agency_id:UInt16} AND (u.route_code = {route:String} OR u.route_code IS NULL) "
        "AND u.captured_at >= {bound:DateTime64}"
    )
    rows = observation_rows(raw, stamp, table, "u.route_code = {route:String}", live_form=True)
    return f"SELECT u.captured_at {rows} ORDER BY u.captured_at DESC LIMIT 1"


# A poll can report several future stops for one trip. The lowest sequence in
# the newest poll is the nearest reported stop and wins the final tie. A
# builder (like `build_route_trips_sql` below) so its shape, including the
# plausibility clamp, is unit-testable without ClickHouse. Clamped the same way
# `pipeline.db.build_dedup_ch_sql` clamps every averaged surface
# (`pipeline.db.observation_filter_ch`) even though this endpoint reports a
# single current value, not an average: a frozen feed can report the same
# implausible reading either way -- map and aggregates must agree on
# plausibility. Each poll is filed under *stamp* (`pipeline.live_filing`), so
# the service day's schedule is the timetable in force on it, not whichever
# was loaded when the poll arrived.
def live_delays_sql(stamp: Stamp) -> str:
    window = "u.captured_at >= {latest_ts:DateTime64} - INTERVAL 5 MINUTE"
    return f"""
    SELECT trip_id, winner.1 AS route_code, winner.2 AS service_type,
        winner.3 AS scheduled_time, winner.4 AS dep_delay,
        winner.5 AS stop_id, winner.6 AS stop_sequence, captured_at
    FROM (
        SELECT u.trip_id AS trip_id,
            argMax(
                tuple(
                    u.route_code, u.service_type, u.scheduled_time,
                    u.dep_delay, u.stop_id, u.stop_sequence
                ),
                (u.captured_at, u.file_name, -toInt32(u.stop_sequence))
            ) AS winner,
            max(u.captured_at) AS captured_at
        {observation_rows(observation_filter_ch(window), stamp, LIVE_TABLE, live_form=True)}
        GROUP BY u.trip_id
    ) AS grouped
    ORDER BY trip_id
    LIMIT {{limit:UInt32}}
"""


async def _live_filing(
    conn: asyncpg.Connection,
    ch: AsyncClient,
    agency_id: int,
    since: datetime,
    latest: datetime,
    *,
    table: str = LIVE_TABLE,
) -> Filing:
    """How a read of *table*'s rows captured from *since* to *latest* files
    them. A row is filed under its capture's service date or the day either
    side (`pipeline.service_day.filed_date_ch`), so the read reaches those."""
    day = timedelta(days=1)
    first, last = service_date_of(since) - day, service_date_of(latest) + day
    return await filing(conn, ch, agency_id, first, last, table=table, since=since)


@router.get("/delays/live", response_model=None)
@limiter.limit(DEFAULT_LIMIT)
async def live_delays(
    request: Request,
    agency_id: int = Depends(get_agency),
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
    limit: int = Query(default=500, ge=1, le=500),
) -> dict[str, Any]:
    """Latest reported stop and delay for trips in the current feed window.

    At most ``limit`` trips, in trip_id order; ``truncated`` says the window
    held more. The order stays trip_id rather than worst-first because the
    page's counts and on-time rate are computed over exactly these rows, and
    a worst-first cut would skew them.
    """
    latest_ts = await max_captured_at(ch, agency_id, table=LIVE_TABLE)
    if latest_ts is None:
        return {"latest_captured_at": None, "rows": [], "truncated": False}

    filed = await _live_filing(conn, ch, agency_id, latest_ts - timedelta(minutes=5), latest_ts)
    rows_result = await ch.query(
        live_delays_sql(filed.stamp),
        parameters={"agency_id": agency_id, "latest_ts": latest_ts, "limit": limit + 1, **filed.params},
    )
    truncated = len(rows_result.result_rows) > limit
    out_rows = []
    for r in rows_result.result_rows[:limit]:
        row = dict(zip(rows_result.column_names, r, strict=True))
        row["captured_at"] = _as_utc(row["captured_at"])
        # scheduled_time arrives as whatever the ingest strategy stored
        # ("HH:MM" for aomori_regex, "HH:MM:SS" for static_join); the response
        # contract is "HH:MM:SS" for every agency.
        if row["scheduled_time"] is not None and len(row["scheduled_time"]) < 8:
            row["scheduled_time"] = f"{row['scheduled_time']}:00"
        out_rows.append(row)

    metadata_by_trip: dict[str, dict] = {}
    if out_rows:
        trip_ids = [row["trip_id"] for row in out_rows]
        stop_sequences = [row["stop_sequence"] for row in out_rows]
        rt_stop_ids = [row["stop_id"] for row in out_rows]
        # Stop/headsign enrichment is non-critical relative to the ClickHouse
        # trip/delay data above (same "one sub-check must not sink the whole
        # response" shape as the freshness probe elsewhere in this file) — a
        # Postgres hiccup degrades to missing stop metadata, not a 500.
        try:
            metadata_rows = await conn.fetch(
                """
                WITH live AS (
                    SELECT *
                    FROM unnest($2::text[], $3::integer[], $4::text[])
                        AS x(trip_id, stop_sequence, rt_stop_id)
                )
                SELECT live.trip_id,
                       COALESCE(rt_stop.stop_id, scheduled_stop.stop_id) AS stop_id,
                       COALESCE(rt_stop.stop_name, scheduled_stop.stop_name) AS stop_name,
                       COALESCE(rt_stop.stop_lat, scheduled_stop.stop_lat) AS stop_lat,
                       COALESCE(rt_stop.stop_lon, scheduled_stop.stop_lon) AS stop_lon,
                       st.trip_headsign,
                       st.direction_id
                FROM live
                LEFT JOIN static_stop_times sst
                  ON sst.agency_id = $1
                 AND sst.trip_id = live.trip_id
                 AND sst.stop_sequence = live.stop_sequence
                LEFT JOIN static_stops rt_stop
                  ON rt_stop.agency_id = $1
                 AND rt_stop.stop_id = NULLIF(live.rt_stop_id, '')
                LEFT JOIN static_stops scheduled_stop
                  ON scheduled_stop.agency_id = $1
                 AND scheduled_stop.stop_id = sst.stop_id
                LEFT JOIN static_trips st
                  ON st.agency_id = $1 AND st.trip_id = live.trip_id
                """,
                agency_id,
                trip_ids,
                stop_sequences,
                rt_stop_ids,
            )
            metadata_by_trip = {row["trip_id"]: dict(row) for row in metadata_rows}
        except Exception:
            _log.warning(
                "Postgres stop-metadata enrichment failed for agency %s — degrading to missing stop info",
                agency_id,
                exc_info=True,
            )

    for row in out_rows:
        metadata = metadata_by_trip.get(row["trip_id"], {})
        row["stop_id"] = metadata.get("stop_id") or row["stop_id"]
        row["stop_name"] = metadata.get("stop_name")
        row["stop_lat"] = metadata.get("stop_lat")
        row["stop_lon"] = metadata.get("stop_lon")
        row["headsign"] = metadata.get("trip_headsign")
        row["direction_id"] = metadata.get("direction_id")
    return {
        "latest_captured_at": latest_ts.isoformat(),
        "rows": out_rows,
        "truncated": truncated,
    }


# Monotonic time of each agency's last successful manual poll, per process.
# A poll inside the cooldown answers from the data that poll already wrote.
_LAST_LIVE_POLL: dict[int, float] = {}
LIVE_POLL_COOLDOWN_S = 30.0


@router.post("/delays/refresh", response_model=None)
@limiter.limit("5/minute", key_func=user_key)
async def refresh_live_delays(
    request: Request,
    agency_id: int = Depends(get_agency),
) -> dict[str, Any]:
    """Fetch the agency's current GTFS-RT feed and persist it before reading.

    Open to every visitor. Three things bound how often it reaches the
    collector: a per-caller rate limit (per address, or per account when
    signed in); a per-agency cooldown, inside which a poll returns
    ``{"status": "recent"}`` without fetching, because the feed cannot have
    moved far since the last successful one; and the ingest advisory lock,
    which refuses (409) a poll that would overlap another refresh or the
    scheduled ingest. Only a successful poll starts the cooldown, so a
    refused or failed one can be retried at once.
    """
    from pipeline.ingest import StaticTimetableMissing

    csrf_guard(request)
    last = _LAST_LIVE_POLL.get(agency_id)
    if last is not None and time.monotonic() - last < LIVE_POLL_COOLDOWN_S:
        return {"status": "recent", "inserted": 0}
    try:
        inserted = await asyncio.to_thread(_ingest_live_agency, agency_id)
    except HTTPException:
        raise
    except StaticTimetableMissing as exc:
        _log.warning("manual live refresh refused: %s", exc)
        raise HTTPException(status_code=503, detail="This agency's timetable is not loaded yet") from exc
    except Exception as exc:
        _log.exception("manual live refresh failed for agency %s", agency_id)
        raise HTTPException(status_code=502, detail="Live feed refresh failed") from exc
    _LAST_LIVE_POLL[agency_id] = time.monotonic()
    return {"status": "updated", "inserted": inserted}


@router.get("/delays/live-progress", response_model=None)
@limiter.limit(DEFAULT_LIMIT)
async def live_trip_progress(
    request: Request,
    trip_id: str = Query(min_length=1, max_length=300),
    agency_id: int = Depends(get_agency),
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
) -> dict[str, Any]:
    """Reported progress for one trip that is present in the live window.

    GTFS-RT TripUpdates commonly contain several upcoming stops. For each
    source snapshot we therefore retain only its lowest stop_sequence — the
    same nearest-reported-stop rule used by ``/delays/live`` — then keep the
    newest report for each sequence. This is a report trail, not a GPS trace
    or proof that the vehicle physically crossed the stop.
    """
    latest_ts = await max_captured_at(ch, agency_id, table=LIVE_TABLE)
    empty: dict[str, Any] = {
        "trip_id": trip_id,
        "route_code": None,
        "headsign": None,
        "direction_id": None,
        "latest_captured_at": latest_ts.isoformat() if latest_ts else None,
        "stops": [],
    }
    if latest_ts is None:
        return empty

    # Restrict this endpoint to trips in the same five-minute live window as
    # /delays/live. Besides matching the UI contract, this prevents arbitrary
    # trip IDs from triggering a wider history scan.
    filed = await _live_filing(conn, ch, agency_id, latest_ts - timedelta(hours=6), latest_ts)
    params = {"agency_id": agency_id, "trip_id": trip_id, "latest_ts": latest_ts, **filed.params}
    active = (
        "u.agency_id = {agency_id:UInt16} AND u.trip_id = {trip_id:String} "
        "AND u.dep_delay IS NOT NULL AND u.captured_at >= {latest_ts:DateTime64} - INTERVAL 5 MINUTE"
    )
    active_result = await ch.query(
        "SELECT argMax(u.route_code, (u.captured_at, u.file_name)) AS route_code "
        + observation_rows(active, filed.stamp, LIVE_TABLE, live_form=True),
        parameters=params,
    )
    if not active_result.result_rows or not active_result.result_rows[0][0]:
        return empty
    route_code = active_result.result_rows[0][0]

    trail = "u.trip_id = {trip_id:String} AND u.captured_at >= {latest_ts:DateTime64} - INTERVAL 6 HOUR"
    progress_result = await ch.query(
        f"""
        SELECT captured_at, file_name, winner.1 AS stop_sequence, winner.2 AS stop_id,
               winner.3 AS scheduled_time, winner.4 AS dep_delay
        FROM (
            SELECT u.captured_at AS captured_at, u.file_name AS file_name,
                   argMin(
                       tuple(u.stop_sequence, u.stop_id, u.scheduled_time, u.dep_delay),
                       toInt32(u.stop_sequence)
                   ) AS winner
            {observation_rows(observation_filter_ch(trail), filed.stamp, LIVE_TABLE, live_form=True)}
            GROUP BY u.captured_at, u.file_name
        ) AS snapshots
        ORDER BY captured_at, file_name
        """,
        parameters=params,
    )

    # A vehicle can remain at the same nearest reported stop for several
    # polls. Keep its latest report so the timeline stays compact.
    by_sequence: dict[int, dict] = {}
    for captured_at, _file_name, stop_sequence, stop_id, scheduled_time, dep_delay in progress_result.result_rows:
        reported_at = _as_utc(captured_at)
        if reported_at is None:
            continue
        by_sequence[stop_sequence] = {
            "stop_sequence": stop_sequence,
            "stop_id": stop_id or None,
            "scheduled_time": f"{scheduled_time}:00" if scheduled_time and len(scheduled_time) < 8 else scheduled_time,
            "dep_delay": dep_delay,
            "reported_at": reported_at.isoformat(),
        }

    metadata = await conn.fetchrow(
        "SELECT trip_headsign, direction_id FROM static_trips WHERE agency_id=$1 AND trip_id=$2",
        agency_id,
        trip_id,
    )
    static_rows = (
        await conn.fetch(
            """
        SELECT sst.stop_sequence, ss.stop_id, ss.stop_name,
               ss.stop_lat, ss.stop_lon
        FROM static_stop_times sst
        LEFT JOIN static_stops ss
          ON ss.agency_id=sst.agency_id AND ss.stop_id=sst.stop_id
        WHERE sst.agency_id=$1 AND sst.trip_id=$2
          AND sst.stop_sequence = ANY($3::integer[])
        """,
            agency_id,
            trip_id,
            list(by_sequence),
        )
        if by_sequence
        else []
    )
    static_by_sequence = {row["stop_sequence"]: row for row in static_rows}
    stops = []
    for sequence in sorted(by_sequence):
        stop = by_sequence[sequence]
        static = static_by_sequence.get(sequence)
        if static:
            stop["stop_id"] = stop["stop_id"] or static["stop_id"]
            stop["stop_name"] = static["stop_name"]
            stop["stop_lat"] = float(static["stop_lat"]) if static["stop_lat"] is not None else None
            stop["stop_lon"] = float(static["stop_lon"]) if static["stop_lon"] is not None else None
        else:
            stop.update({"stop_name": None, "stop_lat": None, "stop_lon": None})
        stops.append(stop)

    return {
        "trip_id": trip_id,
        "route_code": route_code,
        "headsign": metadata["trip_headsign"] if metadata else None,
        "direction_id": metadata["direction_id"] if metadata else None,
        "latest_captured_at": latest_ts.isoformat(),
        "stops": stops,
    }


@router.get("/route-shape", response_model=None)
@limiter.limit(DEFAULT_LIMIT)
async def route_shape(
    request: Request,
    route: str = Query(min_length=1, max_length=300),
    shape: str | None = Query(
        None, min_length=1, max_length=300, description="The variant (shape_id) to show; the most observed by default"
    ),
    agency_id: int = Depends(get_agency),
    ctx: RangeCtx = Depends(get_agency_range_ctx),
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
    locale: str = Depends(get_locale),
) -> dict[str, Any]:
    """Ordered stop sequence + per-stop avg delay for one route over ctx.

    Returns ``{ route, shape_id, variants, segments, geometry, stops: [{
    stop_sequence, stop_name, stop_id, stop_code, platform_code, lon, lat,
    avg_min, samples }], unobserved_stops }``; see
    :func:`pipeline.reports.map.compute_route_shape` for the variant fields.
    Powers the Map tab's per-route overlay (polyline + numbered stops) when the
    user filters to a single route. A stop that stops.txt gives no name is
    named by its sequence in the request's ``Accept-Language``.

    The optional GTFS identifiers (``stop_id`` / ``stop_code`` /
    ``platform_code``) are included so the unified popup template renders
    the same fields it shows for the heatmap layer — without them route
    mode would silently drop the pole badge and stop_id footer.
    """
    return await render_route_shape(conn, ch, agency_id, route, ctx, locale=locale, shape=shape)


async def render_route_shape(
    conn: asyncpg.Connection,
    ch: AsyncClient,
    agency_id: int,
    route: str,
    ctx: RangeCtx,
    *,
    locale: str,
    shape: str | None = None,
) -> dict[str, Any]:
    """``GET /route-shape``'s whole response, for a caller that resolved the
    request itself: a route page's snapshot stores exactly what the page's
    delay by stop was served."""
    body = await compute_route_shape(conn, ch, agency_id, str(route), ctx, locale=locale, shape=shape)
    return {**body, "scope_applied": _ROUTE_SHAPE_SCOPE}


# Today's figures per route: one observation per stop event via the shared
# dedup over the service day in progress, read from `updates_live` alone so
# each stop event counts once. Before the cutover part of this service day is
# also in `updates`, but promotion copies rather than moves it. The
# observations' own service_type is a raw GTFS service id, or empty for one
# that matched no scheduled trip, so it splits nothing here: a route is one row.
def today_routes_sql(stamp: Stamp) -> str:
    return (
        "SELECT route_code, "
        "sum(dep_delay) AS sum_delay_sec, max(dep_delay) AS worst_delay_sec, "
        "uniqExact(trip_id) AS trips_observed, count() AS samples, "
        "max(last_captured_at) AS last_seen_at FROM ("
        + build_dedup_ch_sql(
            table=LIVE_TABLE,
            include_captured_at=True,
            extra_where=filed_between_ch("{day:Date}", "{day:Date}"),
            stamp=stamp,
            live_form=True,
        )
        + ") AS deduped WHERE route_code IS NOT NULL GROUP BY route_code"
    )


# Eight weeks hold eight of every weekday, so even the rarest timetable class
# (a Saturday, or a Sunday or public holiday) has about eight days to pool,
# while a timetable revision or a seasonal shift ages out of the baseline
# within two months instead of weighing on it for good.
TODAY_BASELINE_LOOKBACK_DAYS = 56
# With fewer days of today's class than this in the lookback, one odd day
# would carry the baseline, so the route is judged against its days of every
# class in the lookback instead of being left without one.
MIN_SAME_CLASS_BASELINE_DAYS = 3

# Every route's closed days in [$3, $4), split into the days of today's class
# ($2) and the rest. A route's rows for one date (one per service
# id it ran under, '' among them) count as one day. The histograms merge by
# summing each bucket position in the same GROUP BY pass, so p90 comes from the
# pooled distribution rather than from an average of per-day percentiles,
# without unnesting every row's histogram on each poll of the endpoint.
_HIST_BUCKET_SUMS = ", ".join(f"SUM(hist[{i}])" for i in range(1, N_BUCKETS + 1))
_TODAY_BASELINE_SQL = f"""
    SELECT route_code, date = ANY($2::date[]) AS same_class, COUNT(DISTINCT date) AS days,
           SUM(samples)::bigint AS samples, SUM(sum_delay_sec)::bigint AS sum_delay_sec,
           SUM(late5_count)::bigint AS late5_count, ARRAY[{_HIST_BUCKET_SUMS}]::bigint[] AS hist
    FROM agg_route_daily_dist
    WHERE agency_id = $1 AND date >= $3 AND date < $4
    GROUP BY route_code, same_class
"""


def pool_today_baselines(rows: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Each route's baseline from its same-class and other-class groups.

    The same-class days alone when there are at least
    MIN_SAME_CLASS_BASELINE_DAYS of them, else every day in the lookback. avg is
    summed delay over summed samples, p90 interpolates the merged histogram,
    and late5_pct is the share of those samples more than five minutes late,
    the threshold agg_route_daily_dist's late5_count bakes in.
    ``baseline_samples`` counts the pooled observations behind all three.
    """
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for r in rows:
        groups[r["route_code"]].append(r)
    baselines = {}
    for route_code, route_groups in groups.items():
        same = next((g for g in route_groups if g["same_class"]), None)
        pool = [same] if same is not None and same["days"] >= MIN_SAME_CLASS_BASELINE_DAYS else route_groups
        samples = sum(g["samples"] for g in pool)
        hist = [sum(counts) for counts in zip(*(g["hist"] for g in pool), strict=True)]
        p90 = percentile_from_hist(hist, 0.9)
        late5_pct = Decimal(sum(g["late5_count"] for g in pool) * 100) / Decimal(samples)
        baselines[route_code] = {
            "baseline_avg_sec": _round_half_up_int(sum(g["sum_delay_sec"] for g in pool) / samples),
            "baseline_p90_sec": _round_half_up_int(p90) if p90 is not None else None,
            "baseline_samples": samples,
            "late5_pct": float(late5_pct.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)),
        }
    return baselines


async def fetch_today_baselines(
    conn: asyncpg.Connection, agency_id: int, route_codes: Iterable[str], today: CalendarDate
) -> dict[str, dict[str, Any]]:
    """The routes' baselines for service day ``today``, from their closed days in the lookback.

    Today's timetable class, and the class of every lookback date, come from
    the agency's own calendar (:func:`pipeline.day_types.load_day_types`), the
    same reading the service filter uses. A date is pooled when the calendar
    files it under today's class: on a feed split 平日 / 土曜 / 日祝, a Saturday
    pools past Saturdays, and a public holiday run on the Sunday timetable
    pools past Sundays and holidays; on a feed split 平日 / 土日祝, a 土日祝 day
    pools past Saturdays, Sundays and holidays together.
    """
    lookback_from = today - timedelta(days=TODAY_BASELINE_LOOKBACK_DAYS)
    day_types = await load_day_types(conn, agency_id, lookback_from, today)
    pooled = await _closed_day_baselines(conn, agency_id, today, day_types)
    return {code: pooled[code] for code in route_codes if code in pooled}


# Closed days change only when analyze rebuilds one, while every mounted
# consumer polls the endpoint, so one read pools every route the agency ran in
# the lookback and each poll picks today's routes out of it. The key leaves
# out the route list, which arrives unordered and grows as routes start
# reporting. It carries the day types instead: a timetable load invalidates
# them, and the next request's key differs if the load changed the class of
# any lookback date. The TTL, the report caches', bounds how long a newly
# analyzed day takes to reach the baseline.
@async_lru_cache(maxsize=64, ttl_seconds=300, agency_arg="agency_id")
async def _closed_day_baselines(
    conn: asyncpg.Connection, agency_id: int, today: CalendarDate, day_types: DayTypes
) -> dict[str, dict[str, Any]]:
    """Every route's baseline for ``today``. Callers share the result and must not modify it."""
    lookback_from = today - timedelta(days=TODAY_BASELINE_LOOKBACK_DAYS)
    today_class = day_types.of(today)
    same_class = [d for d, cls in day_types.by_date.items() if cls == today_class and d < today]
    rows = await conn.fetch(_TODAY_BASELINE_SQL, agency_id, same_class, lookback_from, today)
    return pool_today_baselines(rows)


def build_today_routes(
    today_rows: Sequence[Mapping[str, Any]],
    baselines: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Classify today's live per-route figures against their closed-day baselines.

    avg_delay_sec rounds half away from zero, like agg_route_daily's
    ROUND(AVG()), so a day reads the same live as it will once promoted and
    analyzed. Worst route first; the client groups by bucket.
    """
    routes = []
    for r in today_rows:
        b = baselines.get(r["route_code"], {})
        avg_delay_sec = _round_half_up_int(r["sum_delay_sec"] / r["samples"])
        baseline_avg_sec = b.get("baseline_avg_sec")
        baseline_p90_sec = b.get("baseline_p90_sec")
        bucket, deviation_sec, low_confidence = classify_route(
            avg_delay_sec, baseline_avg_sec, baseline_p90_sec, r["samples"]
        )
        last_seen = _as_utc(r["last_seen_at"])
        routes.append(
            {
                "route_code": r["route_code"],
                "avg_delay_sec": avg_delay_sec,
                "worst_delay_sec": r["worst_delay_sec"],
                "trips_observed": r["trips_observed"],
                "samples": r["samples"],
                "last_seen_at": last_seen.isoformat() if last_seen else None,
                "baseline_avg_sec": baseline_avg_sec,
                "baseline_p90_sec": baseline_p90_sec,
                "baseline_samples": b.get("baseline_samples"),
                "deviation_sec": deviation_sec,
                "bucket": bucket,
                "low_confidence": low_confidence,
                # classify_route answers no_baseline whenever avg or p90 is
                # missing, so has_baseline follows the bucket rather than
                # baseline_avg_sec alone.
                "has_baseline": bucket != "no_baseline",
                "late5_pct": b.get("late5_pct"),
            }
        )
    routes.sort(key=lambda x: (-x["worst_delay_sec"], x["route_code"]))
    return routes


@router.get("/today/route-summary", response_model=None)
@limiter.limit(DEFAULT_LIMIT)
async def today_route_summary(
    request: Request,
    agency_id: int = Depends(get_agency),
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
) -> dict[str, Any]:
    """Per-route triage summary for today.

    Today is the service day in progress (:func:`api.range.current_service_date`),
    from its cutover hour to the next one: between midnight and the cutover it
    is still the previous date, so a late-night tail is reported, and judged,
    with the day it belongs to. ``date`` names that service day.

    Powers the 最新観測 tab. Each row is one route, whatever service ids its
    observations carry: today's figures (``avg_delay_sec``,
    ``worst_delay_sec``, ``trips_observed``, ``samples``, ``last_seen_at``)
    beside its baseline (``baseline_avg_sec``, ``baseline_p90_sec``,
    ``late5_pct``), pooled from the route's closed days of today's timetable
    class (:func:`fetch_today_baselines`). A pure classifier
    (:func:`api.triage.classify_route`) then assigns each route a ``bucket``
    (anomaly / watch / normal / no_baseline), a ``deviation_sec`` (today vs
    baseline), and a ``low_confidence`` flag for thin TODAY samples.
    ``baseline_samples`` is the observation count behind the baseline itself,
    from which the client decides its own treatment of a thin one. The client
    groups by bucket, so :func:`build_today_routes`'s worst-first sort is only
    a sensible default.

    Today's figures are computed live from `updates_live`; the baseline comes
    from `agg_route_daily_dist`'s dates before today. Promotion copies whole
    calendar days into `updates`, so before the cutover analyze can already
    have filed a partial row for today's service date, which is no closed day.
    """
    today = current_service_date()
    filed = await filing(conn, ch, agency_id, today, today, table=LIVE_TABLE)
    result = await ch.query(
        today_routes_sql(filed.stamp),
        parameters={
            "agency_id": agency_id,
            "day": today,
            **filed.params,
        },
    )
    today_rows = [dict(zip(result.column_names, r, strict=True)) for r in result.result_rows]
    baselines: dict[str, dict[str, Any]] = {}
    if today_rows:
        baselines = await fetch_today_baselines(conn, agency_id, [r["route_code"] for r in today_rows], today)
    routes = build_today_routes(today_rows, baselines)

    # Freshness header: the newest live poll, else the newest history row. When
    # updates_live holds nothing (its TTL dropped a stalled feed's days, or a
    # local setup never polled) the top bar's freshness chip still has an age to
    # show. Informational: a ClickHouse hiccup here degrades to null.
    latest_ts = None
    try:
        latest_ts = await max_captured_at(ch, agency_id, table=LIVE_TABLE) or await max_captured_at(ch, agency_id)
    except Exception:
        _log.warning("ClickHouse freshness probe failed for agency %s — degrading to null", agency_id, exc_info=True)

    # Feed health over the 7 newest analyzed days, so a feed that froze earlier
    # in the window is not hidden by one clean day.
    fh = await conn.fetchrow(
        "SELECT COALESCE(SUM(raw_samples), 0) AS raw_samples, COALESCE(SUM(clamp_count), 0) AS clamp_count "
        "FROM agg_feed_health WHERE agency_id = $1 "
        "AND date >= (SELECT MAX(date) FROM agg_feed_health WHERE agency_id = $1) - 6",
        agency_id,
    )
    return {
        "latest_captured_at": latest_ts.isoformat() if latest_ts else None,
        "date": today.isoformat() if routes else None,
        "routes": routes,
        "raw_samples": fh["raw_samples"] if fh else 0,
        "clamp_count": fh["clamp_count"] if fh else 0,
    }


class ServiceHours(BaseModel):
    """When a service day's first trip leaves and its last trip arrives."""

    first_departure_at: datetime
    last_arrival_at: datetime


class ServiceHoursResponse(BaseModel):
    """Envelope for ``GET /today/service-hours``: the service day in progress,
    and its hours, null when the loaded timetable runs no trip that day."""

    date: CalendarDate
    hours: ServiceHours | None


@router.get("/today/service-hours", response_model=ServiceHoursResponse)
@limiter.limit(DEFAULT_LIMIT)
async def today_service_hours(
    request: Request,
    agency_id: int = Depends(get_agency),
    conn: asyncpg.Connection = Depends(get_conn),
) -> ServiceHoursResponse:
    """Today's hours by the loaded timetable (:mod:`pipeline.service_hours`).

    Today is the service day in progress (:func:`api.range.current_service_date`),
    so between midnight and the cutover hour these are still the evening's
    hours. The Live map reads them to tell an empty map outside service hours
    from a feed that stopped during them.
    """
    today = current_service_date()
    hours = await load_service_hours(conn, agency_id, today)
    return ServiceHoursResponse(
        date=today,
        hours=None if hours is None else ServiceHours(**hours._asdict()),
    )


MAX_ROUTE_TRIPS = 400
ROUTE_TRIPS_DATE_WINDOW_DAYS = 30
# Total per-stop-row budget across the returned trips, independent of
# MAX_ROUTE_TRIPS: a route whose trips each carry many stops could still ship
# an unbounded number of stop rows -- and an unbounded polyline-drawing cost
# on the frontend -- even while staying under the trip-count cap.
MAX_ROUTE_TRIP_STOPS = 12000


class RouteTripStop(BaseModel):
    """One observed stop of one trip, as a point on a time-distance diagram."""

    stop_id: str | None
    stop_sequence: int
    scheduled_sec: int | None = Field(
        description=(
            "Seconds since the service day's 00:00. Not a clock string: a GTFS "
            "post-midnight continuation (25:30) has no same-day 'HH:MM' form, and a "
            "time axis needs a number anyway. NULL when the row carries no usable "
            "scheduled time."
        )
    )
    observed_sec: int | None = Field(description="``scheduled_sec + delay_sec``; NULL whenever ``scheduled_sec`` is.")
    delay_sec: int


class RouteTripRow(BaseModel):
    """One trip: its summary figures plus the stops a polyline is drawn through."""

    trip_id: str
    scheduled_time: str | None = Field(description='Representative departure clock, "HH:MM".')
    headsign: str | None
    avg_delay_sec: int | None
    samples: int
    stops: list[RouteTripStop]


class RouteTripsResponse(BaseModel):
    date: str | None = Field(description="The service day drawn, or NULL when there is nothing to draw.")
    time_band: TimeBand
    truncated: bool = Field(
        description=(
            f"True when the route ran more than {MAX_ROUTE_TRIPS} trips that day, or its "
            f"kept trips together carry more than {MAX_ROUTE_TRIP_STOPS} stops, and the "
            "least-delayed tail was dropped."
        )
    )
    trips: list[RouteTripRow]
    scope_applied: dict[str, bool]


def resolve_route_trips_date(requested: CalendarDate | None, latest_observed: CalendarDate) -> CalendarDate | None:
    """The service day to draw, or None when the request names a day worth refusing.

    A day later than anything observed has nothing behind it. A day older than
    the probe's own bound is refused rather than answered, because reaching it
    means scanning outside the window that keeps this anonymous, reachable
    endpoint's ClickHouse cost bounded.
    """
    if requested is None:
        return latest_observed
    if requested > latest_observed or requested < latest_observed - timedelta(days=ROUTE_TRIPS_DATE_WINDOW_DAYS):
        return None
    return requested


def build_route_trips_sql(
    time_band: TimeBand, limit: int = MAX_ROUTE_TRIPS, *, table: str = UPDATES_TABLE, stamp: Stamp
) -> tuple[str, dict]:
    """Rendered per-stop dedup query for one route on one service day, plus its params.

    argMax-based dedup (see pipeline/db.py::build_dedup_ch_sql's docstring).
    The four non-key columns are read off the SAME winning row via ONE
    tuple-argMax rather than one argMax per column -- per-column argMax on a
    captured_at tie could silently mix a scheduled time from one physical row
    with a delay from another. They are unpacked by position in the outer
    SELECT, which is also the order `build_route_trips` unpacks each row in.
    A stop whose winning row withdraws its departure (a CANCELED trip or a
    SKIPPED stop, `pipeline.db.departure_ch`) has no delay and no row.

    The trip cap is applied here rather than after the fetch: the response
    carries stops per trip, so a route with many trips would otherwise ship
    and materialise every one of them only to drop the tail. One trip beyond
    the cap is selected so the caller can still tell that a tail existed
    without counting the whole day.

    Each poll is filed under *stamp* (:func:`_route_rows`).
    """
    band_frag, band_params = time_band_clause_ch_for(time_band)
    sql = f"""
        WITH grouped AS (
            SELECT u.trip_id AS trip_id, u.stop_sequence AS stop_sequence,
                argMax(tuple(u.scheduled_time, {departure_ch()}, u.stop_id, u.scheduled_sec),
                    (u.captured_at, u.file_name)) AS winner
            {_route_rows("target_date", stamp, table, "" if band_frag == "1" else band_frag)}
            GROUP BY u.trip_id, u.stop_sequence
            HAVING tupleElement(winner, 2) IS NOT NULL
        ),
        kept AS (
            SELECT trip_id
            FROM grouped
            GROUP BY trip_id
            ORDER BY avg(winner.2) DESC, trip_id
            LIMIT {{rt_limit:UInt32}}
        )
        SELECT trip_id, stop_sequence, winner.1 AS scheduled_time, winner.2 AS dep_delay,
            winner.3 AS stop_id, winner.4 AS scheduled_sec
        FROM grouped
        WHERE trip_id IN (SELECT trip_id FROM kept)
        ORDER BY trip_id, stop_sequence
    """
    return sql, {**band_params, "rt_limit": limit + 1}


def build_route_trips(
    # Sequence, not tuple: the driver types `result_rows` as sequences and
    # this only ever unpacks them by position.
    rows: Iterable[Sequence[Any]],
    limit: int = MAX_ROUTE_TRIPS,
    stop_budget: int = MAX_ROUTE_TRIP_STOPS,
) -> tuple[list[RouteTripRow], bool]:
    """Group `build_route_trips_sql`'s rows into trips, worst-delayed first.

    Each row is ``(trip_id, stop_sequence, scheduled_time, dep_delay, stop_id,
    scheduled_sec)``. Rows must already arrive in stop_sequence order within a
    trip -- the query's ORDER BY provides that, and a trip's ``stops`` list is
    the drawing order of its polyline, so it is preserved as given rather than
    re-derived.

    A stop's time is seconds since the service day's 00:00. Ingest stores a
    feed's clock as written, so ``scheduled_sec`` goes through the same
    service-day cutover as the clock fallback
    (:func:`pipeline.service_day.service_day_offset`): an un-extended
    ``00:10`` lands after its ``23:50`` neighbour, and a GTFS extended hour
    (``24:10``) is kept as it is.

    Two independent caps apply, in order: first ``limit`` trips (the existing
    trip-count cap), then ``stop_budget`` total stop rows across whatever
    trips that leaves. The stop budget walks the already worst-first-sorted
    list and drops a trip in FULL, never mid-polyline, the moment including
    it would cross the budget -- a route with many short trips could still
    carry an unbounded number of stop rows under the trip-count cap alone.
    The first trip is always kept even if its own stop count alone exceeds
    the budget, so a legitimately huge single trip doesn't collapse the
    response to empty.

    Returns the capped list and whether either cap dropped anything. Both
    caps fall on the least-delayed tail because the list is already promised
    worst-first, so a truncated answer still leads with what the reader
    came for.
    """
    per_trip: dict[str, dict] = defaultdict(lambda: {"clocks": [], "stops": []})
    for trip_id, stop_sequence, scheduled_time, dep_delay, stop_id, scheduled_sec in rows:
        t = per_trip[trip_id]
        if scheduled_time is not None:
            t["clocks"].append(scheduled_time)
        sched = service_day_offset(int(scheduled_sec)) if scheduled_sec is not None else clock_to_sec(scheduled_time)
        delay = int(dep_delay)
        t["stops"].append(
            RouteTripStop(
                stop_id=stop_id,
                stop_sequence=int(stop_sequence),
                scheduled_sec=sched,
                observed_sec=None if sched is None else sched + delay,
                delay_sec=delay,
            )
        )

    trips: list[RouteTripRow] = []
    for trip_id, t in per_trip.items():
        stops: list[RouteTripStop] = t["stops"]
        delays = [s.delay_sec for s in stops]
        # The earliest clock by position in the service day, not by string
        # order, so a trip that crosses midnight is labelled with its start.
        clock = min(t["clocks"], key=lambda c: clock_to_sec(c) or 0) if t["clocks"] else None
        trips.append(
            RouteTripRow(
                trip_id=trip_id,
                scheduled_time=clock[:5] if clock else None,
                headsign=None,
                avg_delay_sec=_round_half_up_int(sum(delays) / len(delays)) if delays else None,
                samples=len(delays),
                stops=stops,
            )
        )
    # trip_id breaks ties so the kept set matches the SQL's own ranking,
    # which orders by the same average and then by trip_id.
    trips.sort(key=lambda t: (t.avg_delay_sec is None, -(t.avg_delay_sec or 0), t.trip_id))
    trip_capped = trips[:limit]
    trip_count_truncated = len(trips) > limit

    total_stops = 0
    stop_budget_truncated = False
    stop_capped: list[RouteTripRow] = []
    for trip in trip_capped:
        if stop_capped and total_stops + len(trip.stops) > stop_budget:
            stop_budget_truncated = True
            break
        total_stops += len(trip.stops)
        stop_capped.append(trip)

    return stop_capped, trip_count_truncated or stop_budget_truncated


def attach_headsigns(trips: list[RouteTripRow], headsigns: dict[str, str | None]) -> None:
    """Fill in each trip's headsign from a trip_id -> headsign mapping.

    Separate from :func:`build_route_trips` so the lookup that feeds it can
    run after the cap, against the trips actually being returned rather than
    every trip the day held. A trip with no static row keeps a null headsign.
    """
    for trip in trips:
        trip.headsign = headsigns.get(trip.trip_id)


@router.get("/today/route/{route_code}/trips", response_model=RouteTripsResponse)
@limiter.limit(DEFAULT_LIMIT)
async def route_trips(
    request: Request,
    route_code: str = Path(min_length=1, max_length=300),
    date: CalendarDate | None = Query(
        default=None,
        description="Service day to read. Defaults to the route's latest observed day.",
    ),
    time_band: TimeBand = Query(default="all"),
    agency_id: int = Depends(get_agency),
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
) -> RouteTripsResponse:
    """Per-trip, per-stop delay for one route on one day.

    Answers both "which buses were late" (the worst-first trip list with its
    summary figures) and "where did each one lose time" (each trip's ordered
    stops, which a time-distance diagram draws as one polyline). Read-only.
    """
    # Cheap existence precheck + 30-day-bounded latest-observation probe FIRST,
    # before any further ClickHouse work: a fabricated/nonexistent route_code
    # on this anonymous, reachable endpoint must cost ~0 ClickHouse work, not
    # just a bounded-but-still-huge scan. See `_latest_route_observation` for
    # the full existence-check and bound rationale.
    # Its own computation (pipeline.retained_reads.checked): a floor raised during
    # the probe re-runs it from the new floor. The day it picks is then read as
    # the request's own, so a floor that passes that day during the main read is
    # refused like any other.
    latest_ts = await retained_reads.checked(lambda: _latest_route_observation(conn, ch, agency_id, route_code), conn)
    empty = RouteTripsResponse(
        date=None, time_band=time_band, truncated=False, trips=[], scope_applied=_ROUTE_TRIPS_SCOPE
    )
    if latest_ts is None:
        return empty
    # The service day of the latest observation: the query files captured_at by
    # service date (pipeline.service_day), so a calendar date would name a
    # different day than the rows it returns for anything observed between
    # 00:00 and 04:00 JST, and a UTC date would be wrong until 09:00.
    target_date = resolve_route_trips_date(date, service_date_of(latest_ts))
    if target_date is None:
        return empty

    table = await table_holding(ch, agency_id, target_date)
    filed = await filing(conn, ch, agency_id, target_date, target_date, table=table)
    sql, band_params = build_route_trips_sql(time_band, table=table, stamp=filed.stamp)
    dedup_result = await ch.query(
        sql,
        parameters={
            "agency_id": agency_id,
            "route": route_code,
            "target_date": target_date,
            **band_params,
            **filed.params,
        },
    )
    trips, truncated = build_route_trips(dedup_result.result_rows)

    # Headsigns are read for the trips actually being returned, after the
    # cap: keyed off the pre-cap set this would send the dropped tail's ids
    # to Postgres too, for rows no reader ever sees.
    trip_ids = sorted(t.trip_id for t in trips)
    if trip_ids:
        headsign_rows = await conn.fetch(
            "SELECT trip_id, trip_headsign FROM static_trips WHERE agency_id = $1 AND trip_id = ANY($2)",
            agency_id,
            trip_ids,
        )
        attach_headsigns(trips, {r["trip_id"]: r["trip_headsign"] for r in headsign_rows})
    return RouteTripsResponse(
        date=target_date.isoformat(),
        time_band=time_band,
        truncated=truncated,
        trips=trips,
        scope_applied=_ROUTE_TRIPS_SCOPE,
    )


def _cohort_fields(stop_id: str | None, route_avg_sec: int | None, cohort: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Merge cohort stats for one stop into the stop dict.

    ``route_avg_sec`` is ``None`` for a stop_sequence with zero delay samples
    (see ``route_stop_profile``'s ``avg_delay_sec`` field) — such a stop can
    never be flagged an outlier, regardless of how its cohort compares.

    ``cohort_low_confidence`` flags a thin total observation count behind
    ``cohort_avg_delay_sec`` — independent of ``is_outlier``'s own
    ``cohort_route_count >= 2`` gate, which only checks how many DISTINCT
    routes contributed, not how many total observations they contributed
    between them (two routes with 5 observations each still clears that
    gate but is still a thin average).
    """
    if stop_id is None or stop_id not in cohort:
        return {
            "cohort_avg_delay_sec": None,
            "cohort_route_count": 0,
            "cohort_samples": 0,
            "cohort_low_confidence": False,
            "is_outlier": False,
        }
    c = cohort[stop_id]
    cohort_avg = c["cohort_avg_delay_sec"]
    route_count = c["cohort_route_count"]
    cohort_samples = c["cohort_samples"] or 0
    is_outlier = (
        route_avg_sec is not None and cohort_avg is not None and route_count >= 2 and route_avg_sec > cohort_avg * 1.5
    )
    return {
        "cohort_avg_delay_sec": cohort_avg,
        "cohort_route_count": route_count,
        "cohort_samples": cohort_samples,
        "cohort_low_confidence": cohort_avg is not None and cohort_samples < COHORT_LOW_CONFIDENCE_SAMPLES,
        "is_outlier": is_outlier,
    }


def _route_rows(day_param: str, stamp: Stamp, table: str, filed_where: str = "") -> str:
    """The FROM clause of one route's plausible departures, and the polls
    withdrawing one (`pipeline.db.stop_event_filter_ch`), filed under the
    service day bound as *day_param*, read from *table*, each poll filed under *stamp*
    (`pipeline.static_archive.observation_rows`), and tested by *filed_where*.
    Refitting can give a poll with no route this one, so a read that refiles also
    reads those and tests the route, and *filed_where*, on the filed poll;
    any other tests them on the poll as stored."""
    on_day = filed_between_ch(f"{{{day_param}:Date}}", f"{{{day_param}:Date}}")
    if not stamp.refiles:
        raw = " AND ".join(part for part in ("u.route_code = {route:String}", on_day, filed_where) if part)
        return observation_rows(stop_event_filter_ch(raw), stamp, table, live_form=True)
    raw = f"(u.route_code = {{route:String}} OR u.route_code IS NULL) AND {on_day}"
    filed = " AND ".join(part for part in ("u.route_code = {route:String}", filed_where) if part)
    return observation_rows(stop_event_filter_ch(raw), stamp, table, filed, live_form=True)


def build_route_stop_profile_sql(table: str, stamp: Stamp) -> str:
    """Latest delay per (trip, stop) for one route on one service day, read from
    *table* (`api.clickhouse.table_holding` picks it for the day), each poll
    filed under *stamp* (:func:`_route_rows`).

    argMax-based dedup (see pipeline/db.py::build_dedup_ch_sql's docstring);
    one non-key column is read off the winning row, so one argMax
    (`pipeline.db.latest_departure_ch`) suffices.
    """
    return f"""
    SELECT u.trip_id, u.stop_sequence,
        {latest_departure_ch()} AS dep_delay
    {_route_rows("day", stamp, table)}
    GROUP BY u.trip_id, u.stop_sequence
    HAVING dep_delay IS NOT NULL
"""


@router.get("/today/route/{route_code}/stop-profile", response_model=None)
@limiter.limit(DEFAULT_LIMIT)
async def route_stop_profile(
    request: Request,
    route_code: str = Path(min_length=1, max_length=300),
    agency_id: int = Depends(get_agency),
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
) -> dict[str, Any]:
    """Average delay per stop_sequence along one route on the latest date.

    Joins observed (trip_id, stop_sequence) to static_stops for a stop name,
    ordered by sequence — answers "where on the route does delay build". The
    name is best-effort (MAX over the sequence's mapped stop). Read-only.
    """
    # Existence precheck + bounded route-scoped probe — see
    # `_latest_route_observation` for the full rationale (same
    # fabricated-route-code / unbounded-scan vulnerability, same fix, shared
    # with route_trips above).
    # Its own computation (pipeline.retained_reads.checked): a floor raised during
    # the probe re-runs it from the new floor. The day it picks is then read as
    # the request's own, so a floor that passes that day during the main read is
    # refused like any other.
    latest_ts = await retained_reads.checked(lambda: _latest_route_observation(conn, ch, agency_id, route_code), conn)
    if latest_ts is None:
        return {"date": None, "stops": []}
    # The service day of the latest observation: the query files captured_at by
    # service date (pipeline.service_day), and the day picks the table.
    day = service_date_of(latest_ts)

    table = await table_holding(ch, agency_id, day)
    filed = await filing(conn, ch, agency_id, day, day, table=table)
    dedup_result = await ch.query(
        build_route_stop_profile_sql(table, filed.stamp),
        parameters={"agency_id": agency_id, "route": route_code, "day": day, **filed.params},
    )
    dedup_rows = list(dedup_result.result_rows)

    static_join_rows: list = []
    if dedup_rows:
        dedup_trip_ids = list({tid for tid, _, _ in dedup_rows})
        static_join_rows = await conn.fetch(
            "SELECT sst.trip_id, sst.stop_sequence, sst.stop_id, ss.stop_name "
            "FROM static_stop_times sst "
            "LEFT JOIN static_stops ss ON ss.agency_id = $1 AND ss.stop_id = sst.stop_id "
            "WHERE sst.agency_id = $1 AND sst.trip_id = ANY($2)",
            agency_id,
            dedup_trip_ids,
        )
    static_by_pair = {(r["trip_id"], r["stop_sequence"]): r for r in static_join_rows}

    per_seq: dict[int, dict] = defaultdict(lambda: {"delays": [], "stop_ids": [], "stop_names": []})
    for trip_id, stop_sequence, dep_delay in dedup_rows:
        a = per_seq[stop_sequence]
        a["delays"].append(dep_delay)
        info = static_by_pair.get((trip_id, stop_sequence))
        if info is not None:
            if info["stop_id"] is not None:
                a["stop_ids"].append(info["stop_id"])
            if info["stop_name"] is not None:
                a["stop_names"].append(info["stop_name"])

    rows: list[dict[str, Any]] = [
        {
            "stop_sequence": seq,
            "stop_id": max(a["stop_ids"]) if a["stop_ids"] else None,
            "stop_name": max(a["stop_names"]) if a["stop_names"] else None,
            "avg_delay_sec": _round_half_up_int(sum(a["delays"]) / len(a["delays"])) if a["delays"] else None,
            "samples": len(a["delays"]),
        }
        for seq, a in sorted(per_seq.items())
    ]

    # Build cohort stats per stop_id from agg_route_stop_daily (last 30 days).
    stop_ids = [r["stop_id"] for r in rows if r["stop_id"] is not None]
    cohort_by_stop: dict[str, dict] = {}
    if stop_ids:
        date_from = day - timedelta(days=30)
        cohort_rows = await conn.fetch(
            """
            SELECT
                stop_id,
                COUNT(DISTINCT route_code) AS cohort_route_count,
                SUM(samples)::int AS cohort_samples,
                ROUND(
                    (SUM(delay_sum)::float / NULLIF(SUM(samples), 0))::numeric, 0
                )::int AS cohort_avg_delay_sec
            FROM agg_route_stop_daily
            WHERE agency_id = $1
              AND stop_id = ANY($2)
              AND date >= $3
            GROUP BY stop_id
            """,
            agency_id,
            stop_ids,
            date_from,
        )
        cohort_by_stop = {cr["stop_id"]: dict(cr) for cr in cohort_rows}

    return {
        "date": day.isoformat(),
        "stops": [
            {
                "stop_sequence": r["stop_sequence"],
                "stop_id": r["stop_id"],
                "stop_name": r["stop_name"],
                "avg_delay_sec": r["avg_delay_sec"],
                "samples": r["samples"],
                **_cohort_fields(r["stop_id"], r["avg_delay_sec"], cohort_by_stop),
            }
            for r in rows
        ],
    }


def _heatmap_features(rows: Any) -> dict[str, Any]:
    """Build a GeoJSON FeatureCollection from query rows.

    Each row must have columns: lon, lat, stop_name, stop_ids, platform_codes,
    stop_codes, route_codes, avg_delay_min, p90_delay_min, samples.  Those columns
    are mapped to the GeoJSON Feature properties (stop_id, stop_name, stop_code,
    platform_code, avg_delay_min, p90_delay_min, samples, route_codes,
    low_confidence).

    ``avg_delay_min`` and ``p90_delay_min`` pass through as ``null`` rather
    than a number when the cluster has no usable sample total to divide by, so
    a consumer must treat them as "no average available", never as zero delay.

    ``low_confidence`` reuses the same sample-count floor as the route-level
    baselines (``LOW_CONFIDENCE_SAMPLES``) rather than the cohort-specific one:
    a heatmap cell pools the FULL requested date range (not a fixed 30-day
    window at one stop), so its typical sample density is closer to a route
    baseline's than to a cohort comparison's.
    """
    features = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [round(float(r["lon"]), 6), round(float(r["lat"]), 6)]},
            "properties": {
                "stop_id": r["stop_ids"],
                "stop_name": r["stop_name"],
                "stop_code": r["stop_codes"] or "",
                "platform_code": r["platform_codes"] or "",
                "avg_delay_min": float(r["avg_delay_min"]) if r["avg_delay_min"] is not None else None,
                "p90_delay_min": float(r["p90_delay_min"]) if r["p90_delay_min"] is not None else None,
                "samples": r["samples"],
                "route_codes": r["route_codes"] or "",
                "low_confidence": r["samples"] < LOW_CONFIDENCE_SAMPLES,
            },
        }
        for r in rows
        if r["lon"] is not None and r["lat"] is not None
    ]
    return {"type": "FeatureCollection", "features": features}


# Aggregates `joined` rows into one heatmap feature per (name_key, cluster_id).
# Shared by both branches of the heatmap endpoint: each builds its own `joined`
# CTE from a different aggregate table, aliasing its route column to the common
# name `route_code_val` (a.route_code vs. r.route_codes) so this one projection
# serves both.
_HEATMAP_CLUSTER_PROJECTION_SQL = """
        SELECT
            AVG(ST_X(geom))::numeric AS lon,
            AVG(ST_Y(geom))::numeric AS lat,
            string_agg(DISTINCT stop_name, ' / ' ORDER BY stop_name) AS stop_name,
            string_agg(DISTINCT stop_id, ',') AS stop_ids,
            string_agg(DISTINCT NULLIF(platform_code, ''), ',' ORDER BY NULLIF(platform_code, ''))
                AS platform_codes,
            string_agg(DISTINCT NULLIF(stop_code, ''), ' / ' ORDER BY NULLIF(stop_code, ''))
                AS stop_codes,
            string_agg(DISTINCT route_code_val, ',' ORDER BY route_code_val) AS route_codes,
            -- NULLIF guards the sample total: the aggregates constrain
            -- `samples` to be present, not to be positive, so a cluster
            -- summing to zero observations would otherwise divide by zero and
            -- abort the whole request instead of reporting "no average
            -- available" for that one dot.
            ROUND(SUM(delay_sum)::numeric / NULLIF(SUM(samples), 0) / 60.0, 2) AS avg_delay_min,
            -- p90_delay_min runs PERCENTILE_CONT(0.9) over the joined rows'
            -- own per-row averages (delay_sum/samples for each pre-cluster
            -- stop/date/time_band row), not over the underlying raw
            -- per-observation delays -- the agg schema stores only a summed
            -- delay and a sample count per row, never the raw distribution,
            -- so an exact percentile of individual observations isn't
            -- computable from it. This is a percentile of row-level
            -- averages: a defensible approximation given the schema, but a
            -- different statistic from a true p90 of raw delays.
            ROUND(
                PERCENTILE_CONT(0.9) WITHIN GROUP (
                    ORDER BY delay_sum::float / NULLIF(samples, 0)
                )::numeric / 60.0,
            2) AS p90_delay_min,
            SUM(samples) AS samples
        FROM joined
        GROUP BY name_key, cluster_id
"""


@router.get("/delays/heatmap", response_model=None)
@limiter.limit(DEFAULT_LIMIT)
async def delay_heatmap(
    request: Request,
    agency_id: int = Depends(get_agency),
    ctx: RangeCtx = Depends(get_agency_range_ctx),
    conn: asyncpg.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """Per-stop average delay GeoJSON, scoped to the request's range/DOW/time-band.

    Clustering: two physical platforms with the same ``stop_name`` that lie
    close together collapse into one circle; stops without a ``stop_name``
    each stand alone. The grouping is read from ``stop_clusters``, which the
    static load builds — :mod:`pipeline.stop_clusters` owns the DBSCAN, its
    merge radius and the rationale for that radius. A stop with no
    ``stop_clusters`` row (no geometry, or seeded outside the static load) has
    no dot.

    Output coordinates are the centroid of the merged poles so the dot sits
    between paired platforms rather than on one of them.

    Served entirely from precomputed aggregates (no live ``updates`` scan): the
    no-route case reads ``agg_stop_daily``; a route filter reads
    ``agg_route_stop_daily`` (pre-split by ``route_code``). Both aggregates are
    deduped to one row per trip-stop event, so ``samples`` is an observation count.
    """
    # The same-named-platform grouping is precomputed into stop_clusters by
    # the static load (pipeline/stop_clusters.py owns the DBSCAN and its
    # radius); this request only joins it to the stop attributes it labels
    # with. A stop with no cluster row has no dot.
    clustered_stops_cte = """
        clustered_stops AS (
            SELECT s.stop_id, s.stop_name, s.platform_code, s.stop_code, s.geom, c.name_key, c.cluster_id
            FROM stop_clusters c
            JOIN static_stops s ON s.agency_id = c.agency_id AND s.stop_id = c.stop_id
            WHERE c.agency_id = $1
        )
    """
    if ctx.routes:
        # Route filter → aggregate path (agg_route_stop_daily is pre-split by route_code).
        # Mirrors the no-route branch's spatial grouping; adds a route_code = ANY($2)
        # filter. $1=agency_id, $2=route list, so the ctx filter starts at $3.
        agg_where, params, _ = build_agg_stop_filter(ctx, next_param=3)
        rows = await conn.fetch(
            f"""
            WITH {clustered_stops_cte},
            joined AS (
                SELECT sc.geom, sc.stop_name, sc.stop_id, sc.platform_code, sc.stop_code,
                    sc.name_key, sc.cluster_id, a.route_code AS route_code_val, a.delay_sum, a.samples
                FROM agg_route_stop_daily a
                JOIN clustered_stops sc ON sc.stop_id = a.stop_id
                WHERE a.agency_id = $1 AND a.route_code = ANY($2) AND {agg_where}
            )
            {_HEATMAP_CLUSTER_PROJECTION_SQL}
            """,
            agency_id,
            list(ctx.routes),
            *params,
        )
    else:
        # No route filter → aggregate path (fast; reads from agg_stop_daily).
        agg_where, params, _ = build_agg_stop_filter(ctx, next_param=2)
        rows = await conn.fetch(
            f"""
            WITH {clustered_stops_cte},
            joined AS (
                SELECT sc.geom, sc.stop_name, sc.stop_id, sc.platform_code, sc.stop_code,
                    sc.name_key, sc.cluster_id, r.route_codes AS route_code_val, a.delay_sum, a.samples
                FROM agg_stop_daily a
                JOIN clustered_stops sc ON sc.stop_id = a.stop_id
                LEFT JOIN agg_stop_routes r ON r.agency_id = $1 AND r.stop_id = a.stop_id
                WHERE a.agency_id = $1 AND {agg_where}
            )
            {_HEATMAP_CLUSTER_PROJECTION_SQL}
            """,
            agency_id,
            *params,
        )

    fc = _heatmap_features(rows)
    fc["ctx"] = ctx_payload(ctx)
    return fc


class TimelinePoint(BaseModel):
    """One stop's pooled delay inside one playback frame.

    ``samples`` is an observation count over the deduped set (one per trip-stop
    event), so it counts trip visits to this stop in the bucket, not feed polls.
    """

    stop_id: str
    stop_name: str | None
    lon: float
    lat: float
    avg_delay_min: float
    samples: int


class TimelineFrame(BaseModel):
    """One time bucket of the service day.

    ``mean_delay_min`` is the sample-weighted mean across ``points`` — the
    value the rail's load bar is coloured by — and is ``None`` exactly when
    ``points`` is empty. Frames are dense over the window, so an empty frame
    is a real statement (nothing ran, or nothing cleared the sample floor)
    rather than a gap in the list.
    """

    t: str
    points: list[TimelinePoint]
    mean_delay_min: float | None
    samples: int


class DelayTimelineResponse(BaseModel):
    date: str
    step_minutes: int
    frames: list[TimelineFrame]


def timeline_day_in_range(day: CalendarDate, today: CalendarDate) -> bool:
    """True if ``day`` is no later than ``today`` and no more than
    :data:`api.range.MAX_RANGE_DAYS` before it.

    ``compute_delay_timeline`` is ``@async_lru_cache``d with a small
    ``maxsize=16``, keyed by ``(agency_id, day, step_minutes)`` (see
    ``pipeline.reports.timeline``). Without this bound, an anonymous,
    reachable caller could iterate arbitrary calendar dates to evict every
    real entry from that cache -- the same range window every other
    analytical endpoint already enforces via :func:`api.range.clamp_range_ctx`.
    """
    return today - timedelta(days=MAX_RANGE_DAYS) <= day <= today


@router.get("/delays/timeline", response_model=DelayTimelineResponse)
@limiter.limit(DEFAULT_LIMIT)
async def delay_timeline(
    request: Request,
    date_: str | None = Query(default=None, alias="date"),
    step: int = Query(default=60),
    routes: str | None = Query(default=None, description="Comma-separated route_codes"),
    agency_id: int = Depends(get_agency),
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
) -> DelayTimelineResponse:
    """Positioned per-stop delays for every time bucket of one service day.

    ``routes`` (comma-separated route codes, the form every scope endpoint
    takes) narrows the frames to those routes, so the playback can show the
    same selection the live map is filtered to; omitted means every route.

    Backs the map's day-playback rail. ``date`` omitted resolves to the
    agency's latest observed JST day, so a caller with no prior knowledge of
    the agency's coverage still gets a day with data in it rather than an
    empty rail for today-so-far. An explicit ``date`` outside
    :func:`timeline_day_in_range`'s window is a 422, not a silently-served
    (and cache-evicting) query -- see that function's docstring.

    Read-only, served from whichever table holds the whole service day
    (`api.clickhouse.table_holding`), joined against the
    static schedule for positions — not from the `agg_*` tables, whose
    finest time grain is the seven-band `time_band` column, far coarser than
    the hour (or quarter hour) the rail steps through.
    """
    if step not in ALLOWED_STEP_MINUTES:
        raise HTTPException(status_code=400, detail=f"step must be one of {list(ALLOWED_STEP_MINUTES)}")

    if date_ is None:
        latest = await max_captured_at(ch, agency_id, table=LIVE_TABLE) or await max_captured_at(ch, agency_id)
        day = playback_day_for(latest.astimezone(_JST)) if latest is not None else jst_today()
    else:
        parsed = parse_iso_date(date_)
        if parsed is None:
            raise HTTPException(status_code=400, detail="date must be an ISO-8601 calendar date (YYYY-MM-DD)")
        day = parsed

    if not timeline_day_in_range(day, jst_today()):
        raise HTTPException(
            status_code=422,
            detail=f"date must be within the last {MAX_RANGE_DAYS} days and not in the future",
        )

    # The shared clamp strips, de-duplicates and caps the route list, so a long
    # or repeated list cannot multiply cache entries or widen the query.
    route_filter = clamp_range_ctx(from_=day, to=day, routes=routes.split(",") if routes else ()).routes
    frames = await compute_delay_timeline(
        agency_id, day, step, conn, ch, table=await table_holding(ch, agency_id, day), routes=tuple(route_filter)
    )
    return DelayTimelineResponse(date=day.isoformat(), step_minutes=step, frames=frames)

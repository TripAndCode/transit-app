"""Growable synthetic GTFS static+RT fixture generator.

The other fixtures (``tests/fixtures/hiroden_static.zip`` etc.) and
``tests/pipeline/test_static_loader.py``/``test_static_join.py`` only cover
the *loading* step of the pipeline. This module is what lets tests verify
that ``agg_*`` table values (built by ``pipeline/analyze.py`` from GTFS-RT
``updates`` observations in ClickHouse) are numerically correct against
hand-computable expected results.

This module provides two things:

1. ``build_static_zip`` — a GTFS static zip builder, the one place that
   builds a minimal GTFS static zip for tests
   (``tests/pipeline/test_static_loader.py`` imports it as ``_make_zip``),
   with an optional ``stop_times_rows`` param for patterns whose RT rows
   join to a static stop_id/stop_sequence pair.
2. A small, growable set of named ``SyntheticPattern`` builder functions
   (``uniform_delays``, ``outlier_spike``, ``null_delays``). Each returns a
   fully self-contained dataset — a GTFS static fragment (routes/stops/
   trips/stop_times) plus matching synthetic ``updates`` rows — along with
   an ``expected`` dict of hand-computed ``agg_*`` values. That dict is the
   single source of truth for "what the right answer is" for this pattern;
   ``tests/pipeline/test_synthetic_agg_e2e.py`` and the dashboard display
   check (``tests/dashboard_synthetic_display_test.py``) both import it
   instead of each re-deriving their own expected numbers.

3. ``high_frequency_timetable`` — a timetable of four routes whose scheduled
   headway figures and high-frequency class are hand-computed, with a day of
   departures so analyze judges that day by it. It is not a delay pattern, so
   it is not in ``ALL_PATTERNS``.

Add new patterns as new functions returning ``SyntheticPattern`` — do not
grow the existing three into a single parameterized mega-fixture; the whole
point of separate named functions is that a fourth pattern (e.g.
multi-route, multi-day) can be added without restructuring the existing
ones or their callers.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

# ISODOW helper for the fixed dates below (see `date`/`dow` on each pattern) —
# `date -d 2026-06-01 +%u` => 1 (Monday). Kept as a literal, not computed via
# stdlib, because these are meant to be independently hand-verifiable values,
# not values re-derived by the same kind of code under test.


def build_static_zip(
    tmp_path,
    *,
    stops_rows: list[str] | None = None,
    trips_rows: list[str] | None = None,
    routes_rows: list[str] | None = None,
    stop_times_rows: list[str] | None = None,
    routes_jp_rows: list[str] | None = None,
    calendar_rows: list[str] | None = None,
    filename: str = "test_static.zip",
    trips_header: str = "trip_id,route_id,trip_headsign,shape_id",
) -> str:
    """Build a minimal GTFS Static zip for testing.

    Each of stops.txt/trips.txt/routes.txt/stop_times.txt/routes_jp.txt/
    calendar.txt is included only when its *_rows arg is not None; a
    calendar.txt row reads ``service_id,monday,...,sunday,start_date,end_date``,
    and a trips.txt row *trips_header*'s columns.
    ``stop_times.txt`` lets
    synthetic RT `updates` rows join to a real stop_id/stop_sequence pair the
    same way ``pipeline/analyze.py``'s has_static path does in production.
    ``routes_jp.txt`` is the GTFS-JP route extension, whose rows read
    ``route_id,route_update_date,origin_stop,via_stop,destination_stop``.
    """
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        if stops_rows is not None:
            content = "stop_id,stop_name,stop_lat,stop_lon\n" + "\n".join(stops_rows)
            zf.writestr("stops.txt", content)
        if trips_rows is not None:
            content = f"{trips_header}\n" + "\n".join(trips_rows)
            zf.writestr("trips.txt", content)
        if routes_rows is not None:
            content = "route_id,route_short_name\n" + "\n".join(routes_rows)
            zf.writestr("routes.txt", content)
        if stop_times_rows is not None:
            content = "trip_id,stop_sequence,stop_id,arrival_time,departure_time\n" + "\n".join(stop_times_rows)
            zf.writestr("stop_times.txt", content)
        if routes_jp_rows is not None:
            content = "route_id,route_update_date,origin_stop,via_stop,destination_stop\n" + "\n".join(routes_jp_rows)
            zf.writestr("routes_jp.txt", content)
        if calendar_rows is not None:
            content = (
                "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
                + "\n".join(calendar_rows)
            )
            zf.writestr("calendar.txt", content)
    zip_path = tmp_path / filename
    zip_path.write_bytes(buf.getvalue())
    return str(zip_path)


@dataclass(frozen=True)
class SyntheticPattern:
    """One named, self-contained synthetic dataset.

    ``update_rows`` are ready to pass straight to
    ``pipeline.clickhouse.insert_updates(ch_client, agency_id, pattern.update_rows)``
    — each tuple is ``(file_name, captured_at, trip_id, service_type,
    scheduled_time, route_code, stop_sequence, dep_delay)``, matching
    ``pipeline.clickhouse.UPDATE_COLUMNS`` minus the ``agency_id`` that
    ``insert_updates`` itself prepends. ``captured_at`` is an ISO-8601 UTC
    string (``...Z``) — the same explicit-UTC-string convention already used
    by ``tests/api/test_api_map.py``'s direct ``insert_updates`` calls, which
    sidesteps clickhouse-connect resolving a *naive* datetime via the
    process-local host timezone (see ``pipeline/strategies/_pb.py``'s ``_ts``
    docstring).

    ``expected`` maps agg table name -> a dict of the hand-computed column
    values a row for this pattern's ``route_code``/``stop_id`` must have
    after ``analyze()`` runs. All delay values are chosen so every ratio in
    ``expected`` reduces to a clean, exactly-representable number (no
    recurring binary fractions), so equality assertions don't need a
    tolerance.
    """

    name: str
    route_code: str
    stop_id: str
    stop_name: str
    date: str  # service date "YYYY-MM-DD" every row lands on
    dow: int  # ISODOW of `date` (1=Mon..7=Sun)
    scheduled_time: str  # "HH:MM:SS"
    time_band: str  # matches api.range.time_band_case_sql's bucket for scheduled_time
    service_type: str
    routes_rows: list[str]
    stops_rows: list[str]
    trips_rows: list[str]
    stop_times_rows: list[str]
    update_rows: list[tuple]
    expected: dict


def load_pattern_static(pattern: SyntheticPattern, tmp_path, agency_id, pg_conn, ch_client) -> None:
    """Build and load *pattern*'s static fragment via ``pipeline.static_loader.load_static``."""
    from pipeline.static_loader import load_static

    zip_path = build_static_zip(
        tmp_path,
        stops_rows=pattern.stops_rows,
        trips_rows=pattern.trips_rows,
        routes_rows=pattern.routes_rows,
        stop_times_rows=pattern.stop_times_rows,
        filename=f"{pattern.name}_static.zip",
    )
    load_static(zip_path, agency_id, pg_conn, ch_client=ch_client)


def insert_pattern_updates(pattern: SyntheticPattern, ch_client, agency_id: int) -> int:
    """Insert *pattern*'s synthetic ``updates`` rows into ClickHouse."""
    from pipeline.clickhouse import insert_updates

    return insert_updates(ch_client, agency_id, pattern.update_rows)


def run_pattern(pattern: SyntheticPattern, tmp_path, pg_conn, agency_id, ch_client) -> None:
    """Seed *pattern* end-to-end and build its aggregates: load the static
    fragment, insert the synthetic RT updates, then run ``analyze()``.

    The shared "seed one pattern -> run analyze()" sequence originally
    duplicated between ``tests/pipeline/test_synthetic_agg_e2e.py``'s
    ``_run_pattern`` and ``tests/dashboard_synthetic_display_test.py``'s
    ``seeded_agencies`` fixture (which additionally has to insert its own
    ``agencies`` row per pattern — that part stays at each call site since
    it isn't part of the pattern-seeding sequence itself).
    """
    from pipeline.analyze import analyze

    load_pattern_static(pattern, tmp_path, agency_id, pg_conn, ch_client)
    insert_pattern_updates(pattern, ch_client, agency_id)
    analyze(agency_id, pg_conn, ch_client)


# UTC 2026-05-31T19:00:00 == JST 2026-06-01T04:00:00 (JST = UTC+9), the moment
# service day 2026-06-01 begins (`pipeline.service_day`). Pinned to that instant
# so the whole 86400s of the service day is available as headroom below.
_TS_BASE = datetime(2026, 5, 31, 19, 0, 0, tzinfo=timezone.utc)
_JST = timezone(timedelta(hours=9))


def _ts(offset: int) -> str:
    """captured_at string for the *offset*-th synthetic row (offset in seconds).

    All patterns share the same UTC base instant (`_TS_BASE`, 04:00 JST: the
    moment the service day turns over, see `pipeline.service_day`),
    each row `offset` seconds after it, so every row gets a distinct, ordered
    `captured_at`. `offset` must stay under 86400 (24h) so the service date
    never rolls over past `_TS_BASE`'s day (which would split a pattern's
    rows across two `date` values and break its hand-computed expectations) —
    comfortably above any pattern size in practice, unlike a hardcoded 2-digit
    seconds field, which would silently produce malformed ISO-8601 past 60 rows.
    """
    return (_TS_BASE + timedelta(seconds=offset)).strftime("%Y-%m-%dT%H:%M:%SZ")


def uniform_delays() -> SyntheticPattern:
    """Pattern (a): uniform delays across every trip on one route.

    25 distinct trips, each observed exactly once, all with the same 30s
    departure delay. The mean, on-time rate, and every count-style column
    below are trivial arithmetic on a single repeated value.

    p50_min/p90_min are still worth calling out even though they're trivial
    here: `agg_route_stats`'s percentile columns are built from Postgres's
    `PERCENTILE_DISC(fraction) WITHIN GROUP (ORDER BY dep_delay)` (see
    `pipeline/analyze.py`), which picks the smallest observed value whose
    cumulative distribution is >= the target fraction. When EVERY row in the
    partition is tied at the same value, that value's cumulative distribution
    is 1.0 for both fractions, so p50/p90 both resolve to the tied value
    (0.5 min here) rather than NULL — unlike this codebase's prior hand-rolled
    `PERCENT_RANK()`-based formula, which gave every tied row the same rank
    and so matched zero rows for a fully-tied partition.
    """
    n = 25
    delay_sec = 30
    route_code = "SYN_UNIFORM"
    stop_id = "SYN_S_UNIFORM"
    stop_name = "均一テスト停留所"
    date = "2026-06-01"
    dow = 1
    scheduled_time = "08:00:00"
    time_band = "morning"
    service_type = "平日"

    trip_ids = [f"{route_code}_T{i}" for i in range(n)]
    routes_rows = [f"{route_code},均一テスト系統"]
    stops_rows = [f"{stop_id},{stop_name},40.0,140.0"]
    trips_rows = [f"{tid},{route_code},," for tid in trip_ids]
    stop_times_rows = [f"{tid},1,{stop_id},{scheduled_time},{scheduled_time}" for tid in trip_ids]
    update_rows = [
        (f"{route_code}_{i}.pb", _ts(i), tid, service_type, scheduled_time, route_code, 1, delay_sec)
        for i, tid in enumerate(trip_ids)
    ]

    expected = {
        "agg_route_stats": {
            "avg_min": 0.5,
            "p50_min": 0.5,  # see docstring: fully-tied partition -> the tied value
            "p90_min": 0.5,
            "late_5min_plus": 0,
            "on_time_pct": 100.0,
            "late5_pct": 0.0,
            "samples": n,
        },
        "agg_route_hour": {"avg_min": 0.5, "p50_min": 0.5, "p90_min": 0.5, "samples": n},
        "agg_route_hour_dow": {"avg_min": 0.5, "samples": n},
        "agg_daily_trend": {"avg_min": 0.5, "samples": n},
        "agg_route_daily": {
            "avg_delay_sec": 30,
            "worst_delay_sec": 30,
            "trips_observed": n,
            "samples": n,
        },
        "agg_hour_daily": {"hour": 8, "avg_min": 0.5, "samples": n},
        "agg_stop_daily": {"delay_sum": n * delay_sec, "samples": n},
        "agg_stop_routes": {"route_codes": route_code},
        "agg_feed_health": {"raw_samples": n, "clamp_count": 0},
    }

    return SyntheticPattern(
        name="uniform_delays",
        route_code=route_code,
        stop_id=stop_id,
        stop_name=stop_name,
        date=date,
        dow=dow,
        scheduled_time=scheduled_time,
        time_band=time_band,
        service_type=service_type,
        routes_rows=routes_rows,
        stops_rows=stops_rows,
        trips_rows=trips_rows,
        stop_times_rows=stop_times_rows,
        update_rows=update_rows,
        expected=expected,
    )


def outlier_spike() -> SyntheticPattern:
    """Pattern (b): one clear outlier trip amid otherwise-uniform data.

    24 trips at a 30s delay, plus 1 trip spiking to 600s (10 min — well
    under ``MAX_PLAUSIBLE_DELAY_SEC`` (7200s), so it is a real outlier, not a
    clamped/excluded implausible spike). With 24 of 25 values tied at the
    minimum, the 30s value's cumulative distribution is 24/25 = 0.96, which
    already clears both the 0.5 and 0.9 fractions — so Postgres's
    ``PERCENTILE_DISC()`` puts BOTH p50 and p90 at the tied minimum (0.5 min),
    the true statistical median/90th-percentile of a spike-dominated sample,
    not the outlier itself. This doubles as a percentile mechanics regression
    check, not just a mean/outlier check.
    """
    n = 25
    normal_delay_sec = 30
    spike_delay_sec = 600
    route_code = "SYN_SPIKE"
    stop_id = "SYN_S_SPIKE"
    stop_name = "外れ値テスト停留所"
    date = "2026-06-01"
    dow = 1
    scheduled_time = "08:00:00"
    time_band = "morning"
    service_type = "平日"

    trip_ids = [f"{route_code}_T{i}" for i in range(n)]
    routes_rows = [f"{route_code},外れ値テスト系統"]
    stops_rows = [f"{stop_id},{stop_name},40.1,140.1"]
    trips_rows = [f"{tid},{route_code},," for tid in trip_ids]
    stop_times_rows = [f"{tid},1,{stop_id},{scheduled_time},{scheduled_time}" for tid in trip_ids]

    delays = [normal_delay_sec] * (n - 1) + [spike_delay_sec]
    update_rows = [
        (f"{route_code}_{i}.pb", _ts(i), tid, service_type, scheduled_time, route_code, 1, delay)
        for i, (tid, delay) in enumerate(zip(trip_ids, delays, strict=True))
    ]

    total_delay_sec = normal_delay_sec * (n - 1) + spike_delay_sec  # 720 + 600 = 1320
    avg_delay_sec = total_delay_sec / n  # 52.8

    expected = {
        "agg_route_stats": {
            "avg_min": 0.88,  # round(52.8 / 60, 2)
            "p50_min": 0.5,  # tied-minimum dominates the distribution, see docstring
            "p90_min": 0.5,
            "late_5min_plus": 1,  # only the 600s spike exceeds 300s
            "on_time_pct": 96.0,  # 24/25 <= 60s
            "late5_pct": 4.0,  # 1/25 > 300s
            "samples": n,
        },
        "agg_route_hour": {"avg_min": 0.88, "p50_min": 0.5, "p90_min": 0.5, "samples": n},
        "agg_route_hour_dow": {"avg_min": 0.88, "samples": n},
        "agg_daily_trend": {"avg_min": 0.88, "samples": n},
        "agg_route_daily": {
            "avg_delay_sec": round(avg_delay_sec),  # ROUND(52.8)::int = 53
            "worst_delay_sec": spike_delay_sec,
            "trips_observed": n,
            "samples": n,
        },
        "agg_hour_daily": {"hour": 8, "avg_min": 0.88, "samples": n},
        "agg_stop_daily": {"delay_sum": total_delay_sec, "samples": n},
        "agg_stop_routes": {"route_codes": route_code},
        "agg_feed_health": {"raw_samples": n, "clamp_count": 0},
    }

    return SyntheticPattern(
        name="outlier_spike",
        route_code=route_code,
        stop_id=stop_id,
        stop_name=stop_name,
        date=date,
        dow=dow,
        scheduled_time=scheduled_time,
        time_band=time_band,
        service_type=service_type,
        routes_rows=routes_rows,
        stops_rows=stops_rows,
        trips_rows=trips_rows,
        stop_times_rows=stop_times_rows,
        update_rows=update_rows,
        expected=expected,
    )


def null_delays() -> SyntheticPattern:
    """Pattern (c): a route with some NULL/missing delay observations.

    22 trips carry a real 60s delay; 3 more trips carry a NULL `dep_delay`
    (an arrival-only StopTimeUpdate, or a degraded poll — see
    ``pipeline/db.py``'s ``build_dedup_ch_sql`` docstring). The shared dedup
    builder filters ``dep_delay IS NOT NULL`` before every delay-averaging
    aggregate, so those 3 rows must be excluded from every sample
    count/average below (22, not 25) without aborting `analyze()` — this
    exercises the pipeline's null-handling, not just its arithmetic.
    `agg_stop_routes` is intentionally NOT asserted to differ from the other
    two patterns: it is sourced from an unfiltered raw-key scan (see
    ``pipeline/analyze.py``), so it would show the same `route_codes` value
    with or without the NULL rows — a separate existing regression test
    (``test_analyze_agg_stop_routes_keeps_route_with_only_null_delay_observations``)
    already covers the case where EVERY observation for a key is NULL.

    The 22 valid observations are also all tied at the same 60s delay, so
    `agg_route_stats`/`agg_route_hour`'s p50_min/p90_min resolve to that tied
    value (1.0 min) for the same reason documented on `uniform_delays`
    above — not because of the NULL rows, but because the surviving
    (non-NULL) subset is itself uniform.
    """
    n_valid = 22
    n_null = 3
    n = n_valid + n_null
    delay_sec = 60
    route_code = "SYN_NULLMIX"
    stop_id = "SYN_S_NULLMIX"
    stop_name = "欠測テスト停留所"
    date = "2026-06-01"
    dow = 1
    scheduled_time = "08:00:00"
    time_band = "morning"
    service_type = "平日"

    trip_ids = [f"{route_code}_T{i}" for i in range(n)]
    routes_rows = [f"{route_code},欠測テスト系統"]
    stops_rows = [f"{stop_id},{stop_name},40.2,140.2"]
    trips_rows = [f"{tid},{route_code},," for tid in trip_ids]
    stop_times_rows = [f"{tid},1,{stop_id},{scheduled_time},{scheduled_time}" for tid in trip_ids]

    delays: list[int | None] = [delay_sec] * n_valid + [None] * n_null
    update_rows = [
        (f"{route_code}_{i}.pb", _ts(i), tid, service_type, scheduled_time, route_code, 1, delay)
        for i, (tid, delay) in enumerate(zip(trip_ids, delays, strict=True))
    ]

    expected = {
        "agg_route_stats": {
            "avg_min": 1.0,
            "p50_min": 1.0,  # see docstring: the valid subset is itself fully tied
            "p90_min": 1.0,
            "late_5min_plus": 0,
            "on_time_pct": 100.0,
            "late5_pct": 0.0,
            "samples": n_valid,
        },
        "agg_route_hour": {"avg_min": 1.0, "p50_min": 1.0, "p90_min": 1.0, "samples": n_valid},
        "agg_route_hour_dow": {"avg_min": 1.0, "samples": n_valid},
        "agg_daily_trend": {"avg_min": 1.0, "samples": n_valid},
        "agg_route_daily": {
            "avg_delay_sec": delay_sec,
            "worst_delay_sec": delay_sec,
            "trips_observed": n_valid,
            "samples": n_valid,
        },
        "agg_hour_daily": {"hour": 8, "avg_min": 1.0, "samples": n_valid},
        "agg_stop_daily": {"delay_sum": n_valid * delay_sec, "samples": n_valid},
        "agg_stop_routes": {"route_codes": route_code},
        "agg_feed_health": {"raw_samples": n_valid, "clamp_count": 0},
    }

    return SyntheticPattern(
        name="null_delays",
        route_code=route_code,
        stop_id=stop_id,
        stop_name=stop_name,
        date=date,
        dow=dow,
        scheduled_time=scheduled_time,
        time_band=time_band,
        service_type=service_type,
        routes_rows=routes_rows,
        stops_rows=stops_rows,
        trips_rows=trips_rows,
        stop_times_rows=stop_times_rows,
        update_rows=update_rows,
        expected=expected,
    )


# All patterns, for callers that iterate every pattern rather than naming one.
ALL_PATTERNS = (uniform_delays, outlier_spike, null_delays)


@dataclass(frozen=True)
class SyntheticTimetable:
    """A self-contained static timetable whose routes' scheduled headways are
    hand-computed, loaded under the version name *stem*, with *update_rows*
    (``pipeline.clickhouse.UPDATE_COLUMNS`` minus ``agency_id``) departing on
    *date*, so analyze judges that day by this timetable.

    ``expected`` maps each route_code to its figures under the timetable's one
    service: ``median_sec``, ``sum_sec`` and ``sumsq_sec2`` of its gaps,
    ``frequency``, what the high-frequency test reads as
    ``(covered_sec, total_sec, median_run_hours)``
    (``pipeline.headways.FrequencyInputs``), and ``is_high_frequency``.
    """

    name: str
    stem: str
    date: str
    routes_rows: list[str]
    stops_rows: list[str]
    trips_rows: list[str]
    stop_times_rows: list[str]
    calendar_rows: list[str]
    update_rows: list[tuple]
    expected: dict[str, dict]


def load_timetable(timetable: SyntheticTimetable, tmp_path, pg_conn, agency_id, ch_client) -> None:
    """Make the agency a static_join one and load *timetable*, which archives it."""
    from pipeline.static_loader import load_static

    with pg_conn.cursor() as cur:
        cur.execute("UPDATE agencies SET ingest_strategy = 'static_join' WHERE agency_id = %s", (agency_id,))
    pg_conn.commit()
    zip_path = build_static_zip(
        tmp_path,
        stops_rows=timetable.stops_rows,
        trips_rows=timetable.trips_rows,
        routes_rows=timetable.routes_rows,
        stop_times_rows=timetable.stop_times_rows,
        calendar_rows=timetable.calendar_rows,
        filename=f"{timetable.stem}.zip",
        trips_header="trip_id,route_id,service_id",
    )
    load_static(zip_path, agency_id, pg_conn, ch_client=ch_client)


def run_timetable(timetable: SyntheticTimetable, tmp_path, pg_conn, agency_id, ch_client) -> None:
    """Load *timetable* (:func:`load_timetable`), insert its departures, then run ``analyze()``."""
    from pipeline.analyze import analyze
    from pipeline.clickhouse import insert_updates

    load_timetable(timetable, tmp_path, pg_conn, agency_id, ch_client)
    insert_updates(ch_client, agency_id, timetable.update_rows)
    analyze(agency_id, pg_conn, ch_client)


def _clock_sec(clock: str) -> int:
    hours, minutes, seconds = (int(part) for part in clock.split(":"))
    return hours * 3600 + minutes * 60 + seconds


def _sec_clock(sec: int) -> str:
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def high_frequency_timetable() -> SyntheticTimetable:
    """Four routes, every trip under service WD (every day of 2026), calling at
    stop A, then two minutes later at B, then ten minutes after A at its
    terminus Z, where no one boards and no gap is read. B's times stay in A's
    hour, so A and B have the same gaps and the same frequent hours: each
    route's figures are twice one stop's.

    A route is high-frequency when gaps of 12 minutes or less cover half of
    its scheduled gap time or more, and its stops' median run of consecutive
    hours with five departures or more lasts three hours or more.

    - SYN_HF_BURST, a peak-only burst: every 12 min from 05:30 to 06:30, then
      17:40. At each stop, five gaps of 720 s and one of 40,200 s: coverage
      3,600 / 43,800, and three departures in hours 5 and 6, so no frequent
      hour. Not high-frequency, though its median gap is 720 s.
    - SYN_HF_ALLDAY: every 12 min from 07:00 to 09:48, then every 30 min to
      11:48. At each stop, 14 gaps of 720 s and four of 1,800 s: coverage
      10,080 / 17,280, and five departures in each of hours 7, 8 and 9, a run
      of three. High-frequency, at the span's edge.
    - SYN_HF_RUSH: every 15 min from 06:00 to 07:45, every 10 min to 09:50,
      every 20 min from 10:10 to 11:50. At each stop, eight gaps of 900 s,
      eleven of 600 s and six of 1,200 s: coverage 6,600 / 21,000, and six
      departures in hours 8 and 9 only, a run of two. Not high-frequency;
      its median gap is 900 s.
    - SYN_HF_NIGHT, the clock's edges: from A at 06:00, 07:00, then every 12
      min from 23:00 to 25:48, two trips leaving at 23:36 and two of the
      times written below the 04:00 cutover (00:12 and 01:24, read as 24:12
      and 25:24); only the 23:00 trip calls at B, so B has one departure. A
      has gaps of 3,600 s, 57,600 s and 14 of 720 s, five distinct departures
      in each of hours 23, 24 and 25, a run of three; B has no gap and a run
      of 0, so the median run is 1.5. Not high-frequency, though its median
      gap is 720 s. Read with the terminus, the median run would be 3.

    Each route departs A twice on time on 2026-06-01: its first two trips.
    """
    from pipeline.clickhouse import UPDATE_COLUMNS

    stem = "synthetic_high_frequency"
    day = "2026-06-01"
    service = "WD"
    stop_a, stop_b, terminus = "SYN_HF_A", "SYN_HF_B", "SYN_HF_Z"

    def every(first: str, last: str, minutes: int) -> list[str]:
        return [_sec_clock(sec) for sec in range(_clock_sec(first), _clock_sec(last) + 1, minutes * 60)]

    night = ["06:00:00", "07:00:00", *every("23:00:00", "25:48:00", 12), "23:36:00"]
    night = [{"24:12:00": "00:12:00", "25:24:00": "01:24:00"}.get(clock, clock) for clock in night]
    timetables = {
        "SYN_HF_BURST": [*every("05:30:00", "06:30:00", 12), "17:40:00"],
        "SYN_HF_ALLDAY": [*every("07:00:00", "09:48:00", 12), *every("10:18:00", "11:48:00", 30)],
        "SYN_HF_RUSH": [
            *every("06:00:00", "07:45:00", 15),
            *every("08:00:00", "09:50:00", 10),
            *every("10:10:00", "11:50:00", 20),
        ],
        "SYN_HF_NIGHT": night,
    }

    def calls(route: str, clock: str) -> list[tuple[str, int]]:
        at = _clock_sec(clock)
        if route != "SYN_HF_NIGHT" or clock == "23:00:00":
            return [(stop_a, at), (stop_b, at + 120), (terminus, at + 600)]
        return [(stop_a, at), (terminus, at + 600)]

    trips_rows, stop_times_rows, update_rows = [], [], []
    service_day = datetime.fromisoformat(day).replace(tzinfo=_JST)
    for route, clocks in timetables.items():
        for i, clock in enumerate(clocks):
            trip = f"{route}_T{i:02d}"
            trips_rows.append(f"{trip},{route},{service}")
            stop_times_rows += [
                f"{trip},{sequence},{stop},{_sec_clock(sec)},{_sec_clock(sec)}"
                for sequence, (stop, sec) in enumerate(calls(route, clock), start=1)
            ]
            if i < 2:
                at = _clock_sec(clock)
                values = dict.fromkeys(UPDATE_COLUMNS[1:])
                values.update(
                    file_name=f"{stem}/{trip}.pb",
                    captured_at=(service_day + timedelta(seconds=at - 60))
                    .astimezone(timezone.utc)
                    .strftime("%Y-%m-%dT%H:%M:%SZ"),
                    trip_id=trip,
                    scheduled_time=clock,
                    route_code=route,
                    stop_sequence=1,
                    stop_id=stop_a,
                    dep_delay=0,
                    scheduled_sec=at,
                    static_version_id=stem,
                )
                update_rows.append(tuple(values[column] for column in UPDATE_COLUMNS[1:]))

    expected = {
        "SYN_HF_BURST": {
            "median_sec": 720.0,
            "sum_sec": 2 * (5 * 720 + 40_200),
            "sumsq_sec2": 2 * (5 * 720**2 + 40_200**2),
            "frequency": (2 * 3_600, 2 * 43_800, 0),
            "is_high_frequency": False,
        },
        "SYN_HF_ALLDAY": {
            "median_sec": 720.0,
            "sum_sec": 2 * (14 * 720 + 4 * 1_800),
            "sumsq_sec2": 2 * (14 * 720**2 + 4 * 1_800**2),
            "frequency": (2 * 10_080, 2 * 17_280, 3),
            "is_high_frequency": True,
        },
        "SYN_HF_RUSH": {
            "median_sec": 900.0,
            "sum_sec": 2 * (8 * 900 + 11 * 600 + 6 * 1_200),
            "sumsq_sec2": 2 * (8 * 900**2 + 11 * 600**2 + 6 * 1_200**2),
            "frequency": (2 * 6_600, 2 * 21_000, 2),
            "is_high_frequency": False,
        },
        "SYN_HF_NIGHT": {
            "median_sec": 720.0,
            "sum_sec": 3_600 + 57_600 + 14 * 720,
            "sumsq_sec2": 3_600**2 + 57_600**2 + 14 * 720**2,
            "frequency": (10_080, 71_280, 1.5),
            "is_high_frequency": False,
        },
    }
    return SyntheticTimetable(
        name="high_frequency_timetable",
        stem=stem,
        date=day,
        routes_rows=[f"{route},{route[7:]}" for route in timetables],
        stops_rows=[
            f"{stop_a},高頻度テスト停留所A,40.3,140.3",
            f"{stop_b},高頻度テスト停留所B,40.31,140.31",
            f"{terminus},高頻度テスト終点,40.32,140.32",
        ],
        trips_rows=trips_rows,
        stop_times_rows=stop_times_rows,
        calendar_rows=[f"{service},1,1,1,1,1,1,1,20260101,20261231"],
        update_rows=update_rows,
        expected=expected,
    )

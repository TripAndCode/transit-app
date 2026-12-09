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
from datetime import date as date_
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
        "agg_route_stop_daily": {
            "delay_sum": n * delay_sec,
            "samples": n,
            "on_time_count": n,  # 30s <= 60s
            "late5_count": 0,
            "early_count": 0,
        },
        "agg_stop_routes": {"route_codes": route_code},
        "agg_feed_health": {"raw_samples": n, "clamp_count": 0},
        "trip_departures": {"rows": n, "trips": n, "delay_sum": n * delay_sec, "scheduled_secs": [8 * 3600]},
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
        "agg_route_stop_daily": {
            "delay_sum": total_delay_sec,
            "samples": n,
            "on_time_count": n - 1,  # the 600s spike is the one departure past 60s
            "late5_count": 1,  # and past 300s
            "early_count": 0,
        },
        "agg_stop_routes": {"route_codes": route_code},
        "agg_feed_health": {"raw_samples": n, "clamp_count": 0},
        "trip_departures": {"rows": n, "trips": n, "delay_sum": total_delay_sec, "scheduled_secs": [8 * 3600]},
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
        "agg_route_stop_daily": {
            "delay_sum": n_valid * delay_sec,
            "samples": n_valid,
            "on_time_count": n_valid,  # 60s is on time: the late edge is inclusive
            "late5_count": 0,
            "early_count": 0,
        },
        "agg_stop_routes": {"route_codes": route_code},
        "agg_feed_health": {"raw_samples": n_valid, "clamp_count": 0},
        # A departure with no delay is not kept.
        "trip_departures": {
            "rows": n_valid,
            "trips": n_valid,
            "delay_sum": n_valid * delay_sec,
            "scheduled_secs": [8 * 3600],
        },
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
class ExperimentFixture:
    """A 実証運行 experiment's whole operation, with a timetable change inside
    its own period, for pipeline.reports.experiments end to end.

    Two operators. Operator 1 runs the treated route T, the control route C
    and a feeder F that is no member; its timetable A is in force until the
    third day of the experiment, and timetable B from then on. Operator 2 runs
    one control route X under one timetable. F and X call at one hub, F at
    stop HUB1 and X at HUB2 forty metres away, so the places make them one.

    The pre-period is the seven days before the experiment, all under A; the
    experiment runs seven days, two under A and five under B. Every planned
    trip of T, C and X is observed once, at its first stop, 30 s late (on time)
    or 420 s late (late under either preset); F is never observed.

    ``zips`` maps each operator (1, 2) to its timetables' (stem, files) in load
    order; ``update_rows`` maps each to its ``insert_updates`` rows.
    ``expected`` holds the comparison's hand-computed figures, derived in
    :func:`experiment_timetable_change`'s comments.
    """

    pre_first: date_
    start: date_
    change: date_
    end: date_
    zips: dict[int, list[tuple[str, dict[str, str]]]]
    update_rows: dict[int, list[tuple]]
    expected: dict


def _experiment_files(first: date_, last: date_, trips: dict[str, tuple[str, list[str]]], stops: str) -> dict:
    """A timetable's files: *trips* maps route_id to (first stop, departures
    from it, ``HH:MM``); each trip runs to that route's second stop 10 minutes
    later, every day from *first* to *last*."""

    def clock(hhmm: str, plus: int) -> str:
        hh, mm = (int(x) for x in hhmm.split(":"))
        total = hh * 60 + mm + plus
        return f"{total // 60:02d}:{total % 60:02d}:00"

    trip_rows, time_rows = [], []
    for route, (stop, departures) in trips.items():
        for departs in departures:
            trip_id = f"{route}_{departs.replace(':', '')}"
            trip_rows.append(f"{trip_id},{route},ALL")
            time_rows.append(f"{trip_id},1,{stop},{clock(departs, 0)},{clock(departs, 0)}")
            time_rows.append(f"{trip_id},2,{route}_END,{clock(departs, 10)},{clock(departs, 10)}")
    return {
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n" + stops,
        "routes.txt": "route_id,route_short_name\n" + "\n".join(f"{r},{r}" for r in trips),
        "trips.txt": "trip_id,route_id,service_id\n" + "\n".join(trip_rows),
        "stop_times.txt": "trip_id,stop_sequence,stop_id,arrival_time,departure_time\n" + "\n".join(time_rows),
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
        f"ALL,1,1,1,1,1,1,1,{first:%Y%m%d},{last:%Y%m%d}",
        "feed_info.txt": "feed_publisher_name,feed_publisher_url,feed_lang,feed_start_date,feed_end_date\n"
        f"test,https://example.com,ja,{first:%Y%m%d},{last:%Y%m%d}",
    }


def _every(first: str, minutes: int, n: int) -> list[str]:
    hh, mm = (int(x) for x in first.split(":"))
    return [f"{(hh * 60 + mm + minutes * k) // 60:02d}:{(hh * 60 + mm + minutes * k) % 60:02d}" for k in range(n)]


def experiment_timetable_change(last_day: date_) -> ExperimentFixture:
    """The experiment of :class:`ExperimentFixture`, its last day *last_day*
    (a closed JST day)."""
    end = last_day
    start = end - timedelta(days=6)
    change = start + timedelta(days=2)
    pre_first = start - timedelta(days=7)
    jst = timezone(timedelta(hours=9))

    # T: 60 trips a day under A (every 15 min from 05:00), 80 under B (every
    # 12 min). C: 60 a day under both. X: one, at 12:00.
    t_a, t_b, c_all = _every("05:00", 15, 60), _every("05:00", 12, 80), _every("05:05", 15, 60)
    # F at the hub: hourly 06:00-15:00 under A; under B, half-hourly early,
    # then 10:00, 11:00, 14:00, 15:00, 16:00, leaving 11:00-14:00 empty.
    f_a = _every("06:00", 60, 10)
    f_b = [*_every("06:00", 30, 7), "10:00", "11:00", "14:00", "15:00", "16:00"]
    stops_1 = "\n".join(
        [
            "HUB1,実験ハブ,34.40000,132.45000",
            "T1,T起点,34.41,132.41",
            "C1,C起点,34.42,132.42",
            "T_END,T終点,34.43,132.43",
            "C_END,C終点,34.44,132.44",
            "F_END,F終点,34.45,132.45",
        ]
    )
    stops_2 = "HUB2,実験ハブ,34.40036,132.45000\nX_END,X終点,34.46,132.46"
    far = end + timedelta(days=365)
    zips = {
        1: [
            (
                f"gtfs_static_{pre_first - timedelta(days=30):%Y%m%d}",
                _experiment_files(
                    pre_first - timedelta(days=30),
                    far,
                    {"T": ("T1", t_a), "C": ("C1", c_all), "F": ("HUB1", f_a)},
                    stops_1,
                ),
            ),
            (
                f"gtfs_static_{change - timedelta(days=5):%Y%m%d}",
                _experiment_files(change, far, {"T": ("T1", t_b), "C": ("C1", c_all), "F": ("HUB1", f_b)}, stops_1),
            ),
        ],
        2: [
            (
                f"gtfs_static_{pre_first - timedelta(days=30):%Y%m%d}",
                _experiment_files(pre_first - timedelta(days=30), far, {"X": ("HUB2", ["12:00"])}, stops_2),
            )
        ],
    }

    def rows(route: str, stop: str, day: date_, departures: list[str], late: set[int]) -> list[tuple]:
        out = []
        for k, departs in enumerate(departures):
            hh, mm = (int(x) for x in departs.split(":"))
            scheduled = datetime(day.year, day.month, day.day, hh, mm, tzinfo=jst)
            captured = (scheduled - timedelta(minutes=1)).astimezone(timezone.utc)
            out.append(
                (
                    f"{route}_{day:%Y%m%d}_{k}.pb",
                    captured.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    f"{route}_{departs.replace(':', '')}",
                    "ALL",
                    f"{departs}:00",
                    route,
                    1,
                    420 if k in late else 30,
                    stop,
                )
            )
        return out

    pre_days = [pre_first + timedelta(days=i) for i in range(7)]
    during_days = [start + timedelta(days=i) for i in range(7)]
    # Late trips: T pre 3 a day (21 of 420); T during 13 in all, on its last
    # day under B (13 of 520); C pre none; C during 3 a day (21 of 420).
    updates_1: list[tuple] = []
    for day in pre_days:
        updates_1 += rows("T", "T1", day, t_a, {0, 1, 2})
        updates_1 += rows("C", "C1", day, c_all, set())
    for day in during_days:
        updates_1 += rows("T", "T1", day, t_a if day < change else t_b, set(range(13)) if day == end else set())
        updates_1 += rows("C", "C1", day, c_all, {0, 1, 2})
    updates_2 = [r for day in pre_days + during_days for r in rows("X", "HUB2", day, ["12:00"], set())]

    expected = {
        # Each trip observed once: on time / observed, to one decimal.
        "on_time_pct": {
            ("T", "pre"): 95.0,  # 399 / 420
            ("T", "during"): 97.5,  # 507 / 520: 2 days x 60 + 5 x 80
            ("C", "pre"): 100.0,  # 420 / 420
            ("C", "during"): 95.0,  # 399 / 420
        },
        # (30 s x on time + 420 s x late) / observed / 60, to one decimal.
        "avg_delay_min": {
            ("T", "pre"): 0.8,  # 20790 / 420 = 49.5 s = 0.825 min
            ("T", "during"): 0.7,  # 20670 / 520 = 39.75 s = 0.6625 min
            ("C", "pre"): 0.5,  # 30 s
            ("C", "during"): 0.8,  # 20790 / 420
        },
        "samples": {("T", "pre"): 420, ("T", "during"): 520, ("C", "pre"): 420, ("C", "during"): 420},
        # Planned trips over the days, per day, to one decimal: timetable A's
        # count before the change, B's from it.
        "planned_trips_per_day": {
            ("T", "pre"): 60.0,  # 420 / 7
            ("T", "during"): 74.3,  # (2 x 60 + 5 x 80) / 7 = 520 / 7
            ("C", "pre"): 60.0,
            ("C", "during"): 60.0,
            ("X", "pre"): 1.0,
            ("X", "during"): 1.0,
        },
        "planned_trips": {("T", "pre"): 420, ("T", "during"): 520},
        # Treated change minus control change, T against C.
        "on_time_pp": 7.5,  # (97.5 - 95.0) - (95.0 - 100.0)
        "avg_delay_min_did": -0.4,  # (0.7 - 0.8) - (0.8 - 0.5)
        "planned_did": {"C": 14.3, "X": 14.3},  # (74.3 - 60.0) - 0.0
        # X: seven trips a period, an interval far wider than the gate's 3 pp.
        "x_reason": "ci_wide",
        # Gap time at the hub over 10:00-16:00, stretches longer than an hour.
        # Under A, F leaves hourly 10:00-15:00 and X at 12:00: no stretch
        # longer than an hour (15:00 to the band's end is an hour exactly).
        # Under B, F leaves at 10:00, 11:00, 14:00, 15:00 and X at 12:00:
        # 12:00 to 14:00 is two hours; 11:00-12:00 is an hour exactly.
        "gap_hours_per_day": {
            "pre": 0.0,  # seven days under A
            "during": 1.43,  # two days under A, five under B: 5 x 2 h / 7 = 1.428...
        },
    }
    return ExperimentFixture(pre_first, start, change, end, zips, {1: updates_1, 2: updates_2}, expected)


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

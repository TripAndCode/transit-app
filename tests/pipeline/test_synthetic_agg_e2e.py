"""End-to-end test: synthetic GTFS static+RT fixtures -> analyze() -> agg_* tables.

The other pipeline tests either only exercise the *loading* step
(`test_static_loader.py`/`test_static_join.py`) or seed `updates` with
enough rows to produce SOME aggregate without checking its value is
numerically correct (`test_analyze.py`'s `_seed_updates`, whose delay values
are not chosen to make the resulting `avg_min`/percentiles easy to hand
verify). This module closes that gap: it loads a small synthetic GTFS
static schedule via `pipeline.static_loader.load_static`, inserts matching
synthetic `updates` rows directly into the throwaway ClickHouse, runs
`pipeline.analyze.analyze`, and asserts every touched `agg_*` row against
the hand-computed `expected` dict shipped with each pattern in
`tests.fixtures.synthetic_gtfs` — the single source of truth the dashboard
display check and the live-LLM numeric eval also assert against.
"""

from pipeline import agg_sql, scheduled_headways, static_archive, static_headways
from pipeline.headways import frequency_inputs
from tests.fixtures.synthetic_gtfs import (
    ALL_PATTERNS,
    SyntheticPattern,
    high_frequency_timetable,
    load_timetable,
    null_delays,
    outlier_spike,
    run_pattern,
    run_timetable,
    uniform_delays,
)
from tests.pipeline.ch_agg_helpers import normalized


def _assert_numeric(actual, expected, pattern_name: str, label: str, places: int = 2) -> None:
    """Compare a possibly-NULL numeric aggregate column against its expected value.

    `expected=None` asserts an actual NULL rather than crashing on
    `float(None)` — kept for generality even though none of this module's
    current patterns produce one: `agg_route_stats`/`agg_route_hour`'s
    `PERCENTILE_DISC()`-based p50/p90 always resolve to an observed value for
    any non-empty group (see `synthetic_gtfs.uniform_delays`'s docstring).
    """
    if expected is None:
        assert actual is None, f"{pattern_name}.{label}: expected NULL, got {actual!r}"
    else:
        assert round(float(actual), places) == expected, f"{pattern_name}.{label}"


def _assert_agg_route_stats(pattern: SyntheticPattern, pg_conn, agency_id) -> None:
    exp = pattern.expected["agg_route_stats"]
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT avg_min, p50_min, p90_min, late_5min_plus, on_time_pct, late5_pct, samples "
            "FROM agg_route_stats WHERE agency_id = %s AND route_code = %s AND service_type = %s",
            (agency_id, pattern.route_code, pattern.service_type),
        )
        row = cur.fetchone()
    assert row is not None, f"{pattern.name}: no agg_route_stats row"
    avg_min, p50_min, p90_min, late_5min_plus, on_time_pct, late5_pct, samples = row
    _assert_numeric(avg_min, exp["avg_min"], pattern.name, "avg_min")
    _assert_numeric(p50_min, exp["p50_min"], pattern.name, "p50_min")
    _assert_numeric(p90_min, exp["p90_min"], pattern.name, "p90_min")
    assert late_5min_plus == exp["late_5min_plus"], pattern.name
    _assert_numeric(on_time_pct, exp["on_time_pct"], pattern.name, "on_time_pct", places=1)
    _assert_numeric(late5_pct, exp["late5_pct"], pattern.name, "late5_pct", places=1)
    assert samples == exp["samples"], pattern.name


def _assert_agg_route_hour(pattern: SyntheticPattern, pg_conn, agency_id) -> None:
    exp = pattern.expected["agg_route_hour"]
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT scheduled_time, avg_min, p50_min, p90_min, samples FROM agg_route_hour "
            "WHERE agency_id = %s AND route_code = %s AND service_type = %s",
            (agency_id, pattern.route_code, pattern.service_type),
        )
        row = cur.fetchone()
    assert row is not None, f"{pattern.name}: no agg_route_hour row"
    scheduled_time, avg_min, p50_min, p90_min, samples = row
    assert normalized(scheduled_time) == pattern.scheduled_time, pattern.name
    _assert_numeric(avg_min, exp["avg_min"], pattern.name, "avg_min")
    _assert_numeric(p50_min, exp["p50_min"], pattern.name, "p50_min")
    _assert_numeric(p90_min, exp["p90_min"], pattern.name, "p90_min")
    assert samples == exp["samples"], pattern.name


def _assert_agg_route_hour_dow(pattern: SyntheticPattern, pg_conn, agency_id) -> None:
    exp = pattern.expected["agg_route_hour_dow"]
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT avg_min, samples FROM agg_route_hour_dow "
            "WHERE agency_id = %s AND route_code = %s AND service_type = %s AND dow = %s AND hour = 8",
            (agency_id, pattern.route_code, pattern.service_type, pattern.dow),
        )
        row = cur.fetchone()
    assert row is not None, f"{pattern.name}: no agg_route_hour_dow row"
    avg_min, samples = row
    assert round(float(avg_min), 2) == exp["avg_min"], pattern.name
    assert samples == exp["samples"], pattern.name


def _assert_agg_daily_trend(pattern: SyntheticPattern, pg_conn, agency_id) -> None:
    exp = pattern.expected["agg_daily_trend"]
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT avg_min, samples FROM agg_daily_trend "
            "WHERE agency_id = %s AND route_code = %s AND service_type = %s AND date = %s",
            (agency_id, pattern.route_code, pattern.service_type, pattern.date),
        )
        row = cur.fetchone()
    assert row is not None, f"{pattern.name}: no agg_daily_trend row"
    avg_min, samples = row
    assert round(float(avg_min), 2) == exp["avg_min"], pattern.name
    assert samples == exp["samples"], pattern.name


def _assert_agg_route_daily(pattern: SyntheticPattern, pg_conn, agency_id) -> None:
    exp = pattern.expected["agg_route_daily"]
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT avg_delay_sec, worst_delay_sec, trips_observed, samples FROM agg_route_daily "
            "WHERE agency_id = %s AND route_code = %s AND service_type = %s AND date = %s",
            (agency_id, pattern.route_code, pattern.service_type, pattern.date),
        )
        row = cur.fetchone()
    assert row is not None, f"{pattern.name}: no agg_route_daily row"
    avg_delay_sec, worst_delay_sec, trips_observed, samples = row
    assert avg_delay_sec == exp["avg_delay_sec"], pattern.name
    assert worst_delay_sec == exp["worst_delay_sec"], pattern.name
    assert trips_observed == exp["trips_observed"], pattern.name
    assert samples == exp["samples"], pattern.name


def _assert_agg_hour_daily(pattern: SyntheticPattern, pg_conn, agency_id) -> None:
    exp = pattern.expected["agg_hour_daily"]
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT avg_min, samples FROM agg_hour_daily WHERE agency_id = %s AND date = %s AND hour = %s",
            (agency_id, pattern.date, exp["hour"]),
        )
        row = cur.fetchone()
    assert row is not None, f"{pattern.name}: no agg_hour_daily row for hour={exp['hour']}"
    avg_min, samples = row
    assert round(float(avg_min), 2) == exp["avg_min"], pattern.name
    assert samples == exp["samples"], pattern.name


def _assert_agg_stop_daily(pattern: SyntheticPattern, pg_conn, agency_id) -> None:
    exp = pattern.expected["agg_stop_daily"]
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT time_band, delay_sum, samples FROM agg_stop_daily "
            "WHERE agency_id = %s AND stop_id = %s AND date = %s AND service_type = %s",
            (agency_id, pattern.stop_id, pattern.date, pattern.service_type),
        )
        row = cur.fetchone()
    assert row is not None, f"{pattern.name}: no agg_stop_daily row"
    time_band, delay_sum, samples = row
    assert time_band == pattern.time_band, pattern.name
    assert delay_sum == exp["delay_sum"], pattern.name
    assert samples == exp["samples"], pattern.name


def _assert_agg_route_stop_daily(pattern: SyntheticPattern, pg_conn, agency_id) -> None:
    exp = pattern.expected["agg_route_stop_daily"]
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT time_band, delay_sum, samples, on_time_count, late5_count, early_count "
            "FROM agg_route_stop_daily WHERE agency_id = %s AND route_code = %s AND stop_id = %s "
            "AND date = %s AND service_type = %s",
            (agency_id, pattern.route_code, pattern.stop_id, pattern.date, pattern.service_type),
        )
        row = cur.fetchone()
    assert row is not None, f"{pattern.name}: no agg_route_stop_daily row"
    time_band, *figures = row
    assert time_band == pattern.time_band, pattern.name
    names = ("delay_sum", "samples", "on_time_count", "late5_count", "early_count")
    assert dict(zip(names, figures, strict=True)) == exp, pattern.name


def _assert_agg_stop_routes(pattern: SyntheticPattern, pg_conn, agency_id) -> None:
    exp = pattern.expected["agg_stop_routes"]
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT route_codes FROM agg_stop_routes WHERE agency_id = %s AND stop_id = %s",
            (agency_id, pattern.stop_id),
        )
        row = cur.fetchone()
    assert row is not None, f"{pattern.name}: no agg_stop_routes row"
    assert row[0] == exp["route_codes"], pattern.name


def _assert_agg_feed_health(pattern: SyntheticPattern, pg_conn, agency_id) -> None:
    exp = pattern.expected["agg_feed_health"]
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT raw_samples, clamp_count FROM agg_feed_health WHERE agency_id = %s AND date = %s",
            (agency_id, pattern.date),
        )
        row = cur.fetchone()
    assert row is not None, f"{pattern.name}: no agg_feed_health row"
    raw_samples, clamp_count = row
    assert raw_samples == exp["raw_samples"], pattern.name
    assert clamp_count == exp["clamp_count"], pattern.name


def _assert_trip_departures(pattern: SyntheticPattern, ch_client, agency_id) -> None:
    rows = ch_client.query(
        "SELECT count(), uniqExact(trip_id), sum(dep_delay), arraySort(groupUniqArray(scheduled_sec)) "
        "FROM trip_departures WHERE agency_id = {a:Int32} AND date = {d:Date} AND stop_id = {s:String}",
        parameters={"a": agency_id, "d": pattern.date, "s": pattern.stop_id},
    ).result_rows
    names = ("rows", "trips", "delay_sum", "scheduled_secs")
    assert dict(zip(names, rows[0], strict=True)) == pattern.expected["trip_departures"], pattern.name


# Every builder above, run for every pattern below — kept as one ordered
# tuple so a pattern-specific test failure names exactly which agg_* table
# diverged from the hand-computed `expected` dict.
_ASSERTIONS = (
    _assert_agg_route_stats,
    _assert_agg_route_hour,
    _assert_agg_route_hour_dow,
    _assert_agg_daily_trend,
    _assert_agg_route_daily,
    _assert_agg_hour_daily,
    _assert_agg_stop_daily,
    _assert_agg_route_stop_daily,
    _assert_agg_stop_routes,
    _assert_agg_feed_health,
)


def _assert_all(pattern: SyntheticPattern, pg_conn, agency_id, ch_client) -> None:
    for assertion in _ASSERTIONS:
        assertion(pattern, pg_conn, agency_id)
    _assert_trip_departures(pattern, ch_client, agency_id)


def test_uniform_delays_pattern_aggregates_match_hand_computed_values(tmp_path, pg_conn, agency_id, ch_client):
    pattern = uniform_delays()
    run_pattern(pattern, tmp_path, pg_conn, agency_id, ch_client)
    _assert_all(pattern, pg_conn, agency_id, ch_client)


def test_outlier_spike_pattern_aggregates_match_hand_computed_values(tmp_path, pg_conn, agency_id, ch_client):
    pattern = outlier_spike()
    run_pattern(pattern, tmp_path, pg_conn, agency_id, ch_client)
    _assert_all(pattern, pg_conn, agency_id, ch_client)


def test_null_delays_pattern_aggregates_match_hand_computed_values(tmp_path, pg_conn, agency_id, ch_client):
    pattern = null_delays()
    run_pattern(pattern, tmp_path, pg_conn, agency_id, ch_client)
    _assert_all(pattern, pg_conn, agency_id, ch_client)


def test_all_named_patterns_are_registered_in_all_patterns():
    """Growability guard: a 4th pattern function added to
    `tests.fixtures.synthetic_gtfs` but forgotten from `ALL_PATTERNS` would
    silently stay invisible to every test that loops over `ALL_PATTERNS`
    (the dashboard display check, the live-LLM numeric eval) instead of
    naming patterns individually. Pin the exact registered set so that
    omission fails loudly instead."""
    names = {pattern_fn().name for pattern_fn in ALL_PATTERNS}
    assert names == {"uniform_delays", "outlier_spike", "null_delays"}


def test_every_path_gives_each_route_its_hand_computed_median_and_high_frequency_class(
    tmp_path, pg_conn, agency_id, ch_client
):
    """The timetable loaded now (agg_route_headway), the day judged by the
    timetable archived for it (agg_route_headway_daily, read in ClickHouse)
    and the timetable kept by its content (route_headway_by_content) class
    each route alike: a morning burst and a route frequent only at night
    are not high-frequency, though their median gap is 12 minutes, nor a
    route frequent for a two-hour rush; one frequent for three hours over
    most of its span is."""
    timetable = high_frequency_timetable()
    run_timetable(timetable, tmp_path, pg_conn, agency_id, ch_client)
    expected = {
        route: (figures["median_sec"], figures["is_high_frequency"]) for route, figures in timetable.expected.items()
    }
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT route_code, scheduled_headway_median_sec, is_high_frequency FROM agg_route_headway "
            "WHERE agency_id = %s",
            (agency_id,),
        )
        loaded = {route: (median, high_frequency) for route, median, high_frequency in cur.fetchall()}
        cur.execute(
            "SELECT route_code, scheduled_headway_median_sec, is_high_frequency, scheduled_headway_sum_sec, "
            "scheduled_headway_sumsq_sec2 FROM agg_route_headway_daily WHERE agency_id = %s AND date = %s",
            (agency_id, timetable.date),
        )
        day = {route: figures for route, *figures in cur.fetchall()}
        cur.execute(
            "SELECT route_code, scheduled_headway_median_sec, is_high_frequency, scheduled_headway_sum_sec, "
            "scheduled_headway_sumsq_sec2 FROM route_headway_by_content WHERE agency_id = %s AND logic_version = %s",
            (agency_id, static_headways.logic_version()),
        )
        kept = {route: figures for route, *figures in cur.fetchall()}
    with_sums = {
        route: [figures["median_sec"], figures["is_high_frequency"], figures["sum_sec"], figures["sumsq_sec2"]]
        for route, figures in timetable.expected.items()
    }
    assert loaded == expected
    assert day == with_sums
    assert kept == with_sums


def test_both_engines_read_the_high_frequency_inputs_the_timetable_gives(tmp_path, pg_conn, agency_id, ch_client):
    """ClickHouse, reading the archived timetable, and Postgres, reading the
    loaded one, give each route the hand-computed figures and test inputs:
    each trip's terminus left out, two trips at one second one departure, a
    time written below the 04:00 cutover read a day later, hours past 24
    kept, a stop with one departure counted toward the median run."""
    timetable = high_frequency_timetable()
    load_timetable(timetable, tmp_path, pg_conn, agency_id, ch_client)
    reference = {
        route: (figures["median_sec"], figures["sum_sec"], figures["sumsq_sec2"], figures["frequency"])
        for route, figures in timetable.expected.items()
    }

    # A load archives the timetable it replaces; this one is archived the way analyze archives it.
    content = static_archive.archive_loaded(pg_conn, ch_client, agency_id)
    assert content is not None
    services = frozenset({"WD"})
    archived = scheduled_headways.read_headways(ch_client, agency_id, content, [services])
    clickhouse = {
        route: (kept.median_sec, kept.sum_sec, kept.sumsq_sec2, kept.frequency)
        for (_services, route), kept in archived.items()
    }
    with pg_conn.cursor() as cur:
        cur.execute(agg_sql.route_headway_sql(all_routes=True), {"agency_id": agency_id})
        postgres = {
            route: (median, total, squares, frequency_inputs(departures))
            for route, median, total, squares, departures in cur.fetchall()
        }
    pg_conn.rollback()

    assert clickhouse == reference
    assert postgres == reference

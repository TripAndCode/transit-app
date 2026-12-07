from datetime import date, datetime, time, timedelta, timezone

import pytest

from pipeline import ch_aggregates, static_archive
from pipeline.analyze import analyze
from pipeline.clickhouse import insert_updates
from pipeline.strategies._time import parse_departure_time
from tests.conftest import mirror_updates_to_ch


def _analyze(agency_id, pg_conn, ch_client):
    """Mirror this agency's Postgres `updates` rows into ClickHouse (the
    dedup materialization's source) and run analyze().

    Every fixture in this file seeds Postgres `updates` directly; mirroring
    right before analyze() lets those seeds keep driving the
    ClickHouse-sourced aggregates without duplicating each one. See
    tests.conftest.mirror_updates_to_ch.
    """
    mirror_updates_to_ch(ch_client, agency_id)
    analyze(agency_id, pg_conn, ch_client)


def _seed_updates(pg_conn, agency_id):
    """Insert 25 fake rows directly for analyze testing."""
    with pg_conn.cursor() as cur:
        for i in range(25):
            day = (i % 25) + 1
            seq = (i % 3) + 1
            cur.execute(
                "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
                "scheduled_time, route_code, stop_sequence, dep_delay) VALUES "
                "(%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    agency_id,
                    f"f{i}.pb",
                    f"2026-04-{day:02d}T11:37:00",
                    "平日_11時37分_系統44372",
                    "平日",
                    time(11, 37),  # TIME column after migration 0011 (was "11:37" text).
                    "44372",
                    seq,
                    (seq * 60) + i * 30,
                ),
            )
    pg_conn.commit()


def test_analyze_creates_agg_route_stats(pg_conn, agency_id, ch_client):
    _seed_updates(pg_conn, agency_id)
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT route_code, service_type, avg_min FROM agg_route_stats WHERE agency_id = %s",
            (agency_id,),
        )
        rows = cur.fetchall()
    assert len(rows) > 0
    assert rows[0][0] == "44372"
    assert rows[0][2] is not None


def _seed_thin_route(pg_conn, agency_id, route_code, n):
    """Insert *n* fake rows for a single (route_code, service_type='平日',
    stop_sequence=1) group — deliberately fewer than agg_route_stats' former
    per-(route, service_type) gate (`HAVING COUNT(*) > 20`). A unique day per
    row (like _seed_updates) keeps
    every row a distinct post-dedup (trip_id, date, stop_sequence) key, so
    the post-dedup sample count is exactly *n*.
    """
    with pg_conn.cursor() as cur:
        for i in range(n):
            cur.execute(
                "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
                "scheduled_time, route_code, stop_sequence, dep_delay) VALUES "
                "(%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    agency_id,
                    f"thin{i}.pb",
                    f"2026-04-{i + 1:02d}T09:00:00",
                    f"平日_9時_系統{route_code}",
                    "平日",
                    time(9, 0),
                    route_code,
                    1,
                    30,
                ),
            )
    pg_conn.commit()


def test_analyze_keeps_low_sample_agg_route_stats_row(pg_conn, agency_id, ch_client):
    """analyze() has no insert-time minimum-sample gate on any agg_* table —
    a (route, service_type) group with only 3 samples must still appear in
    agg_route_stats (with samples=3), not be silently dropped the way the
    former `HAVING COUNT(*) > 20` gate would have dropped it."""
    _seed_thin_route(pg_conn, agency_id, "99999", 3)
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT samples FROM agg_route_stats WHERE agency_id = %s AND route_code = %s",
            (agency_id, "99999"),
        )
        row = cur.fetchone()
    assert row is not None
    assert row[0] == 3


def test_analyze_creates_agg_route_hour(pg_conn, agency_id, ch_client):
    _seed_updates(pg_conn, agency_id)
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM agg_route_hour WHERE agency_id = %s",
            (agency_id,),
        )
        count = cur.fetchone()[0]
    assert count > 0


def test_analyze_creates_agg_route_hour_dow(pg_conn, agency_id, ch_client):
    """Characterization: analyze() derives agg_route_hour_dow (dow × scheduled
    hour) from raw `updates`, not just via direct test-fixture inserts (the
    only prior exercise of this table, in test_forecast_heatmap.py)."""
    _seed_updates(pg_conn, agency_id)  # every row scheduled at 11:37 → hour 11
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT hour FROM agg_route_hour_dow WHERE agency_id = %s",
            (agency_id,),
        )
        hours = {r[0] for r in cur.fetchall()}
        cur.execute(
            "SELECT DISTINCT dow FROM agg_route_hour_dow WHERE agency_id = %s",
            (agency_id,),
        )
        dows = {r[0] for r in cur.fetchall()}
        cur.execute(
            "SELECT bool_and(samples > 0 AND avg_min IS NOT NULL) FROM agg_route_hour_dow WHERE agency_id = %s",
            (agency_id,),
        )
        well_formed = cur.fetchone()[0]
    assert hours == {11}
    assert dows <= {1, 2, 3, 4, 5, 6, 7}
    assert len(dows) > 0
    assert well_formed


def test_analyze_creates_agg_route_daily(pg_conn, agency_id, ch_client):
    """Characterization: analyze() derives agg_route_daily (per-route,
    per-day summary powering the fast today/route-summary path) from raw
    `updates`, not just via direct test-fixture inserts (the only prior
    exercise of this table, in test_overview.py)."""
    _seed_updates(pg_conn, agency_id)
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT route_code, service_type, avg_delay_sec, worst_delay_sec, trips_observed, samples, "
            "last_seen_at FROM agg_route_daily WHERE agency_id = %s",
            (agency_id,),
        )
        rows = cur.fetchall()
    assert len(rows) > 0
    for route_code, service_type, avg_delay_sec, worst_delay_sec, trips_observed, samples, last_seen_at in rows:
        assert route_code == "44372"
        assert service_type == "平日"
        assert avg_delay_sec is not None
        assert worst_delay_sec is not None
        assert trips_observed > 0
        assert samples > 0
        assert last_seen_at is not None


def test_analyze_creates_agg_daily_trend(pg_conn, agency_id, ch_client):
    _seed_updates(pg_conn, agency_id)
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM agg_daily_trend WHERE agency_id = %s",
            (agency_id,),
        )
        count = cur.fetchone()[0]
    assert count > 0


def test_analyze_sum_delay_sec_pools_exactly_unlike_reweighted_avg_min(pg_conn, agency_id, ch_client):
    """analyze() must store the exact raw-seconds sum alongside avg_min, so a
    multi-row pool over agg_daily_trend can divide once at the end instead of
    re-weighting each row's own already-rounded avg_min.

    Day 1: 3 observations at 41s/41s/42s -> sum=124s, avg=41.333s (rounds to
    0.69 min). Day 2: 7 observations at 100s each -> sum=700s, avg=100s
    (rounds to 1.67 min). The true combined mean is 824s / 10 / 60 = 1.3733
    min, which rounds to 1.37 -- but re-weighting the two ALREADY-ROUNDED
    per-day avg_min values instead gives
    (0.69*3 + 1.67*7) / 10 = 1.376, which rounds to 1.38: a different, wrong
    answer that exists purely because of the intermediate rounding.
    """
    with pg_conn.cursor() as cur:
        i = 0
        for day, delays in (("2026-04-01", [41, 41, 42]), ("2026-04-02", [100] * 7)):
            for dep in delays:
                cur.execute(
                    "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
                    "scheduled_time, route_code, stop_sequence, dep_delay) VALUES "
                    "(%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        agency_id,
                        f"sdw{i}.pb",
                        f"{day}T09:00:00",
                        f"trip_sdw_{i}",
                        "平日",
                        time(9, 0),
                        "SDW1",
                        1,
                        dep,
                    ),
                )
                i += 1
    pg_conn.commit()
    _analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date, samples, sum_delay_sec FROM agg_daily_trend "
            "WHERE agency_id = %s AND route_code = 'SDW1' ORDER BY date",
            (agency_id,),
        )
        rows = cur.fetchall()
        assert len(rows) == 2
        (_d1, n1, s1), (_d2, n2, s2) = rows
        # sum_delay_sec is the exact SUM(dep_delay) behind each row's avg_min --
        # not itself rounded, unlike avg_min.
        assert (n1, s1) == (3, 124)
        assert (n2, s2) == (7, 700)

        # Fixed pooling: divide the exact raw-seconds sums once, at the end.
        cur.execute(
            "SELECT ROUND((SUM(sum_delay_sec)::numeric / SUM(samples) / 60.0), 2) "
            "FROM agg_daily_trend WHERE agency_id = %s AND route_code = 'SDW1'",
            (agency_id,),
        )
        fixed_avg = float(cur.fetchone()[0])

        # The biased alternative: re-weighting each row's own
        # already-rounded avg_min instead of the raw sum.
        cur.execute(
            "SELECT ROUND((SUM(avg_min * samples) / SUM(samples))::numeric, 2) "
            "FROM agg_daily_trend WHERE agency_id = %s AND route_code = 'SDW1'",
            (agency_id,),
        )
        buggy_avg = float(cur.fetchone()[0])

        # From-scratch cross-check directly over the raw per-observation data
        # (mirrors the slow/live path, which averages raw seconds with no
        # intermediate rounding) -- the fixed figure must match this exactly.
        cur.execute(
            "SELECT ROUND((AVG(dep_delay) / 60.0)::numeric, 2) FROM updates "
            "WHERE agency_id = %s AND route_code = 'SDW1'",
            (agency_id,),
        )
        raw_avg = float(cur.fetchone()[0])

    assert fixed_avg == 1.37
    assert buggy_avg == 1.38
    assert fixed_avg != buggy_avg
    assert fixed_avg == raw_avg


def test_analyze_sum_late_sec_is_clamped_per_observation_not_clamped_average(pg_conn, agency_id, ch_client):
    """analyze() must store the exact per-observation clamped sum
    (SUM(GREATEST(dep_delay, 0))) alongside avg_min, so a downstream reader
    computing a route's total lateness contribution never has to clamp the
    already-signed, already-rounded avg_min instead.

    5 observations at +600s (10 min) and 5 at -480s (-8 min): the day's
    signed average is (5*600 + 5*(-480)) / 10 / 60 = 1.0 min. Clamping THAT
    average would score the day as ``1.0 * 10 = 10`` late-minutes. The true
    per-observation clamped sum is ``5 * 600 = 3000`` seconds = 50 minutes --
    the -480s trips contribute 0, never a negative offset.
    """
    with pg_conn.cursor() as cur:
        i = 0
        for dep in [600, 600, 600, 600, 600, -480, -480, -480, -480, -480]:
            cur.execute(
                "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
                "scheduled_time, route_code, stop_sequence, dep_delay) VALUES "
                "(%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    agency_id,
                    f"mix{i}.pb",
                    "2026-04-01T09:00:00",
                    f"trip_mix_{i}",
                    "平日",
                    time(9, 0),
                    "MIX1",
                    1,
                    dep,
                ),
            )
            i += 1
    pg_conn.commit()
    _analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT samples, avg_min, sum_delay_sec, sum_late_sec FROM agg_daily_trend "
            "WHERE agency_id = %s AND route_code = 'MIX1'",
            (agency_id,),
        )
        samples, avg_min, sum_delay_sec, sum_late_sec = cur.fetchone()
    assert samples == 10
    assert float(avg_min) == 1.0
    assert sum_delay_sec == 600
    assert sum_late_sec == 3000


def test_analyze_creates_agg_hour_daily(pg_conn, agency_id, ch_client):
    # _seed_updates schedules every row at 11:37 → all land in hour 11.
    _seed_updates(pg_conn, agency_id)
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT hour FROM agg_hour_daily WHERE agency_id = %s",
            (agency_id,),
        )
        hours = sorted(r[0] for r in cur.fetchall())
        cur.execute(
            "SELECT bool_and(samples > 0 AND avg_min IS NOT NULL) FROM agg_hour_daily WHERE agency_id = %s",
            (agency_id,),
        )
        well_formed = cur.fetchone()[0]
    assert hours == [11]  # every seeded row is at 11:37
    assert well_formed


def test_analyze_hour_daily_sum_delay_sec_is_exact_raw_sum(pg_conn, agency_id, ch_client):
    """agg_hour_daily must carry the exact SUM(dep_delay) alongside its
    rounded avg_min, mirroring the six tables migration 0028 already covers
    (see pipeline/analyze.py's module docstring) -- a downstream reader
    pooling multiple agg_hour_daily rows (pipeline/reports/overview.py's
    _peak_hour_by_dow fast path) divides SUM(sum_delay_sec) / SUM(samples)
    once, rather than re-weighting the already-rounded avg_min.

    3 observations at +601s and 3 at +599s: the rounded avg_min is exactly
    10.0 either way, but the raw seconds sum (3600) is what a correct
    downstream pool must reproduce -- an implementation that instead backs
    sum_delay_sec out of the rounded avg_min*60*samples would also land on
    3600 here, so this asserts the exact raw total directly rather than
    relying on a coincidental match.
    """
    with pg_conn.cursor() as cur:
        i = 0
        for dep in [601, 601, 601, 599, 599, 599]:
            cur.execute(
                "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
                "scheduled_time, route_code, stop_sequence, dep_delay) VALUES "
                "(%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    agency_id,
                    f"hd{i}.pb",
                    "2026-04-01T09:00:00",
                    f"trip_hd_{i}",
                    "平日",
                    time(9, 0),
                    "HD1",
                    1,
                    dep,
                ),
            )
            i += 1
    pg_conn.commit()
    _analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT samples, avg_min, sum_delay_sec FROM agg_hour_daily "
            "WHERE agency_id = %s AND date = '2026-04-01' AND hour = 9",
            (agency_id,),
        )
        samples, avg_min, sum_delay_sec = cur.fetchone()
    assert samples == 6
    assert float(avg_min) == 10.0
    assert sum_delay_sec == 3600


def test_analyze_buckets_dates_in_jst(pg_conn, agency_id, ch_client):
    """`captured_at::date` must bucket on the JST civil day the API reads under,
    not UTC. A 23:30 UTC observation is 08:30 the NEXT day in JST, so it must
    land on that next date in agg_hour_daily — guards the analyze-connection TZ
    pin (the API/tests are JST; the server default is UTC)."""
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
            "scheduled_time, route_code, stop_sequence, dep_delay) VALUES "
            "(%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                agency_id,
                "tz.pb",
                "2026-05-19T23:30:00+00:00",  # 08:30 JST on 2026-05-20
                "tz_trip",
                "平日",
                time(8, 30),
                "R_TZ",
                1,
                120,
            ),
        )
    pg_conn.commit()
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date FROM agg_hour_daily WHERE agency_id = %s",
            (agency_id,),
        )
        dates = [str(r[0]) for r in cur.fetchall()]
    assert dates == ["2026-05-20"]  # JST date, not the 2026-05-19 UTC date


def test_analyze_agency_isolated(pg_conn, ch_client):
    """analyze() only touches rows for its own agency_id."""
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url) VALUES (%s, %s) RETURNING agency_id",
            ("Agency A", "http://a.example.com"),
        )
        aid_a = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url) VALUES (%s, %s) RETURNING agency_id",
            ("Agency B", "http://b.example.com"),
        )
        aid_b = cur.fetchone()[0]
    pg_conn.commit()

    for agency_id, delay in [(aid_a, 120), (aid_b, 600)]:
        for i in range(25):
            with pg_conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
                    "scheduled_time, route_code, stop_sequence, dep_delay) VALUES "
                    "(%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        agency_id,
                        f"f{i}_{agency_id}.pb",
                        f"2026-04-{(i % 25) + 1:02d}T11:37:00",
                        "平日_11時37分_系統44372",
                        "平日",
                        time(11, 37),  # TIME column after migration 0011 (was "11:37" text).
                        "44372",
                        1,
                        delay,
                    ),
                )
        pg_conn.commit()

    _analyze(aid_a, pg_conn, ch_client)
    _analyze(aid_b, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute("SELECT avg_min FROM agg_route_stats WHERE agency_id = %s", (aid_a,))
        avg_a = cur.fetchone()[0]
        cur.execute("SELECT avg_min FROM agg_route_stats WHERE agency_id = %s", (aid_b,))
        avg_b = cur.fetchone()[0]

    assert round(float(avg_a), 1) == round(120 / 60, 1)
    assert round(float(avg_b), 1) == round(600 / 60, 1)


def test_analyze_purges_stale_rows(pg_conn, agency_id, ch_client):
    """A row that the current analyze SELECT would NOT produce (e.g. a
    fabricated GHOST route) must be removed from every agg_* table by the
    next analyze run. Pins the wipe-and-rewrite semantics across all the
    tables so a future drift back to plain UPSERT, or a missed table in
    the DELETE loop, is caught."""
    _seed_updates(pg_conn, agency_id)

    ghosts = (
        (
            "agg_route_stats",
            "(agency_id, route_code, service_type, avg_min, p50_min, p90_min, "
            "late_5min_plus, on_time_pct, late5_pct, samples)",
            "(%s, 'GHOST', '平日', 99.9, 99.9, 99.9, 999, 0.0, 100.0, 100)",
        ),
        (
            "agg_route_hour",
            "(agency_id, route_code, service_type, scheduled_time, avg_min, p50_min, p90_min, samples)",
            "(%s, 'GHOST', '平日', '11:30:00', 99.9, 99.9, 99.9, 100)",
        ),
        (
            "agg_daily_trend",
            "(agency_id, date, route_code, service_type, avg_min, samples)",
            "(%s, '2099-01-01', 'GHOST', '平日', 99.9, 100)",
        ),
        (
            "agg_hour_daily",
            "(agency_id, date, hour, avg_min, samples)",
            "(%s, '2099-01-01', 11, 99.9, 100)",
        ),
        (
            "agg_route_band_daily",
            "(agency_id, date, route_code, time_band, samples, sum_delay_sec, sum_late_sec)",
            "(%s, '2099-01-01', 'GHOST', 'morning', 100, 999, 999)",
        ),
        (
            "agg_route_segment_runtime",
            "(agency_id, date, route_code, from_stop_id, to_stop_id, time_band, to_stop_sequence, run_sec, "
            "scheduled_samples, scheduled_sum_sec, hold_eligible, holds, terminal_arrivals, terminal_early)",
            "(%s, '2099-01-01', 'GHOST', 'A', 'B', 'morning', 2, '{60}', 1, 60, 0, 0, 0, 0)",
        ),
        (
            "agg_stop_daily",
            "(agency_id, stop_id, date, service_type, time_band, delay_sum, samples)",
            "(%s, 'GHOST_STOP', '2099-01-01', '平日', 'morning', 999, 100)",
        ),
        (
            "agg_stop_hour_daily",
            "(agency_id, stop_id, date, hour, samples, sum_delay_sec, on_time_count, late5_count, early_count)",
            "(%s, 'GHOST_STOP', '2099-01-01', 8, 100, 999, 1, 1, 1)",
        ),
        (
            "agg_stop_departures_daily",
            "(agency_id, stop_id, date, scheduled_secs, dep_delays)",
            "(%s, 'GHOST_STOP', '2099-01-01', '{1}', '{0}')",
        ),
        (
            "agg_stop_routes",
            "(agency_id, stop_id, route_codes)",
            "(%s, 'GHOST_STOP', 'GHOST_ROUTE')",
        ),
    )
    with pg_conn.cursor() as cur:
        for table, cols, values in ghosts:
            cur.execute(f"INSERT INTO {table} {cols} VALUES {values}", (agency_id,))
        pg_conn.commit()

    _analyze(agency_id, pg_conn, ch_client)

    # Tables keyed by route_code use GHOST; stop tables use GHOST_STOP;
    # agg_hour_daily has neither, so its ghost is the 2099 date.
    _stop_ghost_tables = {"agg_stop_daily", "agg_stop_hour_daily", "agg_stop_departures_daily", "agg_stop_routes"}
    _date_ghost_tables = {"agg_hour_daily"}
    with pg_conn.cursor() as cur:
        for table, _cols, _values in ghosts:
            if table in _stop_ghost_tables:
                pred = "stop_id = 'GHOST_STOP'"
            elif table in _date_ghost_tables:
                pred = "date = '2099-01-01'"
            else:
                pred = "route_code = 'GHOST'"
            cur.execute(f"SELECT COUNT(*) FROM {table} WHERE agency_id = %s AND {pred}", (agency_id,))
            ghost_count = cur.fetchone()[0]
            assert ghost_count == 0, f"stale GHOST row survived analyze in {table}"

        # Sanity: the real route_code from _seed_updates is still present.
        cur.execute(
            "SELECT COUNT(*) FROM agg_route_stats WHERE agency_id = %s AND route_code = '44372'",
            (agency_id,),
        )
        assert cur.fetchone()[0] > 0, "real route 44372 missing after analyze"


def _seed_route_group(pg_conn, agency_id, route_code, service_type, n=25):
    """Insert *n* deduped-distinct observations for one (route, service_type).

    Varies trip_id + day so each row survives the dedup DISTINCT ON. Pass
    ``service_type=None`` to simulate the rows that miss the static_join and
    land with a NULL service_type.
    """
    with pg_conn.cursor() as cur:
        for i in range(n):
            cur.execute(
                "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
                "scheduled_time, route_code, stop_sequence, dep_delay) VALUES "
                "(%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    agency_id,
                    f"{route_code}_{service_type}_{i}.pb",
                    f"2026-04-{(i % 25) + 1:02d}T08:10:00",
                    f"trip_{route_code}_{service_type}_{i}",
                    service_type,
                    time(8, 10),
                    route_code,
                    1,
                    60 + i * 5,
                ),
            )
    pg_conn.commit()


def test_analyze_skips_null_service_type_without_crashing(pg_conn, agency_id, ch_client):
    """Rows with a NULL service_type (failed static_join) must not abort analyze.

    A NULL service_type group would violate the NOT NULL constraint on
    agg_route_stats.service_type and roll back the whole run, leaving
    aggregates stale. analyze must drop those rows and materialise the rest.
    """
    _seed_route_group(pg_conn, agency_id, "R1", "平日")
    _seed_route_group(pg_conn, agency_id, "R1", None)

    _analyze(agency_id, pg_conn, ch_client)  # must not raise NotNullViolation

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT service_type FROM agg_route_stats WHERE agency_id = %s",
            (agency_id,),
        )
        service_types = [r[0] for r in cur.fetchall()]
    assert service_types, "expected at least the non-null service_type group"
    assert all(st is not None for st in service_types), "NULL service_type leaked into agg_route_stats"
    assert "平日" in service_types


def _seed_for_stop_agg(pg_conn, agency_id):
    from datetime import time

    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name, geom) "
            "VALUES (%s,'s1','駅前',ST_SetSRID(ST_MakePoint(140.74,40.82),4326))",
            (agency_id,),
        )
        cur.execute(
            "INSERT INTO static_stop_times (agency_id, trip_id, stop_sequence, stop_id) VALUES (%s,'T',1,'s1')",
            (agency_id,),
        )
        for i, delay in enumerate([60, 120, 180]):
            cur.execute(
                "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
                "scheduled_time, route_code, stop_sequence, dep_delay) "
                "VALUES (%s,%s,'2026-06-09T08:10:00','T','平日',%s,'R1',1,%s)",
                (agency_id, f"f{i}.pb", time(8, 10), delay),
            )
    pg_conn.commit()


def test_analyze_builds_agg_stop_daily(pg_conn, agency_id, ch_client):

    _seed_for_stop_agg(pg_conn, agency_id)
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT stop_id, service_type, time_band, delay_sum, samples FROM agg_stop_daily WHERE agency_id=%s",
            (agency_id,),
        )
        rows = cur.fetchall()
    assert len(rows) == 1
    stop_id, svc, band, delay_sum, samples = rows[0]
    assert (stop_id, svc, band) == ("s1", "平日", "morning")
    # The 3 rows are repeated polls of ONE trip-stop event (same dedup key) → they
    # collapse to a single observation carrying the latest estimate (180s).
    assert delay_sum == 180 and samples == 1


def test_analyze_builds_agg_stop_routes(pg_conn, agency_id, ch_client):

    _seed_for_stop_agg(pg_conn, agency_id)
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT route_codes FROM agg_stop_routes WHERE agency_id=%s AND stop_id='s1'", (agency_id,))
        assert cur.fetchone()[0] == "R1"


def test_analyze_builds_agg_stop_routes_comma_joins_multiple_routes(pg_conn, agency_id, ch_client):
    """A stop served by 2+ distinct routes must comma-join them, alphabetically
    ordered — guards the ClickHouse-built stop_route_days path, not
    just the single-route case test_analyze_builds_agg_stop_routes already
    covers."""
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name, geom) "
            "VALUES (%s,'s2','二番停留所',ST_SetSRID(ST_MakePoint(140.75,40.83),4326))",
            (agency_id,),
        )
        cur.execute(
            "INSERT INTO static_stop_times (agency_id, trip_id, stop_sequence, stop_id) VALUES "
            "(%s,'TA',1,'s2'),(%s,'TB',1,'s2')",
            (agency_id, agency_id),
        )
        for trip, route, delay in [("TA", "R_A", 60), ("TB", "R_B", 90)]:
            cur.execute(
                "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
                "scheduled_time, route_code, stop_sequence, dep_delay) "
                "VALUES (%s,%s,'2026-06-09T08:10:00',%s,'平日',%s,%s,1,%s)",
                (agency_id, f"{trip}.pb", trip, time(8, 10), route, delay),
            )
    pg_conn.commit()
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT route_codes FROM agg_stop_routes WHERE agency_id=%s AND stop_id='s2'", (agency_id,))
        route_codes = cur.fetchone()[0]
    assert route_codes == "R_A,R_B"  # comma-joined, alphabetically ordered


def test_analyze_agg_stop_routes_keeps_route_with_only_null_delay_observations(pg_conn, agency_id, ch_client):
    """A (route_code, trip_id, stop_sequence) whose every observed dep_delay
    is NULL (arrival-only StopTimeUpdates — common at a route's last stop in
    GTFS-RT, or a degraded poll) must still show up in agg_stop_routes: this
    table is about which routes serve a stop, independent of whether any
    observation happened to carry a numeric delay.

    So agg_stop_routes must come from stop_route_days, which reads every
    `updates` row's route_code/trip_id/stop_sequence and never touches
    dep_delay — not from the dedup, whose
    `dep_delay IS NOT NULL` pre-filter silently drops this exact case (a
    real, non-trivial share of keys, enough to lose stops' entire route
    coverage in practice)."""
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name, geom) "
            "VALUES (%s,'s3','三番停留所',ST_SetSRID(ST_MakePoint(140.75,40.83),4326))",
            (agency_id,),
        )
        cur.execute(
            "INSERT INTO static_stop_times (agency_id, trip_id, stop_sequence, stop_id) VALUES (%s,'TC',1,'s3')",
            (agency_id,),
        )
        cur.execute(
            "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
            "scheduled_time, route_code, stop_sequence, dep_delay) "
            "VALUES (%s,'TC.pb','2026-06-09T08:10:00','TC','平日',%s,'R_NULL_DELAY',1,NULL)",
            (agency_id, time(8, 10)),
        )
    pg_conn.commit()
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT route_codes FROM agg_stop_routes WHERE agency_id=%s AND stop_id='s3'", (agency_id,))
        row = cur.fetchone()
    assert row is not None, "stop s3 lost all route coverage — the NULL-delay row was dropped"
    assert row[0] == "R_NULL_DELAY"


def test_delayless_rows_arriving_on_a_built_date_update_stop_route_coverage(pg_conn, agency_id, ch_client):
    """A stop whose route coverage comes only from NULL-delay observations gains
    it on the run after those rows land, because total_rows sees them.

    The static stop_time is seeded before the first run so the static
    fingerprint stays put: otherwise the second run would rebuild every date
    on the fingerprint alone and never exercise the ledger.
    """
    _seed_for_stop_agg(pg_conn, agency_id)
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stop_times (agency_id, trip_id, stop_sequence, stop_id) VALUES (%s, 'T_NULL', 1, 's1')",
            (agency_id,),
        )
    pg_conn.commit()
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT max(captured_at) FROM updates WHERE agency_id = %s", (agency_id,))
        when = cur.fetchone()[0]
    insert_updates(
        ch_client,
        agency_id,
        [("nulldelay.pb", when, "T_NULL", "平日", "08:10:00", "R_NULLONLY", 1, None)],
    )
    from pipeline.analyze import _dates_needing_rebuild

    assert _dates_needing_rebuild(agency_id, pg_conn, ch_client) == [when.date()]
    analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT route_codes FROM agg_stop_routes WHERE agency_id = %s AND stop_id = 's1'", (agency_id,))
        assert "R_NULLONLY" in cur.fetchone()[0].split(",")


def test_agg_stop_daily_keeps_null_service_type_as_sentinel(pg_conn, agency_id, ch_client):
    """NULL service_type rows (a missed static_join) must not abort the agg build,
    and — matching agg_route_stop_daily's '' sentinel treatment — must not be
    silently dropped either: a stop whose traffic is entirely NULL-service
    would otherwise read as zero activity on the default (no route filter)
    heatmap while still showing up on the route-filtered view."""
    from datetime import time

    _seed_for_stop_agg(pg_conn, agency_id)  # 3 valid rows, stop s1, service 平日
    with pg_conn.cursor() as cur:
        # a NULL-service_type observation for the same stop/trip
        cur.execute(
            "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
            "scheduled_time, route_code, stop_sequence, dep_delay) "
            "VALUES (%s,'fnull.pb','2026-06-09T08:10:00','T',NULL,%s,'R1',1,240)",
            (agency_id, time(8, 10)),
        )
    pg_conn.commit()
    _analyze(agency_id, pg_conn, ch_client)  # must NOT raise NotNullViolation
    with pg_conn.cursor() as cur:
        cur.execute("SELECT service_type, samples FROM agg_stop_daily WHERE agency_id=%s", (agency_id,))
        rows = cur.fetchall()
    by_svc = dict(rows)
    assert by_svc["平日"] == 1  # 3 polls of one event dedup to latest
    assert by_svc[""] == 1  # NULL service KEPT as '' sentinel, not dropped


def test_analyze_builds_agg_route_stop_daily(pg_conn, agency_id, ch_client):
    """Route-stop aggregate keeps route_code in the key and, unlike agg_stop_daily,
    KEEPS NULL service_type as '' sentinel (parity with the live route heatmap)."""
    from datetime import time

    _seed_for_stop_agg(pg_conn, agency_id)  # R1, service 平日, 3 rows on s1 (delay 60/120/180)
    with pg_conn.cursor() as cur:
        # a NULL-service observation for the same stop/route/band
        cur.execute(
            "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
            "scheduled_time, route_code, stop_sequence, dep_delay) "
            "VALUES (%s,'fnull.pb','2026-06-09T08:10:00','T',NULL,%s,'R1',1,240)",
            (agency_id, time(8, 10)),
        )
    pg_conn.commit()
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT route_code, service_type, time_band, delay_sum, samples "
            "FROM agg_route_stop_daily WHERE agency_id=%s ORDER BY service_type",
            (agency_id,),
        )
        rows = cur.fetchall()
    by_svc = {svc: (delay_sum, samples) for _, svc, _, delay_sum, samples in rows}
    assert all(rc == "R1" for rc, *_ in rows)
    assert by_svc["平日"] == (180, 1)  # 3 polls of one event dedup to latest (180s)
    assert by_svc[""] == (240, 1)  # NULL service KEPT as '' sentinel, not dropped


def test_heatmap_aggs_clamp_implausible_delays(pg_conn, agency_id, ch_client):
    """A frozen-feed spike (|delay| > MAX_PLAUSIBLE_DELAY_SEC) is excluded from
    BOTH heatmap aggregates, so it can't hijack the per-stop mean (see
    pipeline/db.py's MAX_PLAUSIBLE_DELAY_SEC comment)."""
    from datetime import time

    from pipeline.analyze import MAX_PLAUSIBLE_DELAY_SEC

    _seed_for_stop_agg(pg_conn, agency_id)  # 3 plausible rows (60/120/180s), stop s1, route R1, 平日
    with pg_conn.cursor() as cur:
        # an implausible spike well over the ceiling (e.g. a stuck 16h feed value)
        cur.execute(
            "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
            "scheduled_time, route_code, stop_sequence, dep_delay) "
            "VALUES (%s,'fspike.pb','2026-06-09T08:10:00','T','平日',%s,'R1',1,%s)",
            (agency_id, time(8, 10), MAX_PLAUSIBLE_DELAY_SEC + 1),
        )
    pg_conn.commit()
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT delay_sum, samples FROM agg_stop_daily WHERE agency_id=%s", (agency_id,))
        # spike clamped out; the 3 valid polls dedup to one observation (latest 180s)
        assert cur.fetchone() == (180, 1)
        cur.execute(
            "SELECT delay_sum, samples FROM agg_route_stop_daily WHERE agency_id=%s AND service_type='平日'",
            (agency_id,),
        )
        assert cur.fetchone() == (180, 1)  # spike excluded + deduped here too


def test_analyze_builds_agg_feed_health(pg_conn, agency_id, ch_client):
    """agg_feed_health persists per-day raw vs implausible-delay counts as a
    data-quality signal (agency-wide; does not require static data)."""
    from pipeline.analyze import MAX_PLAUSIBLE_DELAY_SEC

    seed = [
        ("2026-06-09T08:10:00", 120),  # normal
        ("2026-06-09T08:11:00", 180),  # normal
        ("2026-06-09T08:12:00", MAX_PLAUSIBLE_DELAY_SEC + 1),  # implausible spike
        ("2026-06-10T08:10:00", 90),  # normal, different day
    ]
    with pg_conn.cursor() as cur:
        for i, (ts, d) in enumerate(seed):
            cur.execute(
                "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
                "scheduled_time, route_code, stop_sequence, dep_delay) "
                "VALUES (%s,%s,%s,%s,'平日',%s,'R1',1,%s)",
                (agency_id, f"f{i}.pb", ts, f"T{i}", time(8, 10), d),
            )
    pg_conn.commit()
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date, raw_samples, clamp_count, total_rows FROM agg_feed_health WHERE agency_id=%s ORDER BY date",
            (agency_id,),
        )
        by_date = {str(d): (raw, clamp, total) for d, raw, clamp, total in cur.fetchall()}
    assert by_date["2026-06-09"] == (3, 1, 3)  # 3 raw observations, 1 implausible
    assert by_date["2026-06-10"] == (1, 0, 1)


def test_agg_feed_health_counts_delayless_rows_in_total_rows_only(pg_conn, agency_id, ch_client):
    """total_rows is the ledger's view of every row; raw_samples stays the
    delay-carrying count, so a date with no delay at all still gets a row."""
    insert_updates(
        ch_client,
        agency_id,
        [
            ("a.pb", datetime(2026, 6, 9, 2, 0, tzinfo=timezone.utc), "T1", "平日", "11:00:00", "R1", 1, 60),
            ("b.pb", datetime(2026, 6, 9, 2, 0, tzinfo=timezone.utc), "T2", "平日", "11:00:00", "R1", 1, None),
            ("c.pb", datetime(2026, 6, 10, 2, 0, tzinfo=timezone.utc), "T3", "平日", "11:00:00", "R1", 1, None),
        ],
    )
    analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date, raw_samples, clamp_count, total_rows FROM agg_feed_health WHERE agency_id=%s ORDER BY date",
            (agency_id,),
        )
        by_date = {str(d): (raw, clamp, total) for d, raw, clamp, total in cur.fetchall()}
    assert by_date == {"2026-06-09": (1, 0, 2), "2026-06-10": (0, 0, 1)}


def test_agg_feed_health_counts_each_days_rows_by_ingest_source(pg_conn, agency_id, ch_client):
    """Archive ingest names a row after its archive file; the collector's push
    and ingest_live name theirs in their own namespaces, which promotion keeps.
    A day can hold either or both, and the two counts add up to total_rows."""

    def at(day):
        return datetime(2026, 6, day, 2, 0, tzinfo=timezone.utc)

    insert_updates(
        ch_client,
        agency_id,
        [
            ("20260609/a.pb", at(9), "T1", "平日", "11:00:00", "R1", 1, 60),
            ("20260609/b.pb", at(9), "T2", "平日", "11:00:00", "R1", 1, None),
            ("oracle/20260610/a.pb", at(10), "T3", "平日", "11:00:00", "R1", 1, 60),
            ("live_20260610T020000", at(10), "T4", "平日", "11:00:00", "R1", 1, 60),
            ("20260611/a.pb", at(11), "T5", "平日", "11:00:00", "R1", 1, 60),
            ("oracle/20260611/a.pb", at(11), "T6", "平日", "11:00:00", "R1", 1, 60),
            ("live_20260611T020000", at(11), "T7", "平日", "11:00:00", "R1", 1, 60),
        ],
    )
    analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date, archive_rows, live_rows, total_rows FROM agg_feed_health WHERE agency_id=%s ORDER BY date",
            (agency_id,),
        )
        by_date = {str(d): (archive, live, total) for d, archive, live, total in cur.fetchall()}
    assert by_date == {"2026-06-09": (2, 0, 2), "2026-06-10": (0, 2, 2), "2026-06-11": (1, 2, 3)}


def _set_ingest_strategy(pg_conn, agency_id, strategy):
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE agencies SET ingest_strategy = %s WHERE agency_id = %s", (strategy, agency_id))
    pg_conn.commit()


def _ch_service_delivered_row(
    trip_id,
    captured_at,
    *,
    file_name="f.pb",
    stop_sequence=1,
    schedule_relationship_trip=None,
    schedule_relationship_stop=None,
    dep_delay=60,
    route_code="R1",
):
    """One ClickHouse `updates` row shaped for `pipeline.clickhouse.insert_updates`
    (agency_id excluded), with only the fields this builder reads populated."""
    return (
        file_name,
        captured_at,
        trip_id,
        "平日",
        "11:00:00",
        route_code,
        stop_sequence,
        dep_delay,
        None,  # stop_id
        None,  # arr_delay
        schedule_relationship_trip,
        schedule_relationship_stop,
        None,  # feed_timestamp
    )


def test_analyze_builds_agg_service_delivered_daily_for_static_join_agency(pg_conn, agency_id, ch_client):
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    day1 = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)  # 2026-04-01 11:00 JST
    day2 = datetime(2026, 4, 2, 2, 0, tzinfo=timezone.utc)
    rows = [
        _ch_service_delivered_row("T1", day1, file_name="t1.pb", schedule_relationship_trip=0),
        _ch_service_delivered_row("T2", day1, file_name="t2.pb", schedule_relationship_trip=3),  # CANCELED
        _ch_service_delivered_row(
            "T3", day1, file_name="t3.pb", schedule_relationship_trip=0, schedule_relationship_stop=1
        ),  # stop SKIPPED
        _ch_service_delivered_row("T4", day2, file_name="t4.pb", schedule_relationship_trip=0),  # normal
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date, non_executed_trips FROM agg_service_delivered_daily WHERE agency_id = %s ORDER BY date",
            (agency_id,),
        )
        by_date = {str(d): n for d, n in cur.fetchall()}
    # T2 (CANCELED) + T3 (its one reported stop SKIPPED) = 2 on day1; day2's
    # T4 has no cancellation/skip -> the source query emits no row for that day at all.
    assert by_date == {"2026-04-01": 2}


def test_analyze_counts_a_trip_not_run_when_cancelled_or_every_stop_it_reports_skipped(pg_conn, agency_id, ch_client):
    """A trip is not run when its latest status is CANCELED, as the one row a
    cancellation listing no stop stores says, or when the latest status of
    every stop it reports is SKIPPED. A trip that skipped only some of its
    stops ran."""
    from pipeline.clickhouse import TRIP_LEVEL_STOP_SEQUENCE

    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    early = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)
    later = datetime(2026, 4, 1, 2, 5, tzinfo=timezone.utc)

    def stop(trip_id, at, seq, status, file_name="a.pb"):
        return _ch_service_delivered_row(
            trip_id,
            at,
            file_name=file_name,
            stop_sequence=seq,
            schedule_relationship_trip=0,
            schedule_relationship_stop=status,
        )

    served, skipped = 0, 1
    rows = [
        stop("partial", early, 1, served),
        stop("partial", early, 2, skipped),
        stop("every_stop_skipped", early, 1, skipped),
        stop("every_stop_skipped", early, 2, skipped),
        stop("skipped_then_served", early, 1, skipped),
        stop("skipped_then_served", early, 2, skipped),
        stop("skipped_then_served", later, 1, served, file_name="b.pb"),
        _ch_service_delivered_row(
            "cancelled_without_stops",
            early,
            file_name="a.pb",
            stop_sequence=TRIP_LEVEL_STOP_SEQUENCE,
            schedule_relationship_trip=3,
            dep_delay=None,
        ),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date, non_executed_trips FROM agg_service_delivered_daily WHERE agency_id = %s",
            (agency_id,),
        )
        assert {str(d): n for d, n in cur.fetchall()} == {"2026-04-01": 2}


def test_analyze_reads_the_same_latest_report_for_service_delivered_as_for_departures(pg_conn, agency_id, ch_client):
    """A report that carries neither a delay nor a CANCELED or SKIPPED status
    says nothing about whether the trip ran, so it leaves the withdrawal
    before it standing: T1, predicted and then cancelled, T2, skipped at its
    one stop, and T4, cancelled without listing a stop, each followed by such
    a report, have no departure and are not run. T3's prediction after its
    skip restores it."""
    from pipeline.clickhouse import TRIP_LEVEL_STOP_SEQUENCE

    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    first, second, third = (datetime(2026, 4, 1, 2, m, tzinfo=timezone.utc) for m in (0, 5, 10))
    no_data, skipped, canceled = 2, 1, 3

    def row(trip_id, at, file_name, *, trip_status=0, stop_status=0, dep_delay=None, stop_sequence=1):
        return _ch_service_delivered_row(
            trip_id,
            at,
            file_name=file_name,
            stop_sequence=stop_sequence,
            schedule_relationship_trip=trip_status,
            schedule_relationship_stop=stop_status,
            dep_delay=dep_delay,
        )

    rows = [
        row("T1", first, "a.pb", dep_delay=60),
        row("T1", second, "b.pb", trip_status=canceled, stop_status=no_data),
        row("T1", third, "c.pb", stop_status=no_data),
        row("T2", first, "a.pb", stop_status=skipped),
        row("T2", second, "b.pb", stop_status=no_data),
        row("T3", first, "a.pb", stop_status=skipped),
        row("T3", second, "b.pb", dep_delay=30),
        row("T3", third, "c.pb", stop_status=no_data),
        row("T4", first, "a.pb", trip_status=canceled, stop_status=None, stop_sequence=TRIP_LEVEL_STOP_SEQUENCE),
        row("T4", second, "b.pb", stop_status=no_data),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date, non_executed_trips FROM agg_service_delivered_daily WHERE agency_id = %s",
            (agency_id,),
        )
        assert {str(d): n for d, n in cur.fetchall()} == {"2026-04-01": 3}
        cur.execute("SELECT trips_observed, samples FROM agg_route_daily WHERE agency_id = %s", (agency_id,))
        assert cur.fetchall() == [(1, 1)]


def test_analyze_counts_a_stop_reported_with_neither_a_delay_nor_a_status_neither_way(pg_conn, agency_id, ch_client):
    """A trip is not run when every stop it reports with a delay or a status
    is SKIPPED; a stop it only ever reports with neither counts neither way.
    So a trip skipping one stop and reporting the other without either is not
    run, and the same trip with a third stop departing ran."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    at = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)
    skipped, no_data = 1, 2

    def stop(trip_id, seq, status, dep_delay=None):
        return _ch_service_delivered_row(
            trip_id,
            at,
            file_name="a.pb",
            stop_sequence=seq,
            schedule_relationship_trip=0,
            schedule_relationship_stop=status,
            dep_delay=dep_delay,
        )

    rows = [
        stop("skipped_and_silent", 1, skipped),
        stop("skipped_and_silent", 2, no_data),
        stop("skipped_silent_and_served", 1, skipped),
        stop("skipped_silent_and_served", 2, no_data),
        stop("skipped_silent_and_served", 3, 0, dep_delay=45),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date, non_executed_trips FROM agg_service_delivered_daily WHERE agency_id = %s",
            (agency_id,),
        )
        assert {str(d): n for d, n in cur.fetchall()} == {"2026-04-01": 1}


def test_analyze_ignores_a_cancellation_listing_no_stop_that_arrives_long_after_the_trip_ran(
    pg_conn, agency_id, ch_client
):
    """A cancellation listing no stop, the trip-level row ingest stores for it,
    counts only when captured by the trip's last scheduled departure that day
    plus 130 minutes, the bound every reading of its stops has. Four trips
    leave stops scheduled at 08:00 and 08:10 JST, each predicted at 07:55:
    one cancelled at 10:20:00, on the bound, is not run, and those cancelled
    at 10:20:01 and at 11:20, after it, ran. A trip no stop of which is
    reported, cancelled at 11:20, is not run however late that is."""
    from pipeline.clickhouse import TRIP_LEVEL_STOP_SEQUENCE

    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    jst = timezone(timedelta(hours=9))
    predicted = datetime(2026, 4, 1, 7, 55, tzinfo=jst)

    def stop(trip_id, seq, scheduled):
        clock = time.fromisoformat(scheduled)
        sec = clock.hour * 3600 + clock.minute * 60
        return ("p.pb", predicted, trip_id, "平日", scheduled, "R1", seq, 0, None, None, 0, 0, None, sec)

    def cancelled(trip_id, at):
        at = datetime.fromisoformat(f"2026-04-01T{at}+09:00")
        file_name = f"c{at:%H%M%S}.pb"
        return (file_name, at, trip_id, "平日", None, "R1", TRIP_LEVEL_STOP_SEQUENCE, None, None, None, 3, None, None)

    rows = []
    for trip_id, at in (("on_bound", "10:20:00"), ("past_bound", "10:20:01"), ("hours_later", "11:20:00")):
        rows += [stop(trip_id, 1, "08:00:00"), stop(trip_id, 2, "08:10:00"), cancelled(trip_id, at)]
    rows.append(cancelled("never_ran", "11:20:00"))
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date, non_executed_trips FROM agg_service_delivered_daily WHERE agency_id = %s",
            (agency_id,),
        )
        assert {str(d): n for d, n in cur.fetchall()} == {"2026-04-01": 2}
        cur.execute("SELECT trips_observed, samples FROM agg_route_daily WHERE agency_id = %s", (agency_id,))
        assert cur.fetchall() == [(3, 6)]


def test_analyze_bounds_a_cancellation_listing_no_stop_by_a_last_stop_reported_only_as_its_arrival(
    pg_conn, agency_id, ch_client
):
    """A feed that reports arrivals reports a trip's last stop as its arrival
    alone. The trip's last scheduled departure is still that stop's, 08:40
    JST here after departures at 08:00 and 08:10, so a cancellation listing no
    stop counts until 10:50:00: one at 10:40, past 08:10's bound, is not run,
    and one at 10:50:01 ran."""
    from pipeline.clickhouse import TRIP_LEVEL_STOP_SEQUENCE

    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    jst = timezone(timedelta(hours=9))
    predicted = datetime(2026, 4, 1, 7, 55, tzinfo=jst)

    def stop(trip_id, seq, scheduled, *, dep_delay=0, arr_delay=None):
        clock = time.fromisoformat(scheduled)
        sec = clock.hour * 3600 + clock.minute * 60
        return ("p.pb", predicted, trip_id, "平日", scheduled, "R1", seq, dep_delay, None, arr_delay, 0, 0, None, sec)

    def cancelled(trip_id, at):
        at = datetime.fromisoformat(f"2026-04-01T{at}+09:00")
        file_name = f"c{at:%H%M%S}.pb"
        return (file_name, at, trip_id, "平日", None, "R1", TRIP_LEVEL_STOP_SEQUENCE, None, None, None, 3, None, None)

    rows = []
    for trip_id, at in (("inside_last_stop", "10:40:00"), ("past_last_stop", "10:50:01")):
        rows += [
            stop(trip_id, 1, "08:00:00"),
            stop(trip_id, 2, "08:10:00"),
            stop(trip_id, 3, "08:40:00", dep_delay=None, arr_delay=30),
            cancelled(trip_id, at),
        ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date, non_executed_trips FROM agg_service_delivered_daily WHERE agency_id = %s",
            (agency_id,),
        )
        assert {str(d): n for d, n in cur.fetchall()} == {"2026-04-01": 1}


def test_analyze_counts_each_trip_not_run_under_the_one_route_its_latest_report_names(pg_conn, agency_id, ch_client):
    """Each trip-day not run lands under one route, so an agency's day is the
    sum of its routes: the route its latest report naming one names, and ''
    where no report names one. A trip both cancelled and skipped at every
    stop counts once."""
    from pipeline.clickhouse import TRIP_LEVEL_STOP_SEQUENCE

    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    early = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)
    later = datetime(2026, 4, 1, 2, 5, tzinfo=timezone.utc)
    next_day = datetime(2026, 4, 2, 2, 0, tzinfo=timezone.utc)
    canceled, skipped = 3, 1

    def row(trip_id, at, route_code, *, trip_status=0, stop_status=None, stop_sequence=1, file_name="a.pb"):
        return _ch_service_delivered_row(
            trip_id,
            at,
            file_name=file_name,
            stop_sequence=stop_sequence,
            schedule_relationship_trip=trip_status,
            schedule_relationship_stop=stop_status,
            route_code=route_code,
        )

    rows = [
        row("A1", early, "RA", trip_status=canceled),
        row("A2", early, "RA", stop_status=skipped),
        # Cancelled and skipped at its one stop: one trip not run, not two.
        row("A3", early, "RA", trip_status=canceled, stop_status=skipped),
        row("B1", early, "RB", trip_status=canceled),
        # The later report names no route, so the earlier one's stands.
        row("B2", early, "RB", stop_status=skipped),
        row("B2", later, None, stop_status=skipped, file_name="b.pb"),
        # Renamed mid-day: the latest report's route.
        row("C1", early, "RA", trip_status=canceled),
        row("C1", later, "RC", trip_status=canceled, file_name="b.pb"),
        row(
            "N1",
            early,
            None,
            trip_status=canceled,
            stop_sequence=TRIP_LEVEL_STOP_SEQUENCE,
        ),
        row("RAN", early, "RA"),
        row("A1", next_day, "RA", trip_status=canceled, file_name="c.pb"),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date, route_code, non_executed_trips FROM agg_service_delivered_daily WHERE agency_id = %s",
            (agency_id,),
        )
        by_route = {(str(d), code): n for d, code, n in cur.fetchall()}
    assert by_route == {
        ("2026-04-01", "RA"): 3,
        ("2026-04-01", "RB"): 2,
        ("2026-04-01", "RC"): 1,
        ("2026-04-01", ""): 1,
        ("2026-04-02", "RA"): 1,
    }


def test_analyze_leaves_no_departure_for_a_trip_predicted_and_then_cancelled_without_listing_a_stop(
    pg_conn, agency_id, ch_client, tmp_path
):
    """Archive ingest stores a cancellation that lists no stop as a
    withdrawal of each stop its trip has not left yet. T1, cancelled before
    it set off, leaves no departure and is not observed. T3, cancelled after
    its first stop, keeps that departure. T4, cancelled after its last stop,
    keeps both. A trip whose last status is CANCELED is not run, so T1, T3 and
    T4 all count as not run, and only T2 ran. The predictions name the route
    and the cancellations name none, so each withdrawal takes the route from
    the timetable, which is the one the predictions named."""
    from pipeline.ingest import ingest
    from tests.fixtures.gtfs_rt import stop_time_update, trip_update, trip_update_feed

    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name) VALUES (%s, 'S1', 'Stop 1')", (agency_id,)
        )
        for trip_id, departures in (
            ("T1", ("11:00:00", "11:05:00")),
            ("T2", ("11:30:00", "11:35:00")),
            ("T3", ("10:57:00", "11:10:00")),
            ("T4", ("10:50:00", "10:56:00")),
        ):
            cur.execute(
                "INSERT INTO static_trips (agency_id, trip_id, route_id, service_id, static_version_id) "
                "VALUES (%s, %s, 'R1', '平日', 'gtfs_static_20260401')",
                (agency_id, trip_id),
            )
            for seq, departure in enumerate(departures, start=1):
                cur.execute(
                    "INSERT INTO static_stop_times (agency_id, trip_id, stop_sequence, stop_id, departure_time) "
                    "VALUES (%s, %s, %s, 'S1', %s)",
                    (agency_id, trip_id, seq, departure),
                )
    pg_conn.commit()
    predicted_at = int(datetime(2026, 4, 1, 1, 55, tzinfo=timezone.utc).timestamp())

    def predicted(trip_id):
        return trip_update(
            trip_id, stop_time_update(1, departure_delay=60), stop_time_update(2, departure_delay=60), route_id="R1"
        )

    (tmp_path / "20260401").mkdir()
    (tmp_path / "20260401" / "TripUpdate_015500.pb").write_bytes(
        trip_update_feed(*(predicted(trip_id) for trip_id in ("T1", "T2", "T3", "T4")), timestamp=predicted_at)
    )
    (tmp_path / "20260401" / "TripUpdate_015800.pb").write_bytes(
        trip_update_feed(
            *(trip_update(trip_id, schedule_relationship=3) for trip_id in ("T1", "T3", "T4")),
            predicted("T2"),
            timestamp=predicted_at + 180,
        )
    )
    # The cancelling poll: T1's two stops, T3's second, T4's trip-level row, T2's two predictions.
    assert ingest(str(tmp_path), agency_id, pg_conn, ch_client) == 8 + 6
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute("SELECT samples, trips_observed FROM agg_route_daily WHERE agency_id = %s", (agency_id,))
        assert cur.fetchall() == [(5, 3)]
        cur.execute(
            "SELECT date, route_code, non_executed_trips FROM agg_service_delivered_daily WHERE agency_id = %s",
            (agency_id,),
        )
        # Under the route the withdrawals take from the timetable.
        assert {(str(d), code): n for d, code, n in cur.fetchall()} == {("2026-04-01", "R1"): 3}


def test_analyze_skips_agg_service_delivered_daily_for_non_static_join_agency(pg_conn, agency_id, ch_client):
    """An agency whose ingest_strategy isn't static_join must get zero rows in
    agg_service_delivered_daily regardless of what schedule_relationship_*
    values happen to be present in `updates` -- the read path's "not
    available" determination keys off ingest_strategy, and this builder must
    not waste a ClickHouse scan on an agency that will never read as
    populated anyway."""
    day1 = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)
    insert_updates(
        ch_client, agency_id, [_ch_service_delivered_row("T1", day1, file_name="t1.pb", schedule_relationship_trip=3)]
    )
    analyze(agency_id, pg_conn, ch_client)  # agency_id fixture leaves ingest_strategy NULL

    with pg_conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM agg_service_delivered_daily WHERE agency_id = %s", (agency_id,))
        count = cur.fetchone()[0]
    assert count == 0


def test_analyze_service_delivered_daily_latest_stop_observation_wins_over_stale_skip(pg_conn, agency_id, ch_client):
    """A stop flagged SKIPPED on an early poll, corrected back to
    normal on a later poll (higher captured_at), must not count as
    non-executed -- the stop-level subquery's raw WHERE must not filter
    `schedule_relationship_stop IS NOT NULL` before argMax runs, or the
    corrective NULL is dropped before the aggregate ever sees it and the
    stale SKIPPED=1 wins."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    early = datetime(2026, 4, 1, 1, 0, tzinfo=timezone.utc)
    later = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)
    rows = [
        # T1: early poll SKIPPED, later poll corrects it back to normal.
        _ch_service_delivered_row(
            "T1", early, file_name="a.pb", schedule_relationship_trip=0, schedule_relationship_stop=1
        ),
        _ch_service_delivered_row(
            "T1", later, file_name="b.pb", schedule_relationship_trip=0, schedule_relationship_stop=None
        ),
        # T2: genuinely SKIPPED, no later correction -- must count.
        _ch_service_delivered_row(
            "T2", early, file_name="c.pb", schedule_relationship_trip=0, schedule_relationship_stop=1
        ),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT non_executed_trips FROM agg_service_delivered_daily WHERE agency_id = %s AND date = '2026-04-01'",
            (agency_id,),
        )
        row = cur.fetchone()
    assert row is not None
    assert row[0] == 1  # only T2; T1's correction must not resurrect the stale SKIPPED flag


def test_service_delivered_rebuilds_only_the_changed_day(pg_conn, agency_id, ch_client):
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    day1 = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)
    day2 = datetime(2026, 4, 2, 2, 0, tzinfo=timezone.utc)
    insert_updates(
        ch_client,
        agency_id,
        [
            _ch_service_delivered_row("T1", day1, file_name="t1.pb", schedule_relationship_trip=3),
            _ch_service_delivered_row("T2", day2, file_name="t2.pb", schedule_relationship_trip=3),
        ],
    )
    analyze(agency_id, pg_conn, ch_client)
    # Values no build would produce. day1's survives only if the next run
    # leaves that day alone; day2's is replaced by 2 only if the rebuild reads
    # the whole day (T2 and T3), not just the new row (which would give 1).
    with pg_conn.cursor() as cur:
        cur.execute(
            "UPDATE agg_service_delivered_daily SET non_executed_trips = "
            "CASE WHEN date = %s THEN 99 ELSE 77 END WHERE agency_id = %s",
            (day1.date(), agency_id),
        )
    pg_conn.commit()
    # A new cancellation lands on day2 only. day2 is 11:00 JST, so the UTC
    # value's .date() is already the JST service date.
    insert_updates(
        ch_client, agency_id, [_ch_service_delivered_row("T3", day2, file_name="t3.pb", schedule_relationship_trip=3)]
    )
    from pipeline.analyze import _dates_needing_rebuild

    assert _dates_needing_rebuild(agency_id, pg_conn, ch_client) == [day2.date()]
    analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date, non_executed_trips FROM agg_service_delivered_daily WHERE agency_id = %s ORDER BY date",
            (agency_id,),
        )
        assert {str(d): n for d, n in cur.fetchall()} == {"2026-04-01": 99, "2026-04-02": 2}


def _seed_route_headway_schedule(
    pg_conn, agency_id, route_id, service_id, stop_id, departure_times, *, terminus=True, stem=None
):
    """Seed one route's static schedule: one trip per entry in
    *departure_times* (GTFS "HH:MM:SS" text), all under *service_id*, all
    calling at *stop_id* -- gives the headway builders consecutive departures
    to diff. Also seeds a matching static_stops row so `_static_loaded`
    (has_static) sees this agency.

    With *terminus*, each trip then ends at its own terminus stop, which no
    headway reads, so *stop_id* is not every trip's last. With *stem*, the
    trips carry that version name and a calendar runs *service_id* every day
    of 2026: what a day's own timetable needs to judge its scheduled headways."""
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            (agency_id, stop_id, stop_id),
        )
        cur.execute(
            "INSERT INTO static_routes (agency_id, route_id, route_short_name) VALUES (%s, %s, %s) "
            "ON CONFLICT DO NOTHING",
            (agency_id, route_id, route_id),
        )
        for i, dep in enumerate(departure_times):
            trip_id = f"{route_id}_T{i}"
            cur.execute(
                "INSERT INTO static_trips (agency_id, trip_id, route_id, service_id, static_version_id) "
                "VALUES (%s, %s, %s, %s, %s)",
                (agency_id, trip_id, route_id, service_id, stem),
            )
            cur.execute(
                "INSERT INTO static_stop_times (agency_id, trip_id, stop_sequence, stop_id, departure_time) "
                "VALUES (%s, %s, 1, %s, %s)",
                (agency_id, trip_id, stop_id, dep),
            )
            if terminus:
                cur.execute(
                    "INSERT INTO static_stop_times (agency_id, trip_id, stop_sequence, stop_id, departure_time) "
                    "VALUES (%s, %s, 2, %s, %s)",
                    (agency_id, trip_id, f"{stop_id}_end", dep),
                )
        if stem is not None:
            cur.execute(
                "INSERT INTO static_calendar (agency_id, service_id, monday, tuesday, wednesday, thursday, friday, "
                "saturday, sunday, start_date, end_date) VALUES (%s, %s, true, true, true, true, true, true, true, "
                "'2026-01-01', '2026-12-31') ON CONFLICT DO NOTHING",
                (agency_id, service_id),
            )
    pg_conn.commit()


def _kept_wait(pg_conn, agency_id, route_code):
    """The scheduled mean wait the loaded timetable's kept sums give *route_code*
    (agg_sql.route_headway_sql(all_routes=True), what pipeline.static_headways keeps)."""
    from pipeline import agg_sql
    from pipeline.headways import mean_wait_from_sums

    with pg_conn.cursor() as cur:
        cur.execute(agg_sql.route_headway_sql(all_routes=True), {"agency_id": agency_id})
        kept = {route: (total, squares) for route, _median, total, squares, _departures in cur.fetchall()}
    return mean_wait_from_sums(*kept[route_code])


def test_analyze_classifies_high_frequency_route_from_static_schedule(pg_conn, agency_id, ch_client):
    """A route every 8 minutes from 08:00 to 10:56 is classified
    high-frequency: every gap frequent, and three hours of five departures
    or more. A 30-minute one is not, nor a morning burst every 12 minutes
    from 05:30 to 06:30 with one more trip at 17:40, though its median gap
    is 12 minutes: its frequent gaps cover 3,600 of 43,800 s, and no hour
    has five departures. Purely static-schedule-derived -- no RT `updates`
    data is seeded at all, confirming agg_route_headway doesn't depend on
    ClickHouse history."""
    _seed_route_headway_schedule(
        pg_conn,
        agency_id,
        "R_FREQ",
        "WD",
        "s1",
        [f"{8 + k * 8 // 60:02d}:{k * 8 % 60:02d}:00" for k in range(23)],
    )
    _seed_route_headway_schedule(
        pg_conn,
        agency_id,
        "R_BURST",
        "WD",
        "s2",
        ["05:30:00", "05:42:00", "05:54:00", "06:06:00", "06:18:00", "06:30:00", "17:40:00"],
    )
    _seed_route_headway_schedule(
        pg_conn,
        agency_id,
        "R_SLOW",
        "WD",
        "s1",
        ["08:00:00", "08:30:00", "09:00:00"],
    )
    _analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT route_code, scheduled_headway_median_sec, is_high_frequency "
            "FROM agg_route_headway WHERE agency_id = %s ORDER BY route_code",
            (agency_id,),
        )
        by_route = {r[0]: (r[1], r[2], _kept_wait(pg_conn, agency_id, r[0])) for r in cur.fetchall()}

    freq_median, freq_hf, freq_wait = by_route["R_FREQ"]
    assert abs(freq_median - 480) < 1  # hand-computed: 480s (8 min) between every pair
    assert freq_hf is True
    # Perfectly regular headway -> mean wait reduces to headway/2 (the
    # E[H^2]/(2E[H]) formula, see pipeline.headways.mean_wait_from_sums).
    assert abs(freq_wait - 240) < 1

    slow_median, slow_hf, slow_wait = by_route["R_SLOW"]
    assert abs(slow_median - 1800) < 1  # hand-computed: 1800s (30 min) between every pair
    assert slow_hf is False
    assert abs(slow_wait - 900) < 1

    burst_median, burst_hf, _burst_wait = by_route["R_BURST"]
    assert burst_median == 720
    assert burst_hf is False


def test_agg_route_headway_parses_departure_times_like_hms_to_sec_sql(pg_conn, agency_id, ch_client):
    """The headway builder shares hms_to_sec_sql's parse: an H:MM departure
    (no seconds) counts as a departure, and an out-of-range minute does not."""
    _seed_route_headway_schedule(
        pg_conn,
        agency_id,
        "R_PARSE",
        "WD",
        "s1",
        ["8:00", "8:10:00", "8:20:00", "8:75:00"],
    )
    _analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT scheduled_samples, scheduled_headway_median_sec FROM agg_route_headway "
            "WHERE agency_id = %s AND route_code = 'R_PARSE'",
            (agency_id,),
        )
        samples, median = cur.fetchone()
    assert samples == 2  # three valid departures -> two gaps
    assert median == 600


def test_agg_route_headway_counts_whitespace_padded_departure_times(pg_conn, agency_id, ch_client):
    """A padded departure_time is still a departure: the headway builder
    parses through hms_to_sec_sql, which ignores surrounding whitespace."""
    _seed_route_headway_schedule(
        pg_conn,
        agency_id,
        "R_PAD",
        "WD",
        "s1",
        ["8:00:00", " 8:10:00 ", "\t8:20:00\n"],
    )
    _analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT scheduled_samples, scheduled_headway_median_sec FROM agg_route_headway "
            "WHERE agency_id = %s AND route_code = 'R_PAD'",
            (agency_id,),
        )
        samples, median = cur.fetchone()
    assert samples == 2
    assert median == 600


def test_agg_route_headway_takes_the_mean_of_the_two_middle_gaps_of_an_even_count(pg_conn, agency_id, ch_client):
    """Gaps of 8 and 20 minutes have a 14-minute median, the mean of the two
    middles, as the actual side's statistics.median takes it, so the route is
    not high-frequency. The lower middle alone would read 8 minutes."""
    _seed_route_headway_schedule(pg_conn, agency_id, "R_EVEN", "WD", "s1", ["08:00:00", "08:08:00", "08:28:00"])
    _analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT scheduled_samples, scheduled_headway_median_sec, is_high_frequency FROM agg_route_headway "
            "WHERE agency_id = %s AND route_code = 'R_EVEN'",
            (agency_id,),
        )
        assert cur.fetchone() == (2, 840, False)


@pytest.mark.parametrize("after_midnight", ["00:10:00", "24:10:00"])
def test_agg_route_headway_places_an_after_midnight_departure_on_its_service_day(
    pg_conn, agency_id, ch_client, after_midnight
):
    """23:30, 23:50 and an after-midnight departure written either as GTFS's
    extended 24:10 or as a plain clock 00:10: both are 20 minutes after 23:50,
    never a departure before the evening's first, which would add a false gap
    of 23 h 20 min that both the median of the two gaps and the mean wait take in."""
    _seed_route_headway_schedule(pg_conn, agency_id, "R_NIGHT", "WD", "s1", ["23:30:00", "23:50:00", after_midnight])
    _analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT scheduled_samples, scheduled_headway_median_sec FROM agg_route_headway "
            "WHERE agency_id = %s AND route_code = 'R_NIGHT'",
            (agency_id,),
        )
        samples, median = cur.fetchone()
    assert (samples, median) == (2, 1200)
    assert _kept_wait(pg_conn, agency_id, "R_NIGHT") == pytest.approx(600)


def _ch_headway_row(
    trip_id,
    captured_at,
    *,
    stop_id,
    scheduled_time="08:00:00",
    scheduled_sec=None,
    dep_delay=0,
    file_name="f.pb",
    route_code="R1",
    stop_sequence=1,
    schedule_relationship_trip=None,
):
    """One ClickHouse `updates` row shaped for `pipeline.clickhouse.insert_updates`
    (agency_id excluded), with only the fields agg_route_headway_daily reads
    populated. `scheduled_sec` follows `scheduled_time` as static_join writes it,
    unless given: an extended-hour departure carries it alone."""
    if scheduled_sec is None and scheduled_time is not None:
        scheduled_sec = parse_departure_time(scheduled_time)[2]
    return (
        file_name,
        captured_at,
        trip_id,
        "平日",
        scheduled_time,
        route_code,
        stop_sequence,
        dep_delay,
        stop_id,
        None,  # arr_delay
        schedule_relationship_trip,
        None,  # schedule_relationship_stop
        None,  # feed_timestamp
        scheduled_sec,
    )


def _ch_dwell_run_polls(
    trip_id,
    captured_at,
    stop_sequence,
    dep_delay,
    arr_delay,
    *,
    route_code="R1",
    service_type="平日",
    arrival_offset_sec=-30,
):
    """The ClickHouse `updates` rows one stop visit gets from a static_join
    feed, shaped for `pipeline.clickhouse.insert_updates` (agency_id excluded).

    The feed reports a stop's departure and its arrival in separate polls,
    never on one row, so each reading present is its own row of its own poll:
    the departure at *captured_at*, the arrival *arrival_offset_sec* from it.
    The default puts the arrival first, as a bus reports them; a positive
    offset leaves the departure the prediction standing before the arrival.
    A trip's last stop gets arrival polls only."""
    rows = []
    for kind, at, dep, arr in (
        ("dep", captured_at, dep_delay, None),
        ("arr", captured_at + timedelta(seconds=arrival_offset_sec), None, arr_delay),
    ):
        if dep is None and arr is None:
            continue
        rows.append(
            (
                f"{kind}-{trip_id}-{stop_sequence}-{at:%H%M%S}.pb",
                at,
                trip_id,
                service_type,
                "10:00:00",  # scheduled_time -- unused by this builder, must still be a valid time string
                route_code,
                stop_sequence,
                dep,
                "S1",  # stop_id
                arr,
                None,  # schedule_relationship_trip
                None,  # schedule_relationship_stop
                None,  # feed_timestamp
            )
        )
    return rows


def test_analyze_reconstructs_actual_headway_for_static_join_agency(pg_conn, agency_id, ch_client):
    """Three trips at the same stop_id on the same route, actual (scheduled
    + dep_delay) departures 8 minutes apart -- a low-noise fixture whose
    reconstructed median headway must land within a few seconds of the
    hand-computed 480s value."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    day = datetime(2026, 3, 31, 23, 0, tzinfo=timezone.utc)  # 2026-04-01 08:00 JST, before its departures
    rows = [
        _ch_headway_row("T1", day, stop_id="s1", scheduled_time="08:00:00", dep_delay=0, file_name="a.pb"),
        _ch_headway_row("T2", day, stop_id="s1", scheduled_time="08:08:00", dep_delay=0, file_name="b.pb"),
        _ch_headway_row("T3", day, stop_id="s1", scheduled_time="08:16:03", dep_delay=-3, file_name="c.pb"),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT actual_headway_median_sec, actual_samples, actual_headway_sum_sec, "
            "actual_headway_sumsq_sec2, long_gap_count FROM agg_route_headway_daily "
            "WHERE agency_id = %s AND route_code = 'R1'",
            (agency_id,),
        )
        row = cur.fetchone()
    assert row is not None
    median_sec, samples, sum_sec, sumsq_sec2, long_gap_count = row
    assert samples == 2  # 3 events -> 2 consecutive gaps
    assert abs(median_sec - 480) <= 3
    # Both gaps land exactly on 480s -- sum/sumsq are the sufficient
    # statistics behind that same median, additive across days (see
    # pipeline.headways module docstring).
    assert abs(sum_sec - 960) <= 6
    assert abs(sumsq_sec2 - 460800) <= 6000
    # No timetable is loaded, so the day has no scheduled headways to judge
    # it by: its long gaps are not counted, which is not a count of none.
    assert long_gap_count is None


def test_analyze_leaves_a_cancelled_departure_out_of_the_actual_headway(pg_conn, agency_id, ch_client):
    """T2's departure was predicted and then withdrawn by a later poll
    cancelling its trip, so the stop saw T1 and T3 alone: one 960 s gap, not
    two of 480 s."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    day = datetime(2026, 3, 31, 23, 0, tzinfo=timezone.utc)  # 2026-04-01 08:00 JST, before its departures
    rows = [
        _ch_headway_row("T1", day, stop_id="s1", scheduled_time="08:00:00", dep_delay=0, file_name="a.pb"),
        _ch_headway_row("T2", day, stop_id="s1", scheduled_time="08:08:00", dep_delay=0, file_name="b.pb"),
        _ch_headway_row(
            "T2",
            day + timedelta(minutes=5),
            stop_id="s1",
            scheduled_time="08:08:00",
            dep_delay=None,
            file_name="d.pb",
            schedule_relationship_trip=3,
        ),
        _ch_headway_row("T3", day, stop_id="s1", scheduled_time="08:16:03", dep_delay=-3, file_name="c.pb"),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    row = _actual_headway_row(pg_conn, agency_id)
    assert row is not None
    median_sec, samples = row
    assert samples == 1
    assert abs(median_sec - 960) <= 3


def _actual_headway_row(pg_conn, agency_id):
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT actual_headway_median_sec, actual_samples FROM agg_route_headway_daily "
            "WHERE agency_id = %s AND route_code = 'R1'",
            (agency_id,),
        )
        return cur.fetchone()


def test_analyze_reconstructs_actual_headway_from_extended_hour_departures(pg_conn, agency_id, ch_client):
    """GTFS writes a departure after midnight as 24:30:00. static_join stores
    that in scheduled_sec alone, with scheduled_time NULL; the late-night gaps
    still count, as they do on the scheduled side."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    night = datetime(2026, 4, 1, 15, 40, tzinfo=timezone.utc)  # 00:40 JST, still the 1 April service day
    rows = [
        _ch_headway_row("T1", night, stop_id="s1", scheduled_time=None, scheduled_sec=88200, file_name="a.pb"),
        _ch_headway_row("T2", night, stop_id="s1", scheduled_time=None, scheduled_sec=88680, file_name="b.pb"),
        _ch_headway_row("T3", night, stop_id="s1", scheduled_time=None, scheduled_sec=89160, file_name="c.pb"),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    row = _actual_headway_row(pg_conn, agency_id)
    assert row is not None
    median_sec, samples = row
    assert samples == 2
    assert abs(median_sec - 480) <= 1


@pytest.mark.parametrize(
    ("scheduled_time", "scheduled_sec"),
    [("00:10:00", None), (None, 87000)],
    ids=["clock", "extended"],
)
def test_analyze_reconstructs_actual_headway_across_midnight(
    pg_conn, agency_id, ch_client, scheduled_time, scheduled_sec
):
    """The last departure of the 1 April service day runs at 00:10, which a
    feed stores either as the clock it wrote (600) or as GTFS's extended 24:10
    (87000). Either way it follows 23:50 by 20 minutes: there is no gap from
    00:10 forward to 23:30, and the 23:50 -> 00:10 gap is kept."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    night = datetime(2026, 4, 1, 15, 10, tzinfo=timezone.utc)  # 00:10 JST, still the 1 April service day
    rows = [
        _ch_headway_row("T1", night, stop_id="s1", scheduled_time="23:30:00", file_name="a.pb"),
        _ch_headway_row("T2", night, stop_id="s1", scheduled_time="23:50:00", file_name="b.pb"),
        _ch_headway_row(
            "T3", night, stop_id="s1", scheduled_time=scheduled_time, scheduled_sec=scheduled_sec, file_name="c.pb"
        ),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date::text, actual_headway_median_sec, actual_samples, actual_headway_sum_sec "
            "FROM agg_route_headway_daily WHERE agency_id = %s AND route_code = 'R1'",
            (agency_id,),
        )
        rows_out = cur.fetchall()
    assert rows_out == [("2026-04-01", 1200, 2, 2400)]


def test_analyze_reconstructs_actual_headway_keeps_an_event_whose_latest_poll_is_implausible(
    pg_conn, agency_id, ch_client
):
    """A frozen-feed spike in an event's latest poll is dropped before the
    latest-observation-wins dedup, as build_dedup_ch_sql drops it, so the event
    keeps its last plausible estimate instead of vanishing and merging its two
    neighbouring gaps into one."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    day = datetime(2026, 3, 31, 23, 0, tzinfo=timezone.utc)  # 2026-04-01 08:00 JST, before its departures
    rows = [
        _ch_headway_row("T1", day, stop_id="s1", scheduled_time="08:00:00", file_name="a.pb"),
        _ch_headway_row("T2", day, stop_id="s1", scheduled_time="08:08:00", file_name="b.pb"),
        _ch_headway_row(
            "T2", day + timedelta(minutes=1), stop_id="s1", scheduled_time="08:08:00", dep_delay=9000, file_name="c.pb"
        ),
        _ch_headway_row("T3", day, stop_id="s1", scheduled_time="08:16:00", file_name="d.pb"),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    row = _actual_headway_row(pg_conn, agency_id)
    assert row is not None
    median_sec, samples = row
    assert samples == 2
    assert abs(median_sec - 480) <= 1


def test_analyze_reconstructs_actual_headway_takes_the_schedule_from_the_latest_poll(pg_conn, agency_id, ch_client):
    """A static reload can move an event's scheduled departure between two of
    its polls. The event's time pairs the latest poll's delay with that same
    poll's schedule, never an older one."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    day = datetime(2026, 3, 31, 23, 0, tzinfo=timezone.utc)  # 2026-04-01 08:00 JST, before its departures
    rows = [
        _ch_headway_row("T1", day, stop_id="s1", scheduled_time="08:00:00", file_name="a.pb"),
        _ch_headway_row("T2", day, stop_id="s1", scheduled_time="08:08:00", file_name="b.pb"),
        _ch_headway_row("T2", day + timedelta(minutes=1), stop_id="s1", scheduled_time="08:10:00", file_name="c.pb"),
        _ch_headway_row("T3", day, stop_id="s1", scheduled_time="08:16:00", file_name="d.pb"),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT actual_headway_sumsq_sec2 FROM agg_route_headway_daily WHERE agency_id = %s AND route_code = 'R1'",
            (agency_id,),
        )
        (sumsq_sec2,) = cur.fetchone()
    # 08:00 -> 08:10 -> 08:16 is 600s then 360s; the older 08:08 would give 480s twice.
    assert sumsq_sec2 == 600**2 + 360**2


def test_analyze_reconstructs_actual_headway_keeps_both_visits_of_a_looping_route(pg_conn, agency_id, ch_client):
    """A looping/branching route can visit the same physical stop_id twice
    within one trip, at two different stop_sequence values. The per-event
    dedup must key on (trip_id, stop_sequence), not trip_id alone, so both
    visits survive as distinct events -- collapsing them via argMax on
    trip_id alone would silently discard one real departure."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    day = datetime(2026, 3, 31, 23, 0, tzinfo=timezone.utc)  # 2026-04-01 08:00 JST, before its departures
    rows = [
        # T1 revisits stop s1 twice within its own trip (stop_sequence 1 and 5),
        # ten minutes apart -- two distinct real events sharing the same trip_id.
        _ch_headway_row(
            "T1",
            day,
            stop_id="s1",
            scheduled_time="08:00:00",
            dep_delay=0,
            file_name="a.pb",
            stop_sequence=1,
        ),
        _ch_headway_row(
            "T1",
            day,
            stop_id="s1",
            scheduled_time="08:10:00",
            dep_delay=0,
            file_name="b.pb",
            stop_sequence=5,
        ),
        # T2 makes a single, ordinary visit to the same stop.
        _ch_headway_row(
            "T2",
            day,
            stop_id="s1",
            scheduled_time="08:20:00",
            dep_delay=0,
            file_name="c.pb",
            stop_sequence=1,
        ),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    row = _actual_headway_row(pg_conn, agency_id)
    assert row is not None
    median_sec, samples = row
    # 3 distinct events (08:00, 08:10, 08:20) -> 2 consecutive gaps. A buggy
    # dedup that collapses T1's two stop_sequence values into one event would
    # only see 2 events -> 1 sample.
    assert samples == 2
    assert abs(median_sec - 600) <= 3


def test_analyze_reconstructs_actual_headway_long_gap_count_against_scheduled_median(pg_conn, agency_id, ch_client):
    """A route classified high-frequency by its static schedule (8-minute /
    480s scheduled headway) whose RT-reconstructed gaps for one day show a
    bunched pair (30s) followed by a compensating long gap (900s, over
    1.75 * 480s = 840s) -- long_gap_count must count only the 900s gap,
    measured against the day's own timetable: the one in force, under the
    service its calendar runs that day. R1_T0 leaves 450s late at 08:07:30,
    R1_T1 on time at 08:08:00, R1_T2 420s late at 08:23:00."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    _seed_route_headway_schedule(
        pg_conn,
        agency_id,
        "R1",
        "WD",
        "s1",
        ["08:00:00", "08:08:00", "08:16:00", "08:24:00", "08:32:00"],
        stem="gtfs_static_20260301",
    )
    day = datetime(2026, 3, 31, 23, 0, tzinfo=timezone.utc)  # 2026-04-01 08:00 JST, before its departures
    rows = [
        _ch_headway_row("R1_T0", day, stop_id="s1", scheduled_time="08:00:00", dep_delay=450, file_name="a.pb"),
        _ch_headway_row("R1_T1", day, stop_id="s1", scheduled_time="08:08:00", dep_delay=0, file_name="b.pb"),
        _ch_headway_row("R1_T2", day, stop_id="s1", scheduled_time="08:16:00", dep_delay=420, file_name="c.pb"),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT actual_samples, actual_headway_sum_sec, actual_headway_sumsq_sec2, long_gap_count "
            "FROM agg_route_headway_daily WHERE agency_id = %s AND route_code = 'R1'",
            (agency_id,),
        )
        row = cur.fetchone()
    assert row is not None
    samples, sum_sec, sumsq_sec2, long_gap_count = row
    assert samples == 2  # gaps: 30s, 900s
    assert abs(sum_sec - 930) <= 3
    assert abs(sumsq_sec2 - (30 * 30 + 900 * 900)) <= 3000
    assert long_gap_count == 1  # only the 900s gap exceeds 1.75 * 480 = 840


def test_analyze_skips_agg_route_headway_daily_for_non_static_join_agency(pg_conn, agency_id, ch_client):
    """Mirrors agg_service_delivered_daily's equivalent guard: an agency
    whose ingest_strategy isn't static_join never gets a row here, since
    stop_id is only confirmed populated for static_join feeds."""
    day = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)
    rows = [
        _ch_headway_row("T1", day, stop_id="s1", scheduled_time="08:00:00", dep_delay=0, file_name="a.pb"),
        _ch_headway_row("T2", day, stop_id="s1", scheduled_time="08:08:00", dep_delay=0, file_name="b.pb"),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)  # agency_id fixture leaves ingest_strategy NULL

    with pg_conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM agg_route_headway_daily WHERE agency_id = %s", (agency_id,))
        count = cur.fetchone()[0]
    assert count == 0


def _seed_dwell_run_schedule(pg_conn, agency_id, trip_id):
    """Static schedule for a 4-stop trip, matching
    tests/unit/test_dwell_run.py's hand-computed fixtures: stop 2 has a 60s
    scheduled dwell (10:05:00 arrival / 10:06:00 departure); stops 1, 3 and
    the terminus, stop 4 (10:15:00), have zero scheduled dwell
    (arrival_time == departure_time)."""
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name) VALUES (%s, 'S1', 'Test Stop')",
            (agency_id,),
        )
        for seq, arr, dep in [
            (1, "10:00:00", "10:00:00"),
            (2, "10:05:00", "10:06:00"),
            (3, "10:10:00", "10:10:00"),
            (4, "10:15:00", "10:15:00"),
        ]:
            cur.execute(
                "INSERT INTO static_stop_times "
                "(agency_id, trip_id, stop_sequence, stop_id, arrival_time, departure_time) "
                "VALUES (%s, %s, %s, 'S1', %s, %s)",
                (agency_id, trip_id, seq, arr, dep),
            )
    pg_conn.commit()


def _dwell_run_totals(pg_conn, agency_id):
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT dwell_samples, dwell_sum_sec, run_samples, run_sum_sec "
            "FROM agg_route_daily_dwell_run WHERE agency_id = %s AND route_code = 'R1'",
            (agency_id,),
        )
        return cur.fetchone()


def test_analyze_builds_agg_route_daily_dwell_run_for_static_join_agency(pg_conn, agency_id, ch_client):
    """Known synthetic arrival/departure timestamps (mirroring
    tests/unit/test_dwell_run.py's hand-computed fixture), reported in
    separate polls as the feed sends them, produce the expected dwell/running
    split once run through analyze()'s SQL builder.

    Stop 1 has no arrival poll -> contributes neither dwell nor running.
    Stop 2: actual arrival 36320s, actual departure 36410s -> dwell 90s;
    running (vs. stop 1's actual departure 36030s) 290s.
    Stop 3: actual arrival == actual departure == 36610s -> dwell 0s;
    running (vs. stop 2's actual departure 36410s) 200s.
    """
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    _seed_dwell_run_schedule(pg_conn, agency_id, "T1")
    day = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)  # 2026-04-01 11:00 JST
    rows = [
        *_ch_dwell_run_polls("T1", day, 1, 30, None),
        *_ch_dwell_run_polls("T1", day, 2, 50, 20),
        *_ch_dwell_run_polls("T1", day, 3, 10, 10),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT dwell_samples, dwell_sum_sec, run_samples, run_sum_sec, "
            "array_length(hist_dwell, 1), array_length(hist_run, 1) "
            "FROM agg_route_daily_dwell_run WHERE agency_id = %s AND route_code = 'R1'",
            (agency_id,),
        )
        row = cur.fetchone()
    assert row is not None
    dwell_samples, dwell_sum_sec, run_samples, run_sum_sec, hist_dwell_len, hist_run_len = row
    assert dwell_samples == 2
    assert dwell_sum_sec == 90
    assert run_samples == 2
    assert run_sum_sec == 490
    assert hist_dwell_len == 26
    assert hist_run_len == 32


@pytest.mark.parametrize(("arrival", "departure"), [("00:03:00", "00:04:00"), ("24:03:00", "24:04:00")])
def test_analyze_dwell_run_runs_forward_across_midnight(pg_conn, agency_id, ch_client, arrival, departure):
    """A trip leaves stop 1 at 23:58 and reaches stop 2 after midnight, which
    the timetable writes either as GTFS's extended 24:03 or as a plain clock
    00:03. Either way the run is 5 minutes, not a day backwards, and stop 2's
    one-minute dwell is unchanged."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name) VALUES (%s, 'S1', 'Test Stop')", (agency_id,)
        )
        for seq, arr, dep in [(1, "23:58:00", "23:58:00"), (2, arrival, departure)]:
            cur.execute(
                "INSERT INTO static_stop_times "
                "(agency_id, trip_id, stop_sequence, stop_id, arrival_time, departure_time) "
                "VALUES (%s, 'T1', %s, 'S1', %s, %s)",
                (agency_id, seq, arr, dep),
            )
    pg_conn.commit()
    leave = datetime(2026, 4, 1, 14, 58, tzinfo=timezone.utc)  # 23:58 JST on 1 April
    rows = [
        *_ch_dwell_run_polls("T1", leave, 1, 0, 0),
        *_ch_dwell_run_polls("T1", leave + timedelta(minutes=6), 2, 0, 0),  # 00:04 JST, same service day
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    assert _dwell_run_totals(pg_conn, agency_id) == (2, 60, 1, 300)


def test_analyze_dwell_run_over_a_whole_trip_of_separate_polls(pg_conn, agency_id, ch_client):
    """A whole trip as the feed reports it: the origin gets an arrival and a
    departure, an intermediate stop only a departure prediction, another
    stop both, and the terminus arrival polls only.

    Stop 1 (origin): arrival 36000, departure 36030 -> dwell 30; no running.
    Stop 2: departure 36410 only -> neither dwell nor running.
    Stop 3: arrival 36620, departure 36610 -> dwell -10; running 36620 - 36410 = 210.
    Stop 4 (terminus): arrival 36960 only -> running 36960 - 36610 = 350; no dwell.
    """
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    _seed_dwell_run_schedule(pg_conn, agency_id, "T1")
    day = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)
    rows = [
        *_ch_dwell_run_polls("T1", day, 1, 30, 0, arrival_offset_sec=-60),
        *_ch_dwell_run_polls("T1", day, 2, 50, None),
        *_ch_dwell_run_polls("T1", day, 3, 10, 20),
        *_ch_dwell_run_polls("T1", day, 4, None, 30),
        *_ch_dwell_run_polls("T1", day + timedelta(minutes=5), 4, None, 60),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    assert _dwell_run_totals(pg_conn, agency_id) == (2, 20, 2, 560)


def test_analyze_dwell_run_arrival_only_stop_leaves_the_next_running_unknown(pg_conn, agency_id, ch_client):
    """Stop 2 is reported only as an arrival. Its own running time is known
    (36320 - 36030 = 290s), but stop 3 has no departure to run from: pairing
    it with stop 1's departure instead would claim 36610 - 36030 = 580s."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    _seed_dwell_run_schedule(pg_conn, agency_id, "T1")
    day = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)
    rows = [
        *_ch_dwell_run_polls("T1", day, 1, 30, None),
        *_ch_dwell_run_polls("T1", day, 2, None, 20),
        *_ch_dwell_run_polls("T1", day, 3, 10, 10),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    assert _dwell_run_totals(pg_conn, agency_id) == (1, 0, 1, 290)


def test_analyze_dwell_run_counts_no_dwell_for_a_departure_reported_before_the_arrival(pg_conn, agency_id, ch_client):
    """Stop 2's only departure poll precedes its arrival poll, so its 90s
    "dwell" is the prediction standing when the bus arrived and is not a
    sample. Running time is unchanged: stop 2 still runs 290s from stop 1,
    and stop 3 still runs 200s from stop 2's departure. Stop 3's departure
    follows its arrival, so its 0s dwell is the one sample."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    _seed_dwell_run_schedule(pg_conn, agency_id, "T1")
    day = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)
    rows = [
        *_ch_dwell_run_polls("T1", day, 1, 30, None),
        *_ch_dwell_run_polls("T1", day, 2, 50, 20, arrival_offset_sec=30),
        *_ch_dwell_run_polls("T1", day, 3, 10, 10),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    assert _dwell_run_totals(pg_conn, agency_id) == (1, 0, 2, 490)


def test_analyze_dwell_run_counts_a_departure_polled_again_after_the_arrival(pg_conn, agency_id, ch_client):
    """Stop 2's departure is predicted at +40 before the bus arrives and
    reported at +50 after it: the later poll is observed, so stop 2's dwell
    of 36410 - 36320 = 90s counts beside stop 3's 0s."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    _seed_dwell_run_schedule(pg_conn, agency_id, "T1")
    day = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)
    rows = [
        *_ch_dwell_run_polls("T1", day, 1, 30, None),
        *_ch_dwell_run_polls("T1", day - timedelta(minutes=1), 2, 40, None),
        *_ch_dwell_run_polls("T1", day, 2, 50, 20),
        *_ch_dwell_run_polls("T1", day, 3, 10, 10),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    assert _dwell_run_totals(pg_conn, agency_id) == (2, 90, 2, 490)


def test_analyze_dwell_run_drops_a_no_route_visit_but_keeps_it_as_the_next_anchor(pg_conn, agency_id, ch_client):
    """Stop 2's polls carry no route_code. Its own dwell and running cannot
    enter the NOT NULL route key, but its departure still anchors stop 3's
    running time: 36610 - 36410 = 200s. Filtering it out before `LAG()` would
    pair stop 3 with stop 1's departure instead (580s)."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    _seed_dwell_run_schedule(pg_conn, agency_id, "T1")
    day = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)
    rows = [
        *_ch_dwell_run_polls("T1", day, 1, 30, None),
        *_ch_dwell_run_polls("T1", day, 2, 50, 20, route_code=None),
        *_ch_dwell_run_polls("T1", day, 3, 10, 10),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT route_code, dwell_samples, dwell_sum_sec, run_samples, run_sum_sec "
            "FROM agg_route_daily_dwell_run WHERE agency_id = %s",
            (agency_id,),
        )
        assert cur.fetchall() == [("R1", 1, 0, 1, 200)]


def test_analyze_skips_agg_route_daily_dwell_run_for_non_static_join_agency(pg_conn, agency_id, ch_client):
    """An agency whose ingest_strategy isn't static_join must get zero rows
    in agg_route_daily_dwell_run regardless of static schedule -- the read
    path's "not available" determination keys off ingest_strategy, not row
    presence (same convention as agg_service_delivered_daily)."""
    _seed_dwell_run_schedule(pg_conn, agency_id, "T1")
    day = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)
    rows = [
        *_ch_dwell_run_polls("T1", day, 1, 30, None),
        *_ch_dwell_run_polls("T1", day, 2, 50, 20),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)  # agency_id fixture leaves ingest_strategy NULL

    with pg_conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM agg_route_daily_dwell_run WHERE agency_id = %s", (agency_id,))
        count = cur.fetchone()[0]
    assert count == 0


def test_analyze_skips_agg_route_daily_dwell_run_without_static_schedule(pg_conn, agency_id, ch_client):
    """static_join alone isn't enough -- without a static schedule loaded
    (no static_stops rows), there's no arrival_time/departure_time to derive
    an actual timestamp from, so this builder must also produce zero rows
    rather than a schedule-less (and therefore meaningless) computation."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    day = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)
    rows = _ch_dwell_run_polls("T1", day, 1, 30, 20)
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM agg_route_daily_dwell_run WHERE agency_id = %s", (agency_id,))
        count = cur.fetchone()[0]
    assert count == 0


def test_analyze_dwell_run_keeps_an_arrival_its_later_departure_poll_does_not_carry(pg_conn, agency_id, ch_client):
    """Stop 2's arrival poll comes an hour before its departure poll, whose
    row carries no arrival. That row is a departure report, not a retraction
    of the arrival, so stop 2 still yields its dwell (90s) and running (290s):
    the same totals as the happy path."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    _seed_dwell_run_schedule(pg_conn, agency_id, "T1")
    later = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)
    rows = [
        *_ch_dwell_run_polls("T1", later, 1, 30, None),
        *_ch_dwell_run_polls("T1", later, 2, 50, 20, arrival_offset_sec=-3600),
        *_ch_dwell_run_polls("T1", later, 3, 10, 10),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    assert _dwell_run_totals(pg_conn, agency_id) == (2, 90, 2, 490)


def test_analyze_dwell_run_missing_schedule_at_interior_stop_does_not_inflate_next_running(
    pg_conn, agency_id, ch_client
):
    """A stop lacking a static schedule row (arrival_time/
    departure_time optional for non-timepoint intermediate stops in real
    GTFS feeds) must yield None for its own dwell/running AND make the
    FOLLOWING stop's running time None too -- not silently pair the
    following stop with the departure from two segments back. The SQL
    builder's `visits` CTE must LEFT JOIN `static_stop_times` (not INNER
    JOIN) and must not filter a NULL-schedule row out of `actuals` before
    the `LAG()` window runs, or `LAG()` silently skips past the missing stop
    and pairs the next stop with the wrong previous departure."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name) VALUES (%s, 'S1', 'Test Stop')",
            (agency_id,),
        )
        # Deliberately NO row for stop_sequence 2 -- only stops 1 and 3 have
        # a static schedule, mirroring an interior stop with no
        # arrival_time/departure_time in the source GTFS feed.
        for seq, arr, dep in [(1, "10:00:00", "10:00:00"), (3, "10:10:00", "10:10:00")]:
            cur.execute(
                "INSERT INTO static_stop_times "
                "(agency_id, trip_id, stop_sequence, stop_id, arrival_time, departure_time) "
                "VALUES (%s, 'T1', %s, 'S1', %s, %s)",
                (agency_id, seq, arr, dep),
            )
    pg_conn.commit()
    day = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)
    rows = [
        *_ch_dwell_run_polls("T1", day, 1, 30, None),
        # Stop 2 has real RT data but no static schedule row above.
        *_ch_dwell_run_polls("T1", day, 2, 50, 20),
        *_ch_dwell_run_polls("T1", day, 3, 10, 10),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    # Stop 3's own dwell (0) is unaffected -- it doesn't depend on stop 2.
    # Stop 3's running time DOES depend on stop 2's actual departure, which
    # is None (no schedule) -- run_samples must be 0, not 1 (which skipping
    # past the missing stop would produce by pairing stop 3 with stop 1's
    # departure instead: actual_arr_sec(3) - actual_dep_sec(1) = 36610 - 36030 = 580).
    assert _dwell_run_totals(pg_conn, agency_id) == (1, 0, 0, 0)


def _seed_static_version(pg_conn, agency_id, version, trip_shape_pairs):
    """Load one static-feed "version" fixture: `static_trips` rows (all
    stamped `static_version_id=version`, mirroring `static_loader.
    load_static()`'s one-value-per-load convention) from
    `trip_shape_pairs` -- a list of `(trip_id, shape_id_or_None)`.

    Also requires `static_stops` to have a row (has_static's gate) -- callers
    that already seeded one elsewhere don't need to call this twice.
    """
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name) VALUES (%s, 'S1', 'Test Stop') "
            "ON CONFLICT DO NOTHING",
            (agency_id,),
        )
        for trip_id, shape_id in trip_shape_pairs:
            cur.execute(
                "INSERT INTO static_trips (agency_id, trip_id, route_id, shape_id, static_version_id) "
                "VALUES (%s, %s, 'R1', %s, %s)",
                (agency_id, trip_id, shape_id, version),
            )
    pg_conn.commit()


def _seed_static_shape(pg_conn, agency_id, shape_id, points):
    """points: list of (lon, lat) in sequence order."""
    placeholders = ",".join("ST_MakePoint(%s, %s)" for _ in points)
    flat = [v for lon, lat in points for v in (lon, lat)]
    with pg_conn.cursor() as cur:
        cur.execute(
            f"INSERT INTO static_shapes (agency_id, shape_id, geom) "
            f"VALUES (%s, %s, ST_SetSRID(ST_MakeLine(ARRAY[{placeholders}]), 4326))",
            [agency_id, shape_id, *flat],
        )
    pg_conn.commit()


def test_analyze_builds_agg_static_version_summary_with_trip_count_and_vehicle_km(pg_conn, agency_id, ch_client):
    """trip_count counts every static_trips row regardless of shape
    presence; vehicle_km sums only the trips whose shape_id resolves in
    static_shapes (T3 has none -- excluded from the sum, not aborting it)."""
    _seed_static_shape(pg_conn, agency_id, "SH1", [(139.0, 35.0), (139.0, 35.01)])
    _seed_static_version(pg_conn, agency_id, "v1", [("T1", "SH1"), ("T2", "SH1"), ("T3", None)])
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT trip_count, vehicle_km FROM agg_static_version_summary "
            "WHERE agency_id = %s AND static_version_id = 'v1'",
            (agency_id,),
        )
        row = cur.fetchone()
        cur.execute(
            "SELECT ST_Length(ST_SetSRID(ST_MakeLine(ST_MakePoint(139.0, 35.0), "
            "ST_MakePoint(139.0, 35.01)), 4326)::geography) / 1000.0"
        )
        (one_shape_km,) = cur.fetchone()
    assert row is not None
    trip_count, vehicle_km = row
    assert trip_count == 3
    assert vehicle_km == pytest.approx(one_shape_km * 2, rel=1e-9)


def test_analyze_static_version_summary_vehicle_km_null_without_any_shapes(pg_conn, agency_id, ch_client):
    """No shapes.txt loaded at all -> vehicle_km reads NULL (not 0), so a
    reader can distinguish "not computable" from "zero planned distance"."""
    _seed_static_version(pg_conn, agency_id, "v1", [("T1", None)])
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT trip_count, vehicle_km FROM agg_static_version_summary WHERE agency_id = %s",
            (agency_id,),
        )
        trip_count, vehicle_km = cur.fetchone()
    assert trip_count == 1
    assert vehicle_km is None


def test_analyze_static_version_summary_preserves_history_across_reload(pg_conn, agency_id, ch_client):
    """A static reload (static_loader.load_static() DELETEs + replaces
    static_trips for the agency) must not erase the PRIOR version's row
    here -- this table is UPSERT-only, exempt from the wipe-and-rewrite loop
    every other agg_* table follows, specifically so a schedule-revision
    boundary can be explained by a real before/after change in planned
    trips. Two different static GTFS versions with a known change in total
    scheduled trips (2 -> 3) must produce two different, both-still-present
    planned-trip-count rows."""
    _seed_static_version(pg_conn, agency_id, "v1", [("T1", None), ("T2", None)])
    analyze(agency_id, pg_conn, ch_client)

    # Simulate static_loader.load_static() reloading a new version: wipe and
    # replace static_trips for this agency, same as its own DELETE-then-INSERT.
    with pg_conn.cursor() as cur:
        cur.execute("DELETE FROM static_trips WHERE agency_id = %s", (agency_id,))
    pg_conn.commit()
    _seed_static_version(pg_conn, agency_id, "v2", [("T3", None), ("T4", None), ("T5", None)])
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT static_version_id, trip_count FROM agg_static_version_summary "
            "WHERE agency_id = %s ORDER BY static_version_id",
            (agency_id,),
        )
        rows = {v: n for v, n in cur.fetchall()}
    assert rows == {"v1": 2, "v2": 3}


def _ch_schedule_revision_row(trip_id, captured_at, static_version_id, *, file_name):
    """One ClickHouse `updates` row stamped with a given static_version_id
    (agency_id excluded, shaped for `pipeline.clickhouse.insert_updates`) --
    everything else is a plausible-but-unused filler."""
    return (
        file_name,
        captured_at,
        trip_id,
        "平日",
        "11:00:00",
        "R1",
        1,
        60,
        None,  # stop_id
        None,  # arr_delay
        None,  # schedule_relationship_trip
        None,  # schedule_relationship_stop
        None,  # feed_timestamp
        None,  # scheduled_sec
        static_version_id,
    )


def test_analyze_builds_agg_schedule_revision_daily_dominant_version_per_day(pg_conn, agency_id, ch_client):
    """Per-day dominant static_version_id is the version stamped on the MOST
    rows that day (mode), not the latest single observation -- day2 mixes 1
    'v1' row with 2 'v2' rows (simulating a mid-day reload), so 'v2' wins."""
    day1 = datetime(2026, 5, 1, 2, 0, tzinfo=timezone.utc)  # 2026-05-01 11:00 JST
    day2 = datetime(2026, 5, 2, 2, 0, tzinfo=timezone.utc)
    rows = [
        _ch_schedule_revision_row("T1", day1, "v1", file_name="d1t1.pb"),
        _ch_schedule_revision_row("T2", day2, "v1", file_name="d2t1.pb"),
        _ch_schedule_revision_row("T3", day2, "v2", file_name="d2t2.pb"),
        _ch_schedule_revision_row("T4", day2, "v2", file_name="d2t3.pb"),
    ]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date, static_version_id FROM agg_schedule_revision_daily WHERE agency_id = %s ORDER BY date",
            (agency_id,),
        )
        by_date = {str(d): v for d, v in cur.fetchall()}
    assert by_date == {"2026-05-01": "v1", "2026-05-02": "v2"}


def test_schedule_revision_rebuilds_only_the_changed_day(pg_conn, agency_id, ch_client):
    """A changed day is recomputed from all of that day's rows — old and new —
    while an unchanged day is left exactly as it stands."""
    day1 = datetime(2026, 5, 1, 2, 0, tzinfo=timezone.utc)
    day2 = datetime(2026, 5, 2, 2, 0, tzinfo=timezone.utc)
    insert_updates(
        ch_client,
        agency_id,
        [
            _ch_schedule_revision_row("T1", day1, "v1", file_name="d1t1.pb"),
            _ch_schedule_revision_row("T2", day2, "v1", file_name="d2t1.pb"),
            _ch_schedule_revision_row("T3", day2, "v1", file_name="d2t2.pb"),
        ],
    )
    analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute(
            "UPDATE agg_schedule_revision_daily SET static_version_id = 'sentinel' WHERE agency_id = %s",
            (agency_id,),
        )
    pg_conn.commit()
    # One new v2 row on day2: reading only the new rows would give v2, and
    # skipping day2 would leave the sentinel. The whole day's mode is v1.
    insert_updates(ch_client, agency_id, [_ch_schedule_revision_row("T4", day2, "v2", file_name="d2t3.pb")])
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date, static_version_id FROM agg_schedule_revision_daily WHERE agency_id = %s ORDER BY date",
            (agency_id,),
        )
        by_date = {str(d): v for d, v in cur.fetchall()}
    assert by_date == {"2026-05-01": "sentinel", "2026-05-02": "v1"}


def test_analyze_skips_agg_schedule_revision_daily_when_static_version_id_always_null(pg_conn, agency_id, ch_client):
    """An ingest strategy that never sets static_version_id (e.g.
    aomori_regex) -- or any day whose rows all carry a NULL one -- must get NO
    row here, never a NULL-version row a boundary could be misdrawn against."""
    day1 = datetime(2026, 5, 1, 2, 0, tzinfo=timezone.utc)
    rows = [_ch_schedule_revision_row("T1", day1, None, file_name="d1t1.pb")]
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM agg_schedule_revision_daily WHERE agency_id = %s", (agency_id,))
        count = cur.fetchone()[0]
    assert count == 0


def test_analyze_times_every_aggregate_it_populates(pg_conn, agency_id, ch_client):
    """Any agg_* table that ends up with rows must appear in the step timing.

    The timing exists to rank aggregates by cost so the expensive ones can be
    moved off Postgres. A builder that does real work but reports no time at
    all reads as free and biases that ranking — worse than not measuring,
    because the gap is invisible in the summary. Several builders bypass
    `_build_and_insert` (a fused `INSERT ... SELECT`, or a hand-rolled
    `execute_values`), so instrumenting the shared primitives is not on its
    own enough to guarantee this.
    """
    from pipeline.analyze import _AGG_TABLES_ORDERED, _step_ms

    _seed_for_stop_agg(pg_conn, agency_id)
    _seed_updates(pg_conn, agency_id)
    _analyze(agency_id, pg_conn, ch_client)

    timing = dict(_step_ms)
    with pg_conn.cursor() as cur:
        populated = set()
        # agg_meta and agg_static_version_summary are UPSERTed rather than
        # wiped and rebuilt, so they are absent from _AGG_TABLES_ORDERED while
        # still writing rows every run that resolves one.
        for table in (*_AGG_TABLES_ORDERED, "agg_meta", "agg_static_version_summary"):
            cur.execute(f"SELECT COUNT(*) FROM {table} WHERE agency_id = %s", (agency_id,))
            if cur.fetchone()[0]:
                populated.add(table)

    # Guards the fixture, not the feature: an empty run would pass vacuously.
    assert len(populated) >= 10, f"fixture exercised too few builders: {sorted(populated)}"

    untimed = {t for t in populated if not any(label.startswith(f"{t}:") for label in timing)}
    assert not untimed, f"populated but untimed: {sorted(untimed)}"


def _agg_snapshot(pg_conn, agency_id):
    """Every row of every rebuilt agg_* table, keyed by table.

    Every table, not just the incremental ones, because the failure this
    catches is asymmetric: a table whose build is date-scoped while its purge
    is not loses all of its history on the first run that rebuilds nothing,
    and a table left out of the incremental set while still reading the
    date-scoped slice is exactly that case. Naming only the tables already
    known to be incremental would let the next one added inherit no coverage.
    """
    from pipeline.analyze import _AGG_TABLES_ORDERED

    out = {}
    with pg_conn.cursor() as cur:
        for table in sorted(_AGG_TABLES_ORDERED):
            cur.execute(f"SELECT * FROM {table} WHERE agency_id = %s", (agency_id,))
            out[table] = sorted(map(str, cur.fetchall()))
    return out


def _fingerprint(pg_conn, agency_id):
    """The loaded timetable's content as analyze() would fold it in right now.

    Resolves `has_static` the same way analyze() does rather than asserting a
    value for it, so a fixture with no static schedule exercises the same
    branch production would.
    """
    from pipeline.analyze import _static_loaded, _static_parts

    return "|".join(_static_parts(agency_id, pg_conn, _static_loaded(pg_conn, agency_id)))


def _feed_health(pg_conn, agency_id):
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date, raw_samples FROM agg_feed_health WHERE agency_id = %s ORDER BY date",
            (agency_id,),
        )
        return cur.fetchall()


def test_dates_needing_rebuild_is_everything_without_a_ledger(pg_conn, agency_id):
    """No agg_feed_health rows means nothing is known, so nothing is assumed."""
    from pipeline.analyze import _dates_needing_rebuild

    assert _dates_needing_rebuild(agency_id, pg_conn, None) is None


def test_dates_needing_rebuild_names_only_what_moved(pg_conn, agency_id, ch_client):
    from pipeline.analyze import _dates_needing_rebuild

    _seed_updates(pg_conn, agency_id)
    _analyze(agency_id, pg_conn, ch_client)
    assert _dates_needing_rebuild(agency_id, pg_conn, ch_client) == []

    # The ledger is the only thing consulted, so editing it is the same signal
    # a newly ingested row would produce: one fewer than ClickHouse holds.
    with pg_conn.cursor() as cur:
        cur.execute(
            "UPDATE agg_feed_health SET raw_samples = raw_samples - 1 "
            "WHERE agency_id = %s AND date = (SELECT max(date) FROM agg_feed_health WHERE agency_id = %s) "
            "RETURNING date",
            (agency_id, agency_id),
        )
        moved = cur.fetchone()[0]
    pg_conn.commit()

    assert _dates_needing_rebuild(agency_id, pg_conn, ch_client) == [moved]

    # One more than ClickHouse holds is a row lost, which may have been filed
    # under either neighbouring day, so both are rebuilt with it.
    with pg_conn.cursor() as cur:
        cur.execute(
            "UPDATE agg_feed_health SET raw_samples = raw_samples + 2 WHERE agency_id = %s AND date = %s",
            (agency_id, moved),
        )
    pg_conn.commit()

    day = timedelta(days=1)
    assert _dates_needing_rebuild(agency_id, pg_conn, ch_client) == [moved - day, moved, moved + day]


class _RecordingCH:
    """Wraps the real client so a test can see which scans a run issued."""

    def __init__(self, inner):
        self._inner = inner
        self.queries: list[str] = []
        self.streams: list[str] = []

    def query(self, sql, parameters=None):
        self.queries.append(sql)
        return self._inner.query(sql, parameters=parameters)

    def query_row_block_stream(self, sql, parameters=None):
        self.streams.append(sql)
        return self._inner.query_row_block_stream(sql, parameters=parameters)

    def __getattr__(self, name):
        return getattr(self._inner, name)


def test_a_second_analyze_leaves_the_aggregates_identical(pg_conn, agency_id, ch_client):
    """Rebuilding only the changed dates must reach the same state as rebuilding
    all of them — otherwise the optimisation silently corrupts history."""
    _set_ingest_strategy(pg_conn, agency_id, "static_join")
    _seed_for_stop_agg(pg_conn, agency_id)
    _analyze(agency_id, pg_conn, ch_client)
    first = _agg_snapshot(pg_conn, agency_id)

    # analyze() directly, not the _analyze() helper: that helper re-mirrors the
    # Postgres seed into ClickHouse each time, which really does change the row
    # counts and so is a different scenario from re-running against unchanged
    # data.
    recording = _RecordingCH(ch_client)
    analyze(agency_id, pg_conn, recording)

    assert _agg_snapshot(pg_conn, agency_id) == first
    assert first["agg_stop_routes"], "fixture built no agg_stop_routes, so its skip would pass vacuously"
    # The no-change run reads `updates` once, for the ledger. Anything else it
    # sends to `updates` is an index-served single-row probe, never a scan; its
    # other reads are of the ClickHouse-computed aggregates, which are
    # aggregate-sized.
    assert recording.streams == []
    ledger = [s for s in recording.queries if "raw_samples" in s and "clamp_count" not in s]
    assert len(ledger) == 1
    others = [s for s in recording.queries if s not in ledger]
    aggregate_reads = tuple(f"FROM {table} " for table in (*ch_aggregates.TABLES, "system.tables"))
    # The internal tables hold a row per delay value, or per observed pair, of every
    # date, so they and the tables finalized from them may be read only by store
    # checks' probes: a table's totals, or an internal table's reference figure.
    totals_reads = tuple(f"FROM {t} " for t in (*ch_aggregates.INTERNAL_TABLES, *ch_aggregates.WHOLE_HISTORY_TABLES))
    probes = ("SELECT count(), ", *(f"SELECT {e} FROM {t} " for t, (_, e, _) in ch_aggregates.REFERENCES.items()))
    # The archive's stop times and schedules are read for one content, or listed
    # by content; its version map and spans hold a row per version name, as does
    # the stop supply's listing of the versions whose calendar is kept.
    archive_reads = (f"FROM {static_archive.ARCHIVE} ", f"FROM {static_archive.SCHEDULE} ")
    name_reads = (
        f"FROM {static_archive.VERSION_MAP} ",
        f"FROM {static_archive.SPANS} ",
        f"FROM {static_archive.CALENDAR} ",
    )
    assert all(
        s.rstrip().endswith("LIMIT 1")
        or (
            any(r in s for r in archive_reads)
            and ("AND content_hash = {key:String}" in s or s.startswith("SELECT DISTINCT content_hash FROM"))
        )
        or any(r in s for r in name_reads)
        or any(r in s for r in aggregate_reads)
        or (any(r in s for r in totals_reads) and s.startswith(probes))
        for s in others
    ), others


def test_a_date_whose_rows_vanish_loses_its_aggregate_rows(pg_conn, agency_id, ch_client):
    """A date present in the ledger but gone from ClickHouse must be purged.

    It cannot be repaired by rebuilding — there is nothing to rebuild from — so
    it is listed as needing work precisely so the purge clears it.
    """
    from pipeline.analyze import _dates_needing_rebuild

    _seed_updates(pg_conn, agency_id)
    _analyze(agency_id, pg_conn, ch_client)
    before = _agg_snapshot(pg_conn, agency_id)
    assert any(rows for rows in before.values())

    # A ledger entry for a date ClickHouse never had.
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agg_feed_health (agency_id, date, raw_samples, clamp_count, total_rows) "
            "VALUES (%s, %s, %s, %s, %s)",
            (agency_id, date(2099, 1, 1), 42, 0, 42),
        )
    pg_conn.commit()

    assert date(2099, 1, 1) in _dates_needing_rebuild(agency_id, pg_conn, ch_client)
    analyze(agency_id, pg_conn, ch_client)
    assert _agg_snapshot(pg_conn, agency_id) == before


def test_every_incremental_table_is_keyed_by_date(pg_conn):
    """A date-scoped purge can only express itself against a `date` column.

    Membership in the incremental set makes analyze() delete by
    `agency_id AND date`, so a table without that column would fail loudly —
    but only on the run where something actually changed, which is not the run
    a new member is likely to be tested on.
    """
    from pipeline.analyze import _INCREMENTAL_AGG_TABLES

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT table_name FROM information_schema.columns WHERE column_name = 'date' AND table_name = ANY(%s)",
            (sorted(_INCREMENTAL_AGG_TABLES),),
        )
        keyed = {r[0] for r in cur.fetchall()}
    assert keyed == set(_INCREMENTAL_AGG_TABLES)


def test_every_incremental_table_can_purge_by_date_from_an_index(pg_conn):
    """Having a `date` column is not the same as being able to find it.

    The purge deletes by `(agency_id, date)` on every incremental run. Where
    no index leads with those two columns, the planner narrows to the agency
    and then reads all of it — which is the cost the incremental rebuild
    exists to avoid, quietly reintroduced on the table it was added for. A
    primary key that puts `date` behind `route_code` (or behind `route_code`
    and `stop_id`) does exactly that, and is not visible from the column list
    alone.
    """
    from pipeline.analyze import _INCREMENTAL_AGG_TABLES

    with pg_conn.cursor() as cur:
        cur.execute(
            """
            SELECT DISTINCT t.relname
            FROM pg_index i
            JOIN pg_class t ON t.oid = i.indrelid
            JOIN pg_attribute a1 ON a1.attrelid = t.oid AND a1.attnum = i.indkey[0]
            JOIN pg_attribute a2 ON a2.attrelid = t.oid AND a2.attnum = i.indkey[1]
            WHERE t.relname = ANY(%s)
              AND a1.attname = 'agency_id'
              AND a2.attname = 'date'
            """,
            (sorted(_INCREMENTAL_AGG_TABLES),),
        )
        indexed = {r[0] for r in cur.fetchall()}
    assert indexed == set(_INCREMENTAL_AGG_TABLES), (
        f"no (agency_id, date)-leading index on: {sorted(set(_INCREMENTAL_AGG_TABLES) - indexed)}"
    )


def test_a_changed_static_schedule_needs_every_date_of_the_tables_that_read_it(pg_conn, agency_id, ch_client):
    """The ledger counts ClickHouse rows, so it cannot see a static reload.

    Several per-date aggregates join the static schedule, which is replaced
    wholesale for the agency, so a new schedule changes what every past date of
    those tables should aggregate to while every per-date row count stands
    still. Their fingerprint carries the schedule; the other tables' does not.
    """
    from pipeline import agg_registry
    from pipeline.agg_registry import Timetable
    from pipeline.analyze import _dates_needing_rebuild, _plan, _static_loaded

    _seed_for_stop_agg(pg_conn, agency_id)
    _analyze(agency_id, pg_conn, ch_client)
    assert _dates_needing_rebuild(agency_id, pg_conn, ch_client) == []

    with pg_conn.cursor() as cur:
        cur.execute(
            "UPDATE static_stop_times SET stop_id = 's2' WHERE agency_id = %s",
            (agency_id,),
        )
        cur.execute("SELECT ingest_strategy FROM agencies WHERE agency_id = %s", (agency_id,))
        (strategy,) = cur.fetchone()
    pg_conn.commit()

    plan = _plan(agency_id, pg_conn, ch_client, _static_loaded(pg_conn, agency_id), strategy)
    # The agency_id fixture's ingest stamps no version, so every timetable reader
    # rebuilds but those kept per archived version, which add the new content's rows.
    readers = {n for n, t in agg_registry.TABLES.items() if t.timetable not in (Timetable.NONE, Timetable.VERSIONS)}
    assert {n for n, scope in plan.scopes.items() if scope is None} == readers


def test_a_changed_static_schedule_repairs_a_past_date(pg_conn, agency_id, ch_client):
    """And the rebuild it forces actually reaches the already-built date."""
    _seed_for_stop_agg(pg_conn, agency_id)
    _analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name, geom) "
            "VALUES (%s,'s2','車庫前',ST_SetSRID(ST_MakePoint(140.75,40.83),4326))",
            (agency_id,),
        )
        cur.execute("UPDATE static_stop_times SET stop_id = 's2' WHERE agency_id = %s", (agency_id,))
    pg_conn.commit()

    # analyze() directly: the _analyze() helper re-mirrors the Postgres seed
    # into ClickHouse, which would move the row counts and so prove nothing
    # about the static signal on its own.
    analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute("SELECT DISTINCT stop_id FROM agg_stop_daily WHERE agency_id = %s", (agency_id,))
        assert [r[0] for r in cur.fetchall()] == ["s2"]


def test_the_static_fingerprint_separates_null_from_empty(pg_conn, agency_id):
    """NULL and '' are different schedules, and hashing must say so.

    A missing arrival_time leaves dwell time unmeasured; an empty one parses
    to NULL by a different route. Rendering NULL as the empty string would
    make the two indistinguishable, so a reload that only flipped one to the
    other would skip the rebuild it needs.
    """
    with pg_conn.cursor() as cur:
        # A static_stops row too: without one there is no loaded schedule to
        # fingerprint, and the comparison below would hold vacuously.
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name) VALUES (%s,'s1','駅前')",
            (agency_id,),
        )
        cur.execute(
            "INSERT INTO static_stop_times (agency_id, trip_id, stop_sequence, stop_id, arrival_time) "
            "VALUES (%s,'T',1,'s1',NULL)",
            (agency_id,),
        )
    pg_conn.commit()
    with_null = _fingerprint(pg_conn, agency_id)
    assert with_null != ""

    with pg_conn.cursor() as cur:
        cur.execute("UPDATE static_stop_times SET arrival_time = '' WHERE agency_id = %s", (agency_id,))
    pg_conn.commit()

    assert _fingerprint(pg_conn, agency_id) != with_null


def test_the_static_fingerprint_notices_a_recalendared_trip(pg_conn, agency_id):
    """Re-calendaring a trip adds and removes no rows, but moves a median.

    agg_route_headway derives each route's scheduled headway median from its
    dominant calendar — the service_id with the most trips — and
    agg_route_headway_daily reads that median back to threshold its long
    gaps. A reimport that moves existing trips onto a different service_id
    changes the median while leaving every trip_id, route_id and row count
    exactly as it was, so a fingerprint over only those would miss it and
    leave the two tables disagreeing.
    """
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name) VALUES (%s,'s1','駅前')",
            (agency_id,),
        )
        cur.execute(
            "INSERT INTO static_trips (agency_id, trip_id, route_id, service_id) VALUES (%s,'T','R(1)','weekday')",
            (agency_id,),
        )
    pg_conn.commit()
    before = _fingerprint(pg_conn, agency_id)

    with pg_conn.cursor() as cur:
        cur.execute("UPDATE static_trips SET service_id = 'holiday' WHERE agency_id = %s", (agency_id,))
    pg_conn.commit()

    assert _fingerprint(pg_conn, agency_id) != before


def test_the_trend_aggregate_stores_dates_and_purges_by_them(pg_conn, agency_id, ch_client):
    """agg_daily_trend's service date is a DATE, the type the per-date purge binds.

    The purge compares the column against the rebuild list's dates as-is; a
    column of any other type would need a cast on one side, and a cast on the
    column side costs it the primary-key prefix the purge narrows by. A purge
    that matched nothing would surface on the reinsert as a primary-key
    collision.
    """
    _seed_updates(pg_conn, agency_id)
    _analyze(agency_id, pg_conn, ch_client)
    before = _agg_snapshot(pg_conn, agency_id)

    with pg_conn.cursor() as cur:
        cur.execute("SELECT DISTINCT date FROM agg_daily_trend WHERE agency_id = %s", (agency_id,))
        stored = [r[0] for r in cur.fetchall()]
    assert stored, "fixture produced no rows, so this would pass vacuously"
    assert all(type(value) is date for value in stored), stored

    # Moving one date's ledger count makes the next run purge and rebuild
    # exactly that date (see test_dates_needing_rebuild_names_only_what_moved).
    with pg_conn.cursor() as cur:
        cur.execute(
            "UPDATE agg_feed_health SET raw_samples = raw_samples + 1 WHERE agency_id = %s AND date = %s",
            (agency_id, max(stored)),
        )
        assert cur.rowcount == 1
    pg_conn.commit()
    analyze(agency_id, pg_conn, ch_client)
    assert _agg_snapshot(pg_conn, agency_id) == before


def _seed_null_key_rows(pg_conn, agency_id):
    """Rows a missed static_join leaves behind: a typed observation with no
    route_code, one with no scheduled_time, and one with neither route nor
    service -- the last reaches the UNTYPED builders where only the route
    filter stands between it and a NOT NULL key."""
    rows = [
        ("noroute.pb", "2026-04-03T08:10:00", "trip_noroute", "平日", time(8, 10), None, 90),
        ("notime.pb", "2026-04-04T08:10:00", "trip_notime", "平日", None, "R1", 120),
        ("nothing.pb", "2026-04-05T08:10:00", "trip_nothing", None, time(8, 10), None, 150),
    ]
    with pg_conn.cursor() as cur:
        for file_name, captured_at, trip_id, service_type, scheduled_time, route_code, dep_delay in rows:
            cur.execute(
                "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
                "scheduled_time, route_code, stop_sequence, dep_delay) VALUES (%s,%s,%s,%s,%s,%s,%s,1,%s)",
                (agency_id, file_name, captured_at, trip_id, service_type, scheduled_time, route_code, dep_delay),
            )
    pg_conn.commit()


def test_analyze_keeps_null_route_code_rows_out_of_route_keyed_aggregates(pg_conn, agency_id, ch_client):
    """A NULL route_code (or NULL scheduled_time for agg_route_hour) must be
    skipped by every route-keyed builder, not abort the run; the rows that do
    carry a key keep their counts."""
    _seed_route_group(pg_conn, agency_id, "R1", "平日")  # 25 typed R1 rows, one per April day
    _seed_null_key_rows(pg_conn, agency_id)

    _analyze(agency_id, pg_conn, ch_client)  # must not raise NotNullViolation

    with pg_conn.cursor() as cur:
        cur.execute("SELECT samples FROM agg_route_stats WHERE agency_id=%s AND route_code='R1'", (agency_id,))
        # 25 + the no-time row (route_stats has no scheduled_time key); the two no-route rows are gone.
        assert cur.fetchone()[0] == 26
        cur.execute("SELECT COUNT(*) FROM agg_route_stats WHERE agency_id=%s", (agency_id,))
        assert cur.fetchone()[0] == 1

        cur.execute("SELECT SUM(samples) FROM agg_route_hour WHERE agency_id=%s", (agency_id,))
        assert cur.fetchone()[0] == 25  # the no-time row has no hour key
        cur.execute("SELECT SUM(samples) FROM agg_route_hour_dow WHERE agency_id=%s", (agency_id,))
        assert cur.fetchone()[0] == 25

        for table in ("agg_daily_trend", "agg_route_daily", "agg_route_daily_dist"):
            cur.execute(
                f"SELECT SUM(samples), COUNT(DISTINCT route_code) FROM {table} WHERE agency_id=%s", (agency_id,)
            )
            total, routes = cur.fetchone()
            assert (total, routes) == (26, 1), f"{table}: {total} samples over {routes} route(s)"


def test_stop_aggregates_keep_a_null_route_code_row_that_route_keyed_ones_drop(pg_conn, agency_id, ch_client):
    """agg_stop_daily is keyed by stop, not route, and must keep counting a
    stop's traffic when the route is unknown; agg_route_stop_daily cannot."""
    _seed_for_stop_agg(pg_conn, agency_id)  # trip T, route R1, stop s1, 2026-06-09 (3 polls of one event)
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
            "scheduled_time, route_code, stop_sequence, dep_delay) "
            "VALUES (%s,'noroute.pb','2026-06-10T08:10:00','T','平日',%s,NULL,1,240)",
            (agency_id, time(8, 10)),
        )
    pg_conn.commit()

    _analyze(agency_id, pg_conn, ch_client)

    with pg_conn.cursor() as cur:
        cur.execute("SELECT COALESCE(SUM(samples), 0) FROM agg_stop_daily WHERE agency_id=%s", (agency_id,))
        assert cur.fetchone()[0] == 2  # 06-09 (R1) and 06-10 (no route) both count for stop s1
        cur.execute("SELECT COALESCE(SUM(samples), 0) FROM agg_route_stop_daily WHERE agency_id=%s", (agency_id,))
        assert cur.fetchone()[0] == 1  # only the keyed event


def test_agg_stop_routes_skips_a_stop_served_only_by_no_route_keys(pg_conn, agency_id, ch_client):
    """A stop whose every observed key lacks a route_code has no route to list;
    it must get no agg_stop_routes row rather than a NULL route_codes that
    aborts the agency's analyze."""
    _seed_for_stop_agg(pg_conn, agency_id)  # stop s1 served by R1
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name, geom) "
            "VALUES (%s,'s3','無路線停留所',ST_SetSRID(ST_MakePoint(140.76,40.84),4326))",
            (agency_id,),
        )
        cur.execute(
            "INSERT INTO static_stop_times (agency_id, trip_id, stop_sequence, stop_id) VALUES (%s,'TN',1,'s3')",
            (agency_id,),
        )
        cur.execute(
            "INSERT INTO updates (agency_id, file_name, captured_at, trip_id, service_type, "
            "scheduled_time, route_code, stop_sequence, dep_delay) "
            "VALUES (%s,'tn.pb','2026-06-09T08:10:00','TN','平日',%s,NULL,1,60)",
            (agency_id, time(8, 10)),
        )
    pg_conn.commit()

    _analyze(agency_id, pg_conn, ch_client)  # must not raise NotNullViolation

    with pg_conn.cursor() as cur:
        cur.execute("SELECT stop_id, route_codes FROM agg_stop_routes WHERE agency_id=%s", (agency_id,))
        assert cur.fetchall() == [("s1", "R1")]


def test_analyze_brings_the_places_to_the_stops_once_it_has_committed(pg_conn, agency_id, ch_client):
    _seed_updates(pg_conn, agency_id)
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name, stop_lat, stop_lon, geom) "
            "VALUES (%s, 'K1', '紙屋町', 34.3955, 132.4558, ST_SetSRID(ST_MakePoint(132.4558, 34.3955), 4326))",
            (agency_id,),
        )
    pg_conn.commit()
    _analyze(agency_id, pg_conn, ch_client)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT p.name_ja FROM stop_place_members m JOIN stop_places p USING (place_id)")
        assert cur.fetchall() == [("紙屋町",)]

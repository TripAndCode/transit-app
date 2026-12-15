"""Tests for the v2 reports endpoints (live queries, no snapshots table)."""

import os
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from httpx import ASGITransport

from pipeline.agg_registry import METHOD_VERSION
from pipeline.reports.definition import METHODOLOGY_URLS
from pipeline.reports.network import invalidate_network_summary
from pipeline.reports.rankings import on_time_window
from tests.api.test_network import (
    _seed,
    _seed_gated_agency,
    _seed_observed_trips,
    _seed_route_dist,
    _seed_saved_plan,
    _seed_service_delivered_daily,
    _seed_static_schedule,
    _seed_two_day_agency,
    _set_ingest_strategy,
    observed_basis,  # noqa: F401 -- fixture
)
from tests.conftest import _test_pool, confirm_rt_field_coverage
from tests.fixtures.observed_route import seed_observed_route
from tests.fixtures.report_csv import read_report_csv


async def _trust_dwell_run(pool, *agency_ids):
    """See tests/api/test_network.py's `_trust_service_delivered` docstring --
    same reasoning, for the dwell_run report. Both reports resolve the same
    `rt_field_coverage_probes` verdict through
    `pipeline.strategies.static_join.rt_field_coverage_gap`."""
    await confirm_rt_field_coverage(pool, *agency_ids)


@pytest.fixture
async def reports_app(apply_schema):
    from api.main import app

    # council_summary reads its verdict from the agencies board's cache, which
    # is keyed on the date range only, so a board another test cached for the
    # same dates would answer with that test's agencies.
    invalidate_network_summary()
    pool = await _test_pool()
    app.state.pool = pool
    # Every report type resolves get_report()'s ch=Depends(get_ch). None is safe:
    # every ClickHouse read these tests reach degrades a failed probe to None
    # (api.clickhouse.newest_filed_date_before_by_agency). No test here passes
    # time_band, the one path that needs a real client.
    app.state.ch_client = None
    row = await pool.fetchrow(
        "INSERT INTO agencies (agency_name, feed_url) VALUES ($1, $2) RETURNING agency_id",
        "Reports Test Agency",
        "http://reports-test.example.com",
    )
    agency_id = row["agency_id"]
    yield app, agency_id, pool
    async with pool.acquire() as conn:
        await conn.execute(
            "TRUNCATE agencies, updates, static_stops, static_stop_times, "
            "static_trips, static_routes, static_calendar_dates, "
            "agg_route_stats, agg_route_hour, "
            "agg_daily_trend, agg_route_daily_dist, rag_chunks CASCADE"
        )
    await pool.close()


def _run_analyze(agency_id, ch_client):
    """Build the agg_* tables (incl. agg_route_daily_dist) from seeded updates.

    analyze()'s dedup materialization reads ClickHouse, but this file's
    fixtures seed Postgres `updates` directly, so mirror the same rows into
    ClickHouse first — see tests.conftest.mirror_updates_to_ch."""

    import psycopg2

    from pipeline.analyze import analyze
    from tests.conftest import mirror_updates_to_ch

    mirror_updates_to_ch(ch_client, agency_id)
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        # Match every real analyze() caller (gtfs_pipeline._get_conn, the
        # cron endpoint), which pins Asia/Tokyo — without this, the naive-UTC
        # captured_at values ClickHouse returns get bulk-loaded under this
        # connection's default (UTC) session timezone instead, masking any
        # timezone-handling bug in analyze()'s ClickHouse bulk-load path.
        with conn.cursor() as cur:
            cur.execute("SET TIME ZONE 'Asia/Tokyo'")
        analyze(agency_id, conn, ch_client)
        conn.commit()
    finally:
        conn.close()


@pytest.fixture
async def reports_client(reports_app):
    app, agency_id, pool = reports_app
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, agency_id, pool


@pytest.mark.asyncio
async def test_reports_list_returns_static_metadata(reports_client):
    """The list endpoint returns the canonical report types regardless of data."""
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports")
    assert resp.status_code == 200
    data = resp.json()
    types = {r["report_type"] for r in data}
    assert types == {
        "route_table",
        "ranking",
        "ranking_best",
        "on_time",
        "worst_5min",
        "trend",
        "compare_ranking",
        "route_delay",
        "dwell_run",
        "council_summary",
        "delay_certificate",
    }
    for r in data:
        assert "rendered_at" in r


@pytest.mark.asyncio
async def test_reports_get_unknown_type_returns_404(reports_client):
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/nonexistent_type")
    assert resp.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("retired", ["dow_weekday", "dow_weekend"])
async def test_the_day_type_route_lists_are_one_report_under_the_service_filter(reports_client, retired):
    """route_delay with service=平日 or 土日祝 is the old per-day-type lists."""
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/{retired}")
    assert resp.status_code == 404


async def _seed_route(pool, agency_id, route_code, service_type, day, delays):
    """Insert one update per delay (distinct trips so dedup keeps them all)."""
    from datetime import datetime, time

    async with pool.acquire() as conn:
        for i, d in enumerate(delays):
            await conn.execute(
                "INSERT INTO updates "
                "(agency_id, trip_id, route_code, service_type, scheduled_time, "
                " stop_sequence, dep_delay, captured_at, file_name) "
                "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)",
                agency_id,
                f"{route_code}-{day}-trip-{i}",
                route_code,
                service_type,
                time(10, 0),
                1,
                d,
                datetime.fromisoformat(f"{day}T10:{i // 60:02d}:{i % 60:02d}"),
                f"test/{route_code}/{day}/{i}.pb",
            )


@pytest.mark.asyncio
async def test_reports_get_ranking_reads_agg(reports_client, ch_client):
    """ranking reads agg_route_daily_dist; seed updates → analyze → render.

    HAVING COUNT(*) > 20, so seed 25 rows for route 44 across distinct trips.
    """
    client, agency_id, pool = reports_client
    day = "2026-05-01"
    await _seed_route(pool, agency_id, "44", "平日", day, [300] * 25)
    _run_analyze(agency_id, ch_client)
    resp = await client.get(f"/api/{agency_id}/reports/ranking?from={day}&to={day}&include_sparse=1")
    assert resp.status_code == 200
    data = resp.json()
    assert data["report_type"] == "ranking"
    assert any(r[0] == "44" for r in data["rows"])  # row index 0 = route_code


@pytest.mark.asyncio
async def test_ranking_agg_values_exact_avg_and_approx_pct(reports_client, ch_client):
    """avg/samples are exact from the aggregate; p50/p90 interpolate from the
    histogram (within one bucket of the true value)."""
    client, agency_id, pool = reports_client
    day = "2026-05-02"
    # 30 samples, all 120s late: avg = 2.0 min exactly; percentiles ~2 min.
    await _seed_route(pool, agency_id, "R1", "平日", day, [120] * 30)
    _run_analyze(agency_id, ch_client)
    rows = await compute_ranking_rows(client, agency_id, day)
    r = next(x for x in rows if x[0] == "R1")
    # (route, service, avg_min, p50_min, p90_min, samples)
    assert r[1] is None  # the active service filter, and there is none
    assert float(r[2]) == 2.0  # exact mean
    assert r[5] == 30  # exact samples
    # 120s falls in the [120,180) bucket -> interpolated p50/p90 in [2.0, 3.0) min
    assert 2.0 <= float(r[3]) < 3.0
    assert 2.0 <= float(r[4]) < 3.0


@pytest.mark.asyncio
async def test_on_time_and_worst_5min_exact_from_agg(reports_client, ch_client):
    """on_time_pct and late5_count are exact (thresholds baked at analyze time)."""
    client, agency_id, pool = reports_client
    day = "2026-05-03"
    # 30 samples: 18 on-time (<=60s), 12 very late (>300s = worst_5min).
    await _seed_route(pool, agency_id, "R2", "平日", day, [30] * 18 + [600] * 12)
    _run_analyze(agency_id, ch_client)

    ot = (await client.get(f"/api/{agency_id}/reports/on_time?from={day}&to={day}")).json()["rows"]
    r = next(x for x in ot if x[0] == "R2")
    assert float(r[2]) == 60.0  # 18/30 = 60.0% on-time, exact

    w5 = (await client.get(f"/api/{agency_id}/reports/worst_5min?from={day}&to={day}")).json()["rows"]
    r = next(x for x in w5 if x[0] == "R2")
    assert r[2] == 12  # exact count of >300s observations


@pytest.mark.asyncio
async def test_no_params_is_the_industry_window_and_the_legacy_preset_keeps_its_figure(reports_client, ch_client):
    """Passing no tolerance params is the default preset, standard_m1_p5,
    spelled the same as asking for it. preset=legacy_60s and the scope's
    spelling of it, early=any&late=60, both still read the legacy figure."""
    client, agency_id, pool = reports_client
    day = "2026-05-15"
    await _seed_route(pool, agency_id, "RLEGACY", "平日", day, [-200] * 8 + [30] * 12 + [90] * 5)
    _run_analyze(agency_id, ch_client)

    async def row(query):
        body = (await client.get(f"/api/{agency_id}/reports/on_time?from={day}&to={day}{query}")).json()
        return next(x for x in body["rows"] if x[0] == "RLEGACY"), body["definition"]["preset"]

    default, standard = await row(""), await row("&preset=standard_m1_p5")
    legacy, spelled = await row("&preset=legacy_60s"), await row("&early=any&late=60")
    assert default == standard
    assert float(default[0][2]) == 68.0  # (12 + 5) / 25: the -200s group is more than a minute early
    assert default[1] == "standard_m1_p5"
    assert legacy == spelled
    assert float(legacy[0][2]) == 80.0  # (8 + 12) / 25 on-time at the legacy <=60s cutoff
    assert legacy[1] == "legacy_60s"


@pytest.mark.asyncio
async def test_on_time_custom_tolerance_matches_hand_computed_window(reports_client, ch_client):
    """An explicit (early_tolerance_sec, late_tolerance_sec) window reads
    agg_route_daily_dist's histogram instead of the exact on_time_count
    column. Both bounds here (-60s, 60s) land exactly on a histogram bucket
    edge (60 seconds away from LO=-300), so the estimate is exact and
    hand-countable: the -200s group falls outside the tighter early
    tolerance and no longer counts as on-time, unlike the legacy unbounded-
    early default. The late group is seeded at 150s (well clear of the
    ``[60, 120)`` bucket the ``late_tolerance_sec=60`` boundary itself falls
    in) so this stays an exact count rather than a one-bucket estimate."""
    client, agency_id, pool = reports_client
    day = "2026-05-16"
    await _seed_route(pool, agency_id, "RTOL", "平日", day, [-200] * 8 + [30] * 12 + [150] * 5)
    _run_analyze(agency_id, ch_client)

    resp = await client.get(
        f"/api/{agency_id}/reports/on_time?from={day}&to={day}&early_tolerance_sec=60&late_tolerance_sec=60"
    )
    assert resp.status_code == 200
    rows = resp.json()["rows"]
    r = next(x for x in rows if x[0] == "RTOL")
    assert float(r[2]) == 48.0  # only the 30s group (12/25) is within [-60, 60]


@pytest.mark.asyncio
async def test_worst_5min_custom_late_tolerance_reads_histogram(reports_client, ch_client):
    """An explicit late_tolerance_sec (even the legacy value, 300) opts into
    the histogram-based estimate instead of the exact late5_count column.
    300 lands on a bucket edge here, so the estimate is exact."""
    client, agency_id, pool = reports_client
    day = "2026-05-17"
    await _seed_route(pool, agency_id, "RSEV", "平日", day, [30] * 8 + [200] * 2 + [400] * 3)
    _run_analyze(agency_id, ch_client)

    resp = await client.get(f"/api/{agency_id}/reports/worst_5min?from={day}&to={day}&late_tolerance_sec=300")
    assert resp.status_code == 200
    rows = resp.json()["rows"]
    r = next(x for x in rows if x[0] == "RSEV")
    assert r[2] == 3  # only the 400s group is later than the 300s cutoff


@pytest.mark.asyncio
async def test_on_time_default_response_carries_the_industry_definition_metadata(reports_client, ch_client):
    """The JSON response's `definition` block must reflect the default
    preset when no tolerance params are passed -- the always-visible
    metadata block a comparison view renders."""
    client, agency_id, pool = reports_client
    day = "2026-05-18"
    await _seed_route(pool, agency_id, "RDEF", "平日", day, [30] * 25)
    _run_analyze(agency_id, ch_client)

    resp = await client.get(f"/api/{agency_id}/reports/on_time?from={day}&to={day}")
    assert resp.status_code == 200
    definition = resp.json()["definition"]
    assert definition["preset"] == "standard_m1_p5"
    assert definition["early_tolerance_sec"] == 60
    assert definition["late_tolerance_sec"] == 300
    assert definition["exclusion_threshold_sec"] == 7200
    assert definition["measurement_point"] == "all_stops_all_observations"
    assert definition["dedup_rule"] == "latest_observation_per_stop_event"


@pytest.mark.asyncio
async def test_on_time_custom_tolerance_response_carries_exact_custom_definition(reports_client, ch_client):
    """Exporting a report with non-default tolerances must show those EXACT
    values in the metadata block, not the legacy_60s defaults."""
    client, agency_id, pool = reports_client
    day = "2026-05-19"
    await _seed_route(pool, agency_id, "RCUS", "平日", day, [30] * 25)
    _run_analyze(agency_id, ch_client)

    resp = await client.get(
        f"/api/{agency_id}/reports/on_time?from={day}&to={day}&early_tolerance_sec=30&late_tolerance_sec=120"
    )
    assert resp.status_code == 200
    definition = resp.json()["definition"]
    assert definition["preset"] == "custom"
    assert definition["early_tolerance_sec"] == 30
    assert definition["late_tolerance_sec"] == 120


@pytest.mark.asyncio
async def test_worst_5min_custom_tolerance_response_carries_exact_custom_definition(reports_client, ch_client):
    client, agency_id, pool = reports_client
    day = "2026-05-20"
    await _seed_route(pool, agency_id, "RW5", "平日", day, [400] * 25)
    _run_analyze(agency_id, ch_client)

    resp = await client.get(f"/api/{agency_id}/reports/worst_5min?from={day}&to={day}&late_tolerance_sec=180")
    assert resp.status_code == 200
    definition = resp.json()["definition"]
    assert definition["preset"] == "custom"
    assert definition["early_tolerance_sec"] is None
    assert definition["late_tolerance_sec"] == 180


@pytest.mark.asyncio
async def test_reports_without_tolerance_concept_still_carry_dedup_and_exclusion_metadata(reports_client, ch_client):
    """ranking has no on-time/late tolerance concept (preset/tolerances are
    None), but the shared dedup rule and exclusion threshold still apply to
    every aggregate it reads, so the metadata block must still surface
    them."""
    client, agency_id, pool = reports_client
    day = "2026-05-21"
    await _seed_route(pool, agency_id, "RRANK", "平日", day, [120] * 25)
    _run_analyze(agency_id, ch_client)

    resp = await client.get(f"/api/{agency_id}/reports/ranking?from={day}&to={day}&include_sparse=1")
    assert resp.status_code == 200
    definition = resp.json()["definition"]
    assert definition["preset"] is None
    assert definition["early_tolerance_sec"] is None
    assert definition["late_tolerance_sec"] is None
    assert definition["exclusion_threshold_sec"] == 7200
    assert definition["dedup_rule"] == "latest_observation_per_stop_event"


@pytest.mark.asyncio
async def test_csv_export_definition_metadata_preamble_reflects_custom_tolerance(reports_client, ch_client):
    """Exporting a CSV with non-default tolerances must render those exact
    values in the leading definition-metadata row, not the legacy_60s
    defaults."""

    client, agency_id, pool = reports_client
    day = "2026-05-22"
    await _seed_route(pool, agency_id, "RCSV", "平日", day, [30] * 25)
    _run_analyze(agency_id, ch_client)

    resp = await client.get(
        f"/api/{agency_id}/reports/on_time?from={day}&to={day}&early_tolerance_sec=45&late_tolerance_sec=90&format=csv"
    )
    assert resp.status_code == 200
    exported = read_report_csv(resp.text)
    preamble = exported.preamble[0]
    assert "45秒" in preamble
    assert "90秒" in preamble
    assert "custom" in preamble
    assert "legacy_60s" not in preamble
    assert "7200" in preamble
    assert exported.header == ["系統コード", "種別", "定時率(%)", "平均遅延(分)", "観測数", "誤差大", "誤差(±ポイント)"]


@pytest.mark.asyncio
async def test_csv_export_definition_metadata_preamble_defaults_to_the_industry_preset(reports_client, ch_client):
    client, agency_id, pool = reports_client
    day = "2026-05-23"
    await _seed_route(pool, agency_id, "RCSVDEF", "平日", day, [30] * 25)
    _run_analyze(agency_id, ch_client)

    resp = await client.get(f"/api/{agency_id}/reports/on_time?from={day}&to={day}&format=csv")
    assert resp.status_code == 200
    import csv
    import io

    rows = list(csv.reader(io.StringIO(resp.text)))
    preamble = rows[0][0]
    assert "プリセット=standard_m1_p5（業界標準）; 早着許容=60秒; 遅延許容=300秒; " in preamble
    assert "legacy_60s" not in preamble


async def _record_builds(pool, *builds):
    """agg_table_state rows as analyze records them: (agency_id, table_name, built_at)."""
    async with pool.acquire() as conn:
        await conn.executemany(
            "INSERT INTO agg_table_state (agency_id, table_name, fingerprint, built_at) VALUES ($1, $2, 'x', $3)",
            builds,
        )


async def _record_timetables(pool, agency_id, versions):
    """agg_schedule_revision_daily rows as analyze records them: {day: version name}."""
    async with pool.acquire() as conn:
        await conn.executemany(
            "INSERT INTO agg_schedule_revision_daily (agency_id, date, static_version_id) VALUES ($1, $2, $3)",
            [(agency_id, date.fromisoformat(day), name) for day, name in versions.items()],
        )


async def _record_contents(pool, agency_id, contents, archived_at=None):
    """The version map's Postgres mirror as the archive writes it: {version name: content hash}, each mapped
    at *archived_at*, by default before _BUILT_AT."""
    await pool.executemany(
        "INSERT INTO static_version_contents (agency_id, static_version_id, content_hash, archived_at) "
        "VALUES ($1, $2, $3, $4)",
        [(agency_id, name, content, archived_at or _MAPPED_AT) for name, content in contents.items()],
    )


async def _record_sources(pool, agency_id, counts):
    """agg_feed_health rows as analyze records them: {day: (archive_rows, live_rows)}."""
    async with pool.acquire() as conn:
        await conn.executemany(
            "INSERT INTO agg_feed_health (agency_id, date, raw_samples, clamp_count, total_rows, archive_rows, "
            "live_rows) VALUES ($1, $2, 0, 0, $3, $4, $5)",
            [
                (agency_id, date.fromisoformat(day), (archive or 0) + (live or 0), archive, live)
                for day, (archive, live) in counts.items()
            ],
        )


# 00:30 JST on 2026-11-06, which is still 2026-11-05 in UTC.
_BUILT_AT = datetime(2026, 11, 5, 15, 30, tzinfo=timezone.utc)
# When the version map's mirror rows a test records were mapped, before _BUILT_AT.
_MAPPED_AT = datetime(2026, 10, 1, tzinfo=timezone.utc)
_SOURCE_NOTE = (
    "アーカイブの日は収集サーバーがその日に取得した全データ、"
    "ライブの日はアプリがリアルタイムで受け取った一部のデータのみ"
)
_BASIS_NOTE = "※値の根拠: 事業者のフィードが停留所ごとに最後に配信した遅延の予測値から算出（通過の観測値ではない）"
_METHODOLOGY_NOTE = f"※算出方法の説明: {METHODOLOGY_URLS['ja']}"
_LIVE_STAMP = f"※算出方法: {METHOD_VERSION}、集計日: 対象外（ライブ集計）"
# The feed quality of a day analyze has not reached: the figures read the
# aggregates, which hold no observation of it yet.
_UNANALYZED_QUALITY = "観測カバー率 —（期間内の集計済みの観測なし）、異常値 —（期間内の集計済みの観測なし）"
# The stamp of a one-day delay record with no timetable, source or analyzed
# observation recorded for its day.
_CERT_STAMP = "\n".join(
    [
        _BASIS_NOTE,
        _METHODOLOGY_NOTE,
        _LIVE_STAMP,
        "※時刻表: 記録なし 1日間（全1日間）",
        "※観測データ: 記録なし 1日間（全1日間）",
        f"※フィード品質（事業者全体）: {_UNANALYZED_QUALITY}",
    ]
)


def _preamble(resp) -> str:
    return resp.text.lstrip("\ufeff").splitlines()[0]


@pytest.mark.asyncio
async def test_a_report_names_the_method_version_and_when_its_aggregates_were_built(reports_client):
    """The newest build analyze recorded for the agency, across the tables a
    report reads; another agency's later build is not this report's, nor is
    the feed-quality scorecard's, which no report reads."""
    client, agency_id, pool = reports_client
    url = f"/api/{agency_id}/reports/ranking?from=2026-05-18&to=2026-05-18"

    unbuilt = (await client.get(url)).json()["definition"]
    assert (unbuilt["method_version"], unbuilt["source"], unbuilt["built_at"]) == (METHOD_VERSION, "aggregates", None)
    assert f"; 算出方法={METHOD_VERSION}; 集計日=不明;" in _preamble(await client.get(f"{url}&format=csv"))

    other = await pool.fetchval(
        "INSERT INTO agencies (agency_name, feed_url) VALUES ('Other', 'http://other.example.com') RETURNING agency_id"
    )
    await _record_builds(
        pool,
        (agency_id, "agg_route_stats", datetime(2026, 11, 4, tzinfo=timezone.utc)),
        (agency_id, "agg_route_daily", _BUILT_AT),
        (other, "agg_route_daily", datetime(2026, 11, 7, tzinfo=timezone.utc)),
        (agency_id, "feed_quality_monthly", datetime(2026, 11, 8, tzinfo=timezone.utc)),
    )
    built = (await client.get(url)).json()["definition"]
    assert (built["method_version"], built["source"]) == (METHOD_VERSION, "aggregates")
    assert datetime.fromisoformat(built["built_at"]) == _BUILT_AT
    assert f"; 算出方法={METHOD_VERSION}; 集計日=2026-11-06;" in _preamble(await client.get(f"{url}&format=csv"))


@pytest.mark.asyncio
async def test_a_report_names_the_timetables_in_force_over_its_days(reports_client):
    """Each timetable most of a day's observations carried, with how many of
    the range's days it covers, then the days none was recorded on; another
    agency's timetables are not this report's."""
    client, agency_id, pool = reports_client
    other = await pool.fetchval(
        "INSERT INTO agencies (agency_name, feed_url) VALUES ('Other', 'http://other.example.com') RETURNING agency_id"
    )
    await _record_timetables(
        pool,
        agency_id,
        {
            "2026-05-17": "gtfs_static_20260301",
            "2026-05-18": "gtfs_static_20260401",
            "2026-05-19": "gtfs_static_20260401",
            "2026-05-20": "gtfs_static_20260401",
            "2026-05-21": "gtfs_static_20260520",
        },
    )
    await _record_timetables(pool, other, {"2026-05-18": "gtfs_static_20260402"})
    url = f"/api/{agency_id}/reports/ranking?from=2026-05-18&to=2026-05-24"

    definition = (await client.get(url)).json()["definition"]
    assert definition["value_basis"] == "feed_prediction"
    assert definition["timetable_versions"] == [
        {
            "agency_id": agency_id,
            "name": "gtfs_static_20260401",
            "fetched_on": "2026-04-01",
            "days": 3,
            "content_hash": None,
        },
        {
            "agency_id": agency_id,
            "name": "gtfs_static_20260520",
            "fetched_on": "2026-05-20",
            "days": 1,
            "content_hash": None,
        },
        {"agency_id": agency_id, "name": None, "fetched_on": None, "days": 3, "content_hash": None},
    ]
    assert (
        "; 集計日=不明; 時刻表=gtfs_static_20260401（2026-04-01取得）3日間、"
        "gtfs_static_20260520（2026-05-20取得）1日間、記録なし 3日間（全7日間）; 観測データ="
    ) in _preamble(await client.get(f"{url}&format=csv"))


@pytest.mark.asyncio
async def test_a_report_names_each_timetable_the_archive_maps_by_its_content(reports_client):
    """A name the version map's Postgres mirror holds for this agency carries
    the first digits of its content's hash, when the agency's aggregates were
    built under it; a name it holds only for another agency, or not at all,
    carries none, and so does one mapped since the aggregates were built."""
    client, agency_id, pool = reports_client
    other = await pool.fetchval(
        "INSERT INTO agencies (agency_name, feed_url) VALUES ('Other', 'http://other.example.com') RETURNING agency_id"
    )
    await _record_timetables(
        pool,
        agency_id,
        {
            "2026-05-18": "gtfs_static_20260401",
            "2026-05-19": "gtfs_static_20260520",
            "2026-05-20": "gtfs_static_20260515",
        },
    )
    await _record_builds(pool, (agency_id, "agg_route_daily_dist", _BUILT_AT))
    await _record_contents(pool, agency_id, {"gtfs_static_20260401": "a1b2c3d4" + "0" * 24})
    await _record_contents(pool, other, {"gtfs_static_20260520": "f" * 32})
    await _record_contents(
        pool, agency_id, {"gtfs_static_20260515": "e" * 32}, archived_at=_BUILT_AT + timedelta(hours=1)
    )
    url = f"/api/{agency_id}/reports/ranking?from=2026-05-18&to=2026-05-20"

    definition = (await client.get(url)).json()["definition"]
    assert [(v["name"], v["content_hash"]) for v in definition["timetable_versions"]] == [
        ("gtfs_static_20260401", "a1b2c3d4"),
        ("gtfs_static_20260520", None),
        ("gtfs_static_20260515", None),
    ]
    assert (
        "; 時刻表=gtfs_static_20260401（2026-04-01取得、内容ハッシュ a1b2c3d4）1日間、"
        "gtfs_static_20260520（2026-05-20取得）1日間、gtfs_static_20260515（2026-05-15取得）1日間（全3日間）; "
    ) in _preamble(await client.get(f"{url}&format=csv"))


@pytest.mark.asyncio
async def test_a_report_names_where_each_of_its_days_observations_came_from(reports_client):
    """Each day of the range is filed under the source most of its observations
    came from, and the days analyze has not counted read unrecorded: days past
    the newest analyzed day and days counted before sources were. Another
    agency's days are not this report's."""
    client, agency_id, pool = reports_client
    other = await pool.fetchval(
        "INSERT INTO agencies (agency_name, feed_url) VALUES ('Other', 'http://other.example.com') RETURNING agency_id"
    )
    await _record_sources(
        pool,
        agency_id,
        {
            "2026-05-17": (0, 50),
            "2026-05-18": (1000, 0),
            "2026-05-19": (800, 40),
            "2026-05-20": (0, 120),
            "2026-05-21": (None, None),
        },
    )
    await _record_sources(pool, other, {"2026-05-22": (0, 100)})
    url = f"/api/{agency_id}/reports/ranking?from=2026-05-18&to=2026-05-24"

    definition = (await client.get(url)).json()["definition"]
    assert definition["source_mix"] == [{"agency_id": agency_id, "archive_days": 2, "live_days": 1, "none_days": 4}]
    assert _preamble(await client.get(f"{url}&format=csv")).endswith(
        f"; 観測データ=アーカイブ 2日間、ライブ 1日間、記録なし 4日間（全7日間）。{_SOURCE_NOTE}"
        f"; フィード品質（事業者全体）={_UNANALYZED_QUALITY}"
    )


_DROP_SOURCE_COLUMNS = "ALTER TABLE agg_feed_health DROP COLUMN archive_rows, DROP COLUMN live_rows"
_ADD_SOURCE_COLUMNS = "ALTER TABLE agg_feed_health ADD COLUMN archive_rows BIGINT, ADD COLUMN live_rows BIGINT"


@pytest.mark.asyncio
async def test_a_database_without_the_source_counts_still_serves_the_report(reports_client):
    """The observations line is enrichment. On a database not yet migrated to
    the source counts, the report is served with the rest of its stamp, and the
    rows it reads after the stamp on the same connection still come back."""
    client, agency_id, pool = reports_client
    day = "2026-05-18"
    await _seed_route_dist(pool, agency_id, "RGATE", [(day, 100, 100 * 120, 40)])
    await _record_timetables(pool, agency_id, {day: "gtfs_static_20260401"})
    await _record_builds(pool, (agency_id, "agg_route_daily_dist", _BUILT_AT))
    url = f"/api/{agency_id}/reports/on_time?from={day}&to={day}"
    await pool.execute(_DROP_SOURCE_COLUMNS)
    try:
        resp = await client.get(url)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert float(next(r for r in body["rows"] if r[0] == "RGATE")[2]) == 40.0
        definition = body["definition"]
        assert definition["source_mix"] is None
        assert datetime.fromisoformat(definition["built_at"]) == _BUILT_AT
        assert definition["timetable_versions"] == [
            {
                "agency_id": agency_id,
                "name": "gtfs_static_20260401",
                "fetched_on": "2026-04-01",
                "days": 1,
                "content_hash": None,
            }
        ]
        assert _preamble(await client.get(f"{url}&format=csv")).endswith(
            "; 時刻表=gtfs_static_20260401（2026-04-01取得）1日間（全1日間）"
            "; フィード品質（事業者全体）=観測カバー率 —（この配信の便は時刻表の便と照合できません）"
            "、異常値 —（期間内の集計済みの観測なし）"
        )
    finally:
        await pool.execute(_ADD_SOURCE_COLUMNS)


@pytest.mark.asyncio
@pytest.mark.parametrize("ddl", [_DROP_SOURCE_COLUMNS, "DROP TABLE agg_feed_health"], ids=["columns", "table"])
async def test_a_failed_source_read_leaves_the_callers_transaction_usable(reports_client, ddl):
    """Inside a caller's open transaction, the failed read rolls back to its
    own savepoint, so the build read after it and the caller's next statement
    still run."""
    import asyncpg

    from pipeline.reports.definition import resolve_definition_meta, stamp_build
    from pipeline.reports.schedule_revision import read_schedule_days

    _client, agency_id, pool = reports_client
    await _record_builds(pool, (agency_id, "agg_route_daily_dist", _BUILT_AT))
    conn = await asyncpg.connect(os.environ["DATABASE_URL"])
    try:
        tx = conn.transaction()
        await tx.start()
        try:
            await conn.execute(ddl)
            schedule = await read_schedule_days(conn, agency_id, date(2026, 5, 18), date(2026, 5, 18))
            meta = await stamp_build(conn, resolve_definition_meta("ranking", None, None), agency_id, schedule)
            assert (meta.source_mix, meta.built_at) == (None, _BUILT_AT)
            assert await conn.fetchval("SELECT count(*) FROM agencies WHERE agency_id = $1", agency_id) == 1
        finally:
            await tx.rollback()
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_a_database_without_the_version_map_mirror_names_its_timetables_with_no_hash(reports_client):
    """The content hash is enrichment too. Inside a caller's open transaction,
    a database not yet migrated to the mirror names its timetables without one,
    and the caller's next statement still runs."""
    import asyncpg

    from pipeline.reports.definition import resolve_definition_meta, stamp_build
    from pipeline.reports.schedule_revision import read_schedule_days

    _client, agency_id, pool = reports_client
    await _record_timetables(pool, agency_id, {"2026-05-18": "gtfs_static_20260401"})
    await _record_contents(pool, agency_id, {"gtfs_static_20260401": "a1b2c3d4" + "0" * 24})
    conn = await asyncpg.connect(os.environ["DATABASE_URL"])
    try:
        tx = conn.transaction()
        await tx.start()
        try:
            await conn.execute("DROP TABLE static_version_contents")
            schedule = await read_schedule_days(conn, agency_id, date(2026, 5, 18), date(2026, 5, 18))
            meta = await stamp_build(conn, resolve_definition_meta("ranking", None, None), agency_id, schedule)
            assert [(v.name, v.content_hash) for v in meta.timetable_versions] == [("gtfs_static_20260401", None)]
            assert meta.source_mix is not None
            assert await conn.fetchval("SELECT count(*) FROM agencies WHERE agency_id = $1", agency_id) == 1
        finally:
            await tx.rollback()
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_rows_cached_before_a_rebuild_are_not_served_under_its_stamp(reports_client):
    """The compute caches outlive a rebuild, so a response stamped with a new
    build must have recomputed its rows since that build."""
    client, agency_id, pool = reports_client
    day = "2026-05-18"
    await _seed_route_dist(pool, agency_id, "RGATE", [(day, 100, 100 * 120, 40)])
    await _record_builds(pool, (agency_id, "agg_route_daily_dist", _BUILT_AT))
    url = f"/api/{agency_id}/reports/on_time?from={day}&to={day}"
    before = (await client.get(url)).json()
    assert float(before["rows"][0][2]) == 40.0

    rebuilt = _BUILT_AT + timedelta(hours=1)
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE agg_route_daily_dist SET on_time_count = 90, late5_count = samples - 90 WHERE agency_id = $1",
            agency_id,
        )
        await conn.execute("UPDATE agg_table_state SET built_at = $2 WHERE agency_id = $1", agency_id, rebuilt)

    after = (await client.get(url)).json()
    assert datetime.fromisoformat(after["definition"]["built_at"]) == rebuilt
    assert float(after["rows"][0][2]) == 90.0


@pytest.mark.asyncio
async def test_a_rebuild_older_than_another_agencys_still_forgets_the_cached_rows(reports_client):
    """analyze stamps a build when it writes the row, not when it commits, so
    a rebuild can land dated before another agency's newer build. It must
    still forget the rows cached before it."""
    client, agency_id, pool = reports_client
    day = "2026-05-18"
    other = await pool.fetchval(
        "INSERT INTO agencies (agency_name, feed_url) VALUES ('Other', 'http://other.example.com') RETURNING agency_id"
    )
    await _seed_route_dist(pool, agency_id, "RGATE", [(day, 100, 100 * 120, 40)])
    await _record_builds(
        pool,
        (agency_id, "agg_route_daily_dist", _BUILT_AT),
        (other, "agg_route_daily_dist", _BUILT_AT + timedelta(hours=2)),
    )
    url = f"/api/{agency_id}/reports/on_time?from={day}&to={day}"
    assert float((await client.get(url)).json()["rows"][0][2]) == 40.0

    rebuilt = _BUILT_AT + timedelta(hours=1)
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE agg_route_daily_dist SET on_time_count = 90, late5_count = samples - 90 WHERE agency_id = $1",
            agency_id,
        )
        await conn.execute("UPDATE agg_table_state SET built_at = $2 WHERE agency_id = $1", agency_id, rebuilt)

    after = (await client.get(url)).json()
    assert datetime.fromisoformat(after["definition"]["built_at"]) == rebuilt
    assert float(after["rows"][0][2]) == 90.0


@pytest.mark.asyncio
async def test_one_agencys_rebuild_forgets_its_cached_rows_and_keeps_another_agencys(reports_client):
    client, agency_id, pool = reports_client
    day = "2026-05-18"
    other = await pool.fetchval(
        "INSERT INTO agencies (agency_name, feed_url) VALUES ('Other', 'http://other.example.com') RETURNING agency_id"
    )
    for aid in (agency_id, other):
        await _seed_route_dist(pool, aid, "RGATE", [(day, 100, 100 * 120, 40)])
    await _record_builds(
        pool, (agency_id, "agg_route_daily_dist", _BUILT_AT), (other, "agg_route_daily_dist", _BUILT_AT)
    )
    urls = {aid: f"/api/{aid}/reports/on_time?from={day}&to={day}" for aid in (agency_id, other)}
    for url in urls.values():
        assert float((await client.get(url)).json()["rows"][0][2]) == 40.0

    async with pool.acquire() as conn:
        await conn.execute("UPDATE agg_route_daily_dist SET on_time_count = 90, late5_count = samples - 90")
        await conn.execute(
            "UPDATE agg_table_state SET built_at = $2 WHERE agency_id = $1", agency_id, _BUILT_AT + timedelta(hours=1)
        )

    assert float((await client.get(urls[agency_id])).json()["rows"][0][2]) == 90.0
    assert float((await client.get(urls[other])).json()["rows"][0][2]) == 40.0


@pytest.mark.asyncio
async def test_an_analyze_that_rebuilds_nothing_keeps_the_cached_rows(reports_client, ch_client, monkeypatch):
    """A periodic analyze that finds nothing new must not forget every cache."""
    import psycopg2

    from pipeline.analyze import analyze
    from pipeline.reports import definition

    client, agency_id, pool = reports_client
    day = "2026-05-18"
    await _seed_route(pool, agency_id, "RNOOP", "平日", day, [30] * 25)
    _run_analyze(agency_id, ch_client)
    url = f"/api/{agency_id}/reports/on_time?from={day}&to={day}"
    first = (await client.get(url)).json()

    cleared: list[None] = []
    monkeypatch.setattr(definition, "clear_all", lambda: cleared.append(None))
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with conn.cursor() as cur:
            cur.execute("SET TIME ZONE 'Asia/Tokyo'")
        analyze(agency_id, conn, ch_client)
    finally:
        conn.close()

    second = (await client.get(url)).json()
    assert cleared == []
    assert second["definition"]["built_at"] == first["definition"]["built_at"]
    assert second["rows"] == first["rows"]


@pytest.mark.asyncio
async def test_the_council_report_text_names_the_method_the_build_day_the_timetables_and_the_sources(reports_client):
    client, agency_id, pool = reports_client
    await _record_builds(pool, (agency_id, "agg_route_daily_dist", _BUILT_AT))
    await _record_timetables(pool, agency_id, {"2026-05-18": "gtfs_static_20260401"})
    await _record_sources(pool, agency_id, {"2026-05-18": (1000, 0)})
    body = (await client.get(f"/api/{agency_id}/reports/council_summary?from=2026-05-18&to=2026-05-18")).json()
    lines = body["text"].split("\n")
    basis = lines.index(_BASIS_NOTE)
    assert lines[basis + 1 : basis + 5] == [
        _METHODOLOGY_NOTE,
        f"※算出方法: {METHOD_VERSION}、集計日: 2026-11-06",
        "※時刻表: gtfs_static_20260401（2026-04-01取得）1日間（全1日間）",
        f"※観測データ: アーカイブ 1日間（全1日間）。{_SOURCE_NOTE}",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("report_type", ["ranking", "council_summary"])
async def test_a_time_band_scans_live_and_names_no_build_day(reports_client, ch_async_client, report_type):
    """The aggregates keep no hour of day, so a time band's figures come from a
    live scan, which no aggregate build governs."""
    from api.main import app

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    await _record_builds(pool, (agency_id, "agg_route_daily_dist", _BUILT_AT))
    await _record_timetables(pool, agency_id, {"2026-05-18": "gtfs_static_20260401"})
    url = f"/api/{agency_id}/reports/{report_type}?from=2026-05-18&to=2026-05-18&time_band=evening"

    body = (await client.get(url)).json()
    assert (body["definition"]["source"], body["definition"]["built_at"]) == ("live", None)
    # The scan joins the same timetables, so it names them all the same.
    assert body["definition"]["timetable_versions"] == [
        {
            "agency_id": agency_id,
            "name": "gtfs_static_20260401",
            "fetched_on": "2026-04-01",
            "days": 1,
            "content_hash": None,
        }
    ]
    assert body["definition"]["source_mix"] == [
        {"agency_id": agency_id, "archive_days": 0, "live_days": 0, "none_days": 1}
    ]
    assert _preamble(await client.get(f"{url}&format=csv")).endswith(
        f"; 算出方法={METHOD_VERSION}; 集計日=対象外（ライブ集計）; "
        "時刻表=gtfs_static_20260401（2026-04-01取得）1日間（全1日間）; 観測データ=記録なし 1日間（全1日間）"
        f"; フィード品質（事業者全体）={_UNANALYZED_QUALITY}"
    )
    if report_type == "council_summary":
        assert _LIVE_STAMP in body["text"].split("\n")


@pytest.mark.asyncio
async def test_the_delay_record_names_no_build_day(reports_client, ch_client, ch_async_client):
    """The record is a live scan of the observations, which no aggregate
    build governs, so its stamp says so."""
    from api.main import app
    from tests.conftest import mirror_updates_to_ch

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-06-20"
    await _seed_route(pool, agency_id, "RCERT", "平日", day, [400])
    mirror_updates_to_ch(ch_client, agency_id)
    await _record_builds(pool, (agency_id, "agg_route_daily", _BUILT_AT))

    body = (await client.get(f"/api/{agency_id}/reports/delay_certificate?from={day}&to={day}")).json()
    assert body["definition"]["method_version"] == METHOD_VERSION
    assert (body["definition"]["source"], body["definition"]["built_at"]) == ("live", None)
    assert body["text"].endswith(f"\n{_CERT_STAMP}")


@pytest.mark.asyncio
async def test_reports_unknown_preset_is_rejected(reports_client):
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/on_time?preset=nope")
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_reports_preset_combined_with_explicit_tolerance_is_rejected(reports_client):
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/on_time?preset=legacy_60s&late_tolerance_sec=90")
    assert resp.status_code == 400


# Whole-minute readings on an on-time window's edges: exactly a minute early,
# exactly five minutes late, and one step past each.
_WINDOW_EDGES = [-120] * 5 + [-60] * 5 + [0] * 5 + [300] * 5 + [301] * 5


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["agg", "live"])
@pytest.mark.parametrize(
    ("query", "preset", "on_time"),
    [
        ("", "standard_m1_p5", 60.0),
        ("&preset=standard_m1_p5", "standard_m1_p5", 60.0),
        ("&early=any&late=300", "custom", 80.0),
    ],
)
async def test_on_time_counts_readings_on_the_windows_edges_exactly_on_both_paths(
    reports_client, ch_client, ch_async_client, path, query, preset, on_time
):
    """standard_m1_p5 is the window operators publish: no more than a minute
    early and five minutes late. A departure exactly a minute early or
    exactly five minutes late is on time, and the aggregates count it as
    the live scan does."""
    client, agency_id, pool = reports_client
    day = "2026-05-14"
    await _seed_route_at(pool, agency_id, "RSTD", "平日", day, "08:00", _WINDOW_EDGES)
    band = await _load_for_path(path, agency_id, ch_client, ch_async_client)

    body = (await client.get(f"/api/{agency_id}/reports/on_time?from={day}&to={day}{band}{query}")).json()
    row = next(r for r in body["rows"] if r[0] == "RSTD")
    assert float(row[2]) == on_time
    assert body["definition"]["preset"] == preset
    assert body["definition"]["late_tolerance_sec"] == 300


@pytest.mark.asyncio
async def test_an_exact_window_reads_the_exact_columns_without_merging_histograms(
    reports_client, ch_client, ch_async_client, monkeypatch
):
    """Merging every route's histogram is the expensive read. A window the
    exact columns answer, the default and the industry window among them,
    never runs it; only an early tolerance off the bucket edges, or a late
    one other than one or five minutes, does. The Routes table and the
    on-time list then merge once more for their routes' reference window,
    which the two share for one scope and window."""
    from pipeline.reports import council, rankings, route_table

    client, agency_id, pool = reports_client
    day = "2026-05-14"
    await _seed_route_at(pool, agency_id, "RQ", "平日", day, "08:00", _WINDOW_EDGES)
    await _load_for_path("agg", agency_id, ch_client, ch_async_client)
    merged: list[str] = []
    for module in (council, rankings, route_table):
        original = module._read_dist_with_hist

        async def spy(*args, _original=original, _name=module.__name__, **kwargs):
            merged.append(_name)
            return await _original(*args, **kwargs)

        monkeypatch.setattr(module, "_read_dist_with_hist", spy)

    async def read(report, query):
        sparse = "&include_sparse=1" if report == "route_table" else ""
        resp = await client.get(f"/api/{agency_id}/reports/{report}?from={day}&to={day}{sparse}{query}")
        assert resp.status_code == 200, (report, query, resp.text)

    for report, query in [
        ("route_table", ""),
        ("route_table", "&preset=standard_m1_p5"),
        ("route_table", "&preset=legacy_60s"),
        ("route_table", "&early=any&late=300"),
        ("route_table", "&early=0&late=60"),
        ("council_summary", ""),
        ("council_summary", "&preset=standard_m1_p5"),
        ("council_summary", "&preset=legacy_60s"),
        ("council_summary", "&early=any&late=300"),
        ("on_time", ""),
        ("on_time", "&preset=standard_m1_p5"),
        ("on_time", "&preset=legacy_60s"),
        ("on_time", "&late=300"),
    ]:
        await read(report, query)
    assert merged == []

    await read("route_table", "&early=90")
    await read("route_table", "&late=120")
    await read("council_summary", "&early=90")
    await read("on_time", "&early=90&late=300")
    assert merged == [
        # route_table early=90: its rows, then its reference window.
        "pipeline.reports.route_table",
        "pipeline.reports.route_table",
        # route_table late=120: the same.
        "pipeline.reports.route_table",
        "pipeline.reports.route_table",
        "pipeline.reports.council",
        # on_time early=90: its rows; its reference is route_table's above.
        "pipeline.reports.rankings",
    ]


# Departures past both of the histogram's open end buckets: earlier than
# -300 s and later than 1800 s.
_BEYOND = [-700] * 5 + [-400] * 5 + [-330] * 5 + [0] * 5 + [2000] * 5 + [2500] * 5


@pytest.mark.asyncio
async def test_a_tolerance_past_the_histograms_end_buckets_is_scanned_live(reports_client, ch_client, ch_async_client):
    """No share of an open end bucket can be put on either side of a
    tolerance there, so those requests scan the observations live, say so,
    and agree with the time-band scan."""
    client, agency_id, pool = reports_client
    day = "2026-05-14"
    await _seed_route_at(pool, agency_id, "RB", "平日", day, "08:00", _BEYOND)
    await _load_for_path("agg", agency_id, ch_client, ch_async_client)

    # (report, query, {row index: expected})
    cases = [
        ("route_table", "&early=360", {2: 33.3, 6: 33.3}),
        ("route_table", "&early=600", {2: 50.0, 6: 16.7}),
        ("route_table", "&early=any&late=2400", {2: 83.3, 6: 50.0}),
        ("on_time", "&early_tolerance_sec=360", {2: 33.3}),
        ("on_time", "&early=any&late=2400", {2: 83.3}),
        ("council_summary", "&early=360", {0: 33.3, 6: 33.3}),
        ("council_summary", "&early=any&late=2400", {0: 83.3}),
        ("worst_5min", "&late_tolerance_sec=2400", {2: 5}),
    ]
    for report, query, expected in cases:
        sparse = "&include_sparse=1" if report == "route_table" else ""
        url = f"/api/{agency_id}/reports/{report}?from={day}&to={day}{sparse}{query}"
        whole_day = (await client.get(url)).json()
        banded = (await client.get(url + "&time_band=morning")).json()
        for body in (whole_day, banded):
            row = next(r for r in body["rows"] if report == "council_summary" or r[0] == "RB")
            assert {i: float(row[i]) for i in expected} == expected, (report, query)
        assert whole_day["definition"]["source"] == "live", (report, query)
        assert whole_day["definition"]["built_at"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("report", ["ranking", "worst_5min", "trend"])
async def test_a_preset_with_a_window_is_rejected_where_no_on_time_window_applies(reports_client, report):
    """worst_5min's late tolerance is its own over-5-minute cutoff, and the
    ranking has no tolerance at all; the default preset, which overrides
    nothing, stays accepted everywhere, and the other one is refused."""
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/{report}?preset=legacy_60s")
    assert resp.status_code == 400
    assert "preset" in resp.json()["detail"]
    assert (await client.get(f"/api/{agency_id}/reports/{report}?preset=standard_m1_p5")).status_code == 200


@pytest.mark.asyncio
async def test_the_industry_preset_is_named_on_the_csv_preamble(reports_client):
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/on_time?preset=standard_m1_p5&format=csv")
    assert resp.status_code == 200
    assert "プリセット=standard_m1_p5" in _preamble(resp)


@pytest.mark.asyncio
async def test_reports_early_tolerance_sec_rejected_for_worst_5min(reports_client):
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/worst_5min?early_tolerance_sec=60")
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_reports_late_tolerance_sec_rejected_for_ranking(reports_client):
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/ranking?late_tolerance_sec=90")
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_on_time_appends_pct_low_confidence_flag(reports_client, ch_client):
    """The on_time report appends a trailing `low_confidence` bool (index 5)
    per row — True when the on-time percentage's 95% Wilson interval is
    wide enough to need a caveat, independent of compute_on_time's own
    samples>20 inclusion gate (see pipeline/stats.py)."""
    client, agency_id, pool = reports_client
    day = "2026-05-09"
    # 25 samples at 80% on-time: comfortably clears the >20 inclusion gate
    # but is still thin enough for a wide Wilson interval.
    await _seed_route(pool, agency_id, "R_UNCERTAIN", "平日", day, [30] * 20 + [600] * 5)
    # 300 samples at 90% on-time: a large-enough baseline that the interval
    # narrows well under the 5pp cutoff.
    await _seed_route(pool, agency_id, "R_CONFIDENT", "平日", day, [30] * 270 + [600] * 30)
    _run_analyze(agency_id, ch_client)

    rows = (await client.get(f"/api/{agency_id}/reports/on_time?from={day}&to={day}")).json()["rows"]
    uncertain = next(x for x in rows if x[0] == "R_UNCERTAIN")
    confident = next(x for x in rows if x[0] == "R_CONFIDENT")
    assert float(uncertain[2]) == 80.0
    assert uncertain[5] is True
    assert float(confident[2]) == 90.0
    assert confident[5] is False
    # Index 6 is the margin the flag is judged on: the 95% interval's
    # half-width in percentage points.
    assert uncertain[6] == 15.2
    assert confident[6] == 3.5


@pytest.mark.asyncio
async def test_on_time_csv_export_renders_low_confidence_marker(reports_client, ch_client):
    """format=csv for the on_time report must render the trailing
    `low_confidence` flag as the same human-readable marker
    frontend/src/components/ReportTable.tsx's on-time column and
    frontend/src/tabs/ask/RichResult.tsx show (a short mark when true, blank
    when false), not csv.writer's literalized "True"/"False" string form
    of the raw Python bool."""

    client, agency_id, pool = reports_client
    day = "2026-05-14"
    await _seed_route(pool, agency_id, "R_UNCERTAIN", "平日", day, [30] * 20 + [600] * 5)
    await _seed_route(pool, agency_id, "R_CONFIDENT", "平日", day, [30] * 270 + [600] * 30)
    _run_analyze(agency_id, ch_client)

    resp = await client.get(f"/api/{agency_id}/reports/on_time?from={day}&to={day}&format=csv")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    body = resp.text
    assert "True" not in body
    assert "False" not in body

    _, header, data_rows = read_report_csv(body)
    assert header[-2:] == ["誤差大", "誤差(±ポイント)"]
    uncertain = next(r for r in data_rows if r[0] == "R_UNCERTAIN")
    confident = next(r for r in data_rows if r[0] == "R_CONFIDENT")
    assert uncertain[-2:] == ["誤差大", "15.2"]
    assert confident[-2:] == ["", "3.5"]


@pytest.mark.asyncio
async def test_ranking_null_service_route_surfaces(reports_client, ch_client):
    """A route whose observations matched no scheduled trip (NULL
    service_type, stored as the '' sentinel) must still rank rather than be
    filtered out."""
    client, agency_id, pool = reports_client
    day = "2026-05-04"
    await _seed_route(pool, agency_id, "R_NULL", None, day, [200] * 25)
    _run_analyze(agency_id, ch_client)
    rows = await compute_ranking_rows(client, agency_id, day)
    r = next(x for x in rows if x[0] == "R_NULL")
    assert r[1] is None  # no service filter


async def compute_ranking_rows(client, agency_id, day):
    resp = await client.get(f"/api/{agency_id}/reports/ranking?from={day}&to={day}&include_sparse=1")
    assert resp.status_code == 200
    return resp.json()["rows"]


@pytest.mark.asyncio
async def test_reports_get_empty_aggregates_renders_no_data(reports_client):
    """With no agg data seeded, the report renders gracefully (text + empty rows)."""
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/ranking")
    assert resp.status_code == 200
    data = resp.json()
    assert data["report_type"] == "ranking"
    assert data["rows"] == []
    assert isinstance(data["text"], str) and len(data["text"]) > 0


@pytest.mark.asyncio
async def test_route_delay_lists_routes_over_the_service_filters_days(reports_client, ch_client):
    """2026-05-23 is a Saturday: the 土日祝 list carries the route and names
    its filter, the 平日 list leaves it out, and with no filter it is listed
    over all its days."""
    client, agency_id, pool = reports_client
    await _seed_route(pool, agency_id, "R_WE", "土日祝", "2026-05-23", [300] * 25)
    await _seed_route(pool, agency_id, "R_WE", "平日", "2026-05-19", [60] * 25)
    _run_analyze(agency_id, ch_client)
    window = "from=2026-05-18&to=2026-05-24"

    weekend = await client.get(f"/api/{agency_id}/reports/route_delay?{window}&service=土日祝")
    weekday = await client.get(f"/api/{agency_id}/reports/route_delay?{window}&service=平日")
    every_day = await client.get(f"/api/{agency_id}/reports/route_delay?{window}")

    assert weekend.status_code == 200, weekend.text
    assert _route_delay_row(weekend.json(), "R_WE") == [["土日祝", 5.0, 25]]
    assert _route_delay_row(weekday.json(), "R_WE") == [["平日", 1.0, 25]]
    assert _route_delay_row(every_day.json(), "R_WE") == [[None, 3.0, 50]]


@pytest.mark.asyncio
async def test_route_delay_honours_the_weekday_filter_inside_the_service_filter(reports_client, ch_client):
    """The calendar weekday filter narrows the days further: Sunday leaves the
    Saturday out of the 土日祝 list."""
    client, agency_id, pool = reports_client
    await _seed_route(pool, agency_id, "R_WE", "土日祝", "2026-05-23", [300] * 25)
    await _seed_route(pool, agency_id, "R_WE", "土日祝", "2026-05-24", [120] * 25)
    _run_analyze(agency_id, ch_client)

    resp = await client.get(
        f"/api/{agency_id}/reports/route_delay?from=2026-05-18&to=2026-05-24&service=土日祝&dow=sun"
    )

    assert _route_delay_row(resp.json(), "R_WE") == [["土日祝", 2.0, 25]]


@pytest.mark.asyncio
async def test_reports_compare_ranking_reads_agg(reports_client, ch_client):
    """compare_ranking reads agg_daily_trend: weekday (Tue 05-19) vs weekend
    (Sat 05-23) per-route avg + delta."""

    client, agency_id, pool = reports_client
    await _seed_route(pool, agency_id, "R_CMP", "平日", "2026-05-19", [120] * 15)  # 2.0 min weekday
    await _seed_route(pool, agency_id, "R_CMP", "土日祝", "2026-05-23", [360] * 15)  # 6.0 min weekend
    _run_analyze(agency_id, ch_client)
    resp = await client.get(f"/api/{agency_id}/reports/compare_ranking?from=2026-05-18&to=2026-05-24")
    assert resp.status_code == 200
    rows = resp.json()["rows"]
    r = next(x for x in rows if x[0] == "R_CMP")
    assert float(r[1]) == 2.0  # heijitsu (weekday)
    assert float(r[2]) == 6.0  # kyujitsu (weekend)
    assert float(r[3]) == 4.0  # abs delta
    assert (r[5], r[6]) == (15, 15)  # samples behind each side
    assert resp.json()["compare_summary"] == {
        "weekday_avg_min": 2.0,
        "weekend_avg_min": 6.0,
        "weekday_samples": 15,
        "weekend_samples": 15,
        "weekday_days": 1,
        "weekend_days": 1,
        "routes": 1,
        "weekday_later": 0,
        "weekend_later": 1,
        "even": 0,
    }

    resp = await client.get(f"/api/{agency_id}/reports/compare_ranking?from=2026-05-18&to=2026-05-24&format=csv")
    assert resp.status_code == 200
    _, header, data_rows = read_report_csv(resp.text)
    assert header == ["系統コード", "平日(分)", "土日祝(分)", "差(絶対値)", "差(符号付き)"]
    assert all(len(row) == len(header) for row in data_rows)


@pytest.mark.asyncio
async def test_ranking_ties_break_by_route_code(reports_client, ch_client):
    """Two routes tied on avg_min (agg fast path) must sort by route_code,
    ascending — regardless of `sort_order`. Without this, ties fall back to
    whatever order Postgres's GROUP BY happens to return them in, which is
    not guaranteed to be stable run to run.
    """
    client, agency_id, pool = reports_client
    day = "2026-05-06"
    await _seed_route(pool, agency_id, "RTIE_B", "平日", day, [300] * 25)  # avg=5.0
    await _seed_route(pool, agency_id, "RTIE_A", "平日", day, [300] * 25)  # avg=5.0, tied
    _run_analyze(agency_id, ch_client)
    rows = await compute_ranking_rows(client, agency_id, day)
    codes = [r[0] for r in rows if r[0] in ("RTIE_A", "RTIE_B")]
    assert codes == ["RTIE_A", "RTIE_B"]


@pytest.mark.asyncio
async def test_reports_ranking_live_ties_break_by_route_code(reports_client, ch_client, ch_async_client):
    """Same tie-break, live path (time_band filter -> ClickHouse `_ranking_live`)."""
    from api.main import app

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-05-13"
    await _seed_route_at(pool, agency_id, "RLTIE_B", "平日", day, "08:00", [300] * 25)
    await _seed_route_at(pool, agency_id, "RLTIE_A", "平日", day, "08:00", [300] * 25)
    from tests.conftest import mirror_updates_to_ch

    mirror_updates_to_ch(ch_client, agency_id)
    resp = await client.get(f"/api/{agency_id}/reports/ranking?from={day}&to={day}&include_sparse=1&time_band=morning")
    assert resp.status_code == 200
    rows = resp.json()["rows"]
    codes = [r[0] for r in rows if r[0] in ("RLTIE_A", "RLTIE_B")]
    assert codes == ["RLTIE_A", "RLTIE_B"]


@pytest.mark.asyncio
async def test_on_time_ties_break_by_route_code(reports_client, ch_client):
    """Two routes tied on on_time_pct (agg fast path) must sort by
    route_code, ascending, for a reproducible top-N cut."""
    client, agency_id, pool = reports_client
    day = "2026-05-07"
    await _seed_route(pool, agency_id, "OTIE_B", "平日", day, [30] * 25)
    await _seed_route(pool, agency_id, "OTIE_A", "平日", day, [30] * 25)
    _run_analyze(agency_id, ch_client)
    resp = await client.get(f"/api/{agency_id}/reports/on_time?from={day}&to={day}")
    rows = resp.json()["rows"]
    codes = [r[0] for r in rows if r[0] in ("OTIE_A", "OTIE_B")]
    assert codes == ["OTIE_A", "OTIE_B"]


@pytest.mark.asyncio
async def test_worst_5min_ties_break_by_route_code(reports_client, ch_client):
    """Two routes tied on late5_count (agg fast path) must sort by
    route_code, ascending, for a reproducible top-N cut."""
    client, agency_id, pool = reports_client
    day = "2026-05-08"
    await _seed_route(pool, agency_id, "WTIE_B", "平日", day, [600] * 25)
    await _seed_route(pool, agency_id, "WTIE_A", "平日", day, [600] * 25)
    _run_analyze(agency_id, ch_client)
    resp = await client.get(f"/api/{agency_id}/reports/worst_5min?from={day}&to={day}")
    rows = resp.json()["rows"]
    codes = [r[0] for r in rows if r[0] in ("WTIE_A", "WTIE_B")]
    assert codes == ["WTIE_A", "WTIE_B"]


@pytest.mark.asyncio
async def test_route_delay_ties_break_by_route_code(reports_client, ch_client):
    """Two routes tied on avg_min (agg fast path) must sort by route_code,
    ascending, for a reproducible top-N cut."""
    client, agency_id, pool = reports_client
    await _seed_route(pool, agency_id, "DTIE_B", "土日祝", "2026-05-23", [300] * 25)
    await _seed_route(pool, agency_id, "DTIE_A", "土日祝", "2026-05-23", [300] * 25)
    _run_analyze(agency_id, ch_client)
    resp = await client.get(f"/api/{agency_id}/reports/route_delay?from=2026-05-18&to=2026-05-24&service=土日祝")
    rows = resp.json()["rows"]
    codes = [r[0] for r in rows if r[0] in ("DTIE_A", "DTIE_B")]
    assert codes == ["DTIE_A", "DTIE_B"]


@pytest.mark.asyncio
async def test_compare_ranking_ties_break_by_route_code(reports_client, ch_client):
    """Two routes tied on abs_delta (agg fast path) must sort by route_code,
    ascending, for a reproducible top-N cut."""
    client, agency_id, pool = reports_client
    await _seed_route(pool, agency_id, "CTIE_B", "平日", "2026-05-19", [120] * 15)
    await _seed_route(pool, agency_id, "CTIE_B", "土日祝", "2026-05-23", [360] * 15)
    await _seed_route(pool, agency_id, "CTIE_A", "平日", "2026-05-19", [120] * 15)
    await _seed_route(pool, agency_id, "CTIE_A", "土日祝", "2026-05-23", [360] * 15)
    _run_analyze(agency_id, ch_client)
    resp = await client.get(f"/api/{agency_id}/reports/compare_ranking?from=2026-05-18&to=2026-05-24")
    rows = resp.json()["rows"]
    codes = [r[0] for r in rows if r[0] in ("CTIE_A", "CTIE_B")]
    assert codes == ["CTIE_A", "CTIE_B"]


@pytest.mark.asyncio
async def test_reports_trend_reads_agg(reports_client, ch_client):
    """trend reads agg_daily_trend (daily series) + agg_hour_daily (hourly cells)."""
    client, agency_id, pool = reports_client
    await _seed_route(pool, agency_id, "R_TR", "平日", "2026-05-19", [180] * 12)
    await _seed_route(pool, agency_id, "R_TR", "平日", "2026-05-20", [240] * 12)
    _run_analyze(agency_id, ch_client)
    resp = await client.get(f"/api/{agency_id}/reports/trend?from=2026-05-18&to=2026-05-24")
    assert resp.status_code == 200
    rows = resp.json()["rows"]
    days = rows[0]["days"]
    assert len(days) == 2  # two seeded days
    assert {d["date"] for d in days} == {"2026-05-19", "2026-05-20"}
    # hourly heatmap cells present (scheduled_time 10:00 → hour 10, ≥3 samples)
    hourly = rows[0]["hourly"]
    assert any(c["hour"] == 10 for c in hourly)
    # sum_delay_sec is the exact raw-seconds total behind that cell's
    # avg_min (agg_hour_daily's own column, populated by analyze()) — 12
    # observations at 180s each, on 2026-05-19.
    cell_19 = next(c for c in hourly if c["date"] == "2026-05-19" and c["hour"] == 10)
    assert cell_19["sum_delay_sec"] == 2160
    # dow_band: pooled from the same hourly cells, no routes/disclaimer keys
    dow_band = rows[0]["dow_band"]
    assert set(dow_band.keys()) == {"grid", "worst"}
    assert len(dow_band["grid"]) == 49
    # 2026-05-19 is a Tuesday (dow=2), hour 10 -> band "forenoon"
    tue_forenoon = next(c for c in dow_band["grid"] if c["dow"] == 2 and c["band"] == "forenoon")
    assert tue_forenoon["samples"] > 0


@pytest.mark.asyncio
async def test_a_timetable_reload_surfaces_as_a_timetable_version_annotation(reports_client, ch_client):
    """A static feed reload visible in `updates.static_version_id`
    surfaces as a `timetable_version` annotation on the trend chart, so a
    metric shift there isn't misread as a service-quality change.

    2026-05-01/02 are stamped 'v1', 2026-05-03 is stamped 'v2' -> the only
    boundary in range is 2026-05-03. Rows carry no delay content beyond what
    the static_version_id builder needs (that builder doesn't depend on
    agg_daily_trend's own >5-samples-per-group gate at all)."""
    from datetime import datetime, timezone

    import psycopg2

    from pipeline.clickhouse import insert_updates

    client, agency_id, _pool = reports_client
    day1 = datetime(2026, 5, 1, 2, 0, tzinfo=timezone.utc)  # 2026-05-01 11:00 JST
    day2 = datetime(2026, 5, 2, 2, 0, tzinfo=timezone.utc)
    day3 = datetime(2026, 5, 3, 2, 0, tzinfo=timezone.utc)

    def _row(trip_id, captured_at, version, file_name):
        return (
            file_name,
            captured_at,
            trip_id,
            "平日",
            "11:00:00",
            "R_REV",
            1,
            60,
            None,
            None,
            None,
            None,
            None,
            None,
            version,
        )

    rows = [
        _row("T1", day1, "v1", "r1.pb"),
        _row("T2", day2, "v1", "r2.pb"),
        _row("T3", day3, "v2", "r3.pb"),
    ]
    insert_updates(ch_client, agency_id, rows)

    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with conn.cursor() as cur:
            cur.execute("SET TIME ZONE 'Asia/Tokyo'")
        from pipeline.analyze import analyze

        analyze(agency_id, conn, ch_client)
        conn.commit()
    finally:
        conn.close()

    marks = await client.get(f"/api/{agency_id}/annotations?from=2026-05-01&to=2026-05-03")
    assert [(a["start_date"], a["title"]) for a in marks.json()["annotations"] if a["kind"] == "timetable_version"] == [
        ("2026-05-03", "v2")
    ]
    resp = await client.get(f"/api/{agency_id}/reports/trend?from=2026-05-01&to=2026-05-03")
    assert resp.status_code == 200
    assert "revision_boundaries" not in resp.json()["rows"][0]
    # The read the annotations take their versions from names the timetables in the definition.
    assert resp.json()["definition"]["timetable_versions"] == [
        {"agency_id": agency_id, "name": "v1", "fetched_on": None, "days": 2, "content_hash": None},
        {"agency_id": agency_id, "name": "v2", "fetched_on": None, "days": 1, "content_hash": None},
    ]
    # Every row came from an archive file, which analyze counted per day.
    assert resp.json()["definition"]["source_mix"] == [
        {"agency_id": agency_id, "archive_days": 3, "live_days": 0, "none_days": 0}
    ]


@pytest.mark.asyncio
async def test_route_delay_keeps_routes_that_matched_no_service(reports_client, ch_client):
    """Observations that matched no scheduled trip carry no raw service id;
    the service filter selects dates, so their route stays in the day type's
    list. A typed-dedup aggregate that drops whole routes fails here."""
    client, agency_id, pool = reports_client
    await _seed_route(pool, agency_id, "R_NULL", None, "2026-05-23", [300] * 25)
    _run_analyze(agency_id, ch_client)
    resp = await client.get(f"/api/{agency_id}/reports/route_delay?from=2026-05-18&to=2026-05-24&service=土日祝")
    assert resp.status_code == 200
    assert _route_delay_row(resp.json(), "R_NULL") == [["土日祝", 5.0, 25]]


def _route_delay_row(body, route_code):
    """``route_code``'s service slot, average and sample count in a route list."""
    return [[r[1], float(r[2]), r[5]] for r in body["rows"] if r[0] == route_code]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["agg", "live"])
async def test_route_delay_counts_a_weekday_public_holiday_as_a_weekend_day(
    reports_client, ch_client, ch_async_client, path
):
    """2026-05-06 is a Wednesday and a public holiday (振替休日). With no
    calendar loaded the agency's day types fall back to the weekday rule, which
    files it under 日祝: the 土日祝 list counts it, the 平日 list does not."""
    client, agency_id, pool = reports_client
    await _seed_route_at(pool, agency_id, "R_HOL", "平日", "2026-05-06", "08:00", [600] * 25)
    await _seed_route_at(pool, agency_id, "R_HOL", "平日", "2026-05-07", "08:00", [120] * 25)
    await _seed_route_at(pool, agency_id, "R_HOL", "土日祝", "2026-05-09", "08:00", [300] * 25)
    band = await _load_for_path(path, agency_id, ch_client, ch_async_client)
    window = f"from=2026-05-04&to=2026-05-10{band}"

    weekday = (await client.get(f"/api/{agency_id}/reports/route_delay?{window}&service=平日")).json()
    weekend = (await client.get(f"/api/{agency_id}/reports/route_delay?{window}&service=土日祝")).json()

    assert _route_delay_row(weekday, "R_HOL") == [["平日", 2.0, 25]]
    assert _route_delay_row(weekend, "R_HOL") == [["土日祝", 7.5, 50]]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["agg", "live"])
async def test_compare_ranking_splits_days_as_the_route_delay_service_filter_does(
    reports_client, ch_client, ch_async_client, path
):
    """The compare ranking's two sides are route_delay's 平日 and 土日祝 lists:
    the weekday holiday 2026-05-06 sits on its 土日祝 side, and each side's
    mean is the one the matching list gives."""
    client, agency_id, pool = reports_client
    await _seed_route_at(pool, agency_id, "R_HOL", "平日", "2026-05-06", "08:00", [600] * 25)
    await _seed_route_at(pool, agency_id, "R_HOL", "平日", "2026-05-07", "08:00", [120] * 25)
    await _seed_route_at(pool, agency_id, "R_HOL", "土日祝", "2026-05-09", "08:00", [300] * 25)
    band = await _load_for_path(path, agency_id, ch_client, ch_async_client)
    window = f"from=2026-05-04&to=2026-05-10{band}"

    compared = (await client.get(f"/api/{agency_id}/reports/compare_ranking?{window}")).json()
    weekday = (await client.get(f"/api/{agency_id}/reports/route_delay?{window}&service=平日")).json()
    weekend = (await client.get(f"/api/{agency_id}/reports/route_delay?{window}&service=土日祝")).json()

    row = next(r for r in compared["rows"] if r[0] == "R_HOL")
    assert [float(v) for v in row[1:5]] == [2.0, 7.5, 5.5, 5.5]
    [[_, weekday_avg, weekday_samples]] = _route_delay_row(weekday, "R_HOL")
    [[_, weekend_avg, weekend_samples]] = _route_delay_row(weekend, "R_HOL")
    assert (float(row[1]), row[5]) == (weekday_avg, weekday_samples)
    assert (float(row[2]), row[6]) == (weekend_avg, weekend_samples)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["agg", "live"])
async def test_compare_ranking_over_a_window_with_no_weekday_compares_nothing(
    reports_client, ch_client, ch_async_client, path
):
    """A window of one Saturday leaves the 平日 side no dates at all: the
    comparison answers with no rows rather than failing."""
    client, agency_id, pool = reports_client
    await _seed_route_at(pool, agency_id, "R_SAT", "土日祝", "2026-05-23", "08:00", [300] * 15)
    band = await _load_for_path(path, agency_id, ch_client, ch_async_client)

    resp = await client.get(f"/api/{agency_id}/reports/compare_ranking?from=2026-05-23&to=2026-05-23{band}")

    assert resp.status_code == 200, resp.text
    assert resp.json()["rows"] == []


@pytest.mark.asyncio
async def test_route_delay_follows_the_calendar_on_a_weekday_run_on_the_weekend_timetable(reports_client, ch_client):
    """A weekday the agency's calendar runs on its weekend timetable, the way a
    feed runs Obon, is a 土日祝 day although it is no public holiday; a
    Saturday it runs on the weekday timetable is a 平日 day."""
    client, agency_id, pool = reports_client
    for service_id, days in (("WD", (True,) * 5 + (False,) * 2), ("WE", (False,) * 5 + (True,) * 2)):
        await pool.execute(
            "INSERT INTO static_calendar (agency_id, service_id, monday, tuesday, wednesday, thursday, friday, "
            "saturday, sunday, start_date, end_date, trips) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, 10)",
            agency_id,
            service_id,
            *days,
            date(2026, 5, 1),
            date(2026, 5, 31),
        )
    # Thursday 05-14 runs the weekend timetable, Saturday 05-16 the weekday one.
    for service_id, day, exception_type in (
        ("WD", "20260514", 2),
        ("WE", "20260514", 1),
        ("WE", "20260516", 2),
        ("WD", "20260516", 1),
    ):
        await pool.execute(
            "INSERT INTO static_calendar_dates (agency_id, service_id, date, exception_type) VALUES ($1, $2, $3, $4)",
            agency_id,
            service_id,
            day,
            exception_type,
        )
    await _seed_route(pool, agency_id, "R_CAL", "平日", "2026-05-13", [120] * 25)
    await _seed_route(pool, agency_id, "R_CAL", "平日", "2026-05-14", [600] * 25)
    await _seed_route(pool, agency_id, "R_CAL", "土日祝", "2026-05-16", [300] * 25)
    _run_analyze(agency_id, ch_client)
    window = "from=2026-05-11&to=2026-05-17"

    weekday = (await client.get(f"/api/{agency_id}/reports/route_delay?{window}&service=平日")).json()
    weekend = (await client.get(f"/api/{agency_id}/reports/route_delay?{window}&service=土日祝")).json()

    assert _route_delay_row(weekday, "R_CAL") == [["平日", 3.5, 50]]
    assert _route_delay_row(weekend, "R_CAL") == [["土日祝", 10.0, 25]]


async def _seed_route_at(pool, agency_id, route_code, service_type, day, sched, delays):
    """Like `_seed_route` but with a caller-chosen `scheduled_time` (HH:MM),
    needed to land inside/outside a specific time_band.

    `sched` (with its ':' stripped) is folded into the trip_id/file_name so
    multiple calls for the same (route_code, day) — e.g. one in-band, one
    out-of-band — don't collide on the updates table's unique key.
    """
    from datetime import datetime, time

    hh, mm = (int(x) for x in sched.split(":"))
    tag = sched.replace(":", "")
    async with pool.acquire() as conn:
        for i, d in enumerate(delays):
            await conn.execute(
                "INSERT INTO updates "
                "(agency_id, trip_id, route_code, service_type, scheduled_time, "
                " stop_sequence, dep_delay, captured_at, file_name) "
                "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)",
                agency_id,
                f"{route_code}-{day}-tb-{tag}-trip-{i}",
                route_code,
                service_type,
                time(hh, mm),
                1,
                d,
                datetime.fromisoformat(f"{day}T10:{i // 60:02d}:{i % 60:02d}"),
                f"test/{route_code}/{day}/tb/{tag}/{i}.pb",
            )


@pytest.mark.asyncio
async def test_reports_ranking_falls_back_to_live_under_time_band(reports_client, ch_client, ch_async_client):
    """A time_band filter bypasses agg_route_daily_dist and reads
    live `updates` from ClickHouse via `_dedup_cte_ch` / `_ranking_live`.

    25 samples inside the 'morning' band (05:00-09:00) clear the ranking's
    HAVING count(*) > 20 gate; a same-route sample outside the band must be
    excluded from both the average and the sample count. Values are spread
    (240..360s, mean 300s) rather than identical: an all-tied partition
    makes PERCENT_RANK's min-rank tie handling give p50/p90 both None (see
    _ranking_live's docstring) — a real, correct edge case, just not the one
    this test is checking.
    """
    from api.main import app

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-05-10"
    await _seed_route_at(pool, agency_id, "R_TB", "平日", day, "08:00", list(range(240, 361, 5)))  # mean 5.0 min
    await _seed_route_at(pool, agency_id, "R_TB", "平日", day, "13:00", [6000])  # way outside the band
    from tests.conftest import mirror_updates_to_ch

    mirror_updates_to_ch(ch_client, agency_id)
    resp = await client.get(f"/api/{agency_id}/reports/ranking?from={day}&to={day}&include_sparse=1&time_band=morning")
    assert resp.status_code == 200
    rows = resp.json()["rows"]
    r = next(x for x in rows if x[0] == "R_TB")
    # (route, service, avg_min, p50_min, p90_min, samples)
    assert float(r[2]) == 5.0
    assert r[5] == 25
    assert 2.0 <= float(r[3]) < 8.0  # p50 within the 240-360s spread
    assert 2.0 <= float(r[4]) < 8.0  # p90 within the 240-360s spread


@pytest.mark.asyncio
async def test_reports_ranking_live_percentile_matches_percent_rank_tie_semantics(
    reports_client, ch_client, ch_async_client
):
    """`_ranking_live` (this endpoint's `time_band`-filtered ClickHouse
    fallback) intentionally reproduces the min-rank-tie `PERCENT_RANK()`
    formula, via `rank()`/`count()` window functions — NOT ClickHouse's
    `quantileExact`, which is a pure positional pick (`sorted[floor(q*n)]`).
    This is a known, accepted divergence from the Postgres aggregate path
    (`agg_route_stats`/`agg_route_hour`), which uses `PERCENTILE_DISC` and
    would give a different answer on the same tied data — see
    `_ranking_live`'s own docstring.

    95 rows at 0s + 5 at 600s (n=100): the min-rank tie handling this
    function reproduces gives every 0s row rank=1 (pct=0) and every 600s row
    rank=96 (pct=95/99≈0.960). That's the only group clearing >=0.5 AND
    >=0.9, so both p50 and p90 must read 10.0 (600s/60). quantileExact(0.5)/
    (0.9) would instead pick position floor(0.5*100)=50 and
    floor(0.9*100)=90 — both still inside the 95-row 0s run — giving 0.0 for
    both. (`PERCENTILE_DISC`, the Postgres aggregate path, would also
    give 0.0 here — the same divergence from this function's 10.0.)
    """
    from api.main import app

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-05-12"
    await _seed_route_at(pool, agency_id, "R_TIE_PR", "平日", day, "08:00", [0] * 95 + [600] * 5)
    from tests.conftest import mirror_updates_to_ch

    mirror_updates_to_ch(ch_client, agency_id)
    resp = await client.get(f"/api/{agency_id}/reports/ranking?from={day}&to={day}&include_sparse=1&time_band=morning")
    assert resp.status_code == 200
    rows = resp.json()["rows"]
    r = next(x for x in rows if x[0] == "R_TIE_PR")
    assert r[5] == 100
    assert float(r[3]) == 10.0  # p50 — quantileExact would have given 0.0
    assert float(r[4]) == 10.0  # p90 — quantileExact would have given 0.0


@pytest.mark.asyncio
async def test_reports_ranking_half_up_rounding_matches_agg_and_live(reports_client, ch_client, ch_async_client):
    """ClickHouse's round() is round-half-to-even; Postgres' numeric ROUND()
    (and this codebase's Decimal(ROUND_HALF_UP) helpers) round half away from
    zero, and the rankings must follow the latter. 12 rows at 127s + 12 rows at 128s average to exactly
    127.5s = 2.125min — an exact .5 boundary at the 3rd decimal. Half-up
    rounds to 2.13; ClickHouse's native round() would give 2.12. Both
    the ClickHouse live fallback (time_band=morning, _ranking_live) and the
    agg fast path (time_band=all, after analyze(), agg_route_daily_dist) must
    agree on 2.13 for the same underlying data.
    """
    from api.main import app

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-05-10"
    await _seed_route_at(pool, agency_id, "R_HALF", "平日", day, "08:00", [127] * 12 + [128] * 12)

    from tests.conftest import mirror_updates_to_ch

    mirror_updates_to_ch(ch_client, agency_id)

    # Live path: time_band forces the ClickHouse fallback.
    resp = await client.get(f"/api/{agency_id}/reports/ranking?from={day}&to={day}&include_sparse=1&time_band=morning")
    assert resp.status_code == 200
    rows = resp.json()["rows"]
    r_live = next(x for x in rows if x[0] == "R_HALF")
    assert float(r_live[2]) == 2.13

    # Fast path: analyze() builds agg_route_daily_dist from the same rows.
    _run_analyze(agency_id, ch_client)
    resp = await client.get(f"/api/{agency_id}/reports/ranking?from={day}&to={day}&include_sparse=1")
    assert resp.status_code == 200
    rows = resp.json()["rows"]
    r_agg = next(x for x in rows if x[0] == "R_HALF")
    assert float(r_agg[2]) == 2.13


# Raw GTFS service ids as a feed spells them; None is an observation that
# matched no scheduled trip. A ranking row is a route whichever of these its
# observations carry.
_RAW_SERVICE_IDS = ("11_平日(共通)", "1_土曜(共通)", None)
# Three morning slices, each above every per-row floor on its own.
_ROUTE_SLICES = (
    ("06:00", [30] * 25),
    ("07:00", [400] * 25),
    ("08:00", list(range(100, 350, 10))),
)


async def _seed_split_and_whole(pool, agency_id, day):
    """R_SPLIT carries each slice under a different raw service id; R_WHOLE
    carries the same observations under one, so its row is the computation
    over all of R_SPLIT's observations."""
    for (sched, delays), service_id in zip(_ROUTE_SLICES, _RAW_SERVICE_IDS, strict=True):
        await _seed_route_at(pool, agency_id, "R_SPLIT", service_id, day, sched, delays)
        await _seed_route_at(pool, agency_id, "R_WHOLE", _RAW_SERVICE_IDS[0], day, sched, delays)


async def _load_for_path(path, agency_id, ch_client, ch_async_client):
    """Build the aggregates (agg path) or point the API at ClickHouse and
    return the time_band that forces the live scan (live path)."""
    from api.main import app
    from tests.conftest import mirror_updates_to_ch

    app.state.ch_client = ch_async_client
    if path == "agg":
        _run_analyze(agency_id, ch_client)
        return ""
    mirror_updates_to_ch(ch_client, agency_id)
    return "&time_band=morning"


def _ranking_query(report, day, band, extra=""):
    sparse = "&include_sparse=1" if report in ("ranking", "ranking_best") else ""
    return f"{report}?from={day}&to={day}{sparse}{band}{extra}"


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["agg", "live"])
@pytest.mark.parametrize("report", ["ranking", "on_time", "worst_5min", "route_delay"])
async def test_a_route_split_across_raw_service_ids_ranks_as_one_row(
    reports_client, ch_client, ch_async_client, report, path
):
    client, agency_id, pool = reports_client
    day = "2026-05-14"
    await _seed_split_and_whole(pool, agency_id, day)
    band = await _load_for_path(path, agency_id, ch_client, ch_async_client)

    resp = await client.get(f"/api/{agency_id}/reports/{_ranking_query(report, day, band)}")
    assert resp.status_code == 200
    rows = resp.json()["rows"]
    split = [r for r in rows if r[0] == "R_SPLIT"]
    whole = next(r for r in rows if r[0] == "R_WHOLE")
    assert len(split) == 1, split
    # Index 1 names the active service filter, and there is none here.
    assert split[0][1] is None and whole[1] is None
    assert split[0][2:] == whole[2:]
    assert "11_平日(共通)" not in resp.text and "1_土曜(共通)" not in resp.text


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["agg", "live"])
async def test_a_split_route_ranks_on_all_its_observations(reports_client, ch_client, ch_async_client, path):
    client, agency_id, pool = reports_client
    day = "2026-05-14"
    await _seed_split_and_whole(pool, agency_id, day)
    band = await _load_for_path(path, agency_id, ch_client, ch_async_client)
    all_delays = [d for _sched, delays in _ROUTE_SLICES for d in delays]

    ranking = (await client.get(f"/api/{agency_id}/reports/{_ranking_query('ranking', day, band)}")).json()
    r = next(x for x in ranking["rows"] if x[0] == "R_SPLIT")
    assert r[5] == len(all_delays)
    assert float(r[2]) == round(sum(all_delays) / len(all_delays) / 60, 2)

    on_time = (await client.get(f"/api/{agency_id}/reports/{_ranking_query('on_time', day, band)}")).json()
    r = next(x for x in on_time["rows"] if x[0] == "R_SPLIT")
    early, late = on_time_window()
    assert float(r[2]) == round(100 * sum(-early <= d <= late for d in all_delays) / len(all_delays), 1)
    assert r[4] == len(all_delays)

    worst = (await client.get(f"/api/{agency_id}/reports/{_ranking_query('worst_5min', day, band)}")).json()
    r = next(x for x in worst["rows"] if x[0] == "R_SPLIT")
    assert r[2] == sum(d > 300 for d in all_delays)
    assert r[4] == len(all_delays)


# Per report: seeds (route, raw service id, scheduled time, delays) where one
# route's fragment would lead a per-fragment ranking, and the route that
# leads once each route's observations are pooled.
_LIMIT_CASES = {
    "ranking": (
        [
            ("R_FRAG", "1_土曜(共通)", "06:00", [900] * 25),
            ("R_FRAG", None, "07:00", [0] * 200),
            ("R_STEADY", "11_平日(共通)", "08:00", [300] * 30),
        ],
        "R_STEADY",
    ),
    # Lowest rate first: R_FRAG's 0% fragment would lead, its 80% whole does not.
    "on_time": (
        [
            ("R_FRAG", "1_土曜(共通)", "06:00", [600] * 25),
            ("R_FRAG", None, "07:00", [0] * 100),
            ("R_STEADY", "11_平日(共通)", "08:00", [0] * 10 + [600] * 15),
        ],
        "R_STEADY",
    ),
    "worst_5min": (
        [
            ("R_FRAG", "1_土曜(共通)", "06:00", [600] * 15 + [0] * 10),
            ("R_FRAG", None, "07:00", [600] * 15 + [0] * 10),
            ("R_STEADY", "11_平日(共通)", "08:00", [600] * 20 + [0] * 5),
        ],
        "R_FRAG",
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["agg", "live"])
@pytest.mark.parametrize("report", sorted(_LIMIT_CASES))
async def test_ranking_limit_cuts_routes_not_fragments(reports_client, ch_client, ch_async_client, report, path):
    client, agency_id, pool = reports_client
    day = "2026-05-14"
    seeds, leader = _LIMIT_CASES[report]
    for route_code, service_id, sched, delays in seeds:
        await _seed_route_at(pool, agency_id, route_code, service_id, day, sched, delays)
    band = await _load_for_path(path, agency_id, ch_client, ch_async_client)

    resp = await client.get(f"/api/{agency_id}/reports/{_ranking_query(report, day, band, '&limit=1')}")
    assert resp.status_code == 200
    assert [r[0] for r in resp.json()["rows"]] == [leader]


@pytest.mark.asyncio
@pytest.mark.parametrize(("service", "label"), [("平日", "平日"), (None, "")])
async def test_ranking_csv_service_column_holds_the_active_filter(reports_client, ch_client, service, label):
    """The CSV keeps its 種別 column; it names the service filter the rows
    were computed under (blank without one), never a raw service id."""

    client, agency_id, pool = reports_client
    day = "2026-05-14"
    await _seed_split_and_whole(pool, agency_id, day)
    _run_analyze(agency_id, ch_client)
    service_q = f"&service={service}" if service else ""

    json_rows = (await client.get(f"/api/{agency_id}/reports/{_ranking_query('ranking', day, '', service_q)}")).json()
    assert {r[1] for r in json_rows["rows"]} == {service}

    resp = await client.get(f"/api/{agency_id}/reports/{_ranking_query('ranking', day, '', service_q + '&format=csv')}")
    assert resp.status_code == 200
    _, header, data_rows = read_report_csv(resp.text)
    assert header == ["系統コード", "種別", "平均遅延(分)", "中央値(分)", "p90(分)", "観測数"]
    assert sorted(r[0] for r in data_rows) == ["R_SPLIT", "R_WHOLE"]
    assert {r[1] for r in data_rows} == {label}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("report", "locale", "header"),
    [
        ("ranking", "ja", "【平日の遅延ランキング上位2系統】"),
        ("ranking", "en", "[Weekday: Delay ranking — top 2 routes]"),
        ("ranking_best", "ja", "【平日の平均遅延の少ない順 上位2系統】"),
        ("ranking_best", "en", "[Weekday: Lowest average delay — top 2 routes]"),
        ("on_time", "ja", "【平日の定時率の低い順】"),
        ("on_time", "en", "[Weekday: On-time rate, lowest first]"),
        ("worst_5min", "ja", "【平日の5分超遅延ランキング】"),
        ("route_delay", "ja", "【平日の遅延ランキング上位2系統】"),
    ],
)
async def test_ranking_text_header_names_the_service_filter_and_row_count(
    reports_client, ch_client, report, locale, header
):
    client, agency_id, pool = reports_client
    day = "2026-05-14"
    await _seed_split_and_whole(pool, agency_id, day)
    _run_analyze(agency_id, ch_client)

    resp = await client.get(
        f"/api/{agency_id}/reports/{_ranking_query(report, day, '', '&service=平日')}",
        headers={"Accept-Language": locale},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["rows"]) == 2
    assert data["text"].split("\n")[0] == header


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["agg", "live"])
async def test_trend_names_a_split_route_once_on_all_its_observations(reports_client, ch_client, ch_async_client, path):
    """Each slice alone is too thin to name a worst route; pooled, the route
    is the day's worst, and it is named once."""
    client, agency_id, pool = reports_client
    day = "2026-05-14"
    for (sched, _delays), service_id in zip(_ROUTE_SLICES, _RAW_SERVICE_IDS, strict=True):
        await _seed_route_at(pool, agency_id, "R_SPLIT", service_id, day, sched, [600] * 4)
    await _seed_route_at(pool, agency_id, "R_OTHER", _RAW_SERVICE_IDS[0], day, "06:00", [300] * 10)
    band = await _load_for_path(path, agency_id, ch_client, ch_async_client)

    resp = await client.get(f"/api/{agency_id}/reports/trend?from={day}&to={day}{band}")
    assert resp.status_code == 200
    (bucket,) = resp.json()["rows"][0]["days"]
    assert bucket["top_offenders"] == [
        {"route_code": "R_SPLIT", "avg_min": 10.0, "samples": 12},
        {"route_code": "R_OTHER", "avg_min": 5.0, "samples": 10},
    ]


@pytest.mark.asyncio
async def test_reports_trend_falls_back_to_live_under_time_band(reports_client, ch_client, ch_async_client):
    """Trend's daily series (compute_trend_series) and hourly
    heatmap (compute_hourly_heatmap) both fall back to the ClickHouse live
    scan under a non-default time_band; only the in-band sample counts."""
    from api.main import app

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-05-11"
    # 6 samples: enough to clear compute_hourly_heatmap's HAVING >= 3 and to be
    # named a top offender by compute_trend_series.
    await _seed_route_at(pool, agency_id, "R_TR2", "平日", day, "06:00", [180] * 6)  # 3.0 min, morning
    await _seed_route_at(pool, agency_id, "R_TR2", "平日", day, "20:00", [6000])  # evening — excluded
    from tests.conftest import mirror_updates_to_ch

    mirror_updates_to_ch(ch_client, agency_id)
    resp = await client.get(f"/api/{agency_id}/reports/trend?from={day}&to={day}&time_band=morning")
    assert resp.status_code == 200
    rows = resp.json()["rows"]
    days = rows[0]["days"]
    assert len(days) == 1
    assert days[0]["date"] == day
    assert days[0]["samples"] == 6
    assert days[0]["avg_min"] == pytest.approx(3.0, abs=0.05)
    hourly = rows[0]["hourly"]
    assert any(c["hour"] == 6 and c["samples"] == 6 for c in hourly)
    assert not any(c["hour"] == 20 for c in hourly)  # outside the morning band
    # The ClickHouse live-fallback branch also reports the exact raw-seconds
    # total (6 observations at 180s each) alongside the rounded avg_min.
    cell_6 = next(c for c in hourly if c["hour"] == 6)
    assert cell_6["sum_delay_sec"] == 1080


@pytest.mark.asyncio
async def test_reports_trend_live_bucket_totals_include_thin_groups_but_offenders_do_not(
    reports_client, ch_client, ch_async_client
):
    """Under a time_band the trend reads ClickHouse, and a route
    with 5 or fewer samples still counts toward its day's average and sample
    total; only the top-offenders attribution ignores it. Mirrors the
    agg_daily_trend path's test of the same name."""
    from api.main import app
    from tests.conftest import mirror_updates_to_ch

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-05-18"
    # 10 samples at 5 min, and a thin group of 3 samples at 10 min.
    await _seed_route_at(pool, agency_id, "R_THICK", "平日", day, "06:00", [300] * 10)
    await _seed_route_at(pool, agency_id, "R_THIN", "平日", day, "06:00", [600] * 3)
    mirror_updates_to_ch(ch_client, agency_id)

    resp = await client.get(f"/api/{agency_id}/reports/trend?from={day}&to={day}&time_band=morning")
    assert resp.status_code == 200
    (bucket,) = resp.json()["rows"][0]["days"]
    assert bucket["samples"] == 13
    assert bucket["avg_min"] == 6.15  # (10*5 + 3*10) / 13, not the thick group's 5.0
    assert [o["route_code"] for o in bucket["top_offenders"]] == ["R_THICK"]


@pytest.mark.asyncio
async def test_reports_compare_ranking_falls_back_to_live_under_time_band(reports_client, ch_client, ch_async_client):
    """A time_band filter bypasses agg_daily_trend and reads live
    `updates` from ClickHouse via `_compare_sides_ch`.

    Hand-computable case: route R1 gets 15 weekday (Tue 2026-05-19)
    observations at 120s (2.00 min) and 15 weekend (Sat 2026-05-23)
    observations at 300s (5.00 min), both inside the 'noon' band
    (12:00-14:00) — expected (heijitsu, kyujitsu, abs_delta, signed_delta) =
    (2.00, 5.00, 3.00, 3.00).

    Two things must NOT leak into that average:
    - An extra R1 weekday observation scheduled at 08:00 (outside 'noon')
      with a wildly different delay (99999s) — if the time_band filter
      weren't applied, this would blow the weekday average far past 2.00.
    - A second route (R_THIN) with only 5 weekday/5 weekend in-band
      observations — below the ``> 10`` minimum-sample-count gate
      (`_compare_sides_ch`'s HAVING) — must not appear
      in the results at all.
    """
    from api.main import app

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client

    # R1: 15+15 in-band observations with known, distinct averages.
    await _seed_route_at(pool, agency_id, "R1", "平日", "2026-05-19", "12:30", [120] * 15)
    await _seed_route_at(pool, agency_id, "R1", "土日祝", "2026-05-23", "12:30", [300] * 15)
    # Out-of-band R1 weekday observation — must be excluded from the average.
    await _seed_route_at(pool, agency_id, "R1", "平日", "2026-05-19", "08:00", [99999])
    # R_THIN: only 5 in-band observations per side — below the minimum sample
    # count, must not appear in the output at all.
    await _seed_route_at(pool, agency_id, "R_THIN", "平日", "2026-05-19", "12:30", [999] * 5)
    await _seed_route_at(pool, agency_id, "R_THIN", "土日祝", "2026-05-23", "12:30", [999] * 5)

    from tests.conftest import mirror_updates_to_ch

    mirror_updates_to_ch(ch_client, agency_id)

    resp = await client.get(f"/api/{agency_id}/reports/compare_ranking?from=2026-05-18&to=2026-05-24&time_band=noon")
    assert resp.status_code == 200
    rows = resp.json()["rows"]

    codes = {r[0] for r in rows}
    assert "R_THIN" not in codes, "route below the minimum-sample-count gate leaked into the results"

    r = next(x for x in rows if x[0] == "R1")
    # (route_code, heijitsu_min, kyujitsu_min, abs_delta, signed_delta)
    assert float(r[1]) == 2.0  # heijitsu (weekday) — the out-of-band 99999s observation must not skew this
    assert float(r[2]) == 5.0  # kyujitsu (weekend)
    assert float(r[3]) == 3.0  # abs delta
    assert float(r[4]) == 3.0  # signed delta (kyujitsu - heijitsu, both positive here)
    summary = resp.json()["compare_summary"]
    assert (summary["routes"], summary["weekday_avg_min"], summary["weekend_avg_min"]) == (1, 2.0, 5.0)
    assert (summary["weekday_samples"], summary["weekend_samples"], summary["weekend_later"]) == (15, 15, 1)


@pytest.mark.asyncio
async def test_reports_unknown_agency_returns_404(reports_client):
    client, _, _ = reports_client
    resp = await client.get("/api/99999/reports")
    assert resp.status_code == 404


# ch=None on a live-fallback path must raise a clear RuntimeError, not a bare
# AttributeError from `ch.query(...)`. Every compute_* function in
# pipeline/reports/rankings.py accepts ch=None (for fast-path-only callers);
# these guard the live branch instead of letting it fail deep inside
# clickhouse_connect. No agg/ClickHouse seeding needed — the guard fires
# before any query is issued.


@pytest.mark.asyncio
async def test_compute_ranking_live_path_without_ch_raises(aconn, aagency_id):
    from datetime import date

    from api.range import RangeCtx
    from pipeline.reports.rankings import compute_ranking

    ctx = RangeCtx(from_date=date(2026, 5, 18), to_date=date(2026, 5, 24), time_band="morning")
    with pytest.raises(RuntimeError, match="ClickHouse client"):
        await compute_ranking(aagency_id, ctx, aconn, ch=None)


@pytest.mark.asyncio
async def test_compute_on_time_live_path_without_ch_raises(aconn, aagency_id):
    from datetime import date

    from api.range import RangeCtx
    from pipeline.reports.rankings import compute_on_time

    ctx = RangeCtx(from_date=date(2026, 5, 18), to_date=date(2026, 5, 24), time_band="morning")
    with pytest.raises(RuntimeError, match="ClickHouse client"):
        await compute_on_time(aagency_id, ctx, aconn, ch=None)


@pytest.mark.asyncio
async def test_compute_worst_5min_live_path_without_ch_raises(aconn, aagency_id):
    from datetime import date

    from api.range import RangeCtx
    from pipeline.reports.rankings import compute_worst_5min

    ctx = RangeCtx(from_date=date(2026, 5, 18), to_date=date(2026, 5, 24), time_band="morning")
    with pytest.raises(RuntimeError, match="ClickHouse client"):
        await compute_worst_5min(aagency_id, ctx, aconn, ch=None)


@pytest.mark.asyncio
async def test_compute_compare_ranking_live_path_without_ch_raises(aconn, aagency_id):
    """Also covers compute_compare_ranking's signature: like its five
    sibling rankings it defaults ``ch`` to None, so this call is valid
    without a ch at all."""
    from datetime import date

    from api.range import RangeCtx
    from pipeline.reports.rankings import compute_compare_ranking

    ctx = RangeCtx(from_date=date(2026, 5, 18), to_date=date(2026, 5, 24), time_band="morning")
    with pytest.raises(RuntimeError, match="ClickHouse client"):
        await compute_compare_ranking(aagency_id, ctx, aconn)


@pytest.mark.asyncio
async def test_compute_hourly_heatmap_live_path_without_ch_raises(aconn, aagency_id):
    from datetime import date

    from api.range import RangeCtx
    from pipeline.reports.rankings import compute_hourly_heatmap

    ctx = RangeCtx(from_date=date(2026, 5, 18), to_date=date(2026, 5, 24), time_band="morning")
    with pytest.raises(RuntimeError, match="ClickHouse client"):
        await compute_hourly_heatmap(aagency_id, ctx, aconn, ch=None)


@pytest.mark.asyncio
async def test_compute_trend_series_live_path_without_ch_raises(aconn, aagency_id):
    from datetime import date

    from api.range import RangeCtx
    from pipeline.reports.rankings import compute_trend_series

    ctx = RangeCtx(from_date=date(2026, 5, 18), to_date=date(2026, 5, 24), time_band="morning")
    with pytest.raises(RuntimeError, match="ClickHouse client"):
        await compute_trend_series(aagency_id, ctx, aconn, ch=None)


@pytest.mark.asyncio
async def test_compute_trend_series_top_offenders_tie_break_is_deterministic(aconn, aagency_id):
    """Two routes tied on avg_min within the same bucket (agg_daily_trend
    fast path) must rank in top_offenders by route_code, ascending —
    `per_day` comes from a GROUP BY with no ordering guarantee.
    """
    from datetime import date

    from api.range import RangeCtx
    from pipeline.reports.rankings import compute_trend_series

    day = date(2026, 5, 18)
    for route_code in ("R_TR_Z", "R_TR_A"):
        await aconn.execute(
            "INSERT INTO agg_daily_trend "
            "(agency_id, date, route_code, service_type, avg_min, samples, sum_delay_sec) "
            "VALUES ($1, $2, $3, $4, $5, $6, $7) "
            "ON CONFLICT (agency_id, date, route_code, service_type) DO UPDATE "
            "SET avg_min = EXCLUDED.avg_min, samples = EXCLUDED.samples, sum_delay_sec = EXCLUDED.sum_delay_sec",
            aagency_id,
            day,
            route_code,
            "平日",
            5.0,
            10,
            round(5.0 * 60 * 10),
        )

    ctx = RangeCtx(from_date=day, to_date=day)
    out = await compute_trend_series(aagency_id, ctx, aconn, top_offenders=2)
    offenders = out["days"][0]["top_offenders"]
    codes = [o["route_code"] for o in offenders if o["route_code"].startswith("R_TR_")]
    assert codes == ["R_TR_A", "R_TR_Z"]


@pytest.mark.asyncio
async def test_compute_trend_series_bucket_totals_include_thin_groups_but_offenders_do_not(aconn, aagency_id):
    """A route with 5 or fewer samples still counts toward its
    day's average and sample total (the same pooling Overview applies to
    agg_daily_trend); only the top-offenders attribution ignores it, because a
    handful of trips is too noisy to name a worst route."""
    from datetime import date

    from api.range import RangeCtx
    from pipeline.reports.rankings import compute_trend_series

    day = date(2026, 5, 18)
    # 10 samples at 5 min, and a thin group of 3 samples at 10 min.
    for route_code, avg_min, samples in (("R_THICK", 5.0, 10), ("R_THIN", 10.0, 3)):
        await aconn.execute(
            "INSERT INTO agg_daily_trend "
            "(agency_id, date, route_code, service_type, avg_min, samples, sum_delay_sec) "
            "VALUES ($1, $2, $3, '平日', $4, $5, $6)",
            aagency_id,
            day,
            route_code,
            avg_min,
            samples,
            round(avg_min * 60 * samples),
        )

    ctx = RangeCtx(from_date=day, to_date=day)
    out = await compute_trend_series(aagency_id, ctx, aconn)
    (bucket,) = out["days"]
    assert bucket["samples"] == 13
    assert bucket["avg_min"] == 6.15  # (10*5 + 3*10) / 13, not the thick group's 5.0
    assert [o["route_code"] for o in bucket["top_offenders"]] == ["R_THICK"]


@pytest.mark.asyncio
async def test_compute_trend_series_week_bucket_pools_exact_sum_not_rounded_avg_min(aconn, aagency_id):
    """A 'week' bucket pools MULTIPLE agg_daily_trend rows (one per day) for
    the same route/service. This must divide the exact raw-seconds sums once
    at the end, not re-weight each day's own already-rounded avg_min.

    Two days in the same ISO week for the same route/service: day 1 (3
    samples, raw-seconds sum 124 -> analyze() rounds that day's own avg_min
    to 0.69 min) and day 2 (7 samples, raw-seconds sum 700 -> rounds to 1.67
    min). Pooling the exact sums gives (124+700)/10/60 = 1.37333... ->
    rounds to 1.37; re-weighting the rounded 0.69/1.67 instead gives
    (0.69*3 + 1.67*7)/10 = 1.376 -> rounds to 1.38, a
    measurably different (and wrong) answer that exists purely from the
    intermediate rounding.
    """
    from datetime import date

    from api.range import RangeCtx
    from pipeline.reports.rankings import compute_trend_series

    # 2026-05-18 (Mon) and 2026-05-19 (Tue) fall in the same ISO week.
    for day, avg_min, samples, sum_delay_sec in (
        (date(2026, 5, 18), 0.69, 3, 124),
        (date(2026, 5, 19), 1.67, 7, 700),
    ):
        await aconn.execute(
            "INSERT INTO agg_daily_trend "
            "(agency_id, date, route_code, service_type, avg_min, samples, sum_delay_sec) "
            "VALUES ($1, $2, 'R_WK', '平日', $3, $4, $5)",
            aagency_id,
            day,
            avg_min,
            samples,
            sum_delay_sec,
        )

    ctx = RangeCtx(from_date=date(2026, 5, 18), to_date=date(2026, 5, 19))
    out = await compute_trend_series(aagency_id, ctx, aconn, granularity="week")
    days = out["days"]
    assert len(days) == 1
    assert days[0]["avg_min"] == 1.37  # NOT the buggy re-weighted 1.38
    offender = next(o for o in days[0]["top_offenders"] if o["route_code"] == "R_WK")
    assert offender["avg_min"] == 1.37


@pytest.mark.asyncio
async def test_compute_trend_series_avg_min_smoothed_is_trailing_pooled_mean(aconn, aagency_id):
    """`avg_min_smoothed` sits alongside the raw per-day `avg_min` — a
    trailing pooled mean over the last (up to 7) OBSERVED days, computed
    from each day's exact raw-seconds sum (not by re-weighting the
    already-rounded daily avg_min values)."""
    from datetime import date

    from api.range import RangeCtx
    from pipeline.reports.rankings import compute_trend_series

    days_seed = [
        (date(2026, 5, 18), 1.0, 10, 600),
        (date(2026, 5, 19), 2.0, 10, 1200),
        (date(2026, 5, 20), 3.0, 10, 1800),
    ]
    for day, avg_min, samples, sum_delay_sec in days_seed:
        await aconn.execute(
            "INSERT INTO agg_daily_trend "
            "(agency_id, date, route_code, service_type, avg_min, samples, sum_delay_sec) "
            "VALUES ($1, $2, 'R_SMOOTH', '平日', $3, $4, $5)",
            aagency_id,
            day,
            avg_min,
            samples,
            sum_delay_sec,
        )

    ctx = RangeCtx(from_date=date(2026, 5, 18), to_date=date(2026, 5, 20))
    out = await compute_trend_series(aagency_id, ctx, aconn)
    days = out["days"]
    assert len(days) == 3
    # Day 1: window is just day 1 itself -> 600/10/60 = 1.0.
    assert days[0]["avg_min"] == 1.0
    assert days[0]["avg_min_smoothed"] == 1.0
    # Day 2: pooled over days 1-2 -> (600+1200)/20/60 = 1.5.
    assert days[1]["avg_min_smoothed"] == 1.5
    # Day 3: pooled over all 3 days (fewer than the 7-day window) ->
    # (600+1200+1800)/30/60 = 2.0 -- NOT a re-weighted mean of 1.0/2.0/3.0
    # (which would also happen to be 2.0 here since samples are equal; the
    # exact-sum pooling is what matters for unequal-samples days elsewhere).
    assert days[2]["avg_min"] == 3.0
    assert days[2]["avg_min_smoothed"] == 2.0

    # Week/month buckets are already smoothed by their own width.
    out_week = await compute_trend_series(aagency_id, ctx, aconn, granularity="week")
    assert out_week["days"][0]["avg_min_smoothed"] is None


async def test_compute_trend_series_excludes_null_sum_delay_sec_group_from_bucket_avg(aconn, aagency_id):
    """A bucket's Python-side pooling (``by_date_samples`` /
    ``by_date_weighted_sec``) must exclude a (route, service) group whose
    ``sum_delay_sec`` is still NULL (migration 0028's column is nullable —
    any ``agg_daily_trend`` row analyze() hasn't rewritten since that
    migration can be in this state) from BOTH the numerator and the
    denominator, not just the numerator.

    Same day, two routes each clearing the ``HAVING SUM(samples) > 5`` gate
    on their own: R_NULL (6 samples, sum_delay_sec NULL) must contribute 0
    to the bucket average; R_OK (6 samples, raw-seconds sum 360 -> exact
    1.0 min) is the only group that should determine it. Pre-fix, R_NULL's
    6 samples would still land in ``by_date_samples`` while contributing
    nothing to ``by_date_weighted_sec``, giving (0+360)/12/60=0.5 instead of
    the correct 360/6/60=1.0.
    """
    from datetime import date

    from api.range import RangeCtx
    from pipeline.reports.rankings import compute_trend_series

    day = date(2026, 5, 20)
    await aconn.execute(
        "INSERT INTO agg_daily_trend "
        "(agency_id, date, route_code, service_type, avg_min, samples, sum_delay_sec) "
        "VALUES ($1, $2, 'R_NULL', '平日', $3, $4, NULL)",
        aagency_id,
        day,
        0.5,  # pre-migration-style rounded avg_min; not used by the fast path
        6,
    )
    await aconn.execute(
        "INSERT INTO agg_daily_trend "
        "(agency_id, date, route_code, service_type, avg_min, samples, sum_delay_sec) "
        "VALUES ($1, $2, 'R_OK', '平日', $3, $4, $5)",
        aagency_id,
        day,
        1.0,
        6,
        360,
    )

    ctx = RangeCtx(from_date=day, to_date=day)
    out = await compute_trend_series(aagency_id, ctx, aconn)
    days = out["days"]
    assert len(days) == 1
    assert days[0]["samples"] == 6  # R_NULL's samples excluded, not counted alongside R_OK's
    assert days[0]["avg_min"] == 1.0  # NOT the buggy 0.5 from counting R_NULL's samples


async def test_compute_trend_series_week_bucket_sql_excludes_null_sum_delay_sec_date(aconn, aagency_id):
    """A week/month bucket's own SQL-level pooling (SUM(sum_delay_sec) /
    SUM(samples) per bucket/route/service, BEFORE the Python-side pooling
    across route/service groups) must also FILTER both sides to the same
    row population. This is a distinct guard from
    ``test_compute_trend_series_excludes_null_sum_delay_sec_group_from_bucket_avg``
    above: that test covers pooling ACROSS route/service groups within one
    bucket; this one covers pooling ACROSS DATES within one route/service
    group for a 'week'/'month' bucket, which happens one layer earlier, at
    the SQL GROUP BY itself.

    Same ISO week, same route/service, two dates: day 1 (6 samples,
    sum_delay_sec NULL) must contribute 0 to this row's own avg_min; day 2
    (6 samples, raw-seconds sum 360 -> exact 1.0 min) is the only date that
    should determine it. Pre-fix, day 1's 6 samples would still land in the
    SQL's own SUM(samples) while contributing nothing to SUM(sum_delay_sec),
    giving (0+360)/12/60=0.5 instead of the correct 360/6/60=1.0 -- silently
    reproducing the exact bug this whole item exists to eliminate, one
    aggregation layer beneath where the Python-side fix already guards.
    """
    from datetime import date

    from api.range import RangeCtx
    from pipeline.reports.rankings import compute_trend_series

    # 2026-05-18 (Mon) and 2026-05-19 (Tue) fall in the same ISO week.
    await aconn.execute(
        "INSERT INTO agg_daily_trend "
        "(agency_id, date, route_code, service_type, avg_min, samples, sum_delay_sec) "
        "VALUES ($1, $2, 'R_WKNULL', '平日', $3, $4, NULL)",
        aagency_id,
        date(2026, 5, 18),
        0.5,  # pre-migration-style rounded avg_min; not used by the fast path
        6,
    )
    await aconn.execute(
        "INSERT INTO agg_daily_trend "
        "(agency_id, date, route_code, service_type, avg_min, samples, sum_delay_sec) "
        "VALUES ($1, $2, 'R_WKNULL', '平日', $3, $4, $5)",
        aagency_id,
        date(2026, 5, 19),
        1.0,
        6,
        360,
    )

    ctx = RangeCtx(from_date=date(2026, 5, 18), to_date=date(2026, 5, 19))
    out = await compute_trend_series(aagency_id, ctx, aconn, granularity="week")
    days = out["days"]
    assert len(days) == 1
    offender = next(o for o in days[0]["top_offenders"] if o["route_code"] == "R_WKNULL")
    assert offender["samples"] == 6  # the NULL date's samples excluded
    assert offender["avg_min"] == 1.0  # NOT the buggy 0.5 from counting the NULL date's samples


def _run_analyze_from_ch(agency_id, ch_client):
    """Like `_run_analyze`, but for dwell_run tests that seed ClickHouse
    `updates` directly (via `insert_updates`) instead of mirroring from
    Postgres `updates` -- `arr_delay` exists only in the ClickHouse `updates`
    schema (Postgres `updates` has zero production readers and was never
    extended to carry it -- see the `transit-app-gotchas` skill), so
    `mirror_updates_to_ch` can't carry an `arr_delay` value through."""

    import psycopg2

    from pipeline.analyze import analyze

    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with conn.cursor() as cur:
            cur.execute("SET TIME ZONE 'Asia/Tokyo'")
        analyze(agency_id, conn, ch_client)
        conn.commit()
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_dwell_run_not_available_for_non_static_join_agency(reports_client):
    """The fixture agency's ingest_strategy is left NULL (not static_join),
    so the decomposition must render an explicit 'not available' state,
    never a zero/blank one."""
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/dwell_run")
    assert resp.status_code == 200
    payload = resp.json()["rows"][0]
    assert payload["available"] is False
    assert payload["routes"] == []
    assert payload["unavailable_reason"] == "feed_unsupported"
    assert payload["last_checked"] is None


@pytest.mark.asyncio
async def test_dwell_run_not_available_for_unconfirmed_static_join_agency(reports_client):
    """`ingest_strategy == 'static_join'` alone is not sufficient trust for
    arr_delay-derived dwell/running times: an agency with no recorded
    coverage verdict must still render 'not available' even though its
    ingest_strategy matches. Records nothing at all, which is the production
    default for a feed nobody has probed."""
    client, agency_id, pool = reports_client
    await pool.execute("UPDATE agencies SET ingest_strategy = 'static_join' WHERE agency_id = $1", agency_id)
    resp = await client.get(f"/api/{agency_id}/reports/dwell_run")
    assert resp.status_code == 200
    payload = resp.json()["rows"][0]
    assert payload["available"] is False
    assert payload["routes"] == []
    assert payload["unavailable_reason"] == "never_probed"
    assert payload["last_checked"] is None


@pytest.mark.asyncio
async def test_dwell_run_with_an_expired_verdict_says_it_awaits_a_recheck(reports_client):
    """A verdict that has lapsed is not a feed without arrivals: the payload
    names the lapse and the day of the last check, and the report text says
    the same rather than blaming the feed."""
    client, agency_id, pool = reports_client
    await pool.execute("UPDATE agencies SET ingest_strategy = 'static_join' WHERE agency_id = $1", agency_id)
    await _trust_dwell_run(pool, agency_id)
    await pool.execute(
        "UPDATE rt_field_coverage_probes SET probed_at = '2026-09-11 10:00+09', expires_at = '2026-10-11 10:00+09' "
        "WHERE agency_id = $1",
        agency_id,
    )
    resp = await client.get(f"/api/{agency_id}/reports/dwell_run", headers={"Accept-Language": "ja"})
    assert resp.status_code == 200
    body = resp.json()
    payload = body["rows"][0]
    assert payload["available"] is False
    assert payload["unavailable_reason"] == "probe_expired"
    assert payload["last_checked"] == "2026-09-11"
    assert "確認期限が切れている" in body["text"]
    assert "2026-09-11" in body["text"]


async def _seed_dwell_run_day(pool, agency_id, route, samples):
    """One 2026-04-01 `agg_route_daily_dwell_run` row for *route* holding
    *samples* dwell and *samples* running observations."""
    dwell_hist = [0] * 26
    run_hist = [0] * 32
    dwell_hist[5] = samples
    run_hist[5] = samples
    await pool.execute(
        "INSERT INTO agg_route_daily_dwell_run (agency_id, date, route_code, service_type, dwell_samples, "
        "dwell_sum_sec, hist_dwell, run_samples, run_sum_sec, hist_run) "
        "VALUES ($1, '2026-04-01', $2, '平日', $3, $4, $5, $3, $6, $7)",
        agency_id,
        route,
        samples,
        60 * samples,
        dwell_hist,
        240 * samples,
        run_hist,
    )


async def _trusted_static_join(pool, agency_id):
    await pool.execute("UPDATE agencies SET ingest_strategy = 'static_join' WHERE agency_id = $1", agency_id)
    await _trust_dwell_run(pool, agency_id)


@pytest.mark.asyncio
async def test_dwell_run_leaves_out_a_route_with_no_dwell_or_running_sample(reports_client):
    """A route-day row with neither a dwell nor a running sample has nothing
    to show; listing it would draw a row of dashes and zero counts as if the
    route had been measured."""
    client, agency_id, pool = reports_client
    await _trusted_static_join(pool, agency_id)
    await _seed_dwell_run_day(pool, agency_id, "EMPTY", 0)
    await _seed_dwell_run_day(pool, agency_id, "SEEN", 2)
    resp = await client.get(f"/api/{agency_id}/reports/dwell_run?from=2026-04-01&to=2026-04-01")
    assert resp.status_code == 200
    payload = resp.json()["rows"][0]
    assert payload["available"] is True
    assert payload["unavailable_reason"] is None
    assert [r["route_code"] for r in payload["routes"]] == ["SEEN"]


NO_PAIRED_SAMPLES_JA = "この期間には、滞留・走行の時間を計算できる観測がありません。"


@pytest.mark.asyncio
async def test_dwell_run_says_when_matched_routes_have_no_paired_sample(reports_client):
    """Routes in scope whose every row holds no dwell and no running sample
    are not a filter that matched nothing: the payload names that, and the
    text says so without suggesting another filter."""
    client, agency_id, pool = reports_client
    await _trusted_static_join(pool, agency_id)
    await _seed_dwell_run_day(pool, agency_id, "R1", 0)
    await _seed_dwell_run_day(pool, agency_id, "R2", 0)
    resp = await client.get(
        f"/api/{agency_id}/reports/dwell_run?from=2026-04-01&to=2026-04-01", headers={"Accept-Language": "ja"}
    )
    assert resp.status_code == 200
    body = resp.json()
    payload = body["rows"][0]
    assert payload["available"] is True
    assert payload["routes"] == []
    assert payload["unavailable_reason"] == "no_paired_samples"
    assert payload["last_checked"] is None
    assert body["text"] == NO_PAIRED_SAMPLES_JA


@pytest.mark.asyncio
async def test_dwell_run_csv_says_when_matched_routes_have_no_paired_sample(reports_client):

    client, agency_id, pool = reports_client
    await _trusted_static_join(pool, agency_id)
    await _seed_dwell_run_day(pool, agency_id, "R1", 0)
    resp = await client.get(
        f"/api/{agency_id}/reports/dwell_run?from=2026-04-01&to=2026-04-01&format=csv",
        headers={"Accept-Language": "ja"},
    )
    assert resp.status_code == 200
    assert read_report_csv(resp.text).rows == [[NO_PAIRED_SAMPLES_JA]]


@pytest.mark.asyncio
async def test_dwell_run_with_no_route_in_scope_names_no_reason(reports_client):
    """Nothing in scope at all is the range's or the filters' answer, which
    the reader can change, so it carries no reason of its own."""
    client, agency_id, pool = reports_client
    await _trusted_static_join(pool, agency_id)
    await _seed_dwell_run_day(pool, agency_id, "R1", 0)
    resp = await client.get(f"/api/{agency_id}/reports/dwell_run?from=2026-05-01&to=2026-05-07")
    assert resp.status_code == 200
    payload = resp.json()["rows"][0]
    assert payload["available"] is True
    assert payload["routes"] == []
    assert payload["unavailable_reason"] is None


@pytest.mark.asyncio
async def test_dwell_run_time_band_filter_is_explicitly_unsupported(reports_client):
    """Even for an available (static_join, confirmed-set) agency, a time_band
    filter isn't servable by this decomposition (no live-scan fallback) --
    must say so explicitly rather than silently ignoring the filter."""
    client, agency_id, pool = reports_client
    await _trust_dwell_run(pool, agency_id)
    await pool.execute("UPDATE agencies SET ingest_strategy = 'static_join' WHERE agency_id = $1", agency_id)
    resp = await client.get(f"/api/{agency_id}/reports/dwell_run?time_band=morning")
    assert resp.status_code == 200
    payload = resp.json()["rows"][0]
    assert payload["available"] is True
    assert payload["time_band_supported"] is False
    assert payload["routes"] == []


@pytest.mark.asyncio
async def test_dwell_run_csv_export_not_available_says_so_instead_of_empty(reports_client):
    """format=csv for a non-static_join agency must render the same explicit
    'not available' message the JSON/text response does -- an empty
    (header-only) CSV would be indistinguishable from "genuinely zero
    observations", exactly the misleading blank the feature exists to
    avoid."""

    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/dwell_run?format=csv")
    assert resp.status_code == 200
    rows = read_report_csv(resp.text).rows
    assert len(rows) == 1
    assert rows[0][0]  # non-empty explanatory message, not silently absent


@pytest.mark.asyncio
async def test_dwell_run_csv_export_time_band_unsupported_says_so_instead_of_empty(reports_client):
    """Same as the not-available case, but for the time_band_supported=False
    state (still an available static_join, confirmed-set agency)."""

    client, agency_id, pool = reports_client
    await _trust_dwell_run(pool, agency_id)
    await pool.execute("UPDATE agencies SET ingest_strategy = 'static_join' WHERE agency_id = $1", agency_id)
    resp = await client.get(f"/api/{agency_id}/reports/dwell_run?time_band=morning&format=csv")
    assert resp.status_code == 200
    rows = read_report_csv(resp.text).rows
    assert len(rows) == 1
    assert rows[0][0]


@pytest.mark.asyncio
@pytest.mark.parametrize(("ui_lang", "accept_language"), [("ja", "en"), ("en", "ja")])
async def test_dwell_run_csv_message_is_in_the_ui_language(reports_client, ui_lang, accept_language):
    """The message standing in for the rows is written to whoever reads the
    file, like the credit, so it follows `lang` (the app's UI language)
    rather than the download link's Accept-Language."""
    import csv
    import io

    from pipeline.query.formatter import format_dwell_run_text

    client, agency_id, pool = reports_client
    await _trust_dwell_run(pool, agency_id)
    await pool.execute("UPDATE agencies SET ingest_strategy = 'static_join' WHERE agency_id = $1", agency_id)
    resp = await client.get(
        f"/api/{agency_id}/reports/dwell_run?time_band=morning&format=csv&lang={ui_lang}",
        headers={"Accept-Language": accept_language},
    )
    assert resp.status_code == 200
    rows = list(csv.reader(io.StringIO(resp.text)))
    unsupported = {"available": True, "time_band_supported": False}
    assert rows[-1] == [format_dwell_run_text(unsupported, locale=ui_lang)]
    assert rows[-1] != [format_dwell_run_text(unsupported, locale=accept_language)]


def _separate_polls(day, trip_id, service_id, visits):
    """ClickHouse `updates` rows for route 44's *visits*, given as
    ``(stop_sequence, dep_delay, arr_delay)``, the way the feed reports them:
    a stop's arrival and then its departure in separate polls, never on one
    row.

    Each row is (file_name, captured_at, trip_id, service_type, scheduled_time,
    route_code, stop_sequence, dep_delay, stop_id, arr_delay, sched_rel_trip,
    sched_rel_stop, feed_timestamp)."""
    from datetime import timedelta

    rows = []
    for seq, dep_delay, arr_delay in visits:
        for kind, at, dep, arr in (
            ("arr", day, None, arr_delay),
            ("dep", day + timedelta(seconds=30), dep_delay, None),
        ):
            if dep is None and arr is None:
                continue
            rows.append(
                (
                    f"{kind}-{trip_id}-{seq}.pb",
                    at,
                    trip_id,
                    service_id,
                    "10:00:00",
                    "44",
                    seq,
                    dep,
                    "S1",
                    arr,
                    None,
                    None,
                    None,
                )
            )
    return rows


@pytest.mark.asyncio
async def test_dwell_run_reads_agg_with_known_synthetic_values(reports_client, ch_client):
    """End-to-end: seed a static schedule + ClickHouse `arr_delay`/`dep_delay`
    for a 3-stop trip (same hand-computed fixture as
    tests/unit/test_dwell_run.py and tests/pipeline/test_analyze.py's
    agg_route_daily_dwell_run test), analyze(), then read it back through the
    HTTP endpoint and check the exact averages."""
    from datetime import datetime, timezone

    from pipeline.clickhouse import insert_updates

    client, agency_id, pool = reports_client
    await _trust_dwell_run(pool, agency_id)
    await pool.execute("UPDATE agencies SET ingest_strategy = 'static_join' WHERE agency_id = $1", agency_id)
    await pool.execute(
        "INSERT INTO static_stops (agency_id, stop_id, stop_name) VALUES ($1, 'S1', 'Test Stop')", agency_id
    )
    for seq, arr, dep in [(1, "10:00:00", "10:00:00"), (2, "10:05:00", "10:06:00"), (3, "10:10:00", "10:10:00")]:
        await pool.execute(
            "INSERT INTO static_stop_times "
            "(agency_id, trip_id, stop_sequence, stop_id, arrival_time, departure_time) "
            "VALUES ($1, 'T1', $2, 'S1', $3, $4)",
            agency_id,
            seq,
            arr,
            dep,
        )

    day = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)  # 2026-04-01 11:00 JST
    rows = _separate_polls(day, "T1", "平日", ((1, 30, None), (2, 50, 20), (3, 10, 10)))
    insert_updates(ch_client, agency_id, rows)
    _run_analyze_from_ch(agency_id, ch_client)

    resp = await client.get(f"/api/{agency_id}/reports/dwell_run?from=2026-04-01&to=2026-04-01")
    assert resp.status_code == 200
    payload = resp.json()["rows"][0]
    assert payload["available"] is True
    assert payload["time_band_supported"] is True
    routes = payload["routes"]
    assert len(routes) == 1
    r = routes[0]
    assert r["route_code"] == "44"
    assert r["dwell_samples"] == 2
    assert r["dwell_avg_sec"] == pytest.approx(45.0)  # (90 + 0) / 2
    assert r["run_samples"] == 2
    assert r["run_avg_sec"] == pytest.approx(245.0)  # (290 + 200) / 2


@pytest.mark.asyncio
@pytest.mark.parametrize(("service", "label"), [(None, None), ("平日", "平日")])
async def test_dwell_run_lists_a_route_once_across_raw_service_ids(reports_client, ch_client, service, label):
    """Two runs of route 44, one matched to a raw service id and one matched
    to none, are one route: one entry over both runs, whose service names the
    active filter (none without one), never a raw id."""
    from datetime import datetime, timezone

    from pipeline.clickhouse import insert_updates

    client, agency_id, pool = reports_client
    await _trust_dwell_run(pool, agency_id)
    await pool.execute("UPDATE agencies SET ingest_strategy = 'static_join' WHERE agency_id = $1", agency_id)
    await pool.execute(
        "INSERT INTO static_stops (agency_id, stop_id, stop_name) VALUES ($1, 'S1', 'Test Stop')", agency_id
    )
    for trip_id in ("T1", "T2"):
        for seq, arr, dep in [(1, "10:00:00", "10:00:00"), (2, "10:05:00", "10:06:00"), (3, "10:10:00", "10:10:00")]:
            await pool.execute(
                "INSERT INTO static_stop_times "
                "(agency_id, trip_id, stop_sequence, stop_id, arrival_time, departure_time) "
                "VALUES ($1, $2, $3, 'S1', $4, $5)",
                agency_id,
                trip_id,
                seq,
                arr,
                dep,
            )

    day = datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc)  # Wednesday 2026-04-01 11:00 JST
    rows = [
        row
        for trip_id, service_id in (("T1", "11_平日(共通)"), ("T2", None))
        for row in _separate_polls(day, trip_id, service_id, ((1, 30, None), (2, 50, 20), (3, 10, 10)))
    ]
    insert_updates(ch_client, agency_id, rows)
    _run_analyze_from_ch(agency_id, ch_client)

    service_q = f"&service={service}" if service else ""
    resp = await client.get(f"/api/{agency_id}/reports/dwell_run?from=2026-04-01&to=2026-04-01{service_q}")
    assert resp.status_code == 200
    (r,) = resp.json()["rows"][0]["routes"]
    assert r["route_code"] == "44"
    assert r["service_type"] == label
    assert r["dwell_samples"] == 4
    assert r["dwell_avg_sec"] == pytest.approx(45.0)
    assert r["run_samples"] == 4
    assert r["run_avg_sec"] == pytest.approx(245.0)


# council_summary / delay_certificate
#
# The report list itself is covered by test_reports_list_returns_static_metadata
# above, which asserts the full 11-type set, so no separate listing test here.


@pytest.mark.asyncio
async def test_council_summary_pools_on_time_across_routes_not_a_naive_average(reports_client, ch_client):
    """The pooled on-time rate must be sample-weighted across every route,
    not an unweighted mean of each route's own rate: under the legacy preset
    R1 (25 samples, 60% on-time) and R2 (10 samples, 100% on-time) pool to
    71.4% ((15+10)/35), not the naive average of the two rates (80%)."""
    client, agency_id, pool = reports_client
    day = "2026-06-10"
    await _seed_route(pool, agency_id, "R1", "平日", day, [30] * 15 + [90] * 10)  # 15/25 on-time (<=60s)
    await _seed_route(pool, agency_id, "R2", "平日", day, [30] * 10)  # 10/10 on-time
    _run_analyze(agency_id, ch_client)

    resp = await client.get(f"/api/{agency_id}/reports/council_summary?from={day}&to={day}&preset=legacy_60s")
    assert resp.status_code == 200
    row = resp.json()["rows"][0]
    # (on_time_pct, avg_delay_min, samples, planned_trips, executed_trips, service_delivered_pct)
    assert row[2] == 35
    assert float(row[0]) == 71.4  # (15+10)/35*100 = 71.428... -> 71.4, not the naive-average 80.0


@pytest.mark.asyncio
async def test_council_summary_custom_tolerance_pools_histogram_not_naive_average(reports_client, ch_client):
    """Same pooling guarantee as the legacy-preset test above, but on the
    query-time histogram-estimate path (an explicit early/late tolerance).
    R1 (-200/30/150 split, mirroring the exact-bucket-edge on_time test) has
    12/25 on-time within [-60, 60]; R2 (10 samples, all at 30s) has 10/10.
    Pooled: 22/35 = 62.857...% -> 62.9, not the naive average (74.0)."""
    client, agency_id, pool = reports_client
    day = "2026-06-11"
    await _seed_route(pool, agency_id, "R1", "平日", day, [-200] * 8 + [30] * 12 + [150] * 5)
    await _seed_route(pool, agency_id, "R2", "平日", day, [30] * 10)
    _run_analyze(agency_id, ch_client)

    resp = await client.get(
        f"/api/{agency_id}/reports/council_summary?from={day}&to={day}&early_tolerance_sec=60&late_tolerance_sec=60"
    )
    assert resp.status_code == 200
    row = resp.json()["rows"][0]
    assert row[2] == 35
    assert float(row[0]) == 62.9


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["agg", "live"])
async def test_council_summary_pools_the_early_departure_rate_across_routes(
    reports_client, ch_client, ch_async_client, path
):
    """The rate counts every departure more than a minute early, pooled over
    the routes like the on-time rate: R1 has 10 of 25 (five more at exactly
    -60 s are not early), R2 none of 15, so 10/40 = 25.0%. A limited early
    tolerance moves the threshold to that limit, where -120 s is not early."""
    client, agency_id, pool = reports_client
    day = "2026-05-14"
    await _seed_route_at(pool, agency_id, "R1", "平日", day, "08:00", [-120] * 5 + [-61] * 5 + [-60] * 5 + [0] * 10)
    await _seed_route_at(pool, agency_id, "R2", "平日", day, "08:00", [30] * 15)
    band = await _load_for_path(path, agency_id, ch_client, ch_async_client)

    body = (await client.get(f"/api/{agency_id}/reports/council_summary?from={day}&to={day}{band}")).json()
    row = body["rows"][0]
    # (on_time_pct, avg_delay_min, samples, planned_trips, executed_trips, service_delivered_pct,
    #  early_departure_pct)
    assert row[2] == 40
    assert row[6] == 25.0
    # The ten more than a minute early are not on time in the default window.
    assert row[0] == 75.0
    assert body["definition"]["early_departure_sec"] == 60
    limited = (await client.get(f"/api/{agency_id}/reports/council_summary?from={day}&to={day}{band}&early=120")).json()
    assert limited["rows"][0][6] == 0.0
    assert limited["definition"]["early_departure_sec"] == 120


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["agg", "live"])
@pytest.mark.parametrize(
    ("query", "on_time"), [("", 75.0), ("&preset=standard_m1_p5", 75.0), ("&early=any&late=300", 87.5)]
)
async def test_council_summary_counts_readings_on_the_windows_edges_exactly_on_both_paths(
    reports_client, ch_client, ch_async_client, path, query, on_time
):
    """R1 sits on the window's edges: 15 of its 25 departures are on time
    under the industry window and 20 under five minutes with early
    departures on time. R2's 15 are on time either way."""
    client, agency_id, pool = reports_client
    day = "2026-05-14"
    await _seed_route_at(pool, agency_id, "R1", "平日", day, "08:00", _WINDOW_EDGES)
    await _seed_route_at(pool, agency_id, "R2", "平日", day, "08:00", [30] * 15)
    band = await _load_for_path(path, agency_id, ch_client, ch_async_client)

    body = (await client.get(f"/api/{agency_id}/reports/council_summary?from={day}&to={day}{band}{query}")).json()
    row = body["rows"][0]
    assert row[2] == 40
    assert row[0] == on_time
    assert row[6] == 12.5


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("lang", "headline", "footnote"),
    [
        (
            "ja",
            "定時率 60.0%、早発率 40.0%（1分を超える早発）、平均遅延",
            "※早発率：定刻より1分を超えて早く発車した割合",
        ),
        (
            "en",
            "On-time rate 60.0%, early departures 40.0% (more than 1 min early), mean delay",
            "* Early-departure rate: the share of departures more than 1 min early",
        ),
    ],
)
async def test_council_summary_text_states_the_early_departure_rate_and_its_threshold(
    reports_client, ch_client, lang, headline, footnote
):
    client, agency_id, pool = reports_client
    day = "2026-06-12"
    await _seed_route(pool, agency_id, "R1", "平日", day, [-120] * 10 + [0] * 15)
    _run_analyze(agency_id, ch_client)

    resp = await client.get(
        f"/api/{agency_id}/reports/council_summary?from={day}&to={day}", headers={"Accept-Language": lang}
    )
    text = resp.json()["text"]
    assert headline in text.split("\n")[1]
    assert footnote in text.split("\n")


@pytest.mark.asyncio
async def test_council_summary_footnotes_change_with_custom_tolerance(reports_client, ch_client):
    """The report template's rendered footnotes must state the exact
    tolerance actually used, in plain words rather than a preset name --
    mirrors the CSV preamble's own guarantee (pipeline.reports.definition)."""
    client, agency_id, pool = reports_client
    day = "2026-06-12"
    await _seed_route(pool, agency_id, "R1", "平日", day, [30] * 25)
    _run_analyze(agency_id, ch_client)

    default_resp = await client.get(f"/api/{agency_id}/reports/council_summary?from={day}&to={day}")
    custom_resp = await client.get(
        f"/api/{agency_id}/reports/council_summary?from={day}&to={day}&early_tolerance_sec=45&late_tolerance_sec=90"
    )
    assert default_resp.status_code == custom_resp.status_code == 200
    default_text = default_resp.json()["text"]
    custom_text = custom_resp.json()["text"]
    legacy_text = (
        await client.get(f"/api/{agency_id}/reports/council_summary?from={day}&to={day}&preset=legacy_60s")
    ).json()["text"]
    assert "定時の定義（業界標準）：定刻から5分以内の遅れと、1分以内の早発" in default_text
    assert "定時の定義（従来の基準）：定刻から1分以内の遅れ（早発も定時として数えます）" in legacy_text
    assert "定時の定義：定刻から1分30秒以内の遅れと、45秒以内の早発" in custom_text
    assert "legacy_60s" not in default_text + custom_text + legacy_text
    assert "standard_m1_p5" not in default_text
    assert "custom" not in custom_text


@pytest.mark.asyncio
async def test_council_summary_service_delivered_not_available_footnote(reports_client, ch_client):
    """An agency with no static schedule (planned_trips == 0, the default
    reports_client fixture's agency) must show "not available", never a
    misleading 100%, and the footnotes and the response must say why."""
    client, agency_id, pool = reports_client
    day = "2026-06-13"
    await _seed_route(pool, agency_id, "R1", "平日", day, [30] * 25)
    _run_analyze(agency_id, ch_client)

    resp = await client.get(f"/api/{agency_id}/reports/council_summary?from={day}&to={day}")
    assert resp.status_code == 200
    body = resp.json()
    row = body["rows"][0]
    assert row[4] is None  # executed_trips
    assert row[5] is None  # service_delivered_pct
    assert "運行率：—（期間に時刻表の計画なし）" in body["text"]
    assert (body["delivered_missing"], body["covered_days"], body["window_days"]) == ("no_plan", 0, 1)


@pytest.mark.asyncio
async def test_council_summary_says_the_plan_could_not_be_read_when_the_planned_figures_fail(
    reports_client, ch_client, monkeypatch
):
    """The planned figures failing in Postgres, as they do on a schema behind
    its migrations, leave the report standing: the on-time figures answer,
    and the rate says its plan could not be read rather than a plan of
    nothing or a 500."""
    from pipeline.reports import service_delivered

    client, agency_id, pool = reports_client
    day = "2026-06-13"
    await _seed_route(pool, agency_id, "R1", "平日", day, [30] * 25)
    _run_analyze(agency_id, ch_client)
    monkeypatch.setattr(service_delivered, "_SERVICE_SQL", "SELECT * FROM planned_trips_not_migrated")

    resp = await client.get(f"/api/{agency_id}/reports/council_summary?from={day}&to={day}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["rows"][0][2] == 25  # samples
    assert body["rows"][0][3:6] == [0, None, None]
    assert (body["delivered_missing"], body["covered_days"], body["window_days"]) == ("unreadable", 0, 1)
    assert "運行率：—（計画を読み込めませんでした）" in body["text"]


@pytest.mark.asyncio
async def test_council_summary_service_delivered_available_when_static_join_and_scheduled(reports_client, ch_client):
    client, agency_id, pool = reports_client
    await confirm_rt_field_coverage(pool, agency_id)
    day = "2026-06-14"
    await _seed_route(pool, agency_id, "R1", "平日", day, [30] * 25)
    _run_analyze(agency_id, ch_client)
    await _seed_static_schedule(
        pool, agency_id, service_id="WD", trip_ids=["T1", "T2", "T3", "T4"], svc_date="20260614"
    )
    await _set_ingest_strategy(pool, agency_id, "static_join")
    await _seed_service_delivered_daily(pool, agency_id, [("2026-06-14", 1)])

    resp = await client.get(f"/api/{agency_id}/reports/council_summary?from={day}&to={day}")
    assert resp.status_code == 200
    body = resp.json()
    row = body["rows"][0]
    assert row[3] == 4  # planned_trips
    assert row[4] == 3  # executed_trips
    assert row[5] == 75.0  # service_delivered_pct
    assert "運行率：—" not in body["text"]
    assert (body["delivered_missing"], body["covered_days"], body["window_days"]) == (None, 1, 1)


@pytest.mark.asyncio
async def test_council_summary_has_no_rate_for_a_feed_that_reports_no_cancellations(reports_client, ch_client):
    """A confirmed static_join feed whose rows were all SCHEDULED takes
    nothing off the plan, so the council report gives no 100% for it: the
    rate is missing, the footnote says the feed doesn't report cancellations,
    and the planned trips still count."""
    client, agency_id, pool = reports_client
    await confirm_rt_field_coverage(pool, agency_id)
    day = "2026-06-15"
    await _seed_route(pool, agency_id, "R1", "平日", day, [30] * 25)
    _run_analyze(agency_id, ch_client)
    await _seed_static_schedule(
        pool, agency_id, service_id="WD", trip_ids=["T1", "T2", "T3", "T4"], svc_date="20260615"
    )
    await _set_ingest_strategy(pool, agency_id, "static_join")

    for locale, line in (
        ("ja", "※運行率：—（この配信は運休を伝えていません）"),
        ("en", "* Service delivered %: — (this feed doesn't report cancellations)"),
    ):
        resp = await client.get(
            f"/api/{agency_id}/reports/council_summary?from={day}&to={day}", headers={"Accept-Language": locale}
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["rows"][0][3:6] == [4, None, None]  # planned, executed, delivered
        assert body["delivered_missing"] == "feed_reports_no_cancellations"
        assert line in body["text"].split("\n")


@pytest.mark.asyncio
async def test_council_summary_says_delivered_figures_stay_agency_wide_under_a_route_filter(reports_client, ch_client):
    import csv
    import io

    client, agency_id, pool = reports_client
    await confirm_rt_field_coverage(pool, agency_id)
    day = "2026-06-16"
    await _seed_route(pool, agency_id, "R1", "平日", day, [30] * 25)
    await _seed_route(pool, agency_id, "R2", "平日", day, [30] * 10)
    _run_analyze(agency_id, ch_client)
    await _seed_static_schedule(
        pool, agency_id, service_id="WD", trip_ids=["T1", "T2", "T3", "T4"], svc_date="20260616"
    )
    await _set_ingest_strategy(pool, agency_id, "static_join")
    await _seed_service_delivered_daily(pool, agency_id, [(day, 1)])

    resp = await client.get(f"/api/{agency_id}/reports/council_summary?from={day}&to={day}&routes=R1")
    assert resp.status_code == 200
    body = resp.json()
    row = body["rows"][0]
    assert row[2] == 25  # samples: R1 only
    assert row[3] == 4  # planned_trips: the whole agency
    assert body["scope_applied"]["routes"] is True
    delivered_scope = body["delivered_scope_applied"]
    assert {f for f, on in delivered_scope.items() if on} == {"from", "to"}
    assert "運行率 75.0%（事業者全体）" in body["text"]
    assert "事業者全体の値です" in body["text"]

    unfiltered = (await client.get(f"/api/{agency_id}/reports/council_summary?from={day}&to={day}")).json()
    assert "運行率 75.0%（事業者全体）" not in unfiltered["text"]
    assert "事業者全体の値です" not in unfiltered["text"]
    assert unfiltered["delivered_scope_applied"] == delivered_scope

    csv_resp = await client.get(f"/api/{agency_id}/reports/council_summary?from={day}&to={day}&routes=R1&format=csv")
    rows = list(csv.reader(io.StringIO(csv_resp.text)))
    header_idx = rows.index(_COUNCIL_CSV_HEADER)
    assert any("事業者全体の値です" in r[0] for r in rows[1:header_idx])

    other = (await client.get(f"/api/{agency_id}/reports/on_time?from={day}&to={day}")).json()
    assert other["delivered_scope_applied"] is None
    assert other["comparability"] is None
    assert (other["delivered_missing"], other["covered_days"], other["window_days"]) == (None, None, None)


@pytest.mark.asyncio
async def test_council_summary_csv_export_includes_extra_footnote_rows(reports_client, ch_client):
    import csv
    import io

    client, agency_id, pool = reports_client
    day = "2026-06-15"
    await _seed_route(pool, agency_id, "R1", "平日", day, [30] * 25)
    _run_analyze(agency_id, ch_client)

    resp = await client.get(f"/api/{agency_id}/reports/council_summary?from={day}&to={day}&format=csv")
    assert resp.status_code == 200
    rows = list(csv.reader(io.StringIO(resp.text)))
    # rows[0] = definition preamble, rows[1..] = extra footnotes, then the
    # column header row, matched by locating it rather than a fixed index --
    # the number of footnote rows (freshness/quality/service-delivered
    # caveats) can legitimately vary by scenario.
    header_idx = rows.index(_COUNCIL_CSV_HEADER)
    assert header_idx >= 1
    footnote_cells = [r[0] for r in rows[1:header_idx]]
    assert "運行率：—（期間に時刻表の計画なし）" in footnote_cells
    data_row = rows[header_idx + 1]
    assert data_row[2] == "25"  # samples
    assert data_row[6] == "0.0"  # early departures
    assert "早発率=60秒を超える早発の割合" in rows[0][0]
    assert "早発率：定刻より1分を超えて早く発車した割合" in footnote_cells


_COUNCIL_CSV_HEADER = [
    "定時率(%)",
    "平均遅延(分)",
    "観測数",
    "計画本数",
    "運行本数",
    "運行実績率(%)",
    "早発率(%)",
    "他事業者と比較できる",
    "比較できない理由",
    "観測カバー率(%)",
    "定時率95%信頼区間下限(%)",
    "定時率95%信頼区間上限(%)",
]

# The council report's gate figures, on the day tests/api/test_network.py's
# _seed_gated_agency seeds.
_GATE_DAY = "2026-04-01"
_THRESHOLDS = {"min_coverage_pct": 70.0, "max_ci_half_width_pp": 3.0, "max_clamp_pct": 5.0}
_DENSE = {"planned": 1000, "observed": 900, "samples": 20000, "on_time": 18000}
# 45 trips cannot pin a 50% on-time rate to within 3 points.
_SPARSE = {"planned": 50, "observed": 45, "samples": 900, "on_time": 450}


async def _add_agency(pool, name):
    row = await pool.fetchrow(
        "INSERT INTO agencies (agency_name, feed_url) VALUES ($1, $2) RETURNING agency_id",
        name,
        f"http://{name.lower()}.example.com",
    )
    return row["agency_id"]


def _council_url(agency_id, day_from=_GATE_DAY, day_to=_GATE_DAY, extra=""):
    return f"/api/{agency_id}/reports/council_summary?from={day_from}&to={day_to}{extra}"


@pytest.mark.asyncio
@pytest.mark.usefixtures("observed_basis")
async def test_council_summary_says_a_comparable_agency_meets_the_boards_conditions(reports_client):
    client, agency_id, pool = reports_client
    await _seed_gated_agency(pool, agency_id, name="Dense", strategy="static_join", delay_min=1, **_DENSE)

    for locale, line in (
        ("ja", "※他事業者との比較: 比較の条件を満たします（観測カバー率 90.0%、定時率の95%信頼区間 87.8–91.8%）"),
        (
            "en",
            "* Comparison with other operators: meets the conditions for a comparison "
            "(observation coverage 90.0%, on-time % 95% interval 87.8–91.8%)",
        ),
    ):
        resp = await client.get(_council_url(agency_id), headers={"Accept-Language": locale})
        assert resp.status_code == 200
        body = resp.json()
        assert body["comparability"] == {
            "comparable": True,
            "reason": None,
            "coverage_pct": 90.0,
            "observed_trips": 900,
            "coverage_planned_trips": 1000,
            "ci_low": 87.8,
            "ci_high": 91.8,
            "clamp_pct": 0.0,
            "planned_trips": 1000,
            "delivered_missing": "feed_unverified",
            "thresholds": _THRESHOLDS,
        }
        assert line in body["text"].split("\n")


@pytest.mark.asyncio
async def test_council_summary_says_an_agency_is_not_ranked_on_its_feeds_predicted_delays(reports_client):
    """Dense, well-covered data on the feed's predicted delays passes every
    check on the data and still is not to be ranked."""
    import csv
    import io

    client, agency_id, pool = reports_client
    await _seed_gated_agency(pool, agency_id, name="Dense", strategy="static_join", delay_min=1, **_DENSE)

    for locale, line in (
        (
            "ja",
            "※他事業者との比較: 条件を満たしません。値はフィードの予測遅延"
            "（観測した通過時刻とのずれが事業者ごとに異なる）。"
            "この事業者の数字を他事業者と順位付けて比べないでください。",
        ),
        (
            "en",
            "* Comparison with other operators: does not meet the conditions. Figures are the feed's predicted "
            "delays, which differ from observed passing times by a different amount for each feed. "
            "Do not rank this operator's figures against other operators'.",
        ),
    ):
        body = (await client.get(_council_url(agency_id), headers={"Accept-Language": locale})).json()
        gate = body["comparability"]
        assert (gate["comparable"], gate["reason"]) == (False, "predicted_basis")
        assert (gate["coverage_pct"], gate["ci_low"], gate["ci_high"]) == (90.0, 87.8, 91.8)
        assert line in body["text"].split("\n")

    rows = list(csv.reader(io.StringIO((await client.get(_council_url(agency_id, extra="&format=csv"))).text)))
    data_row = rows[rows.index(_COUNCIL_CSV_HEADER) + 1]
    assert data_row[7:12] == ["いいえ", "predicted_basis", "90.0", "87.8", "91.8"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("seed", "reason", "words"),
    [
        (_SPARSE, "ci_wide", "定時率の95%信頼区間 ±"),
        # Dense, but the feed reported 400 of 1,000 planned trips.
        ({**_DENSE, "observed": 400}, "coverage_low", "観測カバー率 40.0%（70%未満）"),
    ],
)
async def test_council_summary_says_a_sparse_agency_is_not_to_be_ranked(reports_client, seed, reason, words):
    client, agency_id, pool = reports_client
    await _seed_gated_agency(pool, agency_id, name="Sparse", strategy="static_join", delay_min=5, **seed)

    body = (await client.get(_council_url(agency_id))).json()
    assert (body["comparability"]["comparable"], body["comparability"]["reason"]) == (False, reason)
    line = next(line for line in body["text"].split("\n") if line.startswith("※他事業者との比較"))
    assert line.startswith("※他事業者との比較: 条件を満たしません。" + words)
    assert line.endswith("。この事業者の数字を他事業者と順位付けて比べないでください。")


@pytest.mark.asyncio
async def test_council_summary_cannot_measure_coverage_for_a_feed_whose_trips_are_not_the_timetables(reports_client):
    """aomori_regex parses its trip_ids from the feed's own text, so however
    dense its data, its coverage cannot be measured and the report says why."""
    client, agency_id, pool = reports_client
    await _seed_gated_agency(pool, agency_id, name="Regex", strategy="aomori_regex", delay_min=1, **_DENSE)

    for locale, line in (
        (
            "ja",
            "※他事業者との比較: 条件を満たしません。観測カバー率を測れません（"
            "この配信の便は時刻表の便と照合できません）。この事業者の数字を他事業者と順位付けて比べないでください。",
        ),
        (
            "en",
            "* Comparison with other operators: does not meet the conditions. Observation coverage can't be "
            "measured (this feed's trips can't be matched to the timetable). Do not rank this operator's figures "
            "against other operators'.",
        ),
    ):
        body = (await client.get(_council_url(agency_id), headers={"Accept-Language": locale})).json()
        gate = body["comparability"]
        assert (gate["comparable"], gate["reason"]) == (False, "coverage_unknown")
        assert (gate["coverage_pct"], gate["observed_trips"], gate["coverage_planned_trips"]) == (None, None, None)
        assert (gate["ci_low"], gate["ci_high"]) == (None, None)
        assert line in body["text"].split("\n")


@pytest.mark.asyncio
@pytest.mark.usefixtures("observed_basis")
async def test_council_summary_counts_its_own_missing_last_day_once_another_agency_has_reached_it(reports_client):
    """Coverage stops where the agencies board stops it: the newest day ANY
    agency has observations for. A day no one has reached yet is a lag every
    agency shares; once another agency has reached it, this agency's own
    missing day counts against it, as it does on the board."""
    client, agency_id, pool = reports_client
    url = _council_url(agency_id, "2026-04-01", "2026-04-02")
    await _seed_two_day_agency(pool, agency_id, name="Behind", observed_days=["2026-04-01"])

    alone = (await client.get(url)).json()["comparability"]
    assert (alone["observed_trips"], alone["coverage_planned_trips"], alone["coverage_pct"]) == (900, 1000, 90.0)
    assert alone["comparable"] is True

    # Seeded straight into the tables, past the agencies API that would
    # invalidate the cached board.
    other = await _add_agency(pool, "Current")
    await _seed_two_day_agency(pool, other, name="Current", observed_days=["2026-04-01", "2026-04-02"])
    invalidate_network_summary()
    behind = (await client.get(url)).json()["comparability"]
    assert (behind["observed_trips"], behind["coverage_planned_trips"], behind["coverage_pct"]) == (900, 2000, 45.0)
    assert (behind["comparable"], behind["reason"]) == (False, "coverage_low")

    # A deleted agency is off the board, so its days bound no one's coverage.
    await pool.execute("UPDATE agencies SET deleted_at = now() WHERE agency_id = $1", other)
    invalidate_network_summary()
    assert (await client.get(url)).json()["comparability"]["coverage_pct"] == 90.0


@pytest.mark.asyncio
@pytest.mark.usefixtures("observed_basis")
async def test_council_summary_reads_the_boards_cached_verdict_so_the_two_never_disagree(reports_client):
    """The council report takes its agency's verdict from the agencies
    board's cached result for the same dates, so a change the board has not
    picked up yet changes neither, and both change together once it has."""
    client, agency_id, pool = reports_client
    await _seed_gated_agency(pool, agency_id, name="Dense", strategy="static_join", delay_min=1, **_DENSE)
    board_url = "/api/network/summary"
    params = {"from": _GATE_DAY, "to": _GATE_DAY}

    def row_of(board):
        return next(r for r in board["agencies"] if r["agency_id"] == agency_id)

    cached = row_of((await client.get(board_url, params=params)).json())
    # An analyze run rewrites the day's observed trips after the board was read.
    await pool.execute("UPDATE agg_route_daily SET trips_observed = 400 WHERE agency_id = $1", agency_id)
    gate = (await client.get(_council_url(agency_id))).json()["comparability"]
    assert (gate["comparable"], gate["coverage_pct"]) == (cached["comparable"], cached["coverage_pct"]) == (True, 90.0)

    invalidate_network_summary()
    gate = (await client.get(_council_url(agency_id))).json()["comparability"]
    fresh = row_of((await client.get(board_url, params=params)).json())
    assert (gate["reason"], gate["coverage_pct"]) == (fresh["comparable_reason"], fresh["coverage_pct"])
    assert (gate["reason"], gate["coverage_pct"]) == ("coverage_low", 40.0)


@pytest.mark.asyncio
async def test_council_summary_gives_no_verdict_for_an_agency_the_cached_board_does_not_list(reports_client):
    """An agency added past the agencies API, which would invalidate the
    board, is missing from a board cached before it. Its report then says
    nothing about a comparison rather than guessing one."""
    import csv
    import io

    client, _agency_id, pool = reports_client
    await client.get("/api/network/summary", params={"from": _GATE_DAY, "to": _GATE_DAY})
    late = await _add_agency(pool, "Late")
    await _seed_gated_agency(pool, late, name="Late", strategy="static_join", delay_min=1, **_DENSE)

    body = (await client.get(_council_url(late))).json()
    assert body["comparability"] is None
    assert body["rows"][0][2] == _DENSE["samples"]
    assert not any(line.startswith("※他事業者との比較") for line in body["text"].split("\n"))
    rows = list(csv.reader(io.StringIO((await client.get(_council_url(late, extra="&format=csv"))).text)))
    data_row = rows[rows.index(_COUNCIL_CSV_HEADER) + 1]
    assert data_row[7:] == ["", "", "", "", ""]


@pytest.mark.asyncio
async def test_council_summary_stands_without_a_verdict_when_the_board_cannot_be_built(reports_client, monkeypatch):
    """The board reads every agency's figures, so a failure building it, for
    any agency, leaves the council report without a verdict rather than
    failing a report whose own figures never needed it. Freshness and the
    quality share then come from the report's own reads."""
    import csv
    import io

    from pipeline.reports import council

    client, agency_id, pool = reports_client
    await _seed_gated_agency(pool, agency_id, name="Dense", strategy="static_join", delay_min=1, clamp=300, **_DENSE)

    async def broken_board(*args, **kwargs):
        raise RuntimeError("simulated failure reading another agency's ridership weights")

    monkeypatch.setattr(council, "compute_network_summary", broken_board)

    resp = await client.get(_council_url(agency_id))
    assert resp.status_code == 200
    body = resp.json()
    assert body["comparability"] is None
    assert body["rows"][0][2] == _DENSE["samples"]
    lines = body["text"].split("\n")
    assert not any(line.startswith("※他事業者との比較") for line in lines)
    assert "※フィード品質（事業者全体）: 観測カバー率 90.0%（計画1,000便中900便）、異常値 1.5%" in lines

    csv_resp = await client.get(_council_url(agency_id, extra="&format=csv"))
    assert csv_resp.status_code == 200
    rows = list(csv.reader(io.StringIO(csv_resp.text)))
    data_row = rows[rows.index(_COUNCIL_CSV_HEADER) + 1]
    assert data_row[7:] == ["", "", "", "", ""]


@pytest.mark.asyncio
async def test_council_summary_prints_one_implausible_share_for_its_quality_note_and_its_verdict(reports_client):
    """The quality note and a clamp_high verdict both print the share the
    board's row holds, so a change the cached board has not picked up yet
    never leaves the report with two different shares."""
    import re

    client, agency_id, pool = reports_client
    await _seed_gated_agency(pool, agency_id, name="Noisy", strategy="static_join", delay_min=1, clamp=2000, **_DENSE)
    await client.get("/api/network/summary", params={"from": _GATE_DAY, "to": _GATE_DAY})
    # An analyze run rewrites the day's feed health after the board was read.
    await pool.execute("UPDATE agg_feed_health SET clamp_count = 3000 WHERE agency_id = $1", agency_id)

    body = (await client.get(_council_url(agency_id))).json()
    assert body["comparability"]["reason"] == "clamp_high"
    shares = set(re.findall(r"受信データの([0-9.]+)%|異常値 ([0-9.]+)%", body["text"]))
    printed = {float(share) for pair in shares for share in pair if share}
    assert printed == {10.0}


@pytest.mark.asyncio
async def test_council_summary_judges_an_agency_exactly_as_the_agencies_board_does(reports_client):
    from pipeline.reports.network import compute_network_summary

    client, agency_id, pool = reports_client
    sparse, thin, regex = [await _add_agency(pool, n) for n in ("Sparse", "Thin", "Regex")]
    await _seed_gated_agency(pool, agency_id, name="Dense", strategy="static_join", delay_min=1, **_DENSE)
    await _seed_gated_agency(pool, sparse, name="Sparse", strategy="static_join", delay_min=5, **_SPARSE)
    await _seed_gated_agency(
        pool, thin, name="Thin", strategy="static_join", delay_min=2, clamp=300, **{**_DENSE, "observed": 400}
    )
    await _seed_gated_agency(pool, regex, name="Regex", strategy="aomori_regex", delay_min=1, **_DENSE)

    compute_network_summary.cache_clear()
    board = (await client.get("/api/network/summary", params={"from": _GATE_DAY, "to": _GATE_DAY})).json()
    rows = {r["agency_id"]: r for r in board["agencies"]}
    assert board["comparability"] == _THRESHOLDS
    figures = ("coverage_pct", "observed_trips", "coverage_planned_trips", "ci_low", "ci_high", "clamp_pct")
    figures += ("planned_trips", "delivered_missing")
    for aid in (agency_id, sparse, thin, regex):
        gate = (await client.get(_council_url(aid))).json()["comparability"]
        row = rows[aid]
        assert gate == {
            "comparable": row["comparable"],
            "reason": row["comparable_reason"],
            **{k: row[k] for k in figures},
            "thresholds": board["comparability"],
        }
    assert {rows[aid]["comparable_reason"] for aid in rows} == {
        "predicted_basis",
        "ci_wide",
        "coverage_low",
        "coverage_unknown",
    }


@pytest.mark.asyncio
@pytest.mark.usefixtures("observed_basis")
async def test_council_summary_judges_the_whole_agency_whatever_narrows_its_on_time_figures(reports_client):
    """The gate reads the board's figures: every route, every day of the
    period and the board's on-time definition. A route filter or another
    tolerance narrows the on-time figures, never the verdict, and the notes
    say so."""
    client, agency_id, pool = reports_client
    await _seed_gated_agency(pool, agency_id, name="Dense", strategy="static_join", delay_min=1, **_DENSE)
    # A second route, late every time, that a filter to R1 leaves out.
    await _seed_route_dist(pool, agency_id, "R2", [(_GATE_DAY, 1000, 1000 * 600, 0)])

    unfiltered = (await client.get(_council_url(agency_id))).json()
    by_route = (await client.get(_council_url(agency_id, extra="&routes=R1"))).json()
    custom = "&early_tolerance_sec=45&late_tolerance_sec=90"
    tolerance = (await client.get(_council_url(agency_id, extra=custom))).json()

    assert by_route["rows"][0][0] != unfiltered["rows"][0][0]
    assert by_route["comparability"] == tolerance["comparability"] == unfiltered["comparability"]
    assert unfiltered["comparability"]["comparable"] is True
    assert "他事業者との比較は、系統" not in unfiltered["text"]
    assert "データ品質と他事業者との比較は" in by_route["text"]
    same_definition = "他事業者との比較は、ここで指定した定時の幅ではなく、どの事業者にも共通の定時の定義で判定"
    assert same_definition in tolerance["text"]
    assert same_definition not in unfiltered["text"]


# The definition stamp's feed-quality figures: the period's completeness and
# clamp share, as the agencies board reads them.

_QUALITY_PASS = {
    "coverage_missing": None,
    "coverage_low": False,
    "clamp_missing": None,
    "clamp_high": False,
    "min_coverage_pct": 70.0,
    "max_clamp_pct": 5.0,
}


def _board_quality(row):
    """The stamp's figures for an agency, as its board row prints them."""
    return {
        "agency_id": row["agency_id"],
        "coverage_pct": row["coverage_pct"],
        "observed_trips": row["observed_trips"],
        "coverage_planned_trips": row["coverage_planned_trips"],
        "clamp_pct": row["clamp_pct"],
    }


@pytest.mark.asyncio
async def test_a_reports_stamp_states_the_coverage_and_clamp_share_the_board_reads(reports_client):
    """Coverage stops where the board stops it, at the newest day any agency
    has observations for, so another agency's later day counts this agency's
    missing one against it in the stamp as on the board. The board's own stamp
    states every agency's figures from its rows."""
    client, agency_id, pool = reports_client
    await _seed_two_day_agency(pool, agency_id, name="Behind", observed_days=["2026-04-01"])
    other = await _add_agency(pool, "Current")
    await _seed_two_day_agency(pool, other, name="Current", observed_days=["2026-04-01", "2026-04-02"])
    params = {"from": "2026-04-01", "to": "2026-04-02"}
    board = (await client.get("/api/network/summary", params=params)).json()
    rows = {r["agency_id"]: r for r in board["agencies"]}
    assert (rows[agency_id]["coverage_pct"], rows[agency_id]["comparable_reason"]) == (45.0, "coverage_low")

    url = f"/api/{agency_id}/reports/ranking?from=2026-04-01&to=2026-04-02"
    quality = (await client.get(url)).json()["definition"]["feed_quality"]
    assert quality == [{**_board_quality(rows[agency_id]), **_QUALITY_PASS, "coverage_low": True}]
    assert [q for q in board["definition"]["feed_quality"] if q["agency_id"] == agency_id] == quality
    assert [q["agency_id"] for q in board["definition"]["feed_quality"]] == sorted(rows)
    assert _preamble(await client.get(f"{url}&format=csv")).endswith(
        "; フィード品質（事業者全体）=観測カバー率 45.0%（70%未満）、異常値 0.0%"
    )


@pytest.mark.asyncio
async def test_a_reports_stamp_flags_a_high_clamp_share_in_the_gates_words(reports_client):
    client, agency_id, pool = reports_client
    await _seed_gated_agency(pool, agency_id, name="Noisy", strategy="static_join", delay_min=1, clamp=2000, **_DENSE)
    url = f"/api/{agency_id}/reports/on_time?from={_GATE_DAY}&to={_GATE_DAY}"

    quality = (await client.get(url)).json()["definition"]["feed_quality"]
    assert quality == [
        {
            "agency_id": agency_id,
            "coverage_pct": 90.0,
            "observed_trips": 900,
            "coverage_planned_trips": 1000,
            "clamp_pct": 10.0,
            **_QUALITY_PASS,
            "clamp_high": True,
        }
    ]
    assert _preamble(await client.get(f"{url}&format=csv")).endswith(
        "; フィード品質（事業者全体）=観測カバー率 90.0%（計画1000便中900便）、異常値 10.0%（5%超）"
    )


async def _seed_unplanned(pool, aid):
    """Dense observations on the gate's day, which no timetable plans."""
    await _set_ingest_strategy(pool, aid, "static_join")
    await _seed_observed_trips(pool, aid, [(_GATE_DAY, 900)])
    await _seed(pool, aid, dist=[(_GATE_DAY, 20000, 20000 * 60, 18000)], feed=(_GATE_DAY, 20000, 0))


async def _seed_unmatched(pool, aid):
    await _seed_gated_agency(pool, aid, name="Regex", strategy="aomori_regex", delay_min=1, **_DENSE)


async def _seed_unobserved(pool, aid):
    """A plan for the gate's day, and nothing the feed reported."""
    await _set_ingest_strategy(pool, aid, "static_join")
    await _seed_saved_plan(pool, aid, [(_GATE_DAY, 1000)])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("seed", "coverage_missing", "clamp_pct", "words"),
    [
        (_seed_unplanned, "no_plan", 0.0, "観測カバー率 —（期間に時刻表の計画なし）、異常値 0.0%"),
        (_seed_unmatched, "unmatched", 0.0, "観測カバー率 —（この配信の便は時刻表の便と照合できません）、異常値 0.0%"),
        (
            _seed_unobserved,
            "no_data",
            None,
            "観測カバー率 —（期間内の集計済みの観測なし）、異常値 —（期間内の集計済みの観測なし）",
        ),
    ],
    ids=["no-plan", "unmatched", "unobserved"],
)
async def test_a_reports_stamp_gives_the_reason_a_figure_cannot_be_computed(
    reports_client, seed, coverage_missing, clamp_pct, words
):
    """Never 0 or a guess: a figure that cannot be computed is empty beside
    the board's reason, and an agency with a plan but no observation reads no
    data, as the gate's first check does, not 0%."""
    client, agency_id, pool = reports_client
    await seed(pool, agency_id)
    url = f"/api/{agency_id}/reports/ranking?from={_GATE_DAY}&to={_GATE_DAY}"

    [quality] = (await client.get(url)).json()["definition"]["feed_quality"]
    assert (quality["coverage_pct"], quality["coverage_missing"], quality["coverage_low"]) == (
        None,
        coverage_missing,
        False,
    )
    assert (quality["observed_trips"], quality["coverage_planned_trips"]) == (None, None)
    assert (quality["clamp_pct"], quality["clamp_missing"]) == (clamp_pct, None if clamp_pct is not None else "no_data")
    assert _preamble(await client.get(f"{url}&format=csv")).endswith(f"; フィード品質（事業者全体）={words}")


@pytest.mark.asyncio
async def test_a_failed_plan_read_says_the_plan_could_not_be_read(reports_client, monkeypatch):
    """As on the board, a failure reading the plan leaves the stamp's coverage
    unreadable and the rest of the report standing."""
    from pipeline.reports import network

    client, agency_id, pool = reports_client
    await _seed_gated_agency(pool, agency_id, name="Dense", strategy="static_join", delay_min=1, **_DENSE)

    async def broken(*_args, **_kwargs):
        raise RuntimeError("simulated failure reading the plan")

    monkeypatch.setattr(network, "compute_service_delivered_by_agency", broken)
    resp = await client.get(f"/api/{agency_id}/reports/ranking?from={_GATE_DAY}&to={_GATE_DAY}")
    assert resp.status_code == 200
    [quality] = resp.json()["definition"]["feed_quality"]
    assert (quality["coverage_pct"], quality["coverage_missing"], quality["clamp_pct"]) == (None, "unreadable", 0.0)


@pytest.mark.asyncio
async def test_a_council_report_states_the_figures_its_verdict_reads_once(reports_client):
    """The council's stamp states the board's cached figures, the ones its
    verdict judges, so a change the cached board has not picked up yet never
    leaves the document with two coverages, and its own quality note gives
    way to the stamp's line."""
    client, agency_id, pool = reports_client
    await _seed_gated_agency(pool, agency_id, name="Dense", strategy="static_join", delay_min=1, clamp=300, **_DENSE)
    await client.get("/api/network/summary", params={"from": _GATE_DAY, "to": _GATE_DAY})
    await pool.execute("UPDATE agg_route_daily SET trips_observed = 400 WHERE agency_id = $1", agency_id)

    body = (await client.get(_council_url(agency_id))).json()
    assert body["comparability"]["coverage_pct"] == 90.0
    assert body["definition"]["feed_quality"] == [
        {
            "agency_id": agency_id,
            "coverage_pct": 90.0,
            "observed_trips": 900,
            "coverage_planned_trips": 1000,
            "clamp_pct": 1.5,
            **_QUALITY_PASS,
        }
    ]
    lines = body["text"].split("\n")
    assert "※フィード品質（事業者全体）: 観測カバー率 90.0%（計画1,000便中900便）、異常値 1.5%" in lines
    assert not any(line.startswith("※データ品質") for line in lines)


@pytest.mark.asyncio
async def test_a_council_report_with_a_verdict_reads_no_figures_of_its_own(reports_client, monkeypatch):
    """The verdict's board row already holds the figures, so the council
    report never pays for a read it would discard; another report reads them,
    and a council report without a verdict reads its own."""
    from api.routers import reports as reports_router
    from pipeline.reports import council, network

    client, agency_id, pool = reports_client
    await _seed_gated_agency(pool, agency_id, name="Dense", strategy="static_join", delay_min=1, **_DENSE)
    reads = []
    read = network.compute_agency_feed_quality

    async def recorded(conn, aid, from_date, to_date):
        reads.append(aid)
        return await read(conn, aid, from_date, to_date)

    monkeypatch.setattr(network, "compute_agency_feed_quality", recorded)
    monkeypatch.setattr(reports_router, "compute_agency_feed_quality", recorded)

    body = (await client.get(_council_url(agency_id))).json()
    assert body["comparability"] is not None
    assert body["definition"]["feed_quality"][0]["coverage_pct"] == 90.0
    assert reads == []

    await client.get(f"/api/{agency_id}/reports/on_time?from={_GATE_DAY}&to={_GATE_DAY}")
    assert reads == [agency_id]

    async def broken_board(*args, **kwargs):
        raise RuntimeError("simulated failure building the board")

    monkeypatch.setattr(council, "compute_network_summary", broken_board)
    body = (await client.get(_council_url(agency_id, extra="&routes=R1"))).json()
    assert body["comparability"] is None
    assert body["definition"]["feed_quality"][0]["coverage_pct"] == 90.0
    assert reads == [agency_id, agency_id]


@pytest.mark.asyncio
@pytest.mark.usefixtures("observed_basis")
async def test_council_summary_csv_carries_the_comparability_columns(reports_client):
    import csv
    import io

    client, agency_id, pool = reports_client
    other = await _add_agency(pool, "Sparse")
    await _seed_gated_agency(pool, agency_id, name="Dense", strategy="static_join", delay_min=1, **_DENSE)
    await _seed_gated_agency(pool, other, name="Sparse", strategy="static_join", delay_min=5, **_SPARSE)

    for aid, status in ((agency_id, ["はい", "", "90.0", "87.8", "91.8"]), (other, ["いいえ", "ci_wide", "90.0"])):
        resp = await client.get(_council_url(aid, extra="&format=csv"))
        assert resp.status_code == 200
        rows = list(csv.reader(io.StringIO(resp.text)))
        header_idx = rows.index(_COUNCIL_CSV_HEADER)
        data_row = rows[header_idx + 1]
        assert len(data_row) == len(_COUNCIL_CSV_HEADER)
        assert data_row[7 : 7 + len(status)] == status
        assert any(r[0].startswith("他事業者との比較: ") for r in rows[1:header_idx])
    gate = (await client.get(_council_url(other))).json()["comparability"]
    assert data_row[10:] == [str(gate["ci_low"]), str(gate["ci_high"])]


_CERT_CSV_HEADER = [
    "事業者名",
    "系統コード",
    "種別",
    "日付",
    "定刻",
    "実績時刻",
    "遅延(秒)",
    "記録した停留所",
    "始発の停留所",
]


@pytest.mark.asyncio
async def test_delay_certificate_excludes_at_threshold_includes_one_above(reports_client, ch_client, ch_async_client):
    """Core boundary check: a synthetic trip's dep_delay exactly AT the
    threshold must be excluded ("exceeds", not ">="); one second above must
    be included."""
    from api.main import app

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-06-20"
    threshold = 300
    await _seed_route(pool, agency_id, "RCERT", "平日", day, [threshold, threshold + 1])
    from tests.conftest import mirror_updates_to_ch

    mirror_updates_to_ch(ch_client, agency_id)

    resp = await client.get(f"/api/{agency_id}/reports/delay_certificate?from={day}&to={day}&threshold_sec={threshold}")
    assert resp.status_code == 200
    rows = resp.json()["rows"]
    cert_rows = [r for r in rows if r[1] == "RCERT"]
    delays = [r[6] for r in cert_rows]
    assert threshold not in delays
    assert (threshold + 1) in delays
    assert len(cert_rows) == 1


@pytest.mark.asyncio
async def test_delay_certificate_uses_default_threshold_when_omitted(reports_client, ch_client, ch_async_client):
    from api.main import app
    from pipeline.reports import DEFAULT_DELAY_CERTIFICATE_THRESHOLD_SEC

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-06-21"
    await _seed_route(
        pool,
        agency_id,
        "RDEF",
        "平日",
        day,
        [DEFAULT_DELAY_CERTIFICATE_THRESHOLD_SEC, DEFAULT_DELAY_CERTIFICATE_THRESHOLD_SEC + 1],
    )
    from tests.conftest import mirror_updates_to_ch

    mirror_updates_to_ch(ch_client, agency_id)

    resp = await client.get(f"/api/{agency_id}/reports/delay_certificate?from={day}&to={day}")
    assert resp.status_code == 200
    rows = [r for r in resp.json()["rows"] if r[1] == "RDEF"]
    assert len(rows) == 1
    assert rows[0][6] == DEFAULT_DELAY_CERTIFICATE_THRESHOLD_SEC + 1


@pytest.mark.asyncio
async def test_delay_certificate_row_shape_and_actual_time_shift(reports_client, ch_client, ch_async_client):
    """Row shape is (agency_name, route_code, service_type, date,
    scheduled_time, actual_time, dep_delay, stop_name, stop_is_first);
    actual_time is scheduled_time shifted by dep_delay seconds. _seed_route
    schedules every row at 10:00:00 and loads no timetable, so the stop is
    unknown."""
    from api.main import app

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-06-22"
    await _seed_route(pool, agency_id, "RSHIFT", "平日", day, [400])
    from tests.conftest import mirror_updates_to_ch

    mirror_updates_to_ch(ch_client, agency_id)

    resp = await client.get(f"/api/{agency_id}/reports/delay_certificate?from={day}&to={day}&threshold_sec=300")
    assert resp.status_code == 200
    rows = [r for r in resp.json()["rows"] if r[1] == "RSHIFT"]
    assert len(rows) == 1
    _agency_name, route_code, service_type, date_str, scheduled_time, actual_time, dep_delay, stop, first = rows[0]
    assert route_code == "RSHIFT"
    assert service_type == "平日"
    assert date_str == day
    assert scheduled_time == "10:00:00"
    assert dep_delay == 400
    assert actual_time == "10:06:40"  # 10:00:00 + 400s
    assert (stop, first) == (None, None)


@pytest.mark.asyncio
async def test_delay_certificate_marks_a_run_past_midnight_in_the_request_language(
    reports_client, ch_client, ch_async_client
):
    """The JSON rows follow the request's language; the CSV stays Japanese."""
    from api.main import app
    from tests.conftest import mirror_updates_to_ch

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-06-24"
    await _seed_route_at(pool, agency_id, "RMIDNIGHT", "平日", day, "23:50", [1200])
    mirror_updates_to_ch(ch_client, agency_id)
    url = f"/api/{agency_id}/reports/delay_certificate?from={day}&to={day}&threshold_sec=300"

    resp = await client.get(url, headers={"Accept-Language": "en"})
    assert resp.status_code == 200
    (row,) = [r for r in resp.json()["rows"] if r[1] == "RMIDNIGHT"]
    assert row[5] == "00:10:00 (+1 day)"

    csv_resp = await client.get(url + "&format=csv", headers={"Accept-Language": "en"})
    assert csv_resp.status_code == 200
    assert "00:10:00(+1日)" in csv_resp.text


@pytest.mark.asyncio
async def test_delay_certificate_csv_export(reports_client, ch_client, ch_async_client):
    import csv
    import io

    from api.main import app

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-06-23"
    await _seed_route(pool, agency_id, "RCSV", "平日", day, [400])
    from tests.conftest import mirror_updates_to_ch

    mirror_updates_to_ch(ch_client, agency_id)

    resp = await client.get(
        f"/api/{agency_id}/reports/delay_certificate?from={day}&to={day}&threshold_sec=300&format=csv"
    )
    assert resp.status_code == 200
    # The saved file is named for what the page calls it, a delay record.
    assert resp.headers["content-disposition"] == f'attachment; filename="delay_record_{day}_{day}.csv"'
    rows = list(csv.reader(io.StringIO(resp.text)))
    header_idx = rows.index(_CERT_CSV_HEADER)
    data = [r for r in rows[header_idx + 1 :] if r and r[1] == "RCSV"]
    assert len(data) == 1
    assert data[0][6] == "400"


@pytest.mark.asyncio
async def test_delay_certificate_csv_export_includes_threshold_footnote(reports_client, ch_client, ch_async_client):
    import csv
    import io

    from api.main import app

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-06-26"
    await _seed_route(pool, agency_id, "RFOOT", "平日", day, [400])
    from tests.conftest import mirror_updates_to_ch

    mirror_updates_to_ch(ch_client, agency_id)

    resp = await client.get(
        f"/api/{agency_id}/reports/delay_certificate?from={day}&to={day}&threshold_sec=300&format=csv"
    )
    assert resp.status_code == 200
    rows = list(csv.reader(io.StringIO(resp.text)))
    header_idx = rows.index(_CERT_CSV_HEADER)
    footnote_cells = [r[0] for r in rows[1:header_idx]]
    assert any("300" in c for c in footnote_cells)


@pytest.mark.asyncio
async def test_delay_certificate_reports_the_total_beyond_the_row_cap(reports_client, ch_client, ch_async_client):
    """`limit` caps the rows, never the count: rows_total, the summary text
    and the CSV footnotes all give how many trips qualified, and say only the
    first ones are listed."""
    import csv
    import io

    from api.main import app
    from tests.conftest import mirror_updates_to_ch

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-06-24"
    await _seed_route(pool, agency_id, "RCAP", "平日", day, [400, 500, 600])
    mirror_updates_to_ch(ch_client, agency_id)
    url = f"/api/{agency_id}/reports/delay_certificate?from={day}&to={day}&threshold_sec=300"

    capped = (await client.get(f"{url}&limit=2")).json()
    assert len(capped["rows"]) == 2
    assert capped["rows_total"] == 3
    assert capped["text"] == (
        f"遅延300秒超の便: 3件（日付順の先頭2件を表示。残りは期間を絞って確認できます）\n{_CERT_STAMP}"
    )

    whole = (await client.get(url)).json()
    assert len(whole["rows"]) == 3
    assert whole["rows_total"] == 3
    assert whole["text"] == f"遅延300秒超の便: 3件\n{_CERT_STAMP}"

    resp = await client.get(f"{url}&limit=2&format=csv")
    rows = list(csv.reader(io.StringIO(resp.text)))
    header_idx = rows.index(_CERT_CSV_HEADER)
    assert "該当3件のうち、日付順の先頭2件のみを掲載しています。残りは期間を絞って出力してください。" in [
        r[0] for r in rows[1:header_idx]
    ]
    assert len(rows[header_idx + 1 :]) == 2


@pytest.mark.asyncio
async def test_delay_certificate_uses_origin_stop_delay_per_trip(reports_client, ch_client, ch_async_client):
    """A single trip_id spans many stop events; compute_delay_certificate
    must collapse them to ONE row per (trip_id, date) using the origin
    stop's (lowest stop_sequence) departure delay, not emit one row per
    stop event."""
    from datetime import datetime, time

    from api.main import app
    from tests.conftest import mirror_updates_to_ch

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-06-27"
    trip_id = f"RMULTI-{day}-trip-0"
    async with pool.acquire() as conn:
        # stop_sequence=1 (origin): dep_delay=400, exceeds the 300s threshold.
        # stop_sequence=2 (a later stop on the same trip): dep_delay=100,
        # which alone would NOT exceed the threshold.
        for seq, delay in [(1, 400), (2, 100)]:
            await conn.execute(
                "INSERT INTO updates "
                "(agency_id, trip_id, route_code, service_type, scheduled_time, "
                " stop_sequence, dep_delay, captured_at, file_name) "
                "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)",
                agency_id,
                trip_id,
                "RMULTI",
                "平日",
                time(10, 0),
                seq,
                delay,
                datetime.fromisoformat(f"{day}T10:{seq:02d}:00"),
                f"test/RMULTI/{day}/{seq}.pb",
            )
    mirror_updates_to_ch(ch_client, agency_id)

    resp = await client.get(f"/api/{agency_id}/reports/delay_certificate?from={day}&to={day}&threshold_sec=300")
    assert resp.status_code == 200
    rows = [r for r in resp.json()["rows"] if r[1] == "RMULTI"]
    assert len(rows) == 1
    assert rows[0][6] == 400  # origin stop's dep_delay, not the later stop's


@pytest.mark.asyncio
async def test_delay_certificate_rejects_on_time_only_params(reports_client):
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/delay_certificate?early_tolerance_sec=60")
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_threshold_sec_rejected_for_non_delay_certificate_report(reports_client):
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/on_time?threshold_sec=100")
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_delay_certificate_requires_a_clickhouse_client():
    """Unlike every other report in this package, delay_certificate has no
    fast path at all -- it must raise rather than silently return an empty
    export when no ClickHouse client is available."""
    from pipeline.reports.council import compute_delay_certificate

    with pytest.raises(RuntimeError):
        await compute_delay_certificate(1, object(), object(), None)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_council_summary_degrades_is_stale_when_clickhouse_freshness_probe_fails(reports_client, ch_client):
    """Same degrade shape as pipeline.reports.network.compute_network_summary:
    a ClickHouse hiccup on the freshness-only probe must not fail the whole
    report -- is_stale degrades to False (agg_day, None) rather than 500ing
    the on-time/service-delivered numbers, which come entirely from Postgres."""
    from datetime import date

    from api.range import RangeCtx
    from pipeline.reports.council import compute_council_summary

    _client, agency_id, pool = reports_client
    day = "2026-06-16"
    await _seed_route(pool, agency_id, "R1", "平日", day, [30] * 25)
    _run_analyze(agency_id, ch_client)

    class _BrokenCh:
        async def query(self, *args, **kwargs):
            raise RuntimeError("simulated ClickHouse outage")

    ctx = RangeCtx(from_date=date(2026, 6, 16), to_date=date(2026, 6, 16))
    async with pool.acquire() as conn:
        payload = await compute_council_summary(agency_id, ctx, conn, _BrokenCh())
    assert payload["on_time_pct"] == 100.0
    assert payload["is_stale"] is False


@pytest.mark.asyncio
async def test_report_carries_scope_applied(reports_client):
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/ranking")
    assert resp.status_code == 200
    assert resp.json()["scope_applied"]["routes"] is True
    assert resp.json()["scope_applied"]["late"] is False


@pytest.mark.asyncio
async def test_scope_late_is_ignored_where_a_report_has_no_tolerance(reports_client):
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/ranking?late=180")
    assert resp.status_code == 200
    assert resp.json()["scope_applied"]["late"] is False


@pytest.mark.asyncio
async def test_scope_late_sets_the_on_time_tolerance(reports_client):
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/on_time?late=180&early=30")
    assert resp.status_code == 200
    body = resp.json()
    assert body["definition"]["late_tolerance_sec"] == 180
    assert body["definition"]["early_tolerance_sec"] == 30
    assert body["scope_applied"]["late"] is True


@pytest.mark.asyncio
async def test_scope_late_and_the_explicit_tolerance_together_are_a_400(reports_client):
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/on_time?late=180&late_tolerance_sec=60")
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_hour_with_time_band_is_a_422(reports_client):
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/ranking?hour=7&time_band=morning")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_scope_late_leaves_the_worst_5min_threshold_alone(reports_client):
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/worst_5min?late=60")
    assert resp.status_code == 200
    body = resp.json()
    assert body["definition"]["late_tolerance_sec"] == 300
    assert body["scope_applied"]["late"] is False


@pytest.mark.asyncio
async def test_ranking_leaves_out_groups_with_few_observations_unless_asked(reports_client, ch_client):
    """A special-day variant with a few dozen observations must not top a
    ranking of routes with hundreds; include_sparse brings it back."""
    from pipeline.reports.rankings import RANKING_MIN_SAMPLES

    client, agency_id, pool = reports_client
    day = "2026-05-06"
    await _seed_route(pool, agency_id, "SPARSE", "平日", day, [900] * 30)
    await _seed_route(pool, agency_id, "SOLID", "平日", day, [60] * RANKING_MIN_SAMPLES)
    _run_analyze(agency_id, ch_client)

    default = (await client.get(f"/api/{agency_id}/reports/ranking?from={day}&to={day}")).json()
    assert [r[0] for r in default["rows"]] == ["SOLID"]
    assert default["rows_total"] == 1
    assert default["reliable_min_samples"] == RANKING_MIN_SAMPLES

    sparse = (await client.get(f"/api/{agency_id}/reports/ranking?from={day}&to={day}&include_sparse=1")).json()
    assert [r[0] for r in sparse["rows"]] == ["SPARSE", "SOLID"]
    assert sparse["rows_total"] == 2


@pytest.mark.asyncio
async def test_ranking_counts_every_ranked_group_beyond_the_limit(reports_client, ch_client):
    client, agency_id, pool = reports_client
    day = "2026-05-07"
    for code in ("A1", "A2", "A3"):
        await _seed_route(pool, agency_id, code, "平日", day, [120] * 25)
    _run_analyze(agency_id, ch_client)
    data = (await client.get(f"/api/{agency_id}/reports/ranking?from={day}&to={day}&include_sparse=1&limit=2")).json()
    assert len(data["rows"]) == 2
    assert data["rows_total"] == 3


@pytest.mark.asyncio
async def test_compare_ranking_counts_every_compared_route_beyond_the_limit(reports_client, ch_client):
    client, agency_id, pool = reports_client
    for code in ("C1", "C2", "C3"):
        await _seed_route(pool, agency_id, code, "平日", "2026-05-19", [120] * 15)
        await _seed_route(pool, agency_id, code, "土日祝", "2026-05-23", [360] * 15)
    _run_analyze(agency_id, ch_client)
    data = (await client.get(f"/api/{agency_id}/reports/compare_ranking?from=2026-05-18&to=2026-05-24&limit=2")).json()
    assert len(data["rows"]) == 2
    assert data["rows_total"] == 3


@pytest.mark.asyncio
async def test_live_compare_ranking_counts_every_compared_route_beyond_the_limit(
    reports_client, ch_client, ch_async_client
):
    from api.main import app
    from tests.conftest import mirror_updates_to_ch

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    for code in ("L1", "L2", "L3"):
        await _seed_route_at(pool, agency_id, code, "平日", "2026-05-19", "12:30", [120] * 15)
        await _seed_route_at(pool, agency_id, code, "土日祝", "2026-05-23", "12:30", [300] * 15)
    mirror_updates_to_ch(ch_client, agency_id)
    url = f"/api/{agency_id}/reports/compare_ranking?from=2026-05-18&to=2026-05-24&time_band=noon&limit=2"
    data = (await client.get(url)).json()
    assert len(data["rows"]) == 2
    assert data["rows_total"] == 3


@pytest.mark.asyncio
async def test_non_ranking_reports_carry_no_ranking_counts(reports_client):
    client, agency_id, _ = reports_client
    data = (await client.get(f"/api/{agency_id}/reports/worst_5min")).json()
    assert data["rows_total"] is None
    assert data["reliable_min_samples"] is None
    assert data["compare_summary"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("tolerance", ["", "&late_tolerance_sec=120"])
@pytest.mark.parametrize("path", ["agg", "live"])
async def test_on_time_lists_the_least_punctual_routes_first_and_counts_every_route(
    reports_client, ch_client, ch_async_client, path, tolerance
):
    """The list opens on the routes that most need attention and counts every
    route it ranked, so the ones past the limit stay reachable; order=best
    turns it around. Each way compute_on_time reads (the exact column, the
    histogram window, and both live scans) ranks the whole set."""
    client, agency_id, pool = reports_client
    day = "2026-05-14"
    for code, delays in (("OT_HI", [0] * 25), ("OT_LO", [0] * 10 + [600] * 15), ("OT_MID", [0] * 20 + [600] * 5)):
        await _seed_route_at(pool, agency_id, code, "平日", day, "08:00", delays)
    band = await _load_for_path(path, agency_id, ch_client, ch_async_client)
    url = f"/api/{agency_id}/reports/on_time?from={day}&to={day}{band}{tolerance}&limit=2"

    worst = (await client.get(url)).json()
    assert [r[0] for r in worst["rows"]] == ["OT_LO", "OT_MID"]
    assert worst["rows_total"] == 3
    assert worst["reliable_min_samples"] is None

    best = (await client.get(url + "&order=best")).json()
    assert [r[0] for r in best["rows"]] == ["OT_HI", "OT_MID"]
    assert best["rows_total"] == 3


@pytest.mark.asyncio
async def test_order_applies_only_to_the_on_time_list(reports_client):
    client, agency_id, _ = reports_client
    assert (await client.get(f"/api/{agency_id}/reports/ranking?order=best")).status_code == 400
    assert (await client.get(f"/api/{agency_id}/reports/on_time?order=sideways")).status_code == 422


@pytest.mark.asyncio
async def test_live_ranking_applies_the_same_observation_floor(reports_client, ch_client, ch_async_client):
    from api.main import app
    from pipeline.reports.rankings import RANKING_MIN_SAMPLES
    from tests.conftest import mirror_updates_to_ch

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-05-11"
    await _seed_route_at(pool, agency_id, "SPARSE", "平日", day, "08:00", [900] * 30)
    await _seed_route_at(pool, agency_id, "SOLID", "平日", day, "08:00", [60] * RANKING_MIN_SAMPLES)
    mirror_updates_to_ch(ch_client, agency_id)

    url = f"/api/{agency_id}/reports/ranking?from={day}&to={day}&time_band=morning"
    default = (await client.get(url)).json()
    assert [r[0] for r in default["rows"]] == ["SOLID"]
    sparse = (await client.get(url + "&include_sparse=1&limit=1")).json()
    assert [r[0] for r in sparse["rows"]] == ["SPARSE"]
    assert sparse["rows_total"] == 2


@pytest.mark.asyncio
async def test_include_sparse_is_rejected_outside_the_rankings(reports_client):
    client, agency_id, _ = reports_client
    resp = await client.get(f"/api/{agency_id}/reports/on_time?include_sparse=1")
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_the_service_filter_reads_the_agencys_timetable_days(reports_client, ch_client, ch_async_client):
    """The observations carry the feed's own service_id, or nothing at all for
    a trip the feed never matched, so no row says 平日. The filter keeps the
    dates the agency's calendar runs each timetable (here the weekday rule: no
    calendar is loaded), on the aggregate path and on the ClickHouse live path
    alike."""
    from api.main import app

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    await _seed_route(pool, agency_id, "RW", "11_平日(共通)", "2026-05-11", [120] * 25)  # Monday
    await _seed_route(pool, agency_id, "RW", "", "2026-05-16", [600] * 25)  # Saturday
    await _seed_route(pool, agency_id, "RW", "", "2026-05-17", [300] * 25)  # Sunday
    _run_analyze(agency_id, ch_client)

    async def ranked(service: str, **extra: str) -> list[tuple]:
        params = {"from": "2026-05-11", "to": "2026-05-17", "include_sparse": "1", "service": service, **extra}
        resp = await client.get(f"/api/{agency_id}/reports/ranking", params=params)
        assert resp.status_code == 200, resp.text
        return sorted((r[0], float(r[2]), r[5]) for r in resp.json()["rows"])

    for extra in ({}, {"time_band": "forenoon"}):
        assert await ranked("平日", **extra) == [("RW", 2.0, 25)]
        assert await ranked("土曜", **extra) == [("RW", 10.0, 25)]
        assert await ranked("日祝", **extra) == [("RW", 5.0, 25)]
        # Both weekend days carry the same (empty) service_type, so they pool.
        assert await ranked("土日祝", **extra) == [("RW", 7.5, 50)]


@pytest.mark.asyncio
async def test_route_lists_leave_out_retired_codes_unless_asked(reports_client):
    """A code the current timetable lacks, last seen weeks before the data
    ends, is a renumbered route: the lists leave it out, say how many of their
    rows it is, and keep it on request."""
    client, agency_id, pool = reports_client
    await pool.execute("INSERT INTO static_routes (agency_id, route_id) VALUES ($1, '100')", agency_id)
    await seed_observed_route(pool, agency_id, "100", "2026-09-24", "2026-10-23")
    await seed_observed_route(pool, agency_id, "OLD", "2026-09-24", "2026-09-30")
    window = "from=2026-09-24&to=2026-10-23"

    for report in ("ranking", "ranking_best", "on_time", "worst_5min", "route_delay"):
        resp = await client.get(f"/api/{agency_id}/reports/{report}?{window}")
        assert resp.status_code == 200, (report, resp.text)
        body = resp.json()
        assert [r[0] for r in body["rows"]] == ["100"], report
        assert body["retired_rows"] == 1, report

    # A routes filter that already keeps the retired code out leaves the list
    # none to count.
    filtered = (await client.get(f"/api/{agency_id}/reports/ranking?{window}&routes=100")).json()
    assert [r[0] for r in filtered["rows"]] == ["100"]
    assert filtered["retired_rows"] == 0

    kept = (await client.get(f"/api/{agency_id}/reports/ranking?{window}&include_retired=1")).json()
    assert {r[0] for r in kept["rows"]} == {"100", "OLD"}
    assert kept["retired_rows"] == 1

    # The on-time count is of the routes it lists, retired codes only when kept.
    on_time = (await client.get(f"/api/{agency_id}/reports/on_time?{window}")).json()
    assert on_time["rows_total"] == 1
    on_time_kept = (await client.get(f"/api/{agency_id}/reports/on_time?{window}&include_retired=1")).json()
    assert {r[0] for r in on_time_kept["rows"]} == {"100", "OLD"}
    assert on_time_kept["rows_total"] == 2

    trend = (await client.get(f"/api/{agency_id}/reports/trend?{window}")).json()
    assert trend["retired_rows"] is None


@pytest.mark.asyncio
async def test_the_compare_answer_reads_the_routes_its_list_keeps(reports_client):
    """Past the list's limit, but a retired code only when the list keeps it;
    its days are those any of the routes ran, not their sum."""
    client, agency_id, pool = reports_client
    await pool.execute("INSERT INTO static_routes (agency_id, route_id) VALUES ($1, '100')", agency_id)
    await seed_observed_route(pool, agency_id, "100", "2026-09-24", "2026-10-23")
    await seed_observed_route(pool, agency_id, "OLD", "2026-09-24", "2026-09-30")
    url = f"/api/{agency_id}/reports/compare_ranking?from=2026-09-24&to=2026-10-23&limit=1"

    default = (await client.get(url)).json()
    kept = (await client.get(f"{url}&include_retired=1")).json()

    assert (default["compare_summary"]["routes"], default["rows_total"]) == (1, 1)
    assert (kept["compare_summary"]["routes"], kept["rows_total"], len(kept["rows"])) == (2, 2, 1)
    assert kept["compare_summary"]["weekday_samples"] > default["compare_summary"]["weekday_samples"]
    for side in ("weekday_days", "weekend_days"):
        assert kept["compare_summary"][side] == default["compare_summary"][side] > 0
    assert kept["compare_summary"]["even"] == 2


@pytest.mark.asyncio
async def test_keeping_retired_codes_adds_only_them(reports_client):
    """Both modes list the same current routes: keeping retired codes adds the
    ones ranked among them and nothing else, whatever the agency's whole
    retired set holds."""
    client, agency_id, pool = reports_client
    await pool.execute(
        "INSERT INTO static_routes (agency_id, route_id) VALUES ($1, 'C1'), ($1, 'C2')",
        agency_id,
    )
    await seed_observed_route(pool, agency_id, "C1", "2026-09-24", "2026-10-23", delay=900)
    await seed_observed_route(pool, agency_id, "OLD_A", "2026-09-24", "2026-09-30", delay=600)
    await seed_observed_route(pool, agency_id, "C2", "2026-09-24", "2026-10-23", delay=500)
    await seed_observed_route(pool, agency_id, "OLD_B", "2026-09-24", "2026-09-30", delay=100)
    window = "from=2026-09-24&to=2026-10-23&include_sparse=1"

    # Worst first: C1, OLD_A, C2, OLD_B. One current route is C1; nothing
    # retired ranks above it.
    left = (await client.get(f"/api/{agency_id}/reports/ranking?{window}&limit=1")).json()
    kept = (await client.get(f"/api/{agency_id}/reports/ranking?{window}&limit=1&include_retired=1")).json()
    assert [r[0] for r in left["rows"]] == ["C1"]
    assert [r[0] for r in kept["rows"]] == ["C1"]
    assert left["retired_rows"] == kept["retired_rows"] == 0

    # Two current routes reach past OLD_A, which keeping adds, and not past C2.
    left = (await client.get(f"/api/{agency_id}/reports/ranking?{window}&limit=2")).json()
    kept = (await client.get(f"/api/{agency_id}/reports/ranking?{window}&limit=2&include_retired=1")).json()
    assert [r[0] for r in left["rows"]] == ["C1", "C2"]
    assert [r[0] for r in kept["rows"]] == ["C1", "OLD_A", "C2"]
    assert left["retired_rows"] == kept["retired_rows"] == 1
    assert left["rows_total"] == 2
    assert kept["rows_total"] == 4


@pytest.mark.asyncio
async def test_delay_certificate_tells_a_day_without_data_from_one_without_late_departures(
    reports_client, ch_client, ch_async_client
):
    """No late departure and no data at all both list nothing; `observed`
    tells the passenger which, since "nothing left late" would be false for
    a day the feed never reported."""
    from api.main import app

    client, agency_id, pool = reports_client
    app.state.ch_client = ch_async_client
    day = "2026-06-20"
    await _seed_route(pool, agency_id, "RCERT", "平日", day, [0, 30])
    from tests.conftest import mirror_updates_to_ch

    mirror_updates_to_ch(ch_client, agency_id)

    on_time = (await client.get(f"/api/{agency_id}/reports/delay_certificate?from={day}&to={day}&routes=RCERT")).json()
    assert on_time["rows"] == []
    assert on_time["observed"] is True

    empty = (
        await client.get(f"/api/{agency_id}/reports/delay_certificate?from=2026-06-21&to=2026-06-21&routes=RCERT")
    ).json()
    assert empty["rows"] == []
    assert empty["observed"] is False
    # The staff summary says the same, never "no trip exceeded the threshold".
    assert empty["text"] == f"この期間・条件のリアルタイムデータはありません。\n{_CERT_STAMP}"
    assert on_time["text"] == f"遅延300秒超の便はありませんでした。\n{_CERT_STAMP}"

    ranking = (await client.get(f"/api/{agency_id}/reports/trend?from={day}&to={day}")).json()
    assert ranking["observed"] is None


@pytest.mark.asyncio
async def test_route_lists_leave_out_zero_delay_routes_unless_asked(reports_client):
    """A route whose feed reports every departure exactly on time says nothing
    about punctuality: the lists leave it out rather than rank it first, say
    how many of their rows it is, and keep it on request."""
    client, agency_id, pool = reports_client
    await seed_observed_route(pool, agency_id, "LATE", "2026-09-24", "2026-10-23", delay=400)
    await seed_observed_route(pool, agency_id, "PUNCTUAL", "2026-09-24", "2026-10-23", delay=30)
    await seed_observed_route(pool, agency_id, "ECHO", "2026-09-24", "2026-10-23", delay=0)
    window = "from=2026-09-24&to=2026-10-23"

    for report in ("ranking", "ranking_best", "on_time", "route_delay"):
        resp = await client.get(f"/api/{agency_id}/reports/{report}?{window}")
        assert resp.status_code == 200, (report, resp.text)
        body = resp.json()
        assert "ECHO" not in [r[0] for r in body["rows"]], report
        assert body["zero_delay_rows"] == 1, report
        assert body["retired_rows"] == 0, report

    best = (await client.get(f"/api/{agency_id}/reports/ranking_best?{window}")).json()
    assert [r[0] for r in best["rows"]] == ["PUNCTUAL", "LATE"]
    assert best["rows_total"] == 2

    kept = (await client.get(f"/api/{agency_id}/reports/ranking_best?{window}&include_zero_delay=1")).json()
    assert [r[0] for r in kept["rows"]] == ["ECHO", "PUNCTUAL", "LATE"]
    assert kept["zero_delay_rows"] == 1
    assert kept["rows_total"] == 3

    on_time = (await client.get(f"/api/{agency_id}/reports/on_time?{window}&include_zero_delay=1")).json()
    assert "ECHO" in [r[0] for r in on_time["rows"]]
    # The on-time count leaves the zero-delay route out the same way.
    assert on_time["rows_total"] == 3
    assert (await client.get(f"/api/{agency_id}/reports/on_time?{window}")).json()["rows_total"] == 2

    trend = (await client.get(f"/api/{agency_id}/reports/trend?{window}")).json()
    assert trend["zero_delay_rows"] is None
    refused = await client.get(f"/api/{agency_id}/reports/trend?{window}&include_zero_delay=1")
    assert refused.status_code == 400


@pytest.mark.asyncio
async def test_each_kept_reason_adds_only_its_own_routes(reports_client):
    """Retired and zero-delay codes are left out under their own toggles: every
    combination lists the same current routes, each toggle adds only the rows
    its count names, and a retired code that also reads zero counts once."""
    client, agency_id, pool = reports_client
    await pool.execute(
        "INSERT INTO static_routes (agency_id, route_id) VALUES ($1, 'C1'), ($1, 'C2'), ($1, 'ZERO')",
        agency_id,
    )
    await seed_observed_route(pool, agency_id, "ZERO", "2026-09-24", "2026-10-23", delay=0)
    await seed_observed_route(pool, agency_id, "BOTH", "2026-09-24", "2026-09-30", delay=0)
    await seed_observed_route(pool, agency_id, "C1", "2026-09-24", "2026-10-23", delay=100)
    await seed_observed_route(pool, agency_id, "OLD", "2026-09-24", "2026-09-30", delay=200)
    await seed_observed_route(pool, agency_id, "C2", "2026-09-24", "2026-10-23", delay=300)
    window = "from=2026-09-24&to=2026-10-23&include_sparse=1&limit=2"

    # Best first: BOTH and ZERO tie at 0 and break on the code, then C1, OLD, C2.
    expected = {
        "": (["C1", "C2"], 2),
        "&include_retired=1": (["BOTH", "C1", "OLD", "C2"], 4),
        "&include_zero_delay=1": (["ZERO", "C1", "C2"], 3),
        "&include_retired=1&include_zero_delay=1": (["BOTH", "ZERO", "C1", "OLD", "C2"], 5),
    }
    for toggles, (codes, total) in expected.items():
        body = (await client.get(f"/api/{agency_id}/reports/ranking_best?{window}{toggles}")).json()
        assert [r[0] for r in body["rows"]] == codes, toggles
        assert body["rows_total"] == total, toggles
        assert body["retired_rows"] == 2, toggles
        assert body["zero_delay_rows"] == 1, toggles


# The definition stamp's prediction validations: the newest recorded for each
# agency of the scope, whatever the report's own dates.


async def _record_validation(pool, agency_id, from_date, to_date, kept_on_time, observed_on_time):
    await pool.execute(
        "INSERT INTO prediction_validations (agency_id, from_date, to_date, report_schema, early_tolerance_sec, "
        "late_tolerance_sec, stop_events, compared, kept_on_time, observed_on_time) "
        "VALUES ($1, $2, $3, 2, 60, 300, 1000, 800, $4, $5)",
        agency_id,
        date.fromisoformat(from_date),
        date.fromisoformat(to_date),
        kept_on_time,
        observed_on_time,
    )


def _validation(agency_id, from_date, to_date, offset):
    return {
        "agency_id": agency_id,
        "from_date": from_date,
        "to_date": to_date,
        "early_tolerance_sec": 60,
        "late_tolerance_sec": 300,
        "on_time_offset_pt": offset,
    }


@pytest.mark.asyncio
async def test_a_reports_stamp_states_its_agencys_newest_validation(reports_client):
    """The newest ends latest, and of those is the longest; the report's own
    dates need not fall in it. Another agency's validation is not this
    report's."""
    client, agency_id, pool = reports_client
    other = await _add_agency(pool, "Other")
    await _record_validation(pool, agency_id, "2026-11-01", "2026-11-07", 700, 600)
    await _record_validation(pool, agency_id, "2026-11-15", "2026-11-21", 700, 600)
    await _record_validation(pool, agency_id, "2026-11-13", "2026-11-21", 640, 600)
    await _record_validation(pool, other, "2026-11-22", "2026-11-28", 700, 600)
    url = f"/api/{agency_id}/reports/ranking?from=2026-05-18&to=2026-05-18"

    definition = (await client.get(url)).json()["definition"]
    assert definition["prediction_validations"] == [_validation(agency_id, "2026-11-13", "2026-11-21", 5.0)]
    assert (
        "; 予測値の検証=運行日2026-11-13〜2026-11-21で、予測値で求めた定時率は観測した通過時刻で求めたものより"
        "5.0ポイント高い（定時：定刻から5分以内の遅れと1分以内の早発）; 算出方法の説明="
    ) in _preamble(await client.get(f"{url}&format=csv"))


@pytest.mark.asyncio
async def test_the_boards_stamp_states_each_listed_agencys_validation(reports_client):
    """A deleted agency is off the board, and so is its validation; its own
    scope still reads it."""
    from pipeline.reports.definition import _read_validations

    client, agency_id, pool = reports_client
    other = await _add_agency(pool, "Other")
    await _record_validation(pool, agency_id, "2026-11-13", "2026-11-21", 640, 600)
    await _record_validation(pool, other, "2026-11-13", "2026-11-21", 600, 640)
    params = {"from": "2026-05-18", "to": "2026-05-18"}
    invalidate_network_summary()
    board = (await client.get("/api/network/summary", params=params)).json()["definition"]
    assert board["prediction_validations"] == [
        _validation(agency_id, "2026-11-13", "2026-11-21", 5.0),
        _validation(other, "2026-11-13", "2026-11-21", -5.0),
    ]

    await pool.execute("UPDATE agencies SET deleted_at = now() WHERE agency_id = $1", other)
    invalidate_network_summary()
    board = (await client.get("/api/network/summary", params=params)).json()["definition"]
    assert [check["agency_id"] for check in board["prediction_validations"]] == [agency_id]
    async with pool.acquire() as conn:
        assert [check.agency_id for check in await _read_validations(conn, other)] == [other]

"""``GET /api/{agency_id}/annotations``: the automatic kinds read from their
sources at request time, beside the notes admins stored, for an agency's charts."""

from datetime import date, timedelta

import httpx
import pytest
from httpx import ASGITransport

from tests.conftest import _test_pool

_FROM, _TO = date(2026, 8, 1), date(2026, 8, 14)
_RANGE = f"from={_FROM}&to={_TO}"


@pytest.fixture
async def client(apply_schema):
    from api.main import app

    pool = await _test_pool()
    app.state.pool = pool
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    await pool.close()


@pytest.fixture
async def agency(aconn) -> int:
    agency_id = await aconn.fetchval(
        "INSERT INTO agencies (agency_name, feed_url) VALUES ('hiroshima', 'http://h/rt') RETURNING agency_id"
    )
    await aconn.execute("INSERT INTO static_routes (agency_id, route_id) VALUES ($1, 'R1')", agency_id)
    day = _FROM
    while day <= _TO:
        version = "gtfs_static_20260701" if day < date(2026, 8, 10) else "gtfs_static_20260805"
        await aconn.execute(
            "INSERT INTO agg_schedule_revision_daily (agency_id, date, static_version_id) VALUES ($1, $2, $3)",
            agency_id,
            day,
            version,
        )
        day += timedelta(days=1)
    await aconn.execute(
        "INSERT INTO agency_weather_stations (agency_id, station_id, station_name) VALUES ($1, '67437', '広島')",
        agency_id,
    )
    await aconn.executemany(
        "INSERT INTO weather_daily_observations (station_id, obs_date, precip_mm, source) "
        "VALUES ('67437', $1, $2, 'jma_amedas')",
        [(date(2026, 8, 6), 32.54), (date(2026, 8, 7), 19.5), (date(2026, 8, 8), None), (date(2026, 8, 9), 20.0)],
    )
    # (raw polls, archive rows, live rows, deduplicated samples) per day.
    feed = {}
    day = _FROM - timedelta(days=28)
    while day <= _TO:
        feed[day] = (1000, 1000, 0, 1000)
        day += timedelta(days=1)
    feed[date(2026, 8, 5)] = (300, 300, 0, 300)
    # Live-sampled: sparse by how it was collected, not a feed outage.
    feed[date(2026, 8, 12)] = (200, 20, 180, 200)
    await aconn.executemany(
        "INSERT INTO agg_feed_health (agency_id, date, raw_samples, clamp_count, archive_rows, live_rows) "
        "VALUES ($1, $2, $3, 0, $4, $5)",
        [(agency_id, d, raw, archive, live) for d, (raw, archive, live, _n) in feed.items()],
    )
    await aconn.executemany(
        "INSERT INTO agg_daily_trend (agency_id, date, route_code, service_type, avg_min, samples, sum_delay_sec) "
        "VALUES ($1, $2, $3, '', 1.0, $4, $4 * 60)",
        [
            (agency_id, d, route, part)
            for d, (*_rest, n) in feed.items()
            for route, part in (("R1", n // 2), ("R2", n - n // 2))
        ],
    )
    await aconn.executemany(
        "INSERT INTO annotations (agency_id, scope, scope_id, start_date, end_date, title, body) "
        "VALUES ($1, $2, $3, $4, $5, $6, $7)",
        [
            (agency_id, "agency", None, date(2026, 8, 5), date(2026, 8, 7), "平和記念式典 交通規制", "市中心部"),
            (agency_id, "route", "R1", date(2026, 8, 6), date(2026, 8, 6), "R1 迂回", ""),
            (agency_id, "route", "R2", date(2026, 8, 6), date(2026, 8, 6), "R2 迂回", ""),
            (agency_id, "agency", None, date(2026, 7, 1), date(2026, 7, 2), "範囲外", ""),
        ],
    )
    return agency_id


def _brief(body: dict) -> list[tuple]:
    return [
        (a["kind"], a["start_date"], a["end_date"], a["scope"], a["scope_id"], a["title"], a["value"])
        for a in body["annotations"]
    ]


@pytest.mark.asyncio
async def test_every_kind_is_merged_by_start_date_with_the_route_notes_of_the_route_asked_for(client, agency):
    r = await client.get(f"/api/{agency}/annotations?{_RANGE}&route=R1")
    assert r.status_code == 200
    assert _brief(r.json()) == [
        ("note", "2026-08-05", "2026-08-07", "agency", None, "平和記念式典 交通規制", None),
        ("feed_outage", "2026-08-05", "2026-08-05", "agency", None, None, 30.0),
        ("note", "2026-08-06", "2026-08-06", "route", "R1", "R1 迂回", None),
        ("weather_extreme", "2026-08-06", "2026-08-06", "agency", None, None, 32.5),
        ("weather_extreme", "2026-08-09", "2026-08-09", "agency", None, None, 20.0),
        ("timetable_version", "2026-08-10", "2026-08-10", "agency", None, "gtfs_static_20260805", None),
        ("holiday", "2026-08-11", "2026-08-11", "agency", None, "山の日", None),
        ("live_sampled_day", "2026-08-12", "2026-08-12", "agency", None, None, None),
    ]
    assert r.json()["thresholds"] == {"heavy_rain_mm": 20.0, "feed_gap_share": 0.5}
    assert r.json()["failed_kinds"] == []


@pytest.mark.asyncio
async def test_without_a_route_only_the_agency_notes_are_read(client, agency):
    r = await client.get(f"/api/{agency}/annotations?{_RANGE}")
    notes = [a["title"] for a in r.json()["annotations"] if a["kind"] == "note"]
    assert notes == ["平和記念式典 交通規制"]


@pytest.mark.asyncio
async def test_the_automatic_kinds_are_read_from_their_sources_not_stored(client, aconn, agency):
    await client.get(f"/api/{agency}/annotations?{_RANGE}&route=R1")
    assert await aconn.fetchval("SELECT count(*) FROM annotations") == 4
    await aconn.execute("UPDATE weather_daily_observations SET precip_mm = 5 WHERE obs_date = '2026-08-06'")
    await aconn.execute("UPDATE agg_daily_trend SET samples = 500, sum_delay_sec = 30000 WHERE date = '2026-08-05'")
    r = await client.get(f"/api/{agency}/annotations?{_RANGE}&route=R1")
    kinds = {(a["kind"], a["start_date"]) for a in r.json()["annotations"]}
    assert ("weather_extreme", "2026-08-06") not in kinds
    assert ("feed_outage", "2026-08-05") not in kinds
    assert ("weather_extreme", "2026-08-09") in kinds


@pytest.mark.asyncio
async def test_the_weather_attribution_travels_with_a_weather_mark_in_the_request_language(client, aconn, agency):
    en = await client.get(f"/api/{agency}/annotations?{_RANGE}", headers={"Accept-Language": "en"})
    assert en.json()["weather_attribution"].startswith("Source: Japan Meteorological Agency")
    await aconn.execute("DELETE FROM weather_daily_observations")
    ja = await client.get(f"/api/{agency}/annotations?{_RANGE}", headers={"Accept-Language": "ja"})
    assert ja.json()["weather_attribution"] is None


@pytest.mark.asyncio
async def test_a_range_ending_before_it_starts_is_refused_and_an_unknown_agency_is_404(client, agency):
    assert (await client.get(f"/api/{agency}/annotations?from={_TO}&to={_FROM}")).status_code == 422
    assert (await client.get(f"/api/{agency + 1000}/annotations?{_RANGE}")).status_code == 404


@pytest.mark.asyncio
async def test_a_range_wider_than_the_reports_allow_is_clamped_at_its_start(client, agency):
    r = await client.get(f"/api/{agency}/annotations?from=2020-01-01&to={_TO}")
    assert r.status_code == 200
    assert r.json()["from_date"] == str(_TO - timedelta(days=364))


@pytest.mark.asyncio
async def test_a_failing_kind_is_left_out_and_named_while_the_others_are_read(client, agency, monkeypatch):
    from pipeline.reports import annotations

    async def broken(*_args):
        raise RuntimeError("weather table unreadable")

    monkeypatch.setattr(annotations, "heavy_rain", broken)
    r = await client.get(f"/api/{agency}/annotations?{_RANGE}&route=R1")
    assert r.status_code == 200
    assert r.json()["failed_kinds"] == ["weather_extreme"]
    kinds = {a["kind"] for a in r.json()["annotations"]}
    assert "weather_extreme" not in kinds
    assert {"note", "holiday", "timetable_version", "feed_outage", "live_sampled_day"} <= kinds
    assert r.json()["weather_attribution"] is None


@pytest.mark.asyncio
async def test_a_day_with_no_source_recorded_is_not_judged_a_feed_outage(client, aconn, agency):
    await aconn.execute("DELETE FROM agg_feed_health WHERE date = '2026-08-13'")
    await aconn.execute("UPDATE agg_daily_trend SET samples = 100, sum_delay_sec = 6000 WHERE date = '2026-08-13'")
    r = await client.get(f"/api/{agency}/annotations?{_RANGE}")
    outages = [a["start_date"] for a in r.json()["annotations"] if a["kind"] == "feed_outage"]
    assert outages == ["2026-08-05"]


@pytest.mark.asyncio
async def test_a_range_running_past_today_ends_today(client, agency):
    from api.range import jst_today

    r = await client.get(f"/api/{agency}/annotations?from={_FROM}&to=2099-01-01")
    assert r.status_code == 200
    assert r.json()["to_date"] == str(jst_today())
    assert all(a["start_date"] <= str(jst_today()) for a in r.json()["annotations"])


@pytest.mark.asyncio
async def test_a_kind_failing_inside_a_transaction_leaves_the_others_and_the_transaction_usable(
    aconn, agency, monkeypatch
):
    from pipeline.reports import annotations

    # A statement the server itself refuses, which aborts a transaction without a savepoint.
    monkeypatch.setattr(
        annotations,
        "_HEAVY_RAIN_SQL",
        "SELECT $1::int AS a, $2::date AS b, $3::date AS c, $4::float AS d FROM no_such_weather_table",
    )
    async with aconn.transaction():
        found, failed = await annotations.read_annotations(aconn, agency, _FROM, _TO, "R1")
        assert failed == ["weather_extreme"]
        assert {a.kind for a in found} == {"note", "holiday", "timetable_version", "feed_outage", "live_sampled_day"}
        assert await aconn.fetchval("SELECT count(*) FROM annotations") == 4


def _seed_service_alerts(agency_id: int) -> None:
    """The fixture feed, first seen 8/6 10:00 JST and last seen 8/8 10:00 JST,
    with T1 and T2 running route R1."""
    import os
    from datetime import datetime
    from pathlib import Path
    from zoneinfo import ZoneInfo

    import psycopg2

    from pipeline import service_alerts as sa

    jst = ZoneInfo("Asia/Tokyo")
    raw = (Path(__file__).parents[1] / "fixtures" / "service_alerts.pb").read_bytes()
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with conn, conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO static_trips (agency_id, trip_id, route_id) VALUES (%s, %s, 'R1')",
                [(agency_id, "T1"), (agency_id, "T2")],
            )
        alerts = sa.parse_alerts(raw)
        sa.store_alerts(conn, agency_id, alerts, datetime(2026, 8, 6, 10, tzinfo=jst))
        sa.store_alerts(conn, agency_id, alerts, datetime(2026, 8, 8, 10, tzinfo=jst))
    finally:
        conn.close()


def _alerts(body: dict) -> list[tuple]:
    return [
        (a["start_date"], a["end_date"], a["scope"], a["scope_id"], (a["title"] or "")[:12], a["cause"], a["effect"])
        for a in body["annotations"]
        if a["kind"] == "service_alert"
    ]


@pytest.mark.asyncio
async def test_a_routes_service_alerts_join_the_agencys_and_repeated_notices_collapse(client, agency):
    _seed_service_alerts(agency)
    r = await client.get(f"/api/{agency}/annotations?{_RANGE}&route=R1")
    assert r.status_code == 200
    assert _alerts(r.json()) == [
        ("2026-08-06", "2026-08-06", "route", "R1", "<script>aler", "UNKNOWN_CAUSE", "UNKNOWN_EFFECT"),
        ("2026-08-06", "2026-08-06", "route", "R1", "お知らせ（呉）", "OTHER_CAUSE", "OTHER_EFFECT"),
        ("2026-08-06", "2026-08-06", "agency", None, "大雨による遅れ", "WEATHER", "SIGNIFICANT_DELAYS"),
        ("2026-08-06", "2026-08-08", "agency", None, "のりば変更", "UNKNOWN_CAUSE", "STOP_MOVED"),
        ("2026-08-08", "2026-08-08", "route", "R1", "<script>aler", "UNKNOWN_CAUSE", "UNKNOWN_EFFECT"),
        ("2026-08-08", "2026-08-08", "agency", None, "大雨による遅れ", "WEATHER", "SIGNIFICANT_DELAYS"),
    ]


@pytest.mark.asyncio
async def test_without_a_route_only_the_agency_wide_alerts_are_read(client, agency):
    _seed_service_alerts(agency)
    r = await client.get(f"/api/{agency}/annotations?{_RANGE}")
    assert {a[2] for a in _alerts(r.json())} == {"agency"}
    assert len(_alerts(r.json())) == 3


@pytest.mark.asyncio
async def test_each_active_period_is_its_own_mark_and_marks_are_clamped_to_the_range(client, agency):
    _seed_service_alerts(agency)
    r = await client.get(f"/api/{agency}/annotations?{_RANGE}&route=R2")
    detours = [a[:2] for a in _alerts(r.json()) if a[6] == "DETOUR"]
    assert detours == [("2026-08-03", "2026-08-03"), ("2026-08-10", "2026-08-11")]
    r = await client.get(f"/api/{agency}/annotations?from=2026-08-07&to=2026-08-10&route=R2")
    assert [a[:2] for a in _alerts(r.json()) if a[6] in ("DETOUR", "STOP_MOVED")] == [
        ("2026-08-07", "2026-08-08"),
        ("2026-08-10", "2026-08-10"),
    ]


@pytest.mark.asyncio
async def test_a_failing_service_alert_read_is_named_and_the_rest_still_read(client, agency, monkeypatch):
    from pipeline.reports import annotations

    _seed_service_alerts(agency)
    monkeypatch.setattr(annotations, "_SERVICE_ALERTS_SQL", "SELECT * FROM no_such_alerts_table")
    r = await client.get(f"/api/{agency}/annotations?{_RANGE}&route=R1")
    assert r.json()["failed_kinds"] == ["service_alert"]
    assert "note" in {a["kind"] for a in r.json()["annotations"]}


@pytest.mark.asyncio
async def test_an_alert_whose_reach_ends_before_the_range_is_skipped_by_it(client, aconn, agency):
    _seed_service_alerts(agency)
    await aconn.execute(
        "UPDATE service_alerts SET reach_to = '2026-07-01' WHERE agency_id = $1 AND effect = 'DETOUR'", agency
    )
    r = await client.get(f"/api/{agency}/annotations?{_RANGE}&route=R2")
    assert [a for a in _alerts(r.json()) if a[6] == "DETOUR"] == []
    r = await client.get(f"/api/{agency}/annotations?from=2026-06-01&to=2026-06-30&route=R2")
    assert _alerts(r.json()) == []


def _poll(agency_id: int, alerts: list, day: int, hour: int = 10) -> None:
    """One complete poll at <hour>:00 JST on 2026-08-<day> carrying *alerts*."""
    import os
    from datetime import datetime
    from zoneinfo import ZoneInfo

    import psycopg2

    from pipeline import service_alerts as sa

    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        sa.store_alerts(conn, agency_id, alerts, datetime(2026, 8, day, hour, tzinfo=ZoneInfo("Asia/Tokyo")))
    finally:
        conn.close()


def _alert(header: str, period: tuple[int, int] | None = None):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from pipeline import service_alerts as sa

    def at(day: int) -> int:
        return int(datetime(2026, 8, day, tzinfo=ZoneInfo("Asia/Tokyo")).timestamp())

    periods = [(at(period[0]), at(period[1]))] if period else []
    return sa.ParsedAlert("", periods, "UNKNOWN_CAUSE", "DETOUR", header, "")


async def _spans(client, agency_id: int, header: str) -> list[tuple[str, str]]:
    r = await client.get(f"/api/{agency_id}/annotations?{_RANGE}")
    return [(a[0], a[1]) for a in _alerts(r.json()) if a[4] == header[:12]]


@pytest.mark.asyncio
async def test_an_identical_alert_posted_again_after_leaving_the_feed_is_two_marks(client, agency):
    reposted = _alert("迂回（再掲）")
    for day, alerts in ((2, [reposted]), (3, [reposted]), (4, []), (6, [reposted])):
        _poll(agency, alerts, day)
    assert await _spans(client, agency, "迂回（再掲）") == [("2026-08-02", "2026-08-03"), ("2026-08-06", "2026-08-06")]


@pytest.mark.asyncio
async def test_an_edited_period_leaves_no_mark_at_its_old_end(client, agency):
    _poll(agency, [_alert("工事", (6, 14))], 6)
    _poll(agency, [_alert("工事", (6, 9))], 7)
    assert await _spans(client, agency, "工事") == [("2026-08-06", "2026-08-07"), ("2026-08-06", "2026-08-08")]


@pytest.mark.asyncio
async def test_an_alert_withdrawn_before_its_stated_end_stops_on_the_day_it_was_found_missing(client, agency):
    withdrawn = _alert("通行止め", (6, 14))
    for day in (6, 7, 8):
        _poll(agency, [withdrawn], day)
    assert await _spans(client, agency, "通行止め") == [("2026-08-06", "2026-08-13")]
    _poll(agency, [], 9)
    assert await _spans(client, agency, "通行止め") == [("2026-08-06", "2026-08-09")]


@pytest.mark.asyncio
async def test_under_evening_polls_an_alert_gone_on_its_stated_last_day_is_still_drawn_on_it(client, agency):
    closure = _alert("夜の通行止め", (6, 9))
    _poll(agency, [closure], 6, hour=20)
    _poll(agency, [closure], 7, hour=20)
    _poll(agency, [], 8, hour=20)
    assert await _spans(client, agency, "夜の通行止め") == [("2026-08-06", "2026-08-08")]


@pytest.mark.asyncio
async def test_a_one_day_alert_found_missing_on_its_day_is_still_drawn_on_it(client, agency):
    one_day = _alert("臨時運休", (9, 10))
    _poll(agency, [one_day], 8, hour=20)
    _poll(agency, [], 9, hour=20)
    assert await _spans(client, agency, "臨時運休") == [("2026-08-09", "2026-08-09")]


@pytest.mark.asyncio
async def test_an_alert_gone_before_its_period_starts_is_not_drawn(client, agency):
    _poll(agency, [_alert("予定の工事", (12, 14))], 8)
    _poll(agency, [], 10)
    assert await _spans(client, agency, "予定の工事") == []

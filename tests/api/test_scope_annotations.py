"""``GET /api/places/{id}/annotations`` and ``GET /api/corridors/{id}/annotations``.

Operators A and B share place P1 (A's stop a1 on routes R1 and R2, B's stop b1
on X1); A's stop a2 alone makes place P2 (route R3). Corridor C runs P1 → P2.
A's weather station and B's both saw 32.5 mm on 8/6; only A's saw 20 mm on 8/9.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import httpx
import pytest
from httpx import ASGITransport

from tests.conftest import _test_pool

_FROM, _TO = date(2026, 8, 1), date(2026, 8, 14)
_RANGE = f"from={_FROM}&to={_TO}"
_JST = ZoneInfo("Asia/Tokyo")


@pytest.fixture
async def client(apply_schema):
    from api.main import app

    pool = await _test_pool()
    app.state.pool = pool
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    await pool.close()


async def _alert(conn, agency_id: int, key: str, header: str, routes: list[str]) -> None:
    seen = datetime(2026, 8, 6, 10, tzinfo=_JST)
    await conn.execute(
        "INSERT INTO service_alerts (agency_id, alert_key, first_seen, last_seen, seen_days, reach_to, cause, effect, "
        "header, scope, route_codes) VALUES ($1, $2, $3, $3, ARRAY[DATE '2026-08-06'], $3, 'WEATHER', "
        "'DETOUR', $4, 'route', $5)",
        agency_id,
        key * 64,
        seen,
        header,
        routes,
    )


@pytest.fixture
async def world(aconn) -> dict[str, int]:
    a = await aconn.fetchval(
        "INSERT INTO agencies (agency_name, feed_url) VALUES ('A交通', 'http://a/rt') RETURNING agency_id"
    )
    b = await aconn.fetchval(
        "INSERT INTO agencies (agency_name, feed_url) VALUES ('B電鉄', 'http://b/rt') RETURNING agency_id"
    )
    for place in ("P1", "P2"):
        await aconn.execute(
            "INSERT INTO stop_places (place_id, name_ja, geom) "
            "VALUES ($1, $1, ST_SetSRID(ST_MakePoint(132.4, 34.4), 4326))",
            place,
        )
    members = [("P1", a, "a1"), ("P1", b, "b1"), ("P2", a, "a2")]
    await aconn.executemany(
        "INSERT INTO stop_place_members (place_id, agency_id, stop_id) VALUES ($1, $2, $3)", members
    )
    await aconn.executemany(
        "INSERT INTO agg_stop_routes (agency_id, stop_id, route_codes) VALUES ($1, $2, $3)",
        [(a, "a1", "R1,R2"), (b, "b1", "X1"), (a, "a2", "R3")],
    )
    await aconn.executemany(
        "INSERT INTO annotations (agency_id, scope, scope_id, start_date, end_date, title, body) "
        "VALUES ($1, $2, $3, $4, $5, $6, '')",
        [
            (a, "agency", None, date(2026, 8, 5), date(2026, 8, 7), "A 全体の注記"),
            (a, "route", "R1", date(2026, 8, 6), date(2026, 8, 6), "R1 の注記"),
            (a, "route", "R9", date(2026, 8, 6), date(2026, 8, 6), "R9 の注記"),
            (a, "route", "R3", date(2026, 8, 7), date(2026, 8, 7), "R3 の注記"),
        ],
    )
    await _alert(aconn, a, "a", "R1とR2の運行情報", ["R1", "R2"])
    await _alert(aconn, a, "b", "R9の運行情報", ["R9"])
    for agency, station in ((a, "S1"), (b, "S2")):
        await aconn.execute(
            "INSERT INTO agency_weather_stations (agency_id, station_id, station_name) VALUES ($1, $2, $2)",
            agency,
            station,
        )
    await aconn.executemany(
        "INSERT INTO weather_daily_observations (station_id, obs_date, precip_mm, source) "
        "VALUES ($1, $2, $3, 'jma_amedas')",
        [("S1", date(2026, 8, 6), 32.5), ("S2", date(2026, 8, 6), 32.5), ("S1", date(2026, 8, 9), 20.0)],
    )
    corridor = await aconn.fetchval(
        "INSERT INTO corridors (name, place_ids) VALUES ('C', ARRAY['P1', 'P2']) RETURNING id"
    )
    await aconn.executemany(
        "INSERT INTO corridor_points (corridor_id, position, agency_id, stop_id) VALUES ($1, $2, $3, $4)",
        [(corridor, 0, a, "a1"), (corridor, 1, a, "a2")],
    )
    inactive = await aconn.fetchval(
        "INSERT INTO corridors (name, place_ids, active) VALUES ('off', ARRAY['P1', 'P2'], FALSE) RETURNING id"
    )
    return {"a": a, "b": b, "corridor": corridor, "inactive": inactive}


def _titles(body: dict, kind: str) -> list[str | None]:
    return [x["title"] for x in body["annotations"] if x["kind"] == kind]


@pytest.mark.asyncio
async def test_a_place_lists_each_operators_marks_and_its_serving_routes_notes_and_alerts(client, world):
    a, b = world["a"], world["b"]
    r = await client.get(f"/api/places/P1/annotations?{_RANGE}")
    assert r.status_code == 200
    body = r.json()
    assert body["agencies"] == [{"agency_id": a, "name": "A交通"}, {"agency_id": b, "name": "B電鉄"}]
    assert _titles(body, "note") == ["A 全体の注記", "R1 の注記"]
    notes = {x["title"]: x for x in body["annotations"] if x["kind"] == "note"}
    assert (notes["A 全体の注記"]["agency_ids"], notes["A 全体の注記"]["routes"]) == ([a], [])
    assert (notes["R1 の注記"]["agency_ids"], notes["R1 の注記"]["routes"], notes["R1 の注記"]["scope_id"]) == (
        [a],
        ["R1"],
        "R1",
    )
    alerts = [x for x in body["annotations"] if x["kind"] == "service_alert"]
    assert len(alerts) == 1
    assert (alerts[0]["title"], alerts[0]["routes"], alerts[0]["scope_id"], alerts[0]["agency_ids"]) == (
        "R1とR2の運行情報",
        ["R1", "R2"],
        None,
        [a],
    )
    holidays = [x for x in body["annotations"] if x["kind"] == "holiday"]
    assert [(h["title"], h["agency_ids"]) for h in holidays] == [("山の日", [])]
    rain = {x["start_date"]: x for x in body["annotations"] if x["kind"] == "weather_extreme"}
    assert rain["2026-08-06"]["agency_ids"] == [a, b]
    assert rain["2026-08-09"]["agency_ids"] == [a]
    assert body["weather_attribution"]
    assert body["failed"] == []
    assert body["thresholds"] == {"heavy_rain_mm": 20.0, "feed_gap_share": 0.5}
    order = [(x["start_date"], x["kind"]) for x in body["annotations"]]
    assert order == sorted(
        order,
        key=lambda k: (k[0], ["note", "service_alert", "timetable_version", "holiday", "weather_extreme"].index(k[1])),
    )


@pytest.mark.asyncio
async def test_a_place_served_by_one_operator_names_it_alone(client, world):
    body = (await client.get(f"/api/places/P2/annotations?{_RANGE}")).json()
    assert [a["agency_id"] for a in body["agencies"]] == [world["a"]]
    assert _titles(body, "note") == ["A 全体の注記", "R3 の注記"]
    assert [x for x in body["annotations"] if x["kind"] == "service_alert"] == []


@pytest.mark.asyncio
async def test_a_corridor_unions_its_places(client, world):
    body = (await client.get(f"/api/corridors/{world['corridor']}/annotations?{_RANGE}")).json()
    assert [a["agency_id"] for a in body["agencies"]] == [world["a"], world["b"]]
    assert _titles(body, "note") == ["A 全体の注記", "R1 の注記", "R3 の注記"]
    assert [x["routes"] for x in body["annotations"] if x["kind"] == "service_alert"] == [["R1", "R2"]]
    assert _titles(body, "holiday") == ["山の日"]


@pytest.mark.asyncio
async def test_to_after_today_is_clamped_as_the_agency_endpoint_clamps_it(client, world):
    from api.range import jst_today

    scoped = await client.get(f"/api/places/P1/annotations?from={_FROM}&to=2999-01-01")
    agency = await client.get(f"/api/{world['a']}/annotations?from={_FROM}&to=2999-01-01")
    assert scoped.status_code == 200
    assert scoped.json()["to_date"] == agency.json()["to_date"] == str(jst_today())
    assert scoped.json()["from_date"] == agency.json()["from_date"]
    inverted = await client.get(f"/api/places/P1/annotations?from={_TO}&to={_FROM}")
    assert inverted.status_code == 422


@pytest.mark.asyncio
async def test_an_unknown_place_and_an_unknown_or_inactive_corridor_are_404(client, world):
    assert (await client.get(f"/api/places/nope/annotations?{_RANGE}")).status_code == 404
    assert (await client.get(f"/api/corridors/{world['inactive']}/annotations?{_RANGE}")).status_code == 404
    assert (await client.get(f"/api/corridors/999999/annotations?{_RANGE}")).status_code == 404
    assert (await client.get(f"/api/places/{'x' * 65}/annotations?{_RANGE}")).status_code == 422


@pytest.mark.asyncio
async def test_a_failing_read_is_named_by_operator_while_the_rest_are_read(client, world, monkeypatch):
    from pipeline.reports import annotations

    monkeypatch.setattr(annotations, "_ROUTE_ALERTS_SQL", "SELECT * FROM no_such_alerts_table")
    monkeypatch.setattr(annotations, "_SERVICE_ALERTS_SQL", "SELECT * FROM no_such_alerts_table")
    r = await client.get(f"/api/places/P1/annotations?{_RANGE}")
    assert r.status_code == 200
    body = r.json()
    assert body["failed"] == [
        {"agency_id": world["a"], "kind": "service_alert"},
        {"agency_id": world["b"], "kind": "service_alert"},
    ]
    assert _titles(body, "note") == ["A 全体の注記", "R1 の注記"]
    assert _titles(body, "holiday") == ["山の日"]

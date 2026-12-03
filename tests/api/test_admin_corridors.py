"""``/api/admin/corridors``: admin-only CRUD of the corridors the corridor
screen reads, each mutation audited in its own transaction, and a corridor
that stays on its places when a rebuild of the places moves their ids."""

import json

import httpx
import pytest
from httpx import ASGITransport

from api.routers import admin_corridors
from pipeline import stop_places
from tests.conftest import _test_pool
from tests.fixtures.users import seed_session

_ORIGIN = {"Origin": "http://test"}
_NORTH_40M = 40 / 111_320


@pytest.fixture
async def client(apply_schema):
    from api.main import app
    from api.middleware.ratelimit import limiter

    pool = await _test_pool()
    app.state.pool = pool
    limiter.reset()
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    await pool.close()


def _agency(pg_conn, name: str, stops: list[tuple[str, str, float, float]]) -> int:
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url) VALUES (%s, %s) RETURNING agency_id",
            (name, f"http://{name}/rt"),
        )
        agency_id = cur.fetchone()[0]
        for stop_id, stop_name, lat, lon in stops:
            cur.execute(
                "INSERT INTO static_stops (agency_id, stop_id, stop_name, stop_lat, stop_lon, geom) "
                "VALUES (%s, %s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326))",
                (agency_id, stop_id, stop_name, lat, lon, lon, lat),
            )
    return agency_id


@pytest.fixture
def places(pg_conn) -> dict[str, str]:
    """広島駅, 八丁堀 and 紙屋町, each served by two operators, by name."""
    bus = _agency(
        pg_conn,
        "bus",
        [("K1", "紙屋町", 34.3955, 132.4558), ("H1", "八丁堀", 34.3940, 132.4617), ("S1", "広島駅", 34.3975, 132.4753)],
    )
    tram = _agency(
        pg_conn,
        "tram",
        [
            ("K2", "紙屋町", 34.3955 + _NORTH_40M, 132.4558),
            ("H2", "八丁堀", 34.3940 + _NORTH_40M, 132.4617),
            ("S2", "広島駅", 34.3975 + _NORTH_40M, 132.4753),
        ],
    )
    stop_places.rebuild(pg_conn)
    pg_conn.commit()
    with pg_conn.cursor() as cur:
        cur.execute("SELECT name_ja, place_id FROM stop_places")
        out = dict(cur.fetchall())
    out["bus"], out["tram"] = str(bus), str(tram)
    return out


def _body(places: dict[str, str], **overrides) -> dict:
    return {"name": "広島駅–紙屋町", "place_ids": [places["広島駅"], places["八丁堀"], places["紙屋町"]], **overrides}


async def _admin(aconn) -> str:
    return (await seed_session(aconn, role="admin")).sid


async def _audit(aconn) -> list[dict]:
    rows = await aconn.fetch("SELECT action, target_type, target_id, before, after FROM admin_audit ORDER BY id")
    return [
        {**dict(r), "before": r["before"] and json.loads(r["before"]), "after": r["after"] and json.loads(r["after"])}
        for r in rows
    ]


@pytest.mark.asyncio
async def test_a_non_admin_cannot_create_a_corridor(client, aconn, places):
    sid = (await seed_session(aconn, role="user")).sid
    r = await client.post("/api/admin/corridors", json=_body(places), cookies={"sid": sid}, headers=_ORIGIN)
    assert r.status_code == 403
    assert await aconn.fetchval("SELECT count(*) FROM corridors") == 0


@pytest.mark.asyncio
async def test_an_anonymous_caller_cannot_create_a_corridor(client, aconn, places):
    r = await client.post("/api/admin/corridors", json=_body(places), headers=_ORIGIN)
    assert r.status_code == 401
    assert await aconn.fetchval("SELECT count(*) FROM corridors") == 0


@pytest.mark.asyncio
async def test_a_cross_site_create_is_refused(client, aconn, places):
    r = await client.post(
        "/api/admin/corridors",
        json=_body(places),
        cookies={"sid": await _admin(aconn)},
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403
    assert await aconn.fetchval("SELECT count(*) FROM corridors") == 0


@pytest.mark.asyncio
async def test_create_update_delete_each_write_an_audit_row_and_keep_every_stop_of_each_place(client, aconn, places):
    sid = await _admin(aconn)
    created = await client.post("/api/admin/corridors", json=_body(places), cookies={"sid": sid}, headers=_ORIGIN)
    assert created.status_code == 201, created.text
    corridor = created.json()
    assert corridor["place_ids"] == _body(places)["place_ids"]
    assert [p["name"] for p in corridor["points"]] == ["広島駅", "八丁堀", "紙屋町"]
    kept = await aconn.fetch(
        "SELECT position, agency_id, stop_id FROM corridor_points WHERE corridor_id = $1 ORDER BY 1, 2", corridor["id"]
    )
    bus, tram = int(places["bus"]), int(places["tram"])
    assert [tuple(r) for r in kept] == [
        (0, bus, "S1"),
        (0, tram, "S2"),
        (1, bus, "H1"),
        (1, tram, "H2"),
        (2, bus, "K1"),
        (2, tram, "K2"),
    ]

    shorter = _body(places, place_ids=[places["八丁堀"], places["紙屋町"]], active=False)
    updated = await client.patch(
        f"/api/admin/corridors/{corridor['id']}", json=shorter, cookies={"sid": sid}, headers=_ORIGIN
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["active"] is False
    assert [p["name"] for p in updated.json()["points"]] == ["八丁堀", "紙屋町"]
    positions = await aconn.fetch(
        "SELECT DISTINCT position FROM corridor_points WHERE corridor_id = $1 ORDER BY 1", corridor["id"]
    )
    assert [r[0] for r in positions] == [0, 1]

    deleted = await client.delete(f"/api/admin/corridors/{corridor['id']}", cookies={"sid": sid}, headers=_ORIGIN)
    assert deleted.status_code == 204
    assert await aconn.fetchval("SELECT count(*) FROM corridor_points") == 0

    audit = await _audit(aconn)
    assert [(a["action"], a["target_type"], a["target_id"]) for a in audit] == [
        ("corridor.create", "corridor", str(corridor["id"])),
        ("corridor.update", "corridor", str(corridor["id"])),
        ("corridor.delete", "corridor", str(corridor["id"])),
    ]
    assert audit[0]["after"]["place_ids"] == _body(places)["place_ids"]
    assert audit[1]["before"]["active"] is True and audit[1]["after"]["active"] is False
    assert audit[2]["before"]["name"] == "広島駅–紙屋町"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "place_ids",
    [
        pytest.param(["only"], id="one place"),
        pytest.param([], id="no place"),
        pytest.param(["a", "a"], id="a place twice"),
        pytest.param([f"p{i}" for i in range(31)], id="too many"),
    ],
)
async def test_a_corridor_needs_two_to_thirty_distinct_places(client, aconn, places, place_ids):
    r = await client.post(
        "/api/admin/corridors",
        json=_body(places, place_ids=place_ids),
        cookies={"sid": await _admin(aconn)},
        headers=_ORIGIN,
    )
    assert r.status_code == 422
    assert await aconn.fetchval("SELECT count(*) FROM corridors") == 0


@pytest.mark.asyncio
async def test_an_unknown_place_is_refused_and_named(client, aconn, places):
    sid = await _admin(aconn)
    body = _body(places, place_ids=[places["広島駅"], "0000000000000000"])
    r = await client.post("/api/admin/corridors", json=body, cookies={"sid": sid}, headers=_ORIGIN)
    assert r.status_code == 422
    assert "0000000000000000" in r.json()["detail"]
    assert await aconn.fetchval("SELECT count(*) FROM corridors") == 0
    assert await aconn.fetchval("SELECT count(*) FROM admin_audit") == 0


@pytest.mark.asyncio
async def test_the_number_of_corridors_is_capped(client, aconn, places, monkeypatch):
    monkeypatch.setattr(admin_corridors, "MAX_CORRIDORS", 1)
    sid = await _admin(aconn)
    first = await client.post("/api/admin/corridors", json=_body(places), cookies={"sid": sid}, headers=_ORIGIN)
    assert first.status_code == 201
    second = await client.post("/api/admin/corridors", json=_body(places), cookies={"sid": sid}, headers=_ORIGIN)
    assert second.status_code == 409
    assert await aconn.fetchval("SELECT count(*) FROM corridors") == 1


@pytest.mark.asyncio
async def test_missing_corridors_are_404_and_unaudited(client, aconn, places):
    sid = await _admin(aconn)
    patched = await client.patch(
        "/api/admin/corridors/999", json=_body(places, active=True), cookies={"sid": sid}, headers=_ORIGIN
    )
    deleted = await client.delete("/api/admin/corridors/999", cookies={"sid": sid}, headers=_ORIGIN)
    assert (patched.status_code, deleted.status_code) == (404, 404)
    assert await aconn.fetchval("SELECT count(*) FROM admin_audit") == 0


@pytest.mark.asyncio
async def test_a_replacement_leaving_active_out_is_refused_not_reset(client, aconn, places):
    sid = await _admin(aconn)
    created = await client.post(
        "/api/admin/corridors", json=_body(places, active=False), cookies={"sid": sid}, headers=_ORIGIN
    )
    body = {k: v for k, v in _body(places).items() if k != "active"}
    url = f"/api/admin/corridors/{created.json()['id']}"
    r = await client.patch(url, json=body, cookies={"sid": sid}, headers=_ORIGIN)
    assert r.status_code == 422
    assert await aconn.fetchval("SELECT active FROM corridors") is False


@pytest.mark.asyncio
async def test_the_list_is_admin_only_and_holds_inactive_corridors(client, aconn, places):
    sid = await _admin(aconn)
    await client.post("/api/admin/corridors", json=_body(places, active=False), cookies={"sid": sid}, headers=_ORIGIN)
    user = (await seed_session(aconn, role="user")).sid
    assert (await client.get("/api/admin/corridors", cookies={"sid": user})).status_code == 403
    listed = (await client.get("/api/admin/corridors", cookies={"sid": sid})).json()
    assert [(c["name"], c["active"]) for c in listed] == [("広島駅–紙屋町", False)]
    assert [p["name"] for p in listed[0]["points"]] == ["広島駅", "八丁堀", "紙屋町"]
    # The public list holds active corridors only.
    assert (await client.get("/api/corridors")).json() == {"corridors": []}


@pytest.mark.asyncio
async def test_a_rebuild_that_moves_a_places_id_leaves_the_corridor_on_its_place(client, aconn, pg_conn, places):
    sid = await _admin(aconn)
    created = await client.post("/api/admin/corridors", json=_body(places), cookies={"sid": sid}, headers=_ORIGIN)
    assert created.status_code == 201
    old = places["紙屋町"]
    assert old == stop_places.place_id(int(places["bus"]), "K1")
    # A platform of the lowest operator whose stop_id sorts below K1 joins
    # 紙屋町 and becomes its lowest member, so the place's id moves.
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name, stop_lat, stop_lon, geom) "
            "VALUES (%s, 'A0', '紙屋町', 34.3956, 132.4559, ST_SetSRID(ST_MakePoint(132.4559, 34.3956), 4326))",
            (int(places["bus"]),),
        )
    assert stop_places.rebuild(pg_conn)
    pg_conn.commit()
    moved = stop_places.place_id(int(places["bus"]), "A0")
    assert await aconn.fetchval("SELECT count(*) FROM stop_places WHERE place_id = $1", old) == 0

    listed = (await client.get("/api/corridors")).json()["corridors"]
    assert [(p["place_id"], p["name"], p["state"]) for p in listed[0]["points"]] == [
        (places["広島駅"], "広島駅", "ok"),
        (places["八丁堀"], "八丁堀", "ok"),
        (moved, "紙屋町", "ok"),
    ]
    assert [c["id"] for c in (await client.get("/api/corridors", params={"place_id": moved})).json()["corridors"]] == [
        created.json()["id"]
    ]


@pytest.mark.asyncio
async def test_a_point_none_of_whose_stops_has_a_place_reads_as_unresolved(client, aconn, pg_conn, places):
    sid = await _admin(aconn)
    await client.post("/api/admin/corridors", json=_body(places), cookies={"sid": sid}, headers=_ORIGIN)
    with pg_conn.cursor() as cur:
        cur.execute("DELETE FROM static_stops WHERE stop_id IN ('H1', 'H2')")
    stop_places.rebuild(pg_conn)
    pg_conn.commit()
    listed = (await client.get("/api/corridors")).json()["corridors"]
    assert [(p["name"], p["state"]) for p in listed[0]["points"]] == [
        ("広島駅", "ok"),
        (None, "unresolved"),
        ("紙屋町", "ok"),
    ]

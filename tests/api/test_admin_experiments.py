"""``/api/admin/experiments``: admin-only CRUD of the experiments the
experiment screen reads, each mutation audited in its own transaction, and a
hub kept as the stops its place held."""

import json

import httpx
import pytest
from httpx import ASGITransport

from api.routers import admin_experiments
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


def _agency(pg_conn, name: str, stop_id: str, lat: float) -> int:
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url) VALUES (%s, %s) RETURNING agency_id",
            (name, f"http://{name}/rt"),
        )
        agency_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name, stop_lat, stop_lon, geom) "
            "VALUES (%s, %s, '温品', %s, 132.5, ST_SetSRID(ST_MakePoint(132.5, %s), 4326))",
            (agency_id, stop_id, lat, lat),
        )
    return agency_id


@pytest.fixture
def setup(pg_conn) -> dict:
    """Two operators with a stop each at one place, 温品."""
    bus = _agency(pg_conn, "bus", "N1", 34.42)
    tram = _agency(pg_conn, "tram", "N2", 34.42 + _NORTH_40M)
    stop_places.rebuild(pg_conn)
    pg_conn.commit()
    with pg_conn.cursor() as cur:
        cur.execute("SELECT place_id FROM stop_places")
        (place,) = cur.fetchone()
    return {"bus": bus, "tram": tram, "place": place}


def _stop(pg_conn, agency_id: int, stop_id: str, name: str, lat: float) -> None:
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name, stop_lat, stop_lon, geom) "
            "VALUES (%s, %s, %s, %s, 132.5, ST_SetSRID(ST_MakePoint(132.5, %s), 4326))",
            (agency_id, stop_id, name, lat, lat),
        )


def _body(setup: dict, **overrides) -> dict:
    return {
        "name": "29号線 フィーダー化",
        "start_date": "2026-03-01",
        "end_date": "2026-03-31",
        "pre_days": 28,
        "post_days": 28,
        "hub_place_id": setup["place"],
        "routes": [
            {"agency_id": setup["bus"], "route_code": "29", "role": "treated"},
            {"agency_id": setup["bus"], "route_code": "30", "role": "control"},
            {"agency_id": setup["tram"], "route_code": "2", "role": "control"},
        ],
        **overrides,
    }


async def _admin(aconn) -> str:
    return (await seed_session(aconn, role="admin")).sid


async def _audit(aconn) -> list[dict]:
    rows = await aconn.fetch("SELECT action, target_type, target_id, before, after FROM admin_audit ORDER BY id")
    return [
        {**dict(r), "before": r["before"] and json.loads(r["before"]), "after": r["after"] and json.loads(r["after"])}
        for r in rows
    ]


@pytest.mark.asyncio
async def test_a_non_admin_cannot_create_an_experiment(client, aconn, setup):
    sid = (await seed_session(aconn, role="user")).sid
    r = await client.post("/api/admin/experiments", json=_body(setup), cookies={"sid": sid}, headers=_ORIGIN)
    assert r.status_code == 403
    assert await aconn.fetchval("SELECT count(*) FROM experiments") == 0


@pytest.mark.asyncio
async def test_an_anonymous_caller_cannot_create_an_experiment(client, aconn, setup):
    r = await client.post("/api/admin/experiments", json=_body(setup), headers=_ORIGIN)
    assert r.status_code == 401
    assert await aconn.fetchval("SELECT count(*) FROM experiments") == 0


@pytest.mark.asyncio
async def test_a_cross_site_create_is_refused(client, aconn, setup):
    r = await client.post(
        "/api/admin/experiments",
        json=_body(setup),
        cookies={"sid": await _admin(aconn)},
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403
    assert await aconn.fetchval("SELECT count(*) FROM experiments") == 0


@pytest.mark.asyncio
async def test_create_update_delete_each_write_an_audit_row_and_keep_the_hubs_stops(client, aconn, setup):
    sid = await _admin(aconn)
    created = await client.post("/api/admin/experiments", json=_body(setup), cookies={"sid": sid}, headers=_ORIGIN)
    assert created.status_code == 201, created.text
    experiment = created.json()
    assert experiment["hub"] == {"place_id": setup["place"], "name": "温品"}
    assert [(r["route_code"], r["role"]) for r in experiment["routes"]] == [
        ("29", "treated"),
        ("30", "control"),
        ("2", "control"),
    ]
    kept = await aconn.fetch(
        "SELECT agency_id, stop_id FROM experiment_hub_stops WHERE experiment_id = $1 ORDER BY 1", experiment["id"]
    )
    assert [tuple(r) for r in kept] == [(setup["bus"], "N1"), (setup["tram"], "N2")]

    replaced = _body(setup, hub_place_id=None, post_days=None, active=False, routes=_body(setup)["routes"][:2])
    updated = await client.patch(
        f"/api/admin/experiments/{experiment['id']}", json=replaced, cookies={"sid": sid}, headers=_ORIGIN
    )
    assert updated.status_code == 200, updated.text
    assert (updated.json()["active"], updated.json()["post_days"], len(updated.json()["routes"])) == (False, None, 2)
    assert updated.json()["hub"] is None
    assert await aconn.fetchval("SELECT count(*) FROM experiment_hub_stops") == 0

    deleted = await client.delete(f"/api/admin/experiments/{experiment['id']}", cookies={"sid": sid}, headers=_ORIGIN)
    assert deleted.status_code == 204
    assert await aconn.fetchval("SELECT count(*) FROM experiment_routes") == 0

    audit = await _audit(aconn)
    assert [(a["action"], a["target_type"], a["target_id"]) for a in audit] == [
        ("experiment.create", "experiment", str(experiment["id"])),
        ("experiment.update", "experiment", str(experiment["id"])),
        ("experiment.delete", "experiment", str(experiment["id"])),
    ]
    assert len(audit[0]["after"]["routes"]) == 3
    assert audit[1]["before"]["active"] is True and audit[1]["after"]["active"] is False
    assert len(audit[1]["before"]["routes"]) == 3
    assert audit[2]["before"]["name"] == "29号線 フィーダー化"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"end_date": "2026-02-01"}, id="ends before it starts"),
        pytest.param({"pre_days": 3}, id="pre-period too short"),
        pytest.param({"post_days": 400}, id="post-period too long"),
        pytest.param({"name": "  "}, id="blank name"),
        pytest.param({"routes": []}, id="no route"),
        pytest.param({"routes": [{"agency_id": 1, "route_code": "30", "role": "control"}]}, id="no treated route"),
        pytest.param({"routes": [{"agency_id": 1, "route_code": "29", "role": "treated"}] * 2}, id="one route twice"),
        pytest.param({"end_date": "2027-03-01"}, id="longer than the longest range"),
    ],
)
async def test_an_unusable_definition_is_refused(client, aconn, setup, overrides):
    r = await client.post(
        "/api/admin/experiments", json=_body(setup, **overrides), cookies={"sid": await _admin(aconn)}, headers=_ORIGIN
    )
    assert r.status_code == 422
    assert await aconn.fetchval("SELECT count(*) FROM experiments") == 0


@pytest.mark.asyncio
async def test_an_unknown_place_or_agency_is_refused_and_named(client, aconn, setup):
    sid = await _admin(aconn)
    place = await client.post(
        "/api/admin/experiments",
        json=_body(setup, hub_place_id="0000000000000000"),
        cookies={"sid": sid},
        headers=_ORIGIN,
    )
    assert place.status_code == 422 and "0000000000000000" in place.json()["detail"]
    agency = await client.post(
        "/api/admin/experiments",
        json=_body(setup, routes=[{"agency_id": 99999, "route_code": "1", "role": "treated"}]),
        cookies={"sid": sid},
        headers=_ORIGIN,
    )
    assert agency.status_code == 422 and "99999" in agency.json()["detail"]
    assert await aconn.fetchval("SELECT count(*) FROM experiments") == 0
    assert await aconn.fetchval("SELECT count(*) FROM admin_audit") == 0


@pytest.mark.asyncio
async def test_the_number_of_experiments_is_capped(client, aconn, setup, monkeypatch):
    monkeypatch.setattr(admin_experiments, "MAX_EXPERIMENTS", 1)
    sid = await _admin(aconn)
    first = await client.post("/api/admin/experiments", json=_body(setup), cookies={"sid": sid}, headers=_ORIGIN)
    assert first.status_code == 201
    second = await client.post("/api/admin/experiments", json=_body(setup), cookies={"sid": sid}, headers=_ORIGIN)
    assert second.status_code == 409
    assert await aconn.fetchval("SELECT count(*) FROM experiments") == 1


@pytest.mark.asyncio
async def test_missing_experiments_are_404_and_unaudited(client, aconn, setup):
    sid = await _admin(aconn)
    patched = await client.patch(
        "/api/admin/experiments/999", json=_body(setup, active=True), cookies={"sid": sid}, headers=_ORIGIN
    )
    deleted = await client.delete("/api/admin/experiments/999", cookies={"sid": sid}, headers=_ORIGIN)
    assert (patched.status_code, deleted.status_code) == (404, 404)
    assert await aconn.fetchval("SELECT count(*) FROM admin_audit") == 0


@pytest.mark.asyncio
async def test_a_replacement_leaving_a_field_out_is_refused_not_reset(client, aconn, setup):
    sid = await _admin(aconn)
    created = await client.post(
        "/api/admin/experiments", json=_body(setup, active=False), cookies={"sid": sid}, headers=_ORIGIN
    )
    body = {k: v for k, v in _body(setup).items() if k != "post_days"}
    r = await client.patch(
        f"/api/admin/experiments/{created.json()['id']}",
        json={**body, "active": False},
        cookies={"sid": sid},
        headers=_ORIGIN,
    )
    assert r.status_code == 422
    assert await aconn.fetchval("SELECT post_days FROM experiments") == 28


@pytest.mark.asyncio
async def test_the_list_is_admin_only_and_holds_inactive_experiments(client, aconn, setup):
    sid = await _admin(aconn)
    await client.post("/api/admin/experiments", json=_body(setup, active=False), cookies={"sid": sid}, headers=_ORIGIN)
    user = (await seed_session(aconn, role="user")).sid
    assert (await client.get("/api/admin/experiments", cookies={"sid": user})).status_code == 403
    assert (await client.get("/api/admin/experiments")).status_code == 401
    listed = (await client.get("/api/admin/experiments", cookies={"sid": sid})).json()
    assert [(e["name"], e["active"], len(e["routes"])) for e in listed] == [("29号線 フィーダー化", False, 3)]
    # The public list holds active experiments only.
    assert (await client.get("/api/experiments")).json() == {"experiments": []}


async def _kept(aconn, experiment_id: int) -> list[tuple]:
    rows = await aconn.fetch(
        "SELECT agency_id, stop_id FROM experiment_hub_stops WHERE experiment_id = $1 ORDER BY 1, 2", experiment_id
    )
    return [tuple(r) for r in rows]


@pytest.mark.asyncio
async def test_a_period_of_the_longest_range_is_accepted(client, aconn, setup):
    # 2026-03-01 to 2027-02-28 is 365 days, both ends counted.
    body = _body(setup, start_date="2026-03-01", end_date="2027-02-28")
    r = await client.post("/api/admin/experiments", json=body, cookies={"sid": await _admin(aconn)}, headers=_ORIGIN)
    assert r.status_code == 201, r.text


@pytest.mark.asyncio
async def test_an_edit_after_a_rebuild_moved_the_hubs_id_keeps_its_stops(client, aconn, pg_conn, setup):
    sid = await _admin(aconn)
    created = (
        await client.post("/api/admin/experiments", json=_body(setup), cookies={"sid": sid}, headers=_ORIGIN)
    ).json()
    # A stop sorting below N1 joins the place and becomes its lowest member, so its id moves.
    _stop(pg_conn, setup["bus"], "A0", "温品", 34.42)
    assert stop_places.rebuild(pg_conn)
    pg_conn.commit()
    assert await aconn.fetchval("SELECT count(*) FROM stop_places WHERE place_id = $1", setup["place"]) == 0

    edit = _body(setup, active=False)
    r = await client.patch(f"/api/admin/experiments/{created['id']}", json=edit, cookies={"sid": sid}, headers=_ORIGIN)

    assert r.status_code == 200, r.text
    assert await _kept(aconn, created["id"]) == [(setup["bus"], "N1"), (setup["tram"], "N2")]
    listed = (await client.get("/api/admin/experiments", cookies={"sid": sid})).json()
    moved = await aconn.fetchval("SELECT place_id FROM stop_place_members WHERE stop_id = 'A0'")
    assert listed[0]["hub_place_id"] == setup["place"]
    assert listed[0]["hub"] == {"place_id": moved, "name": "温品"}


@pytest.mark.asyncio
async def test_a_new_hub_reads_its_stops_and_a_cleared_one_drops_them(client, aconn, pg_conn, setup):
    sid = await _admin(aconn)
    created = (
        await client.post("/api/admin/experiments", json=_body(setup), cookies={"sid": sid}, headers=_ORIGIN)
    ).json()
    _stop(pg_conn, setup["bus"], "O1", "大内越峠", 34.50)
    stop_places.rebuild(pg_conn)
    pg_conn.commit()
    other = await aconn.fetchval("SELECT place_id FROM stop_place_members WHERE stop_id = 'O1'")

    url = f"/api/admin/experiments/{created['id']}"
    moved = await client.patch(
        url, json=_body(setup, hub_place_id=other, active=True), cookies={"sid": sid}, headers=_ORIGIN
    )
    assert moved.status_code == 200, moved.text
    assert await _kept(aconn, created["id"]) == [(setup["bus"], "O1")]

    cleared = await client.patch(
        url, json=_body(setup, hub_place_id=None, active=True), cookies={"sid": sid}, headers=_ORIGIN
    )
    assert cleared.status_code == 200, cleared.text
    assert await _kept(aconn, created["id"]) == []


@pytest.mark.asyncio
async def test_a_hub_none_of_whose_stops_is_in_a_place_lists_as_unresolved(client, aconn, pg_conn, setup):
    sid = await _admin(aconn)
    await client.post("/api/admin/experiments", json=_body(setup), cookies={"sid": sid}, headers=_ORIGIN)
    with pg_conn.cursor() as cur:
        cur.execute("DELETE FROM static_stops WHERE stop_id IN ('N1', 'N2')")
    stop_places.rebuild(pg_conn)
    pg_conn.commit()
    listed = (await client.get("/api/admin/experiments", cookies={"sid": sid})).json()
    assert listed[0]["hub"] == {"place_id": None, "name": None}


@pytest.mark.asyncio
async def test_a_hub_whose_operators_are_all_soft_deleted_lists_as_unresolved(client, aconn, setup):
    # The public screen reads the hub at live operators only, so the admin
    # list names no place either.
    sid = await _admin(aconn)
    await client.post("/api/admin/experiments", json=_body(setup), cookies={"sid": sid}, headers=_ORIGIN)
    await aconn.execute(
        "UPDATE agencies SET deleted_at = now() WHERE agency_id = ANY($1::int[])", [setup["bus"], setup["tram"]]
    )
    listed = (await client.get("/api/admin/experiments", cookies={"sid": sid})).json()
    assert listed[0]["hub"] == {"place_id": None, "name": None}


@pytest.mark.asyncio
async def test_a_soft_deleted_operators_route_stays_listed_but_cannot_be_written(client, aconn, setup):
    sid = await _admin(aconn)
    created = (
        await client.post("/api/admin/experiments", json=_body(setup), cookies={"sid": sid}, headers=_ORIGIN)
    ).json()
    await aconn.execute("UPDATE agencies SET deleted_at = now() WHERE agency_id = $1", setup["tram"])
    listed = (await client.get("/api/admin/experiments", cookies={"sid": sid})).json()
    assert len(listed[0]["routes"]) == 3
    r = await client.patch(
        f"/api/admin/experiments/{created['id']}", json=_body(setup, active=True), cookies={"sid": sid}, headers=_ORIGIN
    )
    assert r.status_code == 422 and str(setup["tram"]) in r.json()["detail"]


@pytest.mark.asyncio
async def test_refreshing_a_hub_reads_its_place_again_under_the_same_id(client, aconn, pg_conn, setup):
    sid = await _admin(aconn)
    created = (
        await client.post("/api/admin/experiments", json=_body(setup), cookies={"sid": sid}, headers=_ORIGIN)
    ).json()
    # A stop sorting above N1 joins the place, whose id stays.
    _stop(pg_conn, setup["bus"], "N3", "温品", 34.42)
    stop_places.rebuild(pg_conn)
    pg_conn.commit()
    assert await aconn.fetchval("SELECT place_id FROM stop_place_members WHERE stop_id = 'N3'") == setup["place"]
    url = f"/api/admin/experiments/{created['id']}"

    same = await client.patch(url, json=_body(setup, active=True), cookies={"sid": sid}, headers=_ORIGIN)
    assert same.status_code == 200, same.text
    assert await _kept(aconn, created["id"]) == [(setup["bus"], "N1"), (setup["tram"], "N2")]

    refreshed = await client.patch(
        url, json=_body(setup, active=True, refresh_hub=True), cookies={"sid": sid}, headers=_ORIGIN
    )
    assert refreshed.status_code == 200, refreshed.text
    assert await _kept(aconn, created["id"]) == [(setup["bus"], "N1"), (setup["bus"], "N3"), (setup["tram"], "N2")]
    audit = (await _audit(aconn))[-1]
    assert (audit["action"], audit["after"]["refresh_hub"]) == ("experiment.update", True)
    assert audit["after"]["hub_stops"] == [[setup["bus"], "N1"], [setup["bus"], "N3"], [setup["tram"], "N2"]]

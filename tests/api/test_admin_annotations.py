"""``/api/admin/annotations``: admin-only writes of the notes an agency's charts
show to every reader, each audited in the same transaction as the change."""

import json

import httpx
import pytest
from httpx import ASGITransport

from api.routers import admin_annotations
from tests.conftest import _test_pool
from tests.fixtures.users import seed_session

_ORIGIN = {"Origin": "http://test"}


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
    return agency_id


def _body(agency: int, **overrides) -> dict:
    body = {
        "agency_id": agency,
        "scope": "agency",
        "scope_id": None,
        "start_date": "2026-08-06",
        "end_date": "2026-08-06",
        "title": "平和記念式典 交通規制",
        "body": "",
    }
    return {**body, **overrides}


def _edit(agency: int, **overrides) -> dict:
    body = _body(agency, **overrides)
    del body["agency_id"]
    return body


async def _audit(aconn) -> list[dict]:
    rows = await aconn.fetch("SELECT action, target_type, target_id, before, after FROM admin_audit ORDER BY id")
    return [
        {**dict(r), "before": r["before"] and json.loads(r["before"]), "after": r["after"] and json.loads(r["after"])}
        for r in rows
    ]


@pytest.mark.asyncio
async def test_a_non_admin_cannot_create_a_note(client, aconn, agency):
    sid = (await seed_session(aconn, role="user")).sid
    r = await client.post("/api/admin/annotations", json=_body(agency), cookies={"sid": sid}, headers=_ORIGIN)
    assert r.status_code == 403
    assert await aconn.fetchval("SELECT count(*) FROM annotations") == 0


@pytest.mark.asyncio
async def test_an_anonymous_caller_cannot_create_a_note(client, aconn, agency):
    r = await client.post("/api/admin/annotations", json=_body(agency), headers=_ORIGIN)
    assert r.status_code == 401
    assert await aconn.fetchval("SELECT count(*) FROM annotations") == 0


@pytest.mark.asyncio
async def test_a_cross_site_create_is_refused(client, aconn, agency):
    sid = (await seed_session(aconn, role="admin")).sid
    r = await client.post(
        "/api/admin/annotations",
        json=_body(agency),
        cookies={"sid": sid},
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403
    assert await aconn.fetchval("SELECT count(*) FROM annotations") == 0


@pytest.mark.asyncio
async def test_create_update_delete_each_write_an_audit_row_and_the_note_reaches_readers(client, aconn, agency):
    admin = await seed_session(aconn, role="admin")
    created = await client.post(
        "/api/admin/annotations", json=_body(agency, body="  市中心部  "), cookies={"sid": admin.sid}, headers=_ORIGIN
    )
    assert created.status_code == 201, created.text
    note = created.json()
    assert note["body"] == "市中心部"
    assert note["created_by"] == admin.user_id

    read = await client.get(f"/api/{agency}/annotations?from=2026-08-01&to=2026-08-31")
    assert [(a["kind"], a["id"], a["title"]) for a in read.json()["annotations"] if a["kind"] == "note"] == [
        ("note", note["id"], "平和記念式典 交通規制")
    ]
    assert "created_by" not in read.json()["annotations"][0]

    updated = await client.patch(
        f"/api/admin/annotations/{note['id']}",
        json=_edit(agency, scope="route", scope_id="R1", end_date="2026-08-07"),
        cookies={"sid": admin.sid},
        headers=_ORIGIN,
    )
    assert updated.status_code == 200, updated.text
    assert (updated.json()["scope_id"], updated.json()["end_date"]) == ("R1", "2026-08-07")

    deleted = await client.delete(f"/api/admin/annotations/{note['id']}", cookies={"sid": admin.sid}, headers=_ORIGIN)
    assert deleted.status_code == 204
    assert await aconn.fetchval("SELECT count(*) FROM annotations") == 0

    audit = await _audit(aconn)
    assert [(a["action"], a["target_type"], a["target_id"]) for a in audit] == [
        ("annotation.create", "annotation", str(note["id"])),
        ("annotation.update", "annotation", str(note["id"])),
        ("annotation.delete", "annotation", str(note["id"])),
    ]
    assert audit[0]["before"] is None and audit[0]["after"]["scope"] == "agency"
    assert audit[1]["before"]["scope"] == "agency" and audit[1]["after"]["scope_id"] == "R1"
    assert audit[2]["before"]["end_date"] == "2026-08-07" and audit[2]["after"] is None


@pytest.mark.parametrize(
    ("overrides", "detail"),
    [
        ({"agency_id": 999999}, "agency_id"),
        ({"scope": "route", "scope_id": "nope"}, "scope_id"),
    ],
)
@pytest.mark.asyncio
async def test_an_unknown_agency_or_route_is_refused_and_unaudited(client, aconn, agency, overrides, detail):
    sid = (await seed_session(aconn, role="admin")).sid
    r = await client.post(
        "/api/admin/annotations", json=_body(agency, **overrides), cookies={"sid": sid}, headers=_ORIGIN
    )
    assert r.status_code == 422
    assert detail in r.json()["detail"]
    assert await aconn.fetchval("SELECT count(*) FROM annotations") == 0
    assert await _audit(aconn) == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"end_date": "2026-08-05"},
        {"scope": "route", "scope_id": None},
        {"scope": "agency", "scope_id": "R1"},
        {"title": "   "},
        {"title": "x" * 121},
        {"body": "x" * 2001},
        {"scope_id": "x" * 129, "scope": "route"},
    ],
)
@pytest.mark.asyncio
async def test_misordered_dates_mismatched_scopes_and_overlong_text_are_refused(client, aconn, agency, overrides):
    sid = (await seed_session(aconn, role="admin")).sid
    r = await client.post(
        "/api/admin/annotations", json=_body(agency, **overrides), cookies={"sid": sid}, headers=_ORIGIN
    )
    assert r.status_code == 422
    assert await aconn.fetchval("SELECT count(*) FROM annotations") == 0


@pytest.mark.asyncio
async def test_a_deleted_agency_is_refused(client, aconn, agency):
    await aconn.execute("UPDATE agencies SET deleted_at = now() WHERE agency_id = $1", agency)
    sid = (await seed_session(aconn, role="admin")).sid
    r = await client.post("/api/admin/annotations", json=_body(agency), cookies={"sid": sid}, headers=_ORIGIN)
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_missing_notes_are_404_and_unaudited(client, aconn, agency):
    sid = (await seed_session(aconn, role="admin")).sid
    patch = await client.patch("/api/admin/annotations/999", json=_edit(agency), cookies={"sid": sid}, headers=_ORIGIN)
    delete = await client.delete("/api/admin/annotations/999", cookies={"sid": sid}, headers=_ORIGIN)
    assert (patch.status_code, delete.status_code) == (404, 404)
    assert await _audit(aconn) == []


@pytest.mark.asyncio
async def test_a_replacement_leaving_the_body_out_is_refused_not_reset(client, aconn, agency):
    sid = (await seed_session(aconn, role="admin")).sid
    created = await client.post(
        "/api/admin/annotations", json=_body(agency, body="市中心部"), cookies={"sid": sid}, headers=_ORIGIN
    )
    note_id = created.json()["id"]
    edit = _edit(agency)
    del edit["body"]
    r = await client.patch(f"/api/admin/annotations/{note_id}", json=edit, cookies={"sid": sid}, headers=_ORIGIN)
    assert r.status_code == 422
    assert await aconn.fetchval("SELECT body FROM annotations WHERE id = $1", note_id) == "市中心部"


@pytest.mark.asyncio
async def test_a_route_observed_recently_but_not_in_the_timetable_can_be_noted(client, aconn, agency):
    await aconn.execute(
        "INSERT INTO agg_route_daily (agency_id, date, route_code, service_type, avg_delay_sec, worst_delay_sec, "
        "trips_observed, samples, last_seen_at) VALUES ($1, CURRENT_DATE - 10, 'RETIRED', '', 60, 120, 3, 30, now()), "
        "($1, CURRENT_DATE - $2::int - 1, 'LONG_GONE', '', 60, 120, 3, 30, now())",
        agency,
        admin_annotations.ROUTE_OBSERVED_DAYS,
    )
    sid = (await seed_session(aconn, role="admin")).sid
    r = await client.post(
        "/api/admin/annotations",
        json=_body(agency, scope="route", scope_id="RETIRED"),
        cookies={"sid": sid},
        headers=_ORIGIN,
    )
    assert r.status_code == 201, r.text
    gone = await client.post(
        "/api/admin/annotations",
        json=_body(agency, scope="route", scope_id="LONG_GONE"),
        cookies={"sid": sid},
        headers=_ORIGIN,
    )
    assert gone.status_code == 422


@pytest.mark.asyncio
async def test_a_replacement_keeping_its_route_is_not_checked_again(client, aconn, agency):
    sid = (await seed_session(aconn, role="admin")).sid
    created = await client.post(
        "/api/admin/annotations",
        json=_body(agency, scope="route", scope_id="R1"),
        cookies={"sid": sid},
        headers=_ORIGIN,
    )
    note_id = created.json()["id"]
    await aconn.execute("DELETE FROM static_routes WHERE agency_id = $1", agency)
    kept = await client.patch(
        f"/api/admin/annotations/{note_id}",
        json=_edit(agency, scope="route", scope_id="R1", title="迂回（延長）"),
        cookies={"sid": sid},
        headers=_ORIGIN,
    )
    assert kept.status_code == 200, kept.text
    moved = await client.patch(
        f"/api/admin/annotations/{note_id}",
        json=_edit(agency, scope="route", scope_id="R9"),
        cookies={"sid": sid},
        headers=_ORIGIN,
    )
    assert moved.status_code == 422
    assert "scope_id" in moved.json()["detail"]

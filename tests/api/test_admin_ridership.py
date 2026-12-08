"""``/api/admin/ridership``: an admin uploads an aggregate ridership CSV, reads a
dry-run preview, commits it as one audited import, lists and deletes imports,
and reads each route's coverage, where a cell below k reads as unknown."""

import json

import httpx
import pytest
from httpx import ASGITransport

from api.routers import admin_ridership
from tests.conftest import _test_pool
from tests.fixtures.users import seed_session

_ORIGIN = {"Origin": "http://test", "Content-Type": "text/csv"}
_HEADER_ONLY = "stop_id,day_type,band_start,band_end,boardings\n"
_CSV = (
    "stop_id,stop_name,route,day_type,band_start,band_end,boardings,alightings\n"
    ",広島駅,,weekday,07:00,08:00,120,95\n"
    "S2,,29,weekday,07:00,08:00,5,\n"
    "S3,,,weekday,08:00,09:00,40,\n"
    "S4,,29,weekday,08:00,09:00,30,\n"
    "NOPE,,29,weekday,07:00,08:00,50,\n"
    "PS,,,weekday,07:00,08:00,50,\n"
)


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


_STOP = "INSERT INTO static_stops (agency_id, stop_id, stop_name) VALUES (%s, %s, %s)"
_ROUTE = "INSERT INTO static_routes (agency_id, route_id, route_short_name) VALUES (%s, %s, %s)"
_STOP_TIME = "INSERT INTO static_stop_times (agency_id, trip_id, stop_sequence, stop_id) VALUES (%s, %s, %s, %s)"


@pytest.fixture
def agency_id(pg_conn) -> int:
    """広島駅 is a parent station PS no trip calls at and two poles, S1 on
    route 29 and S1b on route 30, in one stop_clusters group. Route 29 runs
    S1–S2–S3, route 30 runs S1b–S3–S4, route 31 is in routes.txt with no
    trip."""
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO agencies (agency_name, feed_url) VALUES ('bus', 'http://bus/rt') RETURNING agency_id")
        aid = cur.fetchone()[0]
        stops = [
            ("PS", "広島駅"),
            ("S1", "広島駅"),
            ("S1b", "広島駅"),
            ("S2", "八丁堀"),
            ("S3", "紙屋町"),
            ("S4", "十日市"),
        ]
        for stop_id, name in stops:
            cur.execute(_STOP, (aid, stop_id, name))
        for stop_id, name, cluster in [("S1", "広島駅", 0), ("S1b", "広島駅", 0), ("S3", "紙屋町", 0)]:
            cur.execute(
                "INSERT INTO stop_clusters (agency_id, stop_id, name_key, cluster_id) VALUES (%s, %s, %s, %s)",
                (aid, stop_id, name, cluster),
            )
        for route_id, short in [("29", "29号"), ("30", "30号"), ("31", "31号")]:
            cur.execute(_ROUTE, (aid, route_id, short))
        for trip_id, route_id, trip_stops in [("T29", "29", ["S1", "S2", "S3"]), ("T30", "30", ["S1b", "S3", "S4"])]:
            cur.execute(
                "INSERT INTO static_trips (agency_id, trip_id, route_id, static_version_id) VALUES (%s, %s, %s, 'v1')",
                (aid, trip_id, route_id),
            )
            for seq, stop_id in enumerate(trip_stops, start=1):
                cur.execute(_STOP_TIME, (aid, trip_id, seq, stop_id))
    pg_conn.commit()
    return aid


def _params(agency_id: int, **overrides) -> dict:
    return {
        "agency_id": agency_id,
        "source_kind": "survey",
        "label": "2026年6月 乗降調査",
        "period_start": "2026-06-01",
        "period_end": "2026-06-30",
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


async def _commit(client, aconn, agency_id, sid=None, csv=_CSV) -> httpx.Response:
    return await client.post(
        "/api/admin/ridership/imports",
        params=_params(agency_id),
        content=csv.encode(),
        cookies={"sid": sid or await _admin(aconn)},
        headers=_ORIGIN,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/api/admin/ridership/preview"),
        ("POST", "/api/admin/ridership/imports"),
        ("GET", "/api/admin/ridership/imports"),
        ("DELETE", "/api/admin/ridership/imports/1"),
        ("GET", "/api/admin/ridership/imports/1/coverage"),
    ],
)
async def test_every_route_is_admin_only(client, aconn, agency_id, method, path):
    sid = (await seed_session(aconn, role="user")).sid
    kwargs = {"params": _params(agency_id), "content": _CSV.encode()} if method == "POST" else {}
    r = await client.request(method, path, cookies={"sid": sid}, headers=_ORIGIN, **kwargs)
    assert r.status_code == 403
    anonymous = await client.request(method, path, headers=_ORIGIN, **kwargs)
    assert anonymous.status_code == 401
    assert await aconn.fetchval("SELECT count(*) FROM ridership_imports") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/api/admin/ridership/preview", "/api/admin/ridership/imports"])
async def test_a_cross_site_upload_is_refused(client, aconn, agency_id, path):
    r = await client.post(
        path,
        params=_params(agency_id),
        content=_CSV.encode(),
        cookies={"sid": await _admin(aconn)},
        headers={"Origin": "https://evil.example", "Content-Type": "text/csv"},
    )
    assert r.status_code == 403
    assert await aconn.fetchval("SELECT count(*) FROM ridership_imports") == 0


@pytest.mark.asyncio
async def test_the_preview_counts_and_names_rejections_and_writes_nothing(client, aconn, agency_id):
    r = await client.post(
        "/api/admin/ridership/preview",
        params=_params(agency_id),
        content=_CSV.encode(),
        cookies={"sid": await _admin(aconn)},
        headers=_ORIGIN,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["accepted"], body["suppressed"], body["rejected"]) == (2, 1, 3)
    assert body["rejections"] == [
        {"row": 5, "code": "route_not_at_stop", "column": "route", "value": "29"},
        {"row": 6, "code": "unknown_stop", "column": "stop_id", "value": "NOPE"},
        {"row": 7, "code": "unserved_stop", "column": "stop_id", "value": "PS"},
    ]
    assert await aconn.fetchval("SELECT count(*) FROM ridership_imports") == 0
    assert await aconn.fetchval("SELECT count(*) FROM ridership_observations") == 0
    assert await _audit(aconn) == []


@pytest.mark.asyncio
async def test_committing_writes_the_rows_and_one_audit_row_without_the_rows_themselves(client, aconn, agency_id):
    r = await _commit(client, aconn, agency_id)
    assert r.status_code == 201, r.text
    out = r.json()
    assert (out["accepted_rows"], out["suppressed_rows"], out["rejected_rows"]) == (2, 1, 3)
    assert (out["agency_id"], out["source_kind"], out["label"]) == (agency_id, "survey", "2026年6月 乗降調査")
    assert out["uploaded_by"] is not None
    rows = await aconn.fetch(
        "SELECT stop_ids, stop_label, route_code, boardings, boardings_suppressed "
        "FROM ridership_observations ORDER BY stop_ids"
    )
    assert [tuple(r) for r in rows] == [
        (["S1", "S1b"], "広島駅", None, 120, False),
        (["S2"], "S2", "29", None, True),
        (["S3"], "S3", None, 40, False),
    ]
    (audit,) = await _audit(aconn)
    assert (audit["action"], audit["target_type"], audit["target_id"]) == (
        "ridership.import",
        "ridership_import",
        str(out["id"]),
    )
    assert audit["after"]["accepted_rows"] == 2
    assert "S1" not in json.dumps(audit["after"])


@pytest.mark.asyncio
async def test_a_column_the_import_does_not_read_refuses_the_file_with_its_code(client, aconn, agency_id):
    csv = "stop_id,day_type,band_start,band_end,boardings,card_id\nS1,weekday,07:00,08:00,50,123\n"
    r = await _commit(client, aconn, agency_id, csv=csv)
    assert r.status_code == 422
    assert (r.json()["code"], r.json()["columns"]) == ("unknown_columns", "card_id")
    assert await aconn.fetchval("SELECT count(*) FROM ridership_imports") == 0


@pytest.mark.asyncio
async def test_a_file_with_nothing_to_store_is_not_imported(client, aconn, agency_id):
    r = await _commit(client, aconn, agency_id, csv=_HEADER_ONLY + "NOPE,weekday,07:00,08:00,50\n")
    assert r.status_code == 422
    assert r.json()["code"] == "nothing_to_import"
    assert await aconn.fetchval("SELECT count(*) FROM ridership_imports") == 0


@pytest.mark.asyncio
async def test_an_upload_over_the_byte_cap_is_refused_before_it_is_read(client, aconn, agency_id, monkeypatch):
    monkeypatch.setattr(admin_ridership, "MAX_UPLOAD_BYTES", 64)
    r = await _commit(client, aconn, agency_id)
    assert r.status_code == 413
    assert r.json()["code"] == "too_large"


@pytest.mark.asyncio
async def test_an_agency_without_a_loaded_timetable_is_refused(client, aconn, pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO agencies (agency_name, feed_url) VALUES ('new', 'http://new/rt') RETURNING agency_id")
        aid = cur.fetchone()[0]
    pg_conn.commit()
    r = await _commit(client, aconn, aid)
    assert r.status_code == 422
    assert r.json()["code"] == "no_timetable"


@pytest.mark.asyncio
@pytest.mark.parametrize("overrides", [{"source_kind": "api"}, {"label": "  "}, {"agency_id": "x"}])
async def test_malformed_provenance_is_refused(client, aconn, agency_id, overrides):
    r = await client.post(
        "/api/admin/ridership/preview",
        params={**_params(agency_id), **overrides},
        content=_CSV.encode(),
        cookies={"sid": await _admin(aconn)},
        headers=_ORIGIN,
    )
    assert r.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"period_end": "2026-05-01"}, "bad_period"),
        ({"period_start": "2026-01-01", "period_end": "2027-01-02"}, "period_too_long"),
        ({"agency_id": 999999}, "unknown_agency"),
    ],
)
async def test_a_period_or_agency_the_import_cannot_take_is_refused_with_a_code(
    client, aconn, agency_id, overrides, code
):
    r = await client.post(
        "/api/admin/ridership/preview",
        params={**_params(agency_id), **overrides},
        content=_CSV.encode(),
        cookies={"sid": await _admin(aconn)},
        headers=_ORIGIN,
    )
    assert r.status_code == 422
    assert r.json()["code"] == code


@pytest.mark.asyncio
async def test_imports_are_listed_newest_first_and_a_delete_cascades_and_is_audited(client, aconn, agency_id):
    sid = await _admin(aconn)
    first = (await _commit(client, aconn, agency_id, sid)).json()
    second = (await _commit(client, aconn, agency_id, sid)).json()
    listed = await client.get("/api/admin/ridership/imports", cookies={"sid": sid})
    assert listed.status_code == 200
    assert [i["id"] for i in listed.json()] == [second["id"], first["id"]]
    assert listed.json()[0]["agency_name"] == "bus"

    gone = await client.delete(f"/api/admin/ridership/imports/{first['id']}", cookies={"sid": sid}, headers=_ORIGIN)
    assert gone.status_code == 204
    assert await aconn.fetchval("SELECT count(*) FROM ridership_observations WHERE import_id = $1", first["id"]) == 0
    assert await aconn.fetchval("SELECT count(*) FROM ridership_observations WHERE import_id = $1", second["id"]) == 3
    audit = await _audit(aconn)
    assert [a["action"] for a in audit] == ["ridership.import", "ridership.import", "ridership.delete"]
    assert audit[-1]["before"]["id"] == first["id"]

    again = await client.delete(f"/api/admin/ridership/imports/{first['id']}", cookies={"sid": sid}, headers=_ORIGIN)
    assert again.status_code == 404


@pytest.mark.asyncio
async def test_a_cross_site_delete_is_refused(client, aconn, agency_id):
    sid = await _admin(aconn)
    out = (await _commit(client, aconn, agency_id, sid)).json()
    r = await client.delete(
        f"/api/admin/ridership/imports/{out['id']}", cookies={"sid": sid}, headers={"Origin": "https://evil.example"}
    )
    assert r.status_code == 403
    assert await aconn.fetchval("SELECT count(*) FROM ridership_imports") == 1


@pytest.mark.asyncio
async def test_coverage_counts_each_routes_stops_and_reads_a_cell_below_k_as_unknown(client, aconn, agency_id):
    sid = await _admin(aconn)
    out = (await _commit(client, aconn, agency_id, sid)).json()
    r = await client.get(f"/api/admin/ridership/imports/{out['id']}/coverage", cookies={"sid": sid})
    assert r.status_code == 200, r.text
    routes = {row["route_code"]: row for row in r.json()["routes"]}
    assert set(routes) == {"29", "30", "31"}

    # 広島駅's route-less cell covers S1 for route 29 and S1b for route 30; S2's
    # only cell is below k, so its count is unknown, not 0 and not missing;
    # S3's route-less cell covers it for both routes.
    r29 = routes["29"]
    assert r29["route_name"] == "29号"
    assert (r29["stops"], r29["stops_counted"], r29["stops_withheld"], r29["stops_without_data"]) == (3, 2, 1, 0)
    assert r29["share"] == pytest.approx(2 / 3)
    assert r29["bands"] == [
        {"start_min": 420, "end_min": 480, "stops_counted": 1, "stops_withheld": 1},
        {"start_min": 480, "end_min": 540, "stops_counted": 1, "stops_withheld": 0},
    ]

    # S4's row named route 29, which does not call there, and was refused.
    r30 = routes["30"]
    assert (r30["stops"], r30["stops_counted"], r30["stops_withheld"], r30["stops_without_data"]) == (3, 2, 0, 1)
    assert r30["share"] == pytest.approx(2 / 3)

    r31 = routes["31"]
    assert (r31["stops"], r31["share"], r31["bands"]) == (0, None, [])


@pytest.mark.asyncio
async def test_a_cell_naming_a_route_the_timetable_no_longer_has_adds_no_route(client, aconn, agency_id):
    # A timetable reload can retire a route an import named when it was matched.
    sid = await _admin(aconn)
    out = (await _commit(client, aconn, agency_id, sid)).json()
    await aconn.execute(
        "INSERT INTO ridership_observations (import_id, agency_id, stop_ids, stop_label, route_code, "
        "band_start_min, band_end_min, boardings) VALUES ($1, $2, '{S2}', 'S2', '99', 420, 480, 50)",
        out["id"],
        agency_id,
    )
    r = await client.get(f"/api/admin/ridership/imports/{out['id']}/coverage", cookies={"sid": sid})
    assert r.status_code == 200, r.text
    assert [row["route_code"] for row in r.json()["routes"]] == ["29", "30", "31"]


@pytest.mark.asyncio
async def test_coverage_of_an_unknown_import_is_404(client, aconn, agency_id):
    r = await client.get("/api/admin/ridership/imports/999999/coverage", cookies={"sid": await _admin(aconn)})
    assert r.status_code == 404

"""GET /api/experiments/{id}: the synthetic experiment of
``tests.fixtures.synthetic_gtfs.experiment_timetable_change`` pushed through
load_static, analyze and the places, and its comparison checked against the
fixture's hand-computed figures."""

from __future__ import annotations

import io
import zipfile
from datetime import timedelta

import httpx
import pytest
from httpx import ASGITransport

from api.range import last_closed_jst_day
from pipeline import stop_places
from pipeline.cache import clear_all
from pipeline.clickhouse import insert_updates
from pipeline.static_loader import load_static
from tests.fixtures.synthetic_gtfs import ExperimentFixture, experiment_timetable_change
from tests.fixtures.users import seed_session

_ORIGIN = {"Origin": "http://test"}


@pytest.fixture
async def api(ch_async_client):
    from api.main import app
    from api.middleware.ratelimit import limiter
    from tests.conftest import _test_pool

    saved = {name: getattr(app.state, name, None) for name in ("pool", "ch_client")}
    pool = await _test_pool()
    app.state.pool, app.state.ch_client = pool, ch_async_client
    limiter.reset()
    clear_all()
    try:
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            yield http
    finally:
        await pool.close()
        for name, value in saved.items():
            setattr(app.state, name, value)


def _write_zip(tmp_path, stem: str, files: dict[str, str]) -> str:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    path = tmp_path / f"{stem}.zip"
    path.write_bytes(buf.getvalue())
    return str(path)


@pytest.fixture
def seeded(pg_conn, ch_client, tmp_path) -> tuple[ExperimentFixture, dict[int, int], str]:
    """The fixture's operators loaded, observed and analyzed, the places
    rebuilt; returns it, its operators' agency ids, and the hub's place id."""
    from pipeline.analyze import analyze

    fixture = experiment_timetable_change(last_closed_jst_day() - timedelta(days=2))
    ids: dict[int, int] = {}
    for operator, versions in fixture.zips.items():
        with pg_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO agencies (agency_name, feed_url, ingest_strategy) "
                "VALUES (%s, %s, 'static_join') RETURNING agency_id",
                (f"operator {operator}", f"https://op{operator}.example.com/rt"),
            )
            ids[operator] = cur.fetchone()[0]
        pg_conn.commit()
        for stem, files in versions:
            load_static(_write_zip(tmp_path, f"{operator}_{stem}", files), ids[operator], pg_conn, ch_client=ch_client)
        insert_updates(ch_client, ids[operator], fixture.update_rows[operator])
        analyze(ids[operator], pg_conn, ch_client)
        pg_conn.commit()
    stop_places.rebuild(pg_conn)
    pg_conn.commit()
    with pg_conn.cursor() as cur:
        cur.execute("SELECT place_id FROM stop_place_members WHERE agency_id = %s AND stop_id = 'HUB1'", (ids[1],))
        (hub,) = cur.fetchone()
    return fixture, ids, hub


async def _create(api, aconn, fixture: ExperimentFixture, ids: dict[int, int], hub: str) -> int:
    sid = (await seed_session(aconn, role="admin")).sid
    body = {
        "name": "フィーダー化実証",
        "start_date": fixture.start.isoformat(),
        "end_date": fixture.end.isoformat(),
        "pre_days": 7,
        "post_days": None,
        "hub_place_id": hub,
        "routes": [
            {"agency_id": ids[1], "route_code": "T", "role": "treated"},
            {"agency_id": ids[1], "route_code": "C", "role": "control"},
            {"agency_id": ids[2], "route_code": "X", "role": "control"},
        ],
    }
    r = await api.post("/api/admin/experiments", json=body, cookies={"sid": sid}, headers=_ORIGIN)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _cells(body: dict) -> dict[tuple[str, str], dict]:
    return {
        (route["route_code"], period): cell
        for operator in body["operators"]
        for route in operator["routes"]
        for period, cell in route["cells"].items()
        if cell is not None
    }


def _pair(body: dict, control: str) -> dict:
    (pair,) = [p for p in body["pairs"] if p["control"]["route_code"] == control]
    return pair


@pytest.mark.asyncio
async def test_the_comparison_matches_the_hand_computed_figures(api, aconn, seeded):
    fixture, ids, hub = seeded
    experiment_id = await _create(api, aconn, fixture, ids, hub)

    r = await api.get(f"/api/experiments/{experiment_id}")

    assert r.status_code == 200, r.text
    body = r.json()
    expected = fixture.expected
    assert [(p["key"], p["from"], p["to"], p["status"], p["days"]) for p in body["periods"]] == [
        ("pre", fixture.pre_first.isoformat(), (fixture.start - timedelta(days=1)).isoformat(), "ok", 7),
        ("during", fixture.start.isoformat(), fixture.end.isoformat(), "ok", 7),
    ]
    cells = _cells(body)
    for key, value in expected["on_time_pct"].items():
        assert (key, cells[key]["shown"], cells[key]["on_time_pct"]) == (key, True, value)
        assert cells[key]["on_time_ci_low"] <= value <= cells[key]["on_time_ci_high"]
    for key, value in expected["avg_delay_min"].items():
        assert (key, cells[key]["avg_delay_min"]) == (key, value)
    for key, value in expected["samples"].items():
        assert (key, cells[key]["samples"], cells[key]["coverage_pct"]) == (key, value, 100.0)
    for key, value in expected["planned_trips_per_day"].items():
        assert (key, cells[key]["planned_trips_per_day"]) == (key, value)
    for key, value in expected["planned_trips"].items():
        assert (key, cells[key]["planned_trips"]) == (key, value)

    with_c = _pair(body, "C")["differences"]["during"]
    assert with_c["on_time_pp"]["value"] == expected["on_time_pp"]
    assert with_c["on_time_pp"]["ci_low"] < expected["on_time_pp"] < with_c["on_time_pp"]["ci_high"]
    assert with_c["avg_delay_min"]["value"] == expected["avg_delay_min_did"]
    assert with_c["planned_trips_per_day"] == {
        "value": expected["planned_did"]["C"],
        "ci_low": None,
        "ci_high": None,
        "reason": None,
    }

    hub_cells = body["hub"]["cells"]
    assert body["hub"]["name"] == "実験ハブ"
    assert {k: (v["gap_hours_per_day"], v["unknown_days"]) for k, v in hub_cells.items() if v} == {
        k: (v, {}) for k, v in expected["gap_hours_per_day"].items()
    }
    for operator in body["operators"]:
        definition = operator["definition"]
        assert definition["preset"] == "standard_m1_p5"
        assert definition["method_version"]
        assert definition["value_basis"] == "feed_prediction"
        assert any(line.startswith("値の根拠") for line in operator["footnotes"])
        assert any(line.startswith("時刻表") for line in operator["footnotes"])


@pytest.mark.asyncio
async def test_no_difference_resting_on_the_feeds_is_drawn_across_operators(api, aconn, seeded):
    fixture, ids, hub = seeded
    experiment_id = await _create(api, aconn, fixture, ids, hub)

    body = (await api.get(f"/api/experiments/{experiment_id}")).json()

    pair = _pair(body, "X")
    assert pair["same_operator"] is False
    during = pair["differences"]["during"]
    for name in ("on_time_pp", "avg_delay_min", "service_delivered_pp"):
        assert during[name] == {"value": None, "ci_low": None, "ci_high": None, "reason": "cross_operator"}
    assert during["planned_trips_per_day"]["value"] == fixture.expected["planned_did"]["X"]


@pytest.mark.asyncio
async def test_a_route_the_gate_stops_carries_no_figure(api, aconn, seeded):
    fixture, ids, hub = seeded
    experiment_id = await _create(api, aconn, fixture, ids, hub)

    body = (await api.get(f"/api/experiments/{experiment_id}")).json()

    for period in ("pre", "during"):
        cell = _cells(body)[("X", period)]
        assert (cell["shown"], cell["reason"], cell["samples"]) == (False, fixture.expected["x_reason"], 7)
        assert cell["on_time_ci_half_width"] > 3.0
        for field in ("on_time_pct", "on_time_ci_low", "on_time_ci_high", "avg_delay_min", "avg_delay_ci_low"):
            assert cell[field] is None


@pytest.mark.asyncio
async def test_a_period_with_no_data_reads_as_no_data_never_zero(api, aconn, seeded):
    """Pre-period days before the first observation: no figure, and the
    difference drawn from them is not drawn."""
    fixture, ids, _hub = seeded
    sid = (await seed_session(aconn, role="admin")).sid
    body = {
        "name": "観測前",
        "start_date": fixture.pre_first.isoformat(),
        "end_date": fixture.end.isoformat(),
        "pre_days": 7,
        "post_days": None,
        "hub_place_id": None,
        "routes": [
            {"agency_id": ids[1], "route_code": "T", "role": "treated"},
            {"agency_id": ids[1], "route_code": "C", "role": "control"},
        ],
    }
    r = await api.post("/api/admin/experiments", json=body, cookies={"sid": sid}, headers=_ORIGIN)
    assert r.status_code == 201, r.text

    got = (await api.get(f"/api/experiments/{r.json()['id']}")).json()

    pre = _cells(got)[("T", "pre")]
    assert (pre["samples"], pre["shown"], pre["reason"], pre["on_time_pct"], pre["avg_delay_min"]) == (
        0,
        False,
        "no_data",
        None,
        None,
    )
    assert _pair(got, "C")["differences"]["during"]["on_time_pp"]["reason"] == "not_comparable"
    assert got["hub"] is None


@pytest.mark.asyncio
async def test_an_inactive_or_unknown_experiment_is_not_found(api, aconn):
    assert (await api.get("/api/experiments/999")).status_code == 404
    await aconn.execute(
        "INSERT INTO experiments (id, name, start_date, end_date, pre_days, active) "
        "VALUES (5, 'off', '2026-01-10', '2026-01-20', 7, false)"
    )
    assert (await api.get("/api/experiments/5")).status_code == 404
    assert (await api.get("/api/experiments")).json() == {"experiments": []}


@pytest.mark.asyncio
async def test_an_edit_is_read_at_once_not_after_the_cache_expires(api, aconn, seeded):
    fixture, ids, hub = seeded
    experiment_id = await _create(api, aconn, fixture, ids, hub)
    first = (await api.get(f"/api/experiments/{experiment_id}")).json()
    assert len(first["pairs"]) == 2

    sid = (await seed_session(aconn, role="admin")).sid
    edit = {
        "name": "フィーダー化実証",
        "start_date": fixture.start.isoformat(),
        "end_date": fixture.end.isoformat(),
        "pre_days": 7,
        "post_days": None,
        "hub_place_id": hub,
        "routes": [
            {"agency_id": ids[1], "route_code": "T", "role": "treated"},
            {"agency_id": ids[1], "route_code": "C", "role": "control"},
        ],
        "active": True,
    }
    r = await api.patch(f"/api/admin/experiments/{experiment_id}", json=edit, cookies={"sid": sid}, headers=_ORIGIN)
    assert r.status_code == 200, r.text

    second = (await api.get(f"/api/experiments/{experiment_id}")).json()
    assert [p["control"]["route_code"] for p in second["pairs"]] == ["C"]
    assert [o["agency_id"] for o in second["operators"]] == [ids[1]]


@pytest.mark.asyncio
async def test_a_soft_deleted_operator_is_left_out_and_routes_carry_both_names(api, aconn, seeded):
    fixture, ids, hub = seeded
    experiment_id = await _create(api, aconn, fixture, ids, hub)
    before = (await api.get(f"/api/experiments/{experiment_id}")).json()
    assert [o["agency_id"] for o in before["operators"]] == [ids[1], ids[2]]
    # A soft delete moves no experiment's updated_at; the cached comparison
    # must not outlive it.
    await aconn.execute("UPDATE agencies SET deleted_at = now() WHERE agency_id = $1", ids[2])

    body = (await api.get(f"/api/experiments/{experiment_id}")).json()

    assert [o["agency_id"] for o in body["operators"]] == [ids[1]]
    assert [p["control"]["route_code"] for p in body["pairs"]] == ["C"]
    treated = body["operators"][0]["routes"][0]
    assert (treated["route_code"], treated["route_short_name"], treated["route_long_name"]) == ("T", "T", None)
    assert [s["agency_id"] for s in body["hub"]["stops"]] == [ids[1]]


@pytest.mark.asyncio
async def test_a_rebuild_of_the_places_is_read_at_once(api, aconn, pg_conn, seeded):
    """A rebuild that moves the hub place's id moves no experiment's
    updated_at; the hub shows the place as it is now."""
    fixture, ids, hub = seeded
    experiment_id = await _create(api, aconn, fixture, ids, hub)
    assert (await api.get(f"/api/experiments/{experiment_id}")).json()["hub"]["place_id"] == hub

    # A stop sorting below HUB1 joins the hub's place and becomes its lowest member.
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name, stop_lat, stop_lon, geom) "
            "VALUES (%s, 'AHUB', '実験ハブ', 34.40000, 132.45000, ST_SetSRID(ST_MakePoint(132.45, 34.4), 4326))",
            (ids[1],),
        )
    assert stop_places.rebuild(pg_conn)
    pg_conn.commit()
    moved = await aconn.fetchval("SELECT place_id FROM stop_place_members WHERE stop_id = 'AHUB'")
    assert moved != hub

    body = (await api.get(f"/api/experiments/{experiment_id}")).json()
    assert (body["hub"]["place_id"], body["hub"]["name"]) == (moved, "実験ハブ")


def _workbook_rows(content: bytes, sheet: str) -> list[tuple]:
    from openpyxl import load_workbook

    return [tuple(c.value for c in row) for row in load_workbook(io.BytesIO(content))[sheet].iter_rows()]


def _table_after(rows: list[tuple], first: str) -> list[dict]:
    head = next(i for i, r in enumerate(rows) if r[0] == first)
    return [dict(zip(rows[head], r, strict=False)) for r in rows[head + 1 :] if r[1] is not None]


@pytest.mark.asyncio
async def test_the_comparison_downloads_as_a_workbook_stating_the_same_figures(api, aconn, seeded):
    from openpyxl import load_workbook

    fixture, ids, hub = seeded
    experiment_id = await _create(api, aconn, fixture, ids, hub)
    body = (await api.get(f"/api/experiments/{experiment_id}")).json()

    r = await api.get(f"/api/experiments/{experiment_id}", params={"format": "xlsx"})

    assert r.status_code == 200, r.text
    wb = load_workbook(io.BytesIO(r.content))
    definitions = [f"definitions {o['agency_id']}" for o in body["operators"]]
    assert wb.sheetnames == ["系統", "差", "結節点", *definitions, "比較の条件"]
    routes = _table_after(_workbook_rows(r.content, "系統"), "事業者")
    by_key = {(row["系統コード"], row["期間"]): row for row in routes}
    for (code, period), value in fixture.expected["on_time_pct"].items():
        label = {"pre": "実証前", "during": "実証中", "post": "実証後"}[period]
        assert by_key[(code, label)]["定時率(%)"] == value
    for period in ("実証前", "実証中"):
        stopped = by_key[("X", period)]
        assert stopped["定時率(%)"] is None and stopped["平均遅延(分)"] is None
        assert isinstance(stopped["定時率・平均遅延を示さない理由"], str)
    differences = _table_after(_workbook_rows(r.content, "差"), "対象系統の事業者")
    cross = [d for d in differences if d["対照系統"] == "X" and d["指標"] != "計画便数（1日あたり）"]
    assert cross and all(d["差"] is None for d in cross)
    assert all(d["差を示さない理由"].startswith("事業者が異なり") for d in cross)
    planned = next(d for d in differences if d["対照系統"] == "X" and d["指標"] == "計画便数（1日あたり）")
    assert planned["差"] == fixture.expected["planned_did"]["X"] and planned["差を示さない理由"] is None
    stamp = _workbook_rows(r.content, definitions[0])
    assert any(row[0] == "算出方法" and row[1] for row in stamp)


@pytest.mark.asyncio
async def test_the_results_preset_lays_out_the_workbook_and_unknown_layouts_are_refused(api, aconn, seeded):
    fixture, ids, hub = seeded
    experiment_id = await _create(api, aconn, fixture, ids, hub)

    r = await api.get(
        f"/api/experiments/{experiment_id}", params={"format": "xlsx", "layout": "jissho_kekka", "lang": "en"}
    )
    assert r.status_code == 200, r.text
    assert r.headers["content-disposition"].endswith('_jissho_kekka.xlsx"')
    rows = _workbook_rows(r.content, "routes")
    assert ("Layout", "Pilot results table") in [row[:2] for row in rows]
    assert any(row[:3] == ("Operator", "Route", "Route name") for row in rows)
    for key in ("no_such_layout", "keikaku_hyoka"):
        refused = await api.get(f"/api/experiments/{experiment_id}", params={"format": "xlsx", "layout": key})
        assert refused.status_code == 422
        assert refused.json()["detail"] == f"no experiment layout named {key!r}"
    for key in ("jissho_kekka", "no_such_layout"):
        json_layout = await api.get(f"/api/experiments/{experiment_id}", params={"layout": key})
        assert json_layout.status_code == 400, key

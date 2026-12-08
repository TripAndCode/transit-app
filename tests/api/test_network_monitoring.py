"""The places to monitor (GET /api/network/supply/monitoring), read from the
supply aggregates across operators.

Timetable A is in force until 2026-03-31 and B from 2026-04-01
(tests/api/test_network_supply.py). Over 7:00–9:00 on a weekday, S1 departs
at 7:00 and 7:30 under A, its longest gap 7:30–9:00, and at 7:00 and 8:10
under B, its longest gap 7:00–8:10. S4, where every trip ends, departs
nothing on any day.
"""

from __future__ import annotations

import io
from datetime import date
from pathlib import Path

import httpx
import pytest
from httpx import ASGITransport
from openpyxl import load_workbook

from pipeline import static_archive, stop_places, stop_supply
from pipeline.static_loader import load_static
from tests.api.test_network_supply import _A, _B, A_FIRST, B_FIRST, B_LAST, _zip
from tests.api.test_network_supply import A as STEM_A
from tests.api.test_network_supply import B as STEM_B

ON_A, ON_B = "2026-02-10", "2026-06-10"
BAND = {"day_type": "weekday", "from_hour": 7, "to_hour": 9}
_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _load_revised(pg_conn, ch_client, agency_id: int, tmp_path, build: bool) -> None:
    load_static(_zip(tmp_path, STEM_A, A_FIRST, date(2026, 12, 31), _A), agency_id, pg_conn, ch_client=ch_client)
    load_static(_zip(tmp_path, STEM_B, B_FIRST, B_LAST, _B), agency_id, pg_conn, ch_client=ch_client)
    static_archive.archive_loaded(pg_conn, ch_client, agency_id)
    if build:
        stop_supply.rebuild(pg_conn, ch_client, agency_id, full=True)
    pg_conn.commit()


@pytest.fixture
def revised(pg_conn, ch_client, agency_id, tmp_path) -> int:
    _load_revised(pg_conn, ch_client, agency_id, tmp_path, build=True)
    stop_places.rebuild(pg_conn)
    pg_conn.commit()
    return agency_id


@pytest.fixture
async def api(ch_async_client):
    from api.main import app
    from api.middleware.ratelimit import limiter
    from pipeline.cache import clear_all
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


def _by_name(body: dict) -> dict[str, dict]:
    return {p["name"]: p for p in body["places"]}


async def test_a_place_is_listed_from_the_timetable_in_force_on_the_date(revised, api):
    response = await api.get("/api/network/supply/monitoring", params={"date": ON_B, **BAND})
    assert response.status_code == 200, response.text
    body = response.json()
    from api.routers.network import MonitoringResponse

    MonitoringResponse.model_validate(body)
    places = _by_name(body)
    s1 = places["S1前"]
    assert (s1["status"], s1["tripped"]) == ("listed", ["gap", "departures"])
    assert (s1["departures"], s1["per_hour"], s1["longest_gap_min"]) == (2, 1.0, 70.0)
    assert (s1["first_sec"], s1["last_sec"]) == (7 * 3600, 8 * 3600 + 600)
    assert [o["agency_id"] for o in s1["operators"]] == [revised]
    # S4 departs nothing on any day: no figure there says anything of service.
    assert "S4前" not in places
    assert body["timetables"] == [
        {
            "date": ON_B,
            "agency_id": revised,
            "agency_name": "テスト交通",
            "status": "ok",
            "static_version_id": STEM_B,
            "typical_day": "2026-04-01",
        }
    ]


async def test_a_place_without_a_name_is_listed_beside_named_ones(revised, pg_conn, api):
    # A place is unnamed when none of its stops has a name.
    with pg_conn.cursor() as cur:
        cur.execute(
            "UPDATE stop_places SET name_ja = NULL WHERE place_id = "
            "(SELECT place_id FROM stop_place_members WHERE agency_id = %s AND stop_id = 'S1')",
            (revised,),
        )
    pg_conn.commit()
    for fmt in ("json", "csv", "xlsx"):
        response = await api.get("/api/network/supply/monitoring", params={"date": ON_B, **BAND, "format": fmt})
        assert response.status_code == 200, (fmt, response.text)
    body = (await api.get("/api/network/supply/monitoring", params={"date": ON_B, **BAND})).json()
    from api.routers.network import MonitoringResponse

    MonitoringResponse.model_validate(body)
    assert [p["name"] for p in body["places"]] == [None, "S2前", "S3前"]


async def test_a_places_rebuild_reaches_a_cached_list(revised, pg_conn, api):
    params = {"date": ON_B, **BAND}
    assert "S1前" in _by_name((await api.get("/api/network/supply/monitoring", params=params)).json())
    # A rebuild run on its own, as `gtfs_pipeline.py rebuild_places` runs it,
    # moves no aggregate's build.
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE static_stops SET stop_name = '新S1前' WHERE agency_id = %s AND stop_id = 'S1'", (revised,))
    stop_places.rebuild(pg_conn)
    pg_conn.commit()
    names = _by_name((await api.get("/api/network/supply/monitoring", params=params)).json())
    assert "新S1前" in names and "S1前" not in names


async def test_a_place_listed_only_below_the_thresholds_it_trips(revised, api):
    params = {"date": ON_B, **BAND, "max_gap_min": 80, "min_departures": 0.5}
    places = _by_name((await api.get("/api/network/supply/monitoring", params=params)).json())
    assert "S1前" not in places
    params["max_gap_min"] = 69
    s1 = _by_name((await api.get("/api/network/supply/monitoring", params=params)).json())["S1前"]
    assert s1["tripped"] == ["gap"]


async def test_the_comparison_reads_each_dates_own_timetable(revised, api):
    params = {"date": ON_B, "compare": ON_A, **BAND}
    body = (await api.get("/api/network/supply/monitoring", params=params)).json()
    s1 = _by_name(body)["S1前"]
    assert s1["compare"]["longest_gap_min"] == 90.0 and s1["longest_gap_min"] == 70.0
    assert s1["change"] == "gap_narrowed"
    assert {(t["date"], t["static_version_id"]) for t in body["timetables"]} == {(ON_B, STEM_B), (ON_A, STEM_A)}
    params["max_gap_min"] = 80
    s1 = _by_name((await api.get("/api/network/supply/monitoring", params=params)).json())["S1前"]
    # Under A the gap is 90 minutes; under B it is 70.
    assert (s1["compare"]["status"], s1["compare"]["tripped"]) == ("listed", ["gap", "departures"])
    assert s1["tripped"] == ["departures"]
    assert s1["change"] == "gap_narrowed"
    params["min_departures"] = 0.5
    s1 = _by_name((await api.get("/api/network/supply/monitoring", params=params)).json())["S1前"]
    assert (s1["status"], s1["change"]) == ("clear", "no_longer_listed")


async def test_an_operator_not_built_makes_a_shared_place_unknown(revised, pg_conn, ch_client, api, tmp_path):
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url) VALUES ('未集計バス', 'http://example.com/b.pb') "
            "RETURNING agency_id"
        )
        other = cur.fetchone()[0]
    pg_conn.commit()
    (tmp_path / "other").mkdir()
    _load_revised(pg_conn, ch_client, other, tmp_path / "other", build=False)
    stop_places.rebuild(pg_conn)
    pg_conn.commit()
    body = (await api.get("/api/network/supply/monitoring", params={"date": ON_B, **BAND})).json()
    s1 = _by_name(body)["S1前"]
    assert s1["status"] == "unknown"
    assert s1["departures"] == 2
    assert s1["excluded"] == [{"agency_id": other, "agency_name": "未集計バス", "reason": "not_built"}]
    assert {(t["agency_name"], t["status"]) for t in body["timetables"]} == {
        ("テスト交通", "ok"),
        ("未集計バス", "not_built"),
    }


async def test_the_list_downloads_as_a_workbook_and_a_csv(revised, api):
    params = {"date": ON_B, "compare": ON_A, **BAND}
    xlsx = await api.get("/api/network/supply/monitoring", params={**params, "format": "xlsx"})
    assert xlsx.status_code == 200
    assert xlsx.headers["content-disposition"].endswith('_vs_2026-02-10.xlsx"')
    wb = load_workbook(io.BytesIO(xlsx.content))
    assert len(wb.worksheets) == 3
    values = [c.value for row in wb.worksheets[0].iter_rows() for c in row]
    assert "S1前" in values and "引き続き該当（間隔が狭まった）" in values
    csv = await api.get("/api/network/supply/monitoring", params={**params, "format": "csv", "lang": "en"})
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    assert csv.text.startswith("﻿") and "S1前" in csv.text and "still listed, gap narrowed" in csv.text


@pytest.mark.parametrize(
    ("params", "detail"),
    [
        ({"max_gap_min": 59}, None),
        ({"max_gap_min": 120}, "max_gap_min must be shorter than the band"),
        ({"min_departures": 13}, None),
        ({"from_hour": 9, "to_hour": 9}, None),
    ],
)
async def test_thresholds_are_bounded(params, detail, api):
    response = await api.get("/api/network/supply/monitoring", params={"date": ON_B, **BAND, **params})
    assert response.status_code == 422
    if detail is not None:
        assert response.json()["detail"] == detail


@pytest.fixture
def hiroshima(pg_conn, ch_client) -> dict:
    ids = {}
    for name, feed in (("広島バス", "hirobus"), ("広島交通", "hirokoh")):
        with pg_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO agencies (agency_name, feed_url, ingest_strategy) VALUES (%s, %s, 'static_join') "
                "RETURNING agency_id",
                (name, f"http://example.com/{feed}.pb"),
            )
            ids[feed] = cur.fetchone()[0]
        pg_conn.commit()
        load_static(str(_FIXTURES / f"{feed}_static.zip"), ids[feed], pg_conn, ch_client=ch_client)
        static_archive.archive_loaded(pg_conn, ch_client, ids[feed])
        stop_supply.rebuild(pg_conn, ch_client, ids[feed], full=True)
    stop_places.rebuild(pg_conn)
    pg_conn.commit()
    return ids


async def test_the_hiroshima_list_holds_together(hiroshima, api):
    params = {"date": "2026-06-10", "day_type": "weekday", "from_hour": 10, "to_hour": 16}
    body = (await api.get("/api/network/supply/monitoring", params=params)).json()
    places = body["places"]
    assert places and {p["status"] for p in places} == {"listed"}
    for place in places:
        assert place["tripped"]
        # The test is on seconds; a gap of 60 min and a few seconds prints as 60.0.
        gap = place["longest_gap_min"]
        if "gap" in place["tripped"]:
            assert gap is not None and gap >= 60
        else:
            assert gap is None or gap <= 60
        assert ("departures" in place["tripped"]) == (place["departures"] < 12)
        assert place["departures"] == sum(o["departures"] for o in place["operators"])
    shared = [p for p in places if len(p["operators"]) == 2]
    assert shared, "no place both operators serve is listed; the fixtures no longer test the merge"
    # The station is served all day by both; it is not a place to monitor.
    assert "広島駅" not in {p["name"] for p in places}


async def test_a_preset_lays_out_the_list_and_an_unknown_one_is_refused(revised, api):
    params = {"date": ON_B, "compare": ON_A, **BAND, "format": "xlsx"}
    default = await api.get("/api/network/supply/monitoring", params=params)
    preset = await api.get("/api/network/supply/monitoring", params={**params, "layout": "kotsu_kuhaku_monitoring"})
    assert preset.status_code == 200
    assert preset.headers["content-disposition"].endswith('_vs_2026-02-10_kotsu_kuhaku_monitoring.xlsx"')
    rows = [tuple(c.value for c in r) for r in load_workbook(io.BytesIO(preset.content)).worksheets[0].iter_rows()]
    assert ("様式", "交通空白 要モニタリング地点一覧") in [r[:2] for r in rows]
    assert any(r[:3] == ("地点名", "地点ID", "緯度") for r in rows)
    first = [tuple(c.value for c in r) for r in load_workbook(io.BytesIO(default.content)).worksheets[0].iter_rows()]
    assert any(r[:3] == ("場所ID", "場所名", "緯度") for r in first)
    assert "様式" not in [r[0] for r in first]
    csv = await api.get(
        "/api/network/supply/monitoring", params={**params, "format": "csv", "layout": "kotsu_kuhaku_monitoring"}
    )
    assert csv.status_code == 200 and "地点名,地点ID,緯度" in csv.text


@pytest.mark.parametrize("key", ["kotsu_kuhaku_monitoring", "no_such_layout"])
async def test_a_layout_with_the_json_response_is_a_400_whatever_its_key(key, api):
    response = await api.get("/api/network/supply/monitoring", params={"date": ON_B, **BAND, "layout": key})
    assert response.status_code == 400
    assert response.json()["detail"] == "layout only applies to format=csv or xlsx"


@pytest.mark.parametrize("key", ["no_such_layout", "keikaku_hyoka"])
async def test_a_layout_that_is_not_a_monitoring_preset_is_a_422(key, api):
    response = await api.get(
        "/api/network/supply/monitoring", params={"date": ON_B, **BAND, "format": "xlsx", "layout": key}
    )
    assert response.status_code == 422
    assert response.json()["detail"] == f"no monitoring layout named {key!r}"

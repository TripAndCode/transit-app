"""The council report's corridor section (GET /api/{agency}/reports/council_summary).

On tests.api.test_corridors's operators, with the corridor there renamed
"B 広島駅–紙屋町" and two more beside it:

- "A 八丁堀–紙屋町", which only A交通 runs along (12 weekday trips against
  the first corridor's 14), so its name comes first and its trips last;
- "C 白島–広島駅", where A交通 has stops at both places and no trip calls at
  both, so A交通 does not run along it.
"""

from __future__ import annotations

import csv
import io

import pytest

from pipeline.reports.network import invalidate_network_summary
from tests.api.test_corridors import (  # noqa: F401 -- api/corridor are fixtures
    PERIOD,
    _observe,
    _read,
    api,
    corridor,
)
from tests.fixtures.users import seed_session

_FROM, _TO = (d.isoformat() for d in PERIOD)


def _add_corridor(pg_conn, name: str, place_ids: list[str]) -> int:
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO corridors (name, place_ids) VALUES (%s, %s) RETURNING id", (name, place_ids))
        corridor_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO corridor_points SELECT %s, u.ord - 1, m.agency_id, m.stop_id "
            "FROM unnest(%s::text[]) WITH ORDINALITY u(place_id, ord) JOIN stop_place_members m USING (place_id)",
            (corridor_id, place_ids),
        )
    pg_conn.commit()
    return corridor_id


def _place_of(pg_conn, agency_id: int, stop_id: str) -> str:
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT place_id FROM stop_place_members WHERE agency_id = %s AND stop_id = %s", (agency_id, stop_id)
        )
        return cur.fetchone()[0]


@pytest.fixture
def corridors(corridor, pg_conn) -> dict:  # noqa: F811
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE corridors SET name = 'B 広島駅–紙屋町' WHERE id = %s", (corridor["id"],))
    pg_conn.commit()
    station, hatchobori, kamiyacho = corridor["places"]
    shiroshima = _place_of(pg_conn, corridor["a"], "XA")
    invalidate_network_summary()
    return {
        **corridor,
        "short": _add_corridor(pg_conn, "A 八丁堀–紙屋町", [hatchobori, kamiyacho]),
        "crossed": _add_corridor(pg_conn, "C 白島–広島駅", [shiroshima, station]),
    }


async def _report(api, agency_id: int, **params) -> dict:  # noqa: F811
    response = await api.get(f"/api/{agency_id}/reports/council_summary", params={"from": _FROM, "to": _TO, **params})
    assert response.status_code == 200, response.text
    return response.json()


async def test_the_corridors_an_agency_runs_along_come_by_name_with_its_share_of_the_trips(corridors, api):  # noqa: F811
    section = (await _report(api, corridors["a"]))["corridors"]
    assert section["date"] == _TO
    listed = section["corridors"]
    # By name, though the first corridor listed has fewer trips; C is not run along.
    assert [c["name"] for c in listed] == ["A 八丁堀–紙屋町", "B 広島駅–紙屋町"]
    short, whole = listed
    weekday, saturday, _sunday = whole["planned"]
    assert [d["day_type"] for d in whole["planned"]] == ["weekday", "saturday", "sunday_holiday"]
    assert (weekday["trips"], weekday["own_trips"], weekday["own_share_pct"], weekday["not_read"]) == (14, 12, 85.7, [])
    # A weekday timetable runs nothing at the weekend: a known zero, with no share of nothing.
    assert (saturday["trips"], saturday["own_trips"], saturday["own_share_pct"]) == (0, 0, None)
    assert (short["planned"][0]["trips"], short["planned"][0]["own_trips"]) == (12, 12)
    assert whole["others"] == [{"agency_id": corridors["b"], "agency_name": "B電鉄"}]
    assert short["others"] == []
    assert whole["broken"] is False


async def test_a_corridor_the_agency_does_not_run_along_is_left_out(corridors, api):  # noqa: F811
    # C観光 has a stop at 紙屋町 alone; B電鉄 has none at 紙屋町, so of
    # 八丁堀–紙屋町 it has one place.
    c_report = await _report(api, corridors["c"])
    assert c_report["corridors"]["corridors"] == []
    _head, section = c_report["text"].split("\n\n")
    assert section.split("\n")[1] == "この事業者が走る路線軸（隣り合う2か所以上の停留所に続けて停まる）はありません。"
    b_listed = (await _report(api, corridors["b"]))["corridors"]["corridors"]
    assert [c["name"] for c in b_listed] == ["B 広島駅–紙屋町"]


async def test_the_agencys_own_figures_are_the_corridor_screens_and_no_other_operators_are(
    corridors,
    pg_conn,
    api,  # noqa: F811
):
    a, b = corridors["a"], corridors["b"]
    _observe(pg_conn, a, "SA", per_day=8, on_time=8, delay_sec=30)
    _observe(pg_conn, b, "SB", per_day=40, on_time=20, delay_sec=300)
    screen = await _read(api, corridors["id"])
    b_on_screen = [
        (place["position"], o["observed"])
        for place in screen["observed"]
        for o in place["operators"]
        if o["agency_id"] == b
    ]
    report = await _report(api, b)
    (whole,) = report["corridors"]["corridors"]
    assert [(row["position"], row["observed"]) for row in whole["observed"]] == b_on_screen
    assert whole["others"] == [{"agency_id": a, "agency_name": "A交通"}]
    # A's own figures at 広島駅 (100.0% on time) appear nowhere in B's report.
    a_at_station = next(o for o in screen["observed"][0]["operators"] if o["agency_id"] == a)["observed"]
    assert a_at_station["on_time_pct"] == 100.0
    assert "100.0%" not in report["text"].split("\n\n")[1]
    assert report["corridors"]["definition"]["value_basis"] == "feed_prediction"


async def test_an_unreadable_plan_is_unknown_and_never_zero(corridors, api, monkeypatch):  # noqa: F811
    from pipeline.reports import corridors as corridor_reads

    real = corridor_reads._trip_calls

    async def failing_for_a(ch, agency_id, *args):
        if agency_id == corridors["a"]:
            raise RuntimeError("archive unavailable")
        return await real(ch, agency_id, *args)

    monkeypatch.setattr(corridor_reads, "_trip_calls", failing_for_a)
    report = await _report(api, corridors["a"])
    listed = {c["name"]: c for c in report["corridors"]["corridors"]}
    # Whether A runs along any of them is unknown, so none is left out.
    assert sorted(listed) == ["A 八丁堀–紙屋町", "B 広島駅–紙屋町", "C 白島–広島駅"]
    weekday = listed["B 広島駅–紙屋町"]["planned"][0]
    assert (weekday["trips"], weekday["own_trips"], weekday["own_share_pct"]) == (2, None, None)
    assert [(o["agency_name"], o["status"]) for o in weekday["not_read"]] == [("A交通", "read_failed")]
    assert "平日の計画便数：全事業者 2便、うちこの事業者 不明。" in report["text"]


async def test_a_broken_corridor_the_agency_ran_along_still_shows_and_says_so(corridors, pg_conn, api):  # noqa: F811
    # 八丁堀's stops leave every place: the long corridor breaks between A's places.
    with pg_conn.cursor() as cur:
        cur.execute("DELETE FROM stop_place_members WHERE place_id = %s", (corridors["places"][1],))
    pg_conn.commit()
    listed = (await _report(api, corridors["a"]))["corridors"]["corridors"]
    whole = next(c for c in listed if c["name"] == "B 広島駅–紙屋町")
    assert whole["broken"] is True
    assert [p["state"] for p in whole["points"]] == ["ok", "unresolved", "ok"]
    # C観光 never had stops at two neighbouring points, broken or not.
    assert (await _report(api, corridors["c"]))["corridors"]["corridors"] == []


async def test_a_failed_read_says_the_corridors_could_not_be_read(corridors, api, monkeypatch):  # noqa: F811
    from api.routers import reports

    async def failing(*args, **kwargs):
        raise RuntimeError("places unavailable")

    monkeypatch.setattr(reports, "council_corridors", failing)
    report = await _report(api, corridors["a"])
    assert report["corridors"]["corridors"] is None
    assert report["text"].endswith("\n路線軸を読み込めませんでした。")
    assert report["rows"]


async def test_the_csv_carries_the_section_with_names_written_inert(corridors, pg_conn, api):  # noqa: F811
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE corridors SET name = '=B 広島駅–紙屋町' WHERE id = %s", (corridors["id"],))
    pg_conn.commit()
    response = await api.get(
        f"/api/{corridors['a']}/reports/council_summary", params={"from": _FROM, "to": _TO, "format": "csv"}
    )
    assert response.status_code == 200
    rows = list(csv.reader(io.StringIO(response.text.lstrip("﻿"))))
    planned = {r[0]: r for r in rows if len(r) == 9 and r[3] == "平日"}
    assert sorted(planned) == ["'=B 広島駅–紙屋町", "A 八丁堀–紙屋町"]
    assert planned["'=B 広島駅–紙屋町"][4:7] == ["14", "12", "85.7"]


async def test_a_council_snapshot_freezes_the_section_in_both_languages(corridors, aconn, api):  # noqa: F811
    sid = (await seed_session(aconn, role="admin")).sid
    created = await api.post(
        "/api/admin/snapshots",
        json={"screen": "council_report", "agency_id": corridors["a"], "query": {"from": _FROM, "to": _TO}},
        cookies={"sid": sid},
        headers={"Origin": "http://test"},
    )
    assert created.status_code == 201, created.text
    stored = (await api.get(f"/api/snapshots/{created.json()['snapshot_id']}")).json()["payloads"]["report"]
    assert stored["ja"]["corridors"] == stored["en"]["corridors"]
    assert [c["name"] for c in stored["ja"]["corridors"]["corridors"]] == ["A 八丁堀–紙屋町", "B 広島駅–紙屋町"]


async def test_a_corridor_broken_away_from_the_agencys_places_is_judged_like_any_other(corridors, pg_conn, api):  # noqa: F811
    # 白島 → 広島駅 → a point whose stop is in no place: broken at its end,
    # while A交通's own pair 白島–広島駅 still neighbours and no trip of its runs it.
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO corridors (name, place_ids) VALUES ('D 白島–広島駅–?', %s) RETURNING id", (["x", "y", "z"],)
        )
        corridor_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO corridor_points VALUES (%s, 0, %s, 'XA'), (%s, 1, %s, 'SA'), (%s, 2, %s, 'GONE')",
            (corridor_id, corridors["a"], corridor_id, corridors["a"], corridor_id, corridors["b"]),
        )
    pg_conn.commit()
    listed = (await _report(api, corridors["a"]))["corridors"]["corridors"]
    assert "D 白島–広島駅–?" not in [c["name"] for c in listed]


async def test_an_agency_with_no_stop_left_at_a_broken_corridor_is_not_listed_with_it(corridors, pg_conn, api):  # noqa: F811
    # A交通's stops leave every place, and 八丁堀 loses its other stop too:
    # the corridors break between A's written places, but none of them is A's now.
    with pg_conn.cursor() as cur:
        cur.execute("DELETE FROM stop_place_members WHERE agency_id = %s", (corridors["a"],))
        cur.execute("DELETE FROM stop_place_members WHERE place_id = %s", (corridors["places"][1],))
    pg_conn.commit()
    report = await _report(api, corridors["a"])
    assert report["corridors"]["corridors"] == []
    assert "不明" not in report["text"].split("\n\n")[1]


async def test_a_failed_stamp_leaves_the_corridors_standing(corridors, pg_conn, api, monkeypatch):  # noqa: F811
    from api.routers import reports

    _observe(pg_conn, corridors["a"], "SA", per_day=8, on_time=8, delay_sec=30)

    async def failing(*args, **kwargs):
        raise RuntimeError("stamp unavailable")

    monkeypatch.setattr(reports, "observed_definition", failing)
    section = (await _report(api, corridors["a"]))["corridors"]
    assert [c["name"] for c in section["corridors"]] == ["A 八丁堀–紙屋町", "B 広島駅–紙屋町"]
    assert any(row["observed"]["days"] for c in section["corridors"] for row in c["observed"])
    assert section["definition"] is None


async def test_a_snapshot_reads_the_section_once_for_both_languages(corridors, aconn, api, monkeypatch):  # noqa: F811
    from api.routers import reports

    real = reports.council_corridors
    calls = []

    async def failing_once(*args, **kwargs):
        calls.append(args)
        if len(calls) == 1:
            raise RuntimeError("archive unavailable for a moment")
        return await real(*args, **kwargs)

    monkeypatch.setattr(reports, "council_corridors", failing_once)
    sid = (await seed_session(aconn, role="admin")).sid
    created = await api.post(
        "/api/admin/snapshots",
        json={"screen": "council_report", "agency_id": corridors["a"], "query": {"from": _FROM, "to": _TO}},
        cookies={"sid": sid},
        headers={"Origin": "http://test"},
    )
    # One read, so a moment's failure is the same unread section in both
    # languages rather than two that disagree.
    assert created.status_code == 201, created.text
    assert len(calls) == 1
    stored = (await api.get(f"/api/snapshots/{created.json()['snapshot_id']}")).json()["payloads"]["report"]
    assert stored["ja"]["corridors"]["corridors"] is None
    assert stored["en"]["corridors"] == stored["ja"]["corridors"]

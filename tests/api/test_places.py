"""One place read across the two operators serving it (GET /api/places/...).

Operator A (static_join) and operator B (a strategy whose trips cannot be
matched to its timetable) each stop at 紙屋町, forty metres apart, under a
weekday timetable in force over 2026. A runs a trip every quarter hour from
06:00 and B every half hour from 07:00, each from 紙屋町 to a stop of its
own, so 紙屋町 plans 60 and 30 weekday departures. The observed rows are
seeded straight into the aggregates the place reads.
"""

from __future__ import annotations

import io
import zipfile
from datetime import date, timedelta

import httpx
import pytest
from httpx import ASGITransport

from pipeline import static_archive, stop_places, stop_supply
from pipeline.day_types import fallback_day_type, public_holidays_between
from pipeline.reports import places as places_report
from pipeline.static_loader import load_static

FIRST, LAST = date(2026, 1, 1), date(2026, 12, 31)
PERIOD = (date(2026, 2, 2), date(2026, 2, 27))
KAMIYACHO = (34.3955, 132.4558)
_NORTH_40M = 40 / 111_320


def _zip(tmp_path, stem: str, stops: list[tuple[str, str, float, float]], first_min: int, every: int, count: int):
    origin, terminus = stops[0][0], stops[1][0]
    times = [first_min + every * i for i in range(count)]

    def clock(minutes: int) -> str:
        return f"{minutes // 60:02d}:{minutes % 60:02d}:00"

    files = {
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n" + "\n".join(",".join(map(str, s)) for s in stops),
        "routes.txt": "route_id,route_short_name\nR1,R1",
        "trips.txt": "trip_id,route_id,service_id\n" + "\n".join(f"t{i},R1,平日" for i in range(count)),
        "stop_times.txt": "trip_id,stop_sequence,stop_id,arrival_time,departure_time\n"
        + "\n".join(
            f"t{i},1,{origin},{clock(m)},{clock(m)}\nt{i},2,{terminus},{clock(m + 5)},{clock(m + 5)}"
            for i, m in enumerate(times)
        ),
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
        f"平日,1,1,1,1,1,0,0,{FIRST:%Y%m%d},{LAST:%Y%m%d}",
        "feed_info.txt": "feed_publisher_name,feed_publisher_url,feed_lang,feed_start_date,feed_end_date\n"
        f"test,https://example.com,ja,{FIRST:%Y%m%d},{LAST:%Y%m%d}",
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    path = tmp_path / f"{stem}.zip"
    path.write_bytes(buf.getvalue())
    return str(path)


def _new_agency(pg_conn, name: str, strategy: str) -> int:
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url, ingest_strategy) VALUES (%s, %s, %s) RETURNING agency_id",
            (name, f"http://example.com/{strategy}.pb", strategy),
        )
        return cur.fetchone()[0]


@pytest.fixture
def two_operators(pg_conn, ch_client, tmp_path) -> tuple[int, int]:
    a = _new_agency(pg_conn, "A交通", "static_join")
    b = _new_agency(pg_conn, "B電鉄", "aomori_regex")
    pg_conn.commit()
    lat, lon = KAMIYACHO
    a_stops = [("K1", "紙屋町", lat, lon), ("A2", "本通", lat - 0.01, lon)]
    b_stops = [("50020 0", "紙屋町", lat + _NORTH_40M, lon), ("B2", "八丁堀", lat - 0.02, lon)]
    load_static(_zip(tmp_path, "gtfs_static_a", a_stops, 6 * 60, 15, 60), a, pg_conn, ch_client=ch_client)
    load_static(_zip(tmp_path, "gtfs_static_b", b_stops, 7 * 60, 30, 30), b, pg_conn, ch_client=ch_client)
    for agency_id in (a, b):
        static_archive.archive_loaded(pg_conn, ch_client, agency_id)
        stop_supply.rebuild(pg_conn, ch_client, agency_id, full=True)
    stop_places.rebuild(pg_conn)
    pg_conn.commit()
    return a, b


def _weekdays() -> list[date]:
    first, last = PERIOD
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    holidays = set(public_holidays_between(first, last))
    return [d for d in days if fallback_day_type(d, holidays) == "weekday"]


def _observe(pg_conn, agency_id: int, stop_id: str, *, per_day: int, on_time: int, delay_sec: int) -> None:
    """Every weekday of the period: *per_day* departures at the stop, *on_time*
    of them on time, the rest more than five minutes late."""
    with pg_conn.cursor() as cur:
        for day in _weekdays():
            cur.execute(
                "INSERT INTO agg_stop_hour_daily VALUES (%s, %s, %s, 7, %s, %s, %s, %s, 0)",
                (agency_id, stop_id, day, per_day, delay_sec * per_day, on_time, per_day - on_time),
            )
            cur.execute(
                "INSERT INTO agg_hour_daily (agency_id, date, hour, avg_min, samples) VALUES (%s, %s, 7, 1, %s)",
                (agency_id, day, per_day),
            )
            cur.execute(
                "INSERT INTO agg_feed_health (agency_id, date, raw_samples, clamp_count) VALUES (%s, %s, %s, 0)",
                (agency_id, day, per_day),
            )
    pg_conn.commit()


@pytest.fixture
async def api(ch_async_client):
    from api.main import app
    from api.middleware.ratelimit import limiter
    from tests.conftest import _test_pool

    saved = {name: getattr(app.state, name, None) for name in ("pool", "ch_client")}
    pool = await _test_pool()
    app.state.pool, app.state.ch_client = pool, ch_async_client
    limiter.reset()
    try:
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            yield http
    finally:
        await pool.close()
        for name, value in saved.items():
            setattr(app.state, name, value)


def _params() -> dict:
    return {"date": "2026-02-10", "day_type": "weekday", "from": PERIOD[0].isoformat(), "to": PERIOD[1].isoformat()}


async def _place(api, agency_id: int, stop_id: str) -> dict:
    found = await api.get("/api/places/of-stop", params={"agency_id": agency_id, "stop_id": stop_id})
    assert found.status_code == 200
    response = await api.get(f"/api/places/{found.json()['place_id']}", params=_params())
    assert response.status_code == 200
    return response.json()


async def test_the_place_plans_each_operators_departures_and_combines_them(two_operators, api):
    a, b = two_operators
    place = await _place(api, a, "K1")
    assert place["name"] == "紙屋町"
    assert [(m["agency_name"], m["stop_id"]) for m in place["members"]] == [("A交通", "K1"), ("B電鉄", "50020 0")]
    a_row, b_row = place["operators"]
    assert (a_row["agency_id"], b_row["agency_id"]) == (a, b)
    assert a_row["planned"]["departures"] == 60 and b_row["planned"]["departures"] == 30
    combined = {
        h["hour"]: (h["departures"], h["interval_min"], h["longest_gap_min"]) for h in place["combined"]["hours"]
    }
    # Hour 6 is A's alone, four departures; from 7, A's four and B's two. B
    # leaves with A on the hour and the half, so the wait is as long as A's own.
    assert combined[6] == (4, 15.0, 15.0)
    assert combined[7] == (6, 10.0, 15.0)
    # A's last trip leaves at 20:45, so the 21 o'clock hour is B's two.
    assert combined[21] == (2, 30.0, 30.0)
    assert place["combined"]["excluded"] == [] and place["combined"]["gaps_unread"] == []


async def test_each_operators_figures_stand_alone_and_none_are_pooled(two_operators, pg_conn, api):
    a, b = two_operators
    _observe(pg_conn, a, "K1", per_day=60, on_time=48, delay_sec=60)
    _observe(pg_conn, b, "50020 0", per_day=30, on_time=15, delay_sec=240)
    place = await _place(api, a, "K1")
    a_seen, b_seen = (o["observed"] for o in place["operators"])
    assert a_seen["shown"] and a_seen["reason"] == "predicted_basis"
    assert (a_seen["on_time_pct"], a_seen["avg_delay_min"], a_seen["coverage_pct"]) == (80.0, 1.0, 100.0)
    assert place["operators"][0]["definition"]["value_basis"] == "feed_prediction"
    # B's trips cannot be matched to its timetable, so its coverage is unknown and its figures withheld.
    assert not b_seen["shown"] and b_seen["reason"] == "coverage_unknown"
    assert b_seen["samples"] == 30 * len(_weekdays())
    assert (b_seen["on_time"], b_seen["on_time_pct"], b_seen["avg_delay_min"], b_seen["ci_low"]) == (None,) * 4
    # Nothing sets the operators' delays together.
    assert set(place["combined"]) == {"hours", "excluded", "gaps_unread"}
    assert not {"on_time", "on_time_pct", "avg_delay_min", "samples"} & set(place)


async def test_an_operator_short_of_its_plan_is_withheld(two_operators, pg_conn, api):
    a, _ = two_operators
    _observe(pg_conn, a, "K1", per_day=30, on_time=30, delay_sec=0)
    (a_seen, _) = (o["observed"] for o in (await _place(api, a, "K1"))["operators"])
    assert (a_seen["shown"], a_seen["reason"], a_seen["coverage_pct"]) == (False, "coverage_low", 50.0)
    assert a_seen["on_time_pct"] is None


async def test_a_version_in_force_with_no_built_plan_is_unknown_coverage_never_none_planned(
    two_operators, pg_conn, api
):
    a, _ = two_operators
    _observe(pg_conn, a, "K1", per_day=60, on_time=48, delay_sec=60)
    with pg_conn.cursor() as cur:
        cur.execute("DELETE FROM agg_stop_supply_days WHERE agency_id = %s", (a,))
    pg_conn.commit()
    a_row = (await _place(api, a, "K1"))["operators"][0]
    seen = a_row["observed"]
    assert (seen["shown"], seen["reason"], seen["delivered_missing"]) == (False, "coverage_unknown", "unreadable")
    assert (seen["coverage_planned_trips"], seen["planned_trips"]) == (None, None)
    assert a_row["planned"]["status"] == "not_built"


async def test_an_operator_without_a_timetable_is_left_out_of_the_combined_count(two_operators, api):
    a, b = two_operators
    params = {**_params(), "date": "2027-02-10"}
    found = await api.get("/api/places/of-stop", params={"agency_id": a, "stop_id": "K1"})
    place = (await api.get(f"/api/places/{found.json()['place_id']}", params=params)).json()
    assert [o["planned"]["status"] for o in place["operators"]] == ["no_timetable", "no_timetable"]
    assert place["combined"] == {"hours": [], "excluded": [a, b], "gaps_unread": []}


@pytest.mark.parametrize(("failure", "reason"), [("raise", "read_failed"), ("none", "calendar_missing")])
async def test_one_operators_unread_departure_times_leave_every_longest_wait_unknown(
    two_operators, api, monkeypatch, failure, reason
):
    a, b = two_operators
    real = static_archive.archived_calendar_async

    async def unreadable_for_b(ch, agency_id, *args):
        if agency_id == b:
            if failure == "raise":
                raise RuntimeError("archive unavailable")
            return None
        return await real(ch, agency_id, *args)

    monkeypatch.setattr(static_archive, "archived_calendar_async", unreadable_for_b)
    place = await _place(api, a, "K1")
    # B's departures could fall inside any of A's gaps, so no hour's longest
    # wait is told; the counts come from the built plan and stand.
    assert place["combined"]["gaps_unread"] == [{"agency_id": b, "reason": reason}]
    combined = {h["hour"]: (h["departures"], h["longest_gap_min"]) for h in place["combined"]["hours"]}
    assert combined[7] == (6, None)
    assert all(h["longest_gap_min"] is None for h in place["combined"]["hours"])
    assert place["combined"]["excluded"] == []


async def test_a_place_reads_a_departure_after_midnight_in_its_service_days_hour(pg_conn, ch_client, tmp_path, api):
    # A trip every twenty minutes from 23:30, the last two written 24:10 and
    # 24:30, ending at a stop of its own, which departs nowhere.
    c = _new_agency(pg_conn, "C観光", "static_join")
    pg_conn.commit()
    lat, lon = KAMIYACHO
    stops = [("C1", "深夜町", lat + 0.05, lon), ("C2", "終点", lat + 0.06, lon)]
    load_static(_zip(tmp_path, "gtfs_static_c", stops, 23 * 60 + 30, 20, 4), c, pg_conn, ch_client=ch_client)
    static_archive.archive_loaded(pg_conn, ch_client, c)
    stop_supply.rebuild(pg_conn, ch_client, c, full=True)
    stop_places.rebuild(pg_conn)
    pg_conn.commit()
    place = await _place(api, c, "C1")
    combined = [(h["hour"], h["departures"], h["longest_gap_min"]) for h in place["combined"]["hours"]]
    assert combined == [(23, 2, 20.0), (24, 2, 20.0)]


async def test_a_stop_a_timetable_load_removed_reads_as_out_of_the_timetable(two_operators, pg_conn, api):
    a, b = two_operators
    with pg_conn.cursor() as cur:
        cur.execute("DELETE FROM static_stops WHERE agency_id = %s AND stop_id = '50020 0'", (b,))
    pg_conn.commit()
    members = (await _place(api, a, "K1"))["members"]
    assert [(m["stop_id"], m["in_timetable"], m["stop_name"]) for m in members] == [
        ("K1", True, "紙屋町"),
        ("50020 0", False, None),
    ]


async def test_each_member_carries_its_platform_code_or_null(two_operators, pg_conn, api):
    a, b = two_operators
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE static_stops SET platform_code = '3' WHERE agency_id = %s AND stop_id = 'K1'", (a,))
        cur.execute("UPDATE static_stops SET platform_code = ' ' WHERE agency_id = %s AND stop_id = '50020 0'", (b,))
    pg_conn.commit()
    members = (await _place(api, a, "K1"))["members"]
    assert [(m["stop_id"], m["platform_code"]) for m in members] == [("K1", "3"), ("50020 0", None)]


async def test_a_search_finds_the_place_by_any_of_its_stops_names(two_operators, api):
    body = (await api.get("/api/places", params={"q": "紙屋"})).json()
    assert [(p["name"], p["agencies"], p["operators"], p["stops"]) for p in body["places"]] == [
        ("紙屋町", ["A交通", "B電鉄"], 2, 2)
    ]
    assert body["truncated"] is False
    assert (await api.get("/api/places", params={"q": "  "})).status_code == 422


async def test_a_search_counts_two_operators_of_one_name_as_two(two_operators, api, pg_conn):
    _, b = two_operators
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE agencies SET agency_name = 'A交通' WHERE agency_id = %s", (b,))
    pg_conn.commit()
    (place,) = (await api.get("/api/places", params={"q": "紙屋"})).json()["places"]
    assert (place["agencies"], place["operators"]) == (["A交通"], 2)


async def test_a_search_cut_at_its_limit_says_so_and_keeps_the_shared_place(two_operators, api, pg_conn, monkeypatch):
    _, b = two_operators
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE static_stops SET stop_name = '紙屋町東' WHERE agency_id = %s AND stop_id = 'B2'", (b,))
    pg_conn.commit()
    full = (await api.get("/api/places", params={"q": "紙屋"})).json()
    assert [p["name"] for p in full["places"]] == ["紙屋町", "八丁堀"]
    assert full["truncated"] is False

    monkeypatch.setattr(places_report, "SEARCH_LIMIT", 1)
    cut = (await api.get("/api/places", params={"q": "紙屋"})).json()
    assert [p["name"] for p in cut["places"]] == ["紙屋町"]
    assert cut["truncated"] is True


async def test_unknown_places_and_stops_are_not_found(two_operators, api):
    assert (await api.get("/api/places/0000000000000000", params=_params())).status_code == 404
    assert (await api.get("/api/places/of-stop", params={"agency_id": 1, "stop_id": "nope"})).status_code == 404

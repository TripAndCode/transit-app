"""One corridor read across the operators serving it (GET /api/corridors/...).

The corridor runs 広島駅 → 八丁堀 → 紙屋町. Under a weekday timetable in force
over 2026:

- A交通 runs route R1 along all three every quarter hour from 07:00 to 08:45
  (eight trips), reaching 八丁堀 five minutes on, waiting there a minute and
  reaching 紙屋町 four minutes later, and back from 紙屋町 at 05 and 35 past
  07 and 08 (four trips) five minutes between places. Its route X1 runs from a stop of its own
  into 紙屋町 and ends there, calling at one corridor place only.
- B電鉄 runs 広島駅 → 八丁堀 at 07:02 and 07:32.
- C観光 has a stop at 紙屋町 and no timetable at all.

Observed rows are seeded straight into the aggregates the places read, and
into trip_departures for the trips along the corridor.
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
from pipeline.reports.comparability import trip_interval
from pipeline.static_loader import load_static

FIRST, LAST = date(2026, 1, 1), date(2026, 12, 31)
PERIOD = (date(2026, 2, 2), date(2026, 2, 27))
# Long enough for an operator's trip-days to narrow the interval to a shown figure.
TRIP_PERIOD = (date(2026, 1, 5), date(2026, 3, 31))
_NORTH_40M = 40 / 111_320
STATION, HATCHOBORI, KAMIYACHO = (34.3975, 132.4753), (34.3940, 132.4617), (34.3955, 132.4558)


def _clock(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}:00"


def _zip(tmp_path, stem: str, stops, trips: list[tuple[str, str, list[tuple]]]) -> str:
    """A weekday timetable of *trips* (trip_id, route_id, [(stop_id, minutes)
    or (stop_id, arrival minutes, departure minutes)])."""
    routes = sorted({route for _, route, _ in trips})
    files = {
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n" + "\n".join(",".join(map(str, s)) for s in stops),
        "routes.txt": "route_id,route_short_name\n" + "\n".join(f"{r},{r}" for r in routes),
        "trips.txt": "trip_id,route_id,service_id\n" + "\n".join(f"{t},{r},平日" for t, r, _ in trips),
        "stop_times.txt": "trip_id,stop_sequence,stop_id,arrival_time,departure_time\n"
        + "\n".join(
            f"{t},{i + 1},{call[0]},{_clock(call[1])},{_clock(call[-1])}"
            for t, _, calls in trips
            for i, call in enumerate(calls)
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


def _new_agency(pg_conn, name: str) -> int:
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url, ingest_strategy) VALUES (%s, %s, 'static_join') "
            "RETURNING agency_id",
            (name, f"http://example.com/{name}.pb"),
        )
        return cur.fetchone()[0]


def _a_trips() -> list[tuple[str, str, list[tuple[str, int]]]]:
    forward = [
        (f"f{i}", "R1", [("SA", m), ("HA", m + 5, m + 6), ("KA", m + 10)]) for i, m in enumerate(range(420, 540, 15))
    ]
    back = [(f"b{i}", "R1", [("KA", m), ("HA", m + 5), ("SA", m + 10)]) for i, m in enumerate((425, 455, 485, 515))]
    crossing = [(f"x{i}", "X1", [("XA", m), ("KA", m + 4)]) for i, m in enumerate((430, 460, 490, 520))]
    return forward + back + crossing


@pytest.fixture
def corridor(pg_conn, ch_client, tmp_path) -> dict:
    a, b, c = (_new_agency(pg_conn, name) for name in ("A交通", "B電鉄", "C観光"))
    pg_conn.commit()
    a_stops = [
        ("SA", "広島駅", *STATION),
        ("HA", "八丁堀", *HATCHOBORI),
        ("KA", "紙屋町", *KAMIYACHO),
        ("XA", "白島", 34.41, 132.46),
    ]
    b_stops = [
        ("SB", "広島駅", STATION[0] + _NORTH_40M, STATION[1]),
        ("HB", "八丁堀", HATCHOBORI[0] + _NORTH_40M, HATCHOBORI[1]),
    ]
    b_trips = [(f"t{i}", "B1", [("SB", m), ("HB", m + 5)]) for i, m in enumerate((422, 452))]
    load_static(_zip(tmp_path, "gtfs_static_a", a_stops, _a_trips()), a, pg_conn, ch_client=ch_client)
    load_static(_zip(tmp_path, "gtfs_static_b", b_stops, b_trips), b, pg_conn, ch_client=ch_client)
    for agency_id in (a, b):
        static_archive.archive_loaded(pg_conn, ch_client, agency_id)
        stop_supply.rebuild(pg_conn, ch_client, agency_id, full=True)
    with pg_conn.cursor() as cur:
        lat, lon = KAMIYACHO
        cur.execute(
            "INSERT INTO static_stops (agency_id, stop_id, stop_name, stop_lat, stop_lon, geom) "
            "VALUES (%s, 'KC', '紙屋町', %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326))",
            (c, lat - _NORTH_40M, lon, lon, lat - _NORTH_40M),
        )
    stop_places.rebuild(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT place_id FROM stop_place_members WHERE agency_id = %s AND stop_id = ANY(%s) "
            "ORDER BY array_position(%s, stop_id)",
            (a, ["SA", "HA", "KA"], ["SA", "HA", "KA"]),
        )
        place_ids = [r[0] for r in cur.fetchall()]
        cur.execute("INSERT INTO corridors (name, place_ids) VALUES ('広島駅–紙屋町', %s) RETURNING id", (place_ids,))
        corridor_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO corridor_points SELECT %s, u.ord - 1, m.agency_id, m.stop_id "
            "FROM unnest(%s::text[]) WITH ORDINALITY u(place_id, ord) JOIN stop_place_members m USING (place_id)",
            (corridor_id, place_ids),
        )
    pg_conn.commit()
    return {"id": corridor_id, "a": a, "b": b, "c": c, "places": place_ids}


def _weekdays(period: tuple[date, date] = PERIOD) -> list[date]:
    first, last = period
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    holidays = set(public_holidays_between(first, last))
    return [d for d in days if fallback_day_type(d, holidays) == "weekday"]


def _observe(pg_conn, agency_id: int, stop_id: str, *, per_day: int, on_time: int, delay_sec: int) -> None:
    with pg_conn.cursor() as cur:
        for day in _weekdays():
            cur.execute(
                "INSERT INTO agg_stop_hour_daily VALUES (%s, %s, %s, 7, %s, %s, %s, %s, 0)",
                (agency_id, stop_id, day, per_day, delay_sec * per_day, on_time, per_day - on_time),
            )
            cur.execute(
                "INSERT INTO agg_hour_daily (agency_id, date, hour, avg_min, samples) VALUES (%s, %s, 7, 1, %s) "
                "ON CONFLICT DO NOTHING",
                (agency_id, day, per_day),
            )
            cur.execute(
                "INSERT INTO agg_feed_health (agency_id, date, raw_samples, clamp_count) VALUES (%s, %s, %s, 0) "
                "ON CONFLICT DO NOTHING",
                (agency_id, day, per_day),
            )
    pg_conn.commit()


def _observe_route(
    pg_conn, agency_id: int, route: str, stop_id: str, *, per_day: int, late: int = 0, uncounted: date | None = None
) -> None:
    """Seeds agg_route_stop_daily each weekday of the period, the day's
    departures split over two time bands and two service types, *late* of
    them more than five minutes late; *uncounted* keeps no on-time counts."""
    with pg_conn.cursor() as cur:
        for day in _weekdays():
            counted = day != uncounted
            for band, service, n, n_late in (
                ("morning", "平日", per_day - 1, late),
                ("forenoon", "", 1, 0),
            ):
                cur.execute(
                    "INSERT INTO agg_route_stop_daily (agency_id, route_code, stop_id, date, service_type, time_band, "
                    "delay_sum, samples, on_time_count, late5_count, early_count) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        agency_id,
                        route,
                        stop_id,
                        day,
                        service,
                        band,
                        600 * n_late,
                        n,
                        n - n_late if counted else None,
                        n_late if counted else None,
                        0 if counted else None,
                    ),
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


def _params(**overrides) -> dict:
    return {
        "date": "2026-02-10",
        "day_type": "weekday",
        "from": PERIOD[0].isoformat(),
        "to": PERIOD[1].isoformat(),
        **overrides,
    }


async def _read(api, corridor_id: int, **overrides) -> dict:
    response = await api.get(f"/api/corridors/{corridor_id}", params=_params(**overrides))
    assert response.status_code == 200, response.text
    return response.json()


async def test_trips_along_the_corridor_count_once_and_a_crossing_route_not_at_all(corridor, api):
    body = await _read(api, corridor["id"])
    assert body["min_consecutive_places"] == 2
    assert [p["name"] for p in body["points"]] == ["広島駅", "八丁堀", "紙屋町"]
    a, b, c = body["operators"]
    assert [o["agency_name"] for o in (a, b, c)] == ["A交通", "B電鉄", "C観光"]
    assert (a["planned"]["trips"], a["planned"]["routes"]) == (12, ["R1"])
    assert (b["planned"]["trips"], b["planned"]["routes"]) == (2, ["B1"])
    assert body["combined"]["hours"] == [{"hour": 7, "trips": 8}, {"hour": 8, "trips": 6}]
    assert body["combined"]["trips"] == 14


async def test_an_operator_without_a_timetable_is_listed_and_never_counted_as_zero(corridor, api):
    body = await _read(api, corridor["id"])
    c = body["operators"][2]
    assert c["planned"]["status"] == "no_timetable"
    assert (c["planned"]["trips"], c["planned"]["hours"], c["planned"]["routes"]) == (None, None, None)
    assert body["combined"]["excluded"] == [corridor["c"]]
    # On a date no timetable is in force on, nothing is counted, not zero trips.
    later = await _read(api, corridor["id"], date="2027-02-10")
    assert [o["planned"]["trips"] for o in later["operators"]] == [None, None, None]
    assert later["combined"] == {"hours": [], "trips": None, "excluded": [corridor["a"], corridor["b"], corridor["c"]]}
    assert {d["departures"] for p in later["pairs"] for d in p["directions"].values()} == {None}


async def test_each_pair_merges_every_operators_departures_one_direction_at_a_time(corridor, api):
    station_hatchobori, hatchobori_kamiyacho = (await _read(api, corridor["id"]))["pairs"]
    assert (station_hatchobori["from_position"], station_hatchobori["to_position"]) == (0, 1)
    forward = station_hatchobori["directions"]["forward"]
    # 07:00 07:02 07:15 07:30 07:32 07:45: six, ten minutes apart on average,
    # fifteen the longest wait.
    assert forward["hours"][0] == {"hour": 7, "departures": 6, "interval_min": 10.0, "longest_gap_min": 15.0}
    assert forward["hours"][1] == {"hour": 8, "departures": 4, "interval_min": 15.0, "longest_gap_min": 15.0}
    assert [(o["agency_id"], o["departures"]) for o in forward["operators"]] == [
        (corridor["a"], 8),
        (corridor["b"], 2),
    ]
    # Running time ends at the arrival: A reaches 八丁堀 at five past and leaves at six.
    assert forward["run_min_median"] == 5.0
    assert [o["run_min_median"] for o in forward["operators"]] == [5.0, 5.0]
    assert station_hatchobori["directions"]["reverse"]["departures"] == 4
    assert hatchobori_kamiyacho["directions"]["forward"]["departures"] == 8
    assert hatchobori_kamiyacho["directions"]["forward"]["run_min_median"] == 4.0
    # X1's trips end at 紙屋町 from a stop off the corridor: no pass.
    assert hatchobori_kamiyacho["directions"]["reverse"]["departures"] == 4


async def test_each_operators_figures_at_each_place_are_the_places_own_and_never_pooled(corridor, pg_conn, api):
    a, b = corridor["a"], corridor["b"]
    _observe(pg_conn, a, "SA", per_day=8, on_time=8, delay_sec=30)
    _observe(pg_conn, b, "SB", per_day=2, on_time=1, delay_sec=300)
    body = await _read(api, corridor["id"])
    station, hatchobori, kamiyacho = body["observed"]
    assert [o["agency_name"] for o in station["operators"]] == ["A交通", "B電鉄"]
    assert [o["agency_name"] for o in hatchobori["operators"]] == ["A交通", "B電鉄"]
    # B's trips stop short of 紙屋町, and C has no plan to say it serves the corridor.
    assert [o["agency_name"] for o in kamiyacho["operators"]] == ["A交通"]
    a_seen, b_seen = (o["observed"] for o in station["operators"])
    days = len(_weekdays())
    assert (a_seen["samples"], b_seen["samples"]) == (8 * days, 2 * days)
    place = (await api.get(f"/api/places/{station['place_id']}", params=_params())).json()
    assert [o["observed"] for o in place["operators"]] == [a_seen, b_seen]
    assert not {"on_time", "on_time_pct", "avg_delay_min", "samples"} & set(body["combined"])
    assert body["operators"][0]["definition"]["value_basis"] == "feed_prediction"
    assert body["operators"][2].get("definition") is None


async def test_beside_each_places_figures_are_those_of_the_serving_routes_alone_there(corridor, pg_conn, api):
    a, b = corridor["a"], corridor["b"]
    _observe(pg_conn, a, "SA", per_day=8, on_time=8, delay_sec=30)
    _observe(pg_conn, b, "SB", per_day=2, on_time=2, delay_sec=30)
    for stop, per_day in (("SA", 8), ("HA", 12), ("KA", 4)):
        _observe_route(pg_conn, a, "R1", stop, per_day=per_day)
    # X1 ends at 紙屋町 off the corridor: its departures there are none of R1's.
    _observe_route(pg_conn, a, "X1", "KA", per_day=4, late=3)
    _observe_route(pg_conn, b, "B1", "SB", per_day=2)
    body = await _read(api, corridor["id"])
    days = len(_weekdays())
    serving = {
        (place["position"], o["agency_name"]): o["serving"] for place in body["observed"] for o in place["operators"]
    }
    # R1 plans 8 departures at 広島駅, 12 at 八丁堀 and 4 at 紙屋町 (its
    # trips back), each weekday; B1 2 at 広島駅 and none at 八丁堀, its end.
    for key, route, per_day in (
        ((0, "A交通"), "R1", 8),
        ((1, "A交通"), "R1", 12),
        ((2, "A交通"), "R1", 4),
        ((0, "B電鉄"), "B1", 2),
    ):
        seen = serving[key]["observed"]
        assert (serving[key]["routes"], serving[key]["uncounted_days"]) == ([route], 0), key
        assert (seen["samples"], seen["planned_trips"], seen["coverage_pct"]) == (per_day * days,) * 2 + (100.0,), key
        assert seen["reason"] != "no_data", key


async def test_a_day_without_on_time_counts_for_a_route_leaves_both_sides_of_its_figure(corridor, pg_conn, api):
    a = corridor["a"]
    _observe_route(pg_conn, a, "R1", "KA", per_day=4, uncounted=_weekdays()[0])
    body = await _read(api, corridor["id"])
    [operator] = body["observed"][2]["operators"]
    days = len(_weekdays()) - 1
    assert operator["serving"]["uncounted_days"] == 1
    seen = operator["serving"]["observed"]
    assert (seen["samples"], seen["days"], seen["planned_trips"]) == (4 * days, days, 4 * days)
    # Observed only by route, A's figures still carry their stamp.
    assert operator["observed"]["days"] == 0
    assert body["operators"][0]["definition"] is not None


async def test_the_routes_planned_departures_add_up_to_the_stops_planned_supply(corridor, ch_async_client):
    from pipeline.reports.corridors import _route_reads
    from pipeline.reports.places import _DAILY_PLANS_SQL
    from tests.conftest import _test_pool

    a, stops = corridor["a"], ["SA", "HA", "KA", "XA"]
    pool = await _test_pool()
    try:
        async with pool.acquire() as conn:
            reads = await _route_reads(conn, ch_async_client, a, stops, ["R1", "X1"], *PERIOD)
            versions = sorted({(stem, content) for _, _, stem, content in reads.segments})
            stems, contents = [v[0] for v in versions], [v[1] for v in versions]
            supply = {(r[0], r[1], r[2]): r[4] for r in await conn.fetch(_DAILY_PLANS_SQL, a, stems, contents, stops)}
    finally:
        await pool.close()
    by_route = {key: sum(by.values()) for key, by in reads.planned.items()}
    assert by_route == {key: supply[key] for key in by_route}
    [weekday] = [n for (_, _, day_type), n in by_route.items() if day_type == "weekday"]
    # R1 8 at 広島駅, 12 at 八丁堀 and 4 at 紙屋町; X1 4 at 白島 and none at 紙屋町, its end.
    assert weekday == 28


async def test_a_corridor_lists_by_name_and_an_inactive_one_is_not_found(corridor, pg_conn, api):
    listed = (await api.get("/api/corridors")).json()["corridors"]
    assert [(c["id"], [p["name"] for p in c["points"]]) for c in listed] == [
        (corridor["id"], ["広島駅", "八丁堀", "紙屋町"])
    ]
    of_place = await api.get("/api/corridors", params={"place_id": corridor["places"][1]})
    assert [c["id"] for c in of_place.json()["corridors"]] == [corridor["id"]]
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE corridors SET active = false")
    pg_conn.commit()
    assert (await api.get(f"/api/corridors/{corridor['id']}", params=_params())).status_code == 404
    assert (await api.get("/api/corridors/999999", params=_params())).status_code == 404


async def test_one_operators_failed_read_leaves_the_others_standing(corridor, api, monkeypatch):
    from pipeline.reports import corridors

    real = corridors._trip_calls

    async def failing_for_b(ch, agency_id, *args):
        if agency_id == corridor["b"]:
            raise RuntimeError("archive unavailable")
        return await real(ch, agency_id, *args)

    monkeypatch.setattr(corridors, "_trip_calls", failing_for_b)
    body = await _read(api, corridor["id"])
    a, b, _ = body["operators"]
    assert (a["planned"]["status"], a["planned"]["trips"]) == ("ok", 12)
    assert (b["planned"]["status"], b["planned"]["trips"]) == ("read_failed", None)
    assert body["combined"]["excluded"] == [corridor["b"], corridor["c"]]
    assert body["combined"]["trips"] == 12
    # B is named wherever it has stops, never dropped as if it served nothing.
    station, hatchobori, kamiyacho = body["observed"]
    unread = [("B電鉄", "read_failed")]
    assert [(o["agency_name"], o["status"]) for o in station["not_read"]] == unread
    assert [(o["agency_name"], o["status"]) for o in hatchobori["not_read"]] == unread
    assert [(o["agency_name"], o["status"]) for o in kamiyacho["not_read"]] == [("C観光", "no_timetable")]
    first, second = body["pairs"]
    assert [o["agency_name"] for o in first["directions"]["forward"]["not_read"]] == ["B電鉄"]
    assert first["directions"]["forward"]["departures"] == 8
    assert second["directions"]["forward"]["not_read"] == []


async def test_a_stretch_only_unread_operators_have_stops_at_both_ends_of_has_no_count(corridor, api, monkeypatch):
    from pipeline.reports import corridors

    real = corridors._trip_calls

    async def failing_for_a(ch, agency_id, *args):
        if agency_id == corridor["a"]:
            raise RuntimeError("archive unavailable")
        return await real(ch, agency_id, *args)

    monkeypatch.setattr(corridors, "_trip_calls", failing_for_a)
    station_hatchobori, hatchobori_kamiyacho = (await _read(api, corridor["id"]))["pairs"]
    # B still runs 広島駅–八丁堀; only A has stops at both 八丁堀 and 紙屋町.
    assert station_hatchobori["directions"]["forward"]["departures"] == 2
    for direction in hatchobori_kamiyacho["directions"].values():
        assert direction["departures"] is None
        assert [o["agency_name"] for o in direction["not_read"]] == ["A交通"]


_TRIP_COLUMNS = ("agency_id", "date", "trip_id", "stop_sequence", "stop_id", "scheduled_sec", "dep_delay")


def _depart(pg_conn, ch_client, agency_id: int, departures: list[tuple[str, int, str, int]]) -> None:
    """Seeds trip_departures each weekday of TRIP_PERIOD with *departures*
    (trip_id, stop sequence, stop id, delay in seconds), and the day as
    observed."""
    days = _weekdays(TRIP_PERIOD)
    rows = [(agency_id, day, trip, seq, stop, 0, delay) for day in days for trip, seq, stop, delay in departures]
    ch_client.insert("trip_departures", rows, column_names=_TRIP_COLUMNS)
    with pg_conn.cursor() as cur:
        for day in days:
            cur.execute(
                "INSERT INTO agg_hour_daily (agency_id, date, hour, avg_min, samples) VALUES (%s, %s, 7, 1, 1) "
                "ON CONFLICT DO NOTHING",
                (agency_id, day),
            )
            cur.execute(
                "INSERT INTO agg_feed_health (agency_id, date, raw_samples, clamp_count) VALUES (%s, %s, 1, 0) "
                "ON CONFLICT DO NOTHING",
                (agency_id, day),
            )
    pg_conn.commit()


def _a_departures() -> list[tuple[str, int, str, int]]:
    forward = [(f"f{i}", seq, stop, 0) for i in range(8) for seq, stop in ((1, "SA"), (2, "HA"), (3, "KA"))]
    back = [(f"b{i}", seq, stop, 0) for i in range(3) for seq, stop in ((1, "KA"), (2, "HA"), (3, "SA"))]
    # b3 is seen at its first call only, ten minutes late; x0 crosses the
    # corridor at 紙屋町 and serves none of it.
    return forward + back + [("b3", 1, "KA", 600), ("x0", 2, "KA", 0)]


def _b_departures() -> list[tuple[str, int, str, int]]:
    return [(f"t{i}", seq, stop, 0) for i in range(2) for seq, stop in ((1, "SB"), (2, "HB"))]


async def _read_trips(api, corridor_id: int) -> dict:
    period = {"from": TRIP_PERIOD[0].isoformat(), "to": TRIP_PERIOD[1].isoformat()}
    response = await api.get(f"/api/corridors/{corridor_id}/trips", params=period)
    assert response.status_code == 200, response.text
    return response.json()


async def test_each_operators_trips_along_the_corridor_count_once_each_and_are_never_pooled(
    corridor, pg_conn, ch_client, api
):
    _depart(pg_conn, ch_client, corridor["a"], _a_departures())
    _depart(pg_conn, ch_client, corridor["b"], _b_departures())
    body = await _read_trips(api, corridor["id"])
    days = len(_weekdays(TRIP_PERIOD))
    assert (body["from"], body["to"], body["min_consecutive_places"]) == (*map(date.isoformat, TRIP_PERIOD), 2)
    # C観光 has a stop at one place only, so its trips cannot run along it.
    a, b = body["operators"]
    assert (a["agency_name"], a["status"], b["agency_name"], b["status"]) == ("A交通", "ok", "B電鉄", "ok")
    # Eleven of A's twelve trips ran on time at every call and b3 was late at
    # the one call seen: 11 of 12 trips, where its departures pooled would
    # read 33 of 34.
    seen = a["observed"]
    assert (seen["shown"], seen["on_time_pct"]) == (True, 91.7)
    assert (seen["samples"], seen["calls"], seen["days"]) == (12 * days, 34 * days, days)
    assert (seen["ci_low"], seen["ci_high"]) == trip_interval(11 * days, 12 * days, 12 * days)
    assert (seen["observed_trips"], seen["coverage_planned_trips"]) == (12 * days, 12 * days)
    assert seen["coverage_pct"] == 100.0
    assert a["definition"] is not None
    assert (b["observed"]["on_time_pct"], b["observed"]["samples"]) == (100.0, 2 * days)
    assert b["definition"] is not None


async def test_an_operator_whose_trip_ids_are_not_the_timetables_is_unmatched_not_zero(corridor, pg_conn, api):
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE agencies SET ingest_strategy = 'aomori_regex' WHERE agency_id = %s", (corridor["b"],))
    pg_conn.commit()
    a, b = (await _read_trips(api, corridor["id"]))["operators"]
    assert (b["status"], b["observed"], b["definition"]) == ("unmatched", None, None)
    # Nothing observed: A's figure is withheld for want of data, never zero.
    assert (a["status"], a["observed"]["samples"], a["observed"]["reason"]) == ("ok", 0, "no_data")
    assert (a["observed"]["on_time_pct"], a["definition"]) == (None, None)
    assert (await api.get("/api/corridors/999999/trips")).status_code == 404


@pytest.mark.parametrize("read", ["_serving_trips", "feed_counts"])
async def test_one_operators_failed_trip_read_leaves_the_others_standing(
    read, corridor, pg_conn, ch_client, api, monkeypatch
):
    from pipeline.reports import corridor_trips

    real = getattr(corridor_trips, read)

    async def failing_for_b(store, agency_id, *args):
        if agency_id == corridor["b"]:
            raise RuntimeError(f"{read} unavailable")
        return await real(store, agency_id, *args)

    monkeypatch.setattr(corridor_trips, read, failing_for_b)
    _depart(pg_conn, ch_client, corridor["a"], _a_departures())
    a, b = (await _read_trips(api, corridor["id"]))["operators"]
    assert (b["status"], b["observed"], b["definition"]) == ("read_failed", None, None)
    assert a["observed"]["samples"] == 12 * len(_weekdays(TRIP_PERIOD))

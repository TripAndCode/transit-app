"""Running time along a corridor's stretches, operator by operator
(pipeline.reports.corridor_segments, GET /api/corridors/{id}/slow-segments).

The corridor runs 広島駅 → 八丁堀 → 紙屋町 (places P0, P1, P2). A交通 and B電鉄
both name their stops there S1, H1 and K1, so only the agency tells their
rows apart. A交通 also has 立町 (T1), between 八丁堀 and 紙屋町 and off the
corridor. C観光 has stops at 八丁堀 and 紙屋町 and an untrusted feed.

With Monday 2026-04-13 closed, the window covers the eight weeks from Monday
2026-02-16 to the week of Monday 2026-04-06; runs are seeded on Tuesdays, none
of which is a holiday. Every timetable gives a stop pair 120 s.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from api.range import jst_today
from pipeline.reports.corridor_segments import read_corridor_segments
from pipeline.reports.slow_zones import read_slow_zones, window_dates, window_weeks
from tests.conftest import confirm_rt_field_coverage

LAST = date(2026, 4, 13)
NEWEST = date(2026, 4, 7)
SCHEDULED = 120
PLACES = (("P0", "広島駅"), ("P1", "八丁堀"), ("P2", "紙屋町"))
STOPS = {"S1": "P0", "H1": "P1", "K1": "P2"}


async def _agency(conn, name: str, *, trusted: bool = True) -> int:
    agency_id = await conn.fetchval(
        "INSERT INTO agencies (agency_name, feed_url, ingest_strategy) VALUES ($1, $2, 'static_join') "
        "RETURNING agency_id",
        name,
        f"http://example.com/{name}.pb",
    )
    if trusted:
        await confirm_rt_field_coverage(conn, agency_id)
    return agency_id


async def _corridor(conn, *, untrusted_stops: bool = True) -> dict:
    for i, (place_id, name) in enumerate(PLACES):
        await conn.execute(
            "INSERT INTO stop_places (place_id, name_ja, geom) "
            "VALUES ($1, $2, ST_SetSRID(ST_MakePoint($3, 34.39), 4326))",
            place_id,
            name,
            132.45 + i * 0.005,
        )
    b = await _agency(conn, "B電鉄")
    a = await _agency(conn, "A交通")
    c = await _agency(conn, "C観光", trusted=False)
    members = [(a, stop, place) for stop, place in STOPS.items()] + [(b, stop, place) for stop, place in STOPS.items()]
    if untrusted_stops:
        members += [(c, "H9", "P1"), (c, "K9", "P2")]
    for agency_id, stop_id, place_id in members:
        await conn.execute(
            "INSERT INTO stop_place_members (place_id, agency_id, stop_id) VALUES ($1, $2, $3)",
            place_id,
            agency_id,
            stop_id,
        )
    corridor_id = await conn.fetchval(
        "INSERT INTO corridors (name, place_ids) VALUES ('広島駅–紙屋町', $1) RETURNING id", [p for p, _ in PLACES]
    )
    await conn.execute(
        "INSERT INTO corridor_points SELECT $1, u.ord - 1, m.agency_id, m.stop_id "
        "FROM unnest($2::text[]) WITH ORDINALITY u(place_id, ord) JOIN stop_place_members m USING (place_id)",
        corridor_id,
        [p for p, _ in PLACES],
    )
    return {"id": corridor_id, "a": a, "b": b, "c": c}


async def _runs(conn, agency_id, day, run_sec, pair, *, route="R1", band="morning"):
    """One agg row: *run_sec* observed runs, each scheduled ``SCHEDULED``."""
    await conn.execute(
        "INSERT INTO agg_route_segment_runtime (agency_id, date, route_code, from_stop_id, to_stop_id, time_band, "
        "to_stop_sequence, run_sec, scheduled_samples, scheduled_sum_sec, hold_eligible, holds, "
        "terminal_arrivals, terminal_early) VALUES ($1, $2, $3, $4, $5, $6, 2, $7, $8, $9, 0, 0, 0, 0)",
        agency_id,
        day,
        route,
        *pair,
        band,
        run_sec,
        len(run_sec),
        len(run_sec) * SCHEDULED,
    )


def _read(conn, corridor_id, *, last_day=LAST, day_type="weekday", band="morning"):
    return read_corridor_segments(conn, corridor_id, last_day=last_day, day_type=day_type, time_band=band)


def _operators(result, low: int, direction: str) -> list[dict]:
    return result["stretches"][low]["directions"][direction]["operators"]


@pytest.mark.asyncio
async def test_each_operator_reads_its_own_runs_side_by_side_by_name(aconn):
    """A交通 takes 200 s on 八丁堀 → 紙屋町 and B電鉄 120 s, over stop ids of
    the same names: pooled, the 42 runs' median would be 160 s for both."""
    ids = await _corridor(aconn)
    await _runs(aconn, ids["a"], NEWEST, [200] * 21, ("H1", "K1"))
    await _runs(aconn, ids["b"], NEWEST, [120] * 21, ("H1", "K1"))

    result = await _read(aconn, ids["id"])

    assert result["weeks"][-1] == date(2026, 4, 6)
    assert [(s["from_position"], s["to_position"]) for s in result["stretches"]] == [(0, 1), (1, 2)]
    a, b, c = _operators(result, 1, "forward")
    assert [o["agency_name"] for o in (a, b, c)] == ["A交通", "B電鉄", "C観光"]
    assert (a["status"], a["run_p50_sec"], a["scheduled_run_sec"], a["excess_sec"]) == ("measured", 200.0, 120.0, 80.0)
    assert (b["status"], b["run_p50_sec"], b["excess_sec"]) == ("measured", 120.0, 0.0)
    assert a["samples"] == b["samples"] == 21
    assert a["routes"] == ["R1"]
    assert a["value_basis"] == b["value_basis"] == "feed_prediction"
    assert (c["status"], c["run_p50_sec"]) == ("unavailable", None)
    assert c["unavailable_reason"] is not None
    # C観光 has no stop at 広島駅, so it is not listed on the first stretch.
    assert [o["agency_name"] for o in _operators(result, 0, "forward")] == ["A交通", "B電鉄"]


@pytest.mark.asyncio
async def test_an_operator_under_the_floor_says_how_many_runs_and_shows_no_figure(aconn):
    ids = await _corridor(aconn)
    await _runs(aconn, ids["a"], NEWEST, [200] * 20, ("H1", "K1"))

    a = _operators(await _read(aconn, ids["id"]), 1, "forward")[0]

    assert (a["status"], a["samples"]) == ("too_few_runs", 20)
    assert (a["run_p50_sec"], a["scheduled_run_sec"], a["excess_sec"]) == (None, None, None)
    assert a["slow_weeks"] == 0


@pytest.mark.asyncio
async def test_a_stretch_reads_only_its_own_direction(aconn):
    """Runs from 八丁堀 to 紙屋町 make the forward stretch alone; the reverse
    has no pair, and neither has a stretch whose pairs run between other places."""
    ids = await _corridor(aconn)
    await _runs(aconn, ids["a"], NEWEST, [200] * 21, ("H1", "K1"))
    await _runs(aconn, ids["a"], NEWEST, [300] * 21, ("S1", "K1"))

    result = await _read(aconn, ids["id"])

    forward, reverse = (_operators(result, 1, d)[0] for d in ("forward", "reverse"))
    assert (forward["status"], forward["run_p50_sec"]) == ("measured", 200.0)
    assert (reverse["status"], reverse["samples"], reverse["run_p50_sec"]) == ("no_direct_pair", None, None)
    assert {_operators(result, 0, d)[0]["status"] for d in ("forward", "reverse")} == {"no_direct_pair"}


@pytest.mark.asyncio
async def test_a_stretch_with_a_stop_between_is_not_measured(aconn):
    """A交通 calls at 立町 between 八丁堀 and 紙屋町: no stop pair runs
    directly between the places, so its stretch has no figure, however
    well both of its pairs are observed."""
    ids = await _corridor(aconn)
    await _runs(aconn, ids["a"], NEWEST, [100] * 21, ("H1", "T1"))
    await _runs(aconn, ids["a"], NEWEST, [100] * 21, ("T1", "K1"))

    a = _operators(await _read(aconn, ids["id"]), 1, "forward")[0]

    assert (a["status"], a["samples"], a["run_p50_sec"], a["excess_sec"]) == ("no_direct_pair", None, None, None)


@pytest.mark.asyncio
async def test_a_pair_with_no_run_in_the_newest_week_is_not_zero(aconn):
    ids = await _corridor(aconn)
    await _runs(aconn, ids["a"], date(2026, 3, 31), [200] * 21, ("H1", "K1"))
    await _runs(aconn, ids["a"], NEWEST, [], ("H1", "K1"))

    a = _operators(await _read(aconn, ids["id"]), 1, "forward")[0]

    assert (a["status"], a["samples"], a["run_p50_sec"]) == ("no_runs", None, None)


@pytest.mark.asyncio
async def test_an_operators_stops_at_both_places_pool_into_its_stretch(aconn):
    """A交通's second 八丁堀 stop H2 also runs to 紙屋町: its eleven 200 s runs
    and H1's ten 140 s runs make one stretch of 21 runs, median 200 s."""
    ids = await _corridor(aconn)
    await aconn.execute(
        "INSERT INTO stop_place_members (place_id, agency_id, stop_id) VALUES ('P1', $1, 'H2')", ids["a"]
    )
    await aconn.execute("INSERT INTO corridor_points VALUES ($1, 1, $2, 'H2')", ids["id"], ids["a"])
    await _runs(aconn, ids["a"], NEWEST, [140] * 10, ("H1", "K1"))
    await _runs(aconn, ids["a"], NEWEST, [200] * 11, ("H2", "K1"), route="R2")

    a = _operators(await _read(aconn, ids["id"]), 1, "forward")[0]

    assert (a["status"], a["samples"], a["run_p50_sec"]) == ("measured", 21, 200.0)
    assert a["routes"] == ["R1", "R2"]


@pytest.mark.asyncio
async def test_the_slow_streak_matches_the_slow_zone_of_the_same_pair(aconn):
    """Slow, on time, slow, slow over the four newest weeks: slow zones read
    the pair H1 → K1 as two weeks slow in a row, and so does the stretch."""
    ids = await _corridor(aconn)
    for tuesday, run in ((date(2026, 3, 17), 200), (date(2026, 3, 24), 120), (date(2026, 3, 31), 200), (NEWEST, 200)):
        await _runs(aconn, ids["a"], tuesday, [run] * 21, ("H1", "K1"))

    a = _operators(await _read(aconn, ids["id"]), 1, "forward")[0]
    zones = await read_slow_zones(ids["a"], aconn, last_day=LAST, day_type="weekday", time_band="morning")

    [segment] = zones.segments
    assert a["slow_weeks"] == segment.slow_weeks == 2


@pytest.mark.asyncio
async def test_another_band_or_day_type_is_another_read(aconn):
    ids = await _corridor(aconn)
    await _runs(aconn, ids["a"], NEWEST, [200] * 21, ("H1", "K1"), band="evening")
    await _runs(aconn, ids["a"], date(2026, 4, 11), [200] * 21, ("H1", "K1"))  # a Saturday

    morning = _operators(await _read(aconn, ids["id"]), 1, "forward")[0]
    evening = _operators(await _read(aconn, ids["id"], band="evening"), 1, "forward")[0]
    weekend = _operators(await _read(aconn, ids["id"], day_type="weekend_holiday"), 1, "forward")[0]

    assert morning["status"] == "no_direct_pair"
    assert (evening["status"], evening["run_p50_sec"]) == ("measured", 200.0)
    assert (weekend["status"], weekend["run_p50_sec"]) == ("measured", 200.0)


@pytest.mark.asyncio
async def test_an_unresolved_point_breaks_the_stretches_across_it(aconn):
    """Every stop of 八丁堀 has left its place: the point reads unresolved and
    no stretch runs across it."""
    ids = await _corridor(aconn, untrusted_stops=False)
    await aconn.execute("DELETE FROM stop_place_members WHERE place_id = 'P1'")
    await _runs(aconn, ids["a"], NEWEST, [200] * 21, ("H1", "K1"))

    result = await _read(aconn, ids["id"])

    assert [p["state"] for p in result["points"]] == ["ok", "unresolved", "ok"]
    assert result["stretches"] == []


@pytest.mark.asyncio
async def test_the_endpoint_reads_the_weeks_before_the_last_closed_day(client, aconn):
    ids = await _corridor(aconn)
    weeks = window_weeks(jst_today() - timedelta(days=1))[-3:]
    for monday in weeks:
        day = window_dates([monday], "weekday")[0]
        await _runs(aconn, ids["a"], day, [200, 201, 202] * 7, ("H1", "K1"))

    r = await client.get(f"/api/corridors/{ids['id']}/slow-segments")

    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["day_type"], body["time_band"]) == ("weekday", "morning")
    assert body["weeks"][-1] == weeks[-1].isoformat()
    assert body["thresholds"] == {"excess_sec": 60, "min_scheduled_sec": 60, "min_weeks": 3, "min_samples": 21}
    assert [p["name"] for p in body["points"]] == ["広島駅", "八丁堀", "紙屋町"]
    a = body["stretches"][1]["directions"]["forward"]["operators"][0]
    assert (a["agency_name"], a["status"], a["run_p50_sec"], a["excess_sec"]) == ("A交通", "measured", 201.0, 81.0)
    assert a["slow_weeks"] == 3


@pytest.mark.asyncio
async def test_the_endpoint_404s_for_no_active_corridor(client, aconn):
    ids = await _corridor(aconn)
    await aconn.execute("UPDATE corridors SET active = false WHERE id = $1", ids["id"])

    assert (await client.get(f"/api/corridors/{ids['id']}/slow-segments")).status_code == 404
    assert (await client.get(f"/api/corridors/{ids['id']}/slow-segments?time_band=all")).status_code == 422

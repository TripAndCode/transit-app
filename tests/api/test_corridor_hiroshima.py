"""The 広島駅–紙屋町 corridor on the committed Hiroshima fixtures: 広島バス and
広島交通's timetables, read on a typical weekday.

The corridor is the 広島駅 → 紙屋町 example docs/features/corridors.md names. On
the fixtures it runs 広島駅 → 稲荷町 → 銀山町 → 八丁堀 → 紙屋町, along 相生通り. 広島バス calls at all
five; 広島交通 runs 広島駅 → 八丁堀 → 立町 → 紙屋町 without calling at 稲荷町
or 銀山町, so it serves the corridor between 八丁堀 and 紙屋町 only.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from httpx import ASGITransport

from pipeline import static_archive, stop_places, stop_supply
from pipeline.static_loader import load_static

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
#: The example corridor's points, each named by one of 広島バス's stops there.
EXAMPLE = (
    ("広島駅", "50060 0"),
    ("稲荷町", "50050 0"),
    ("銀山町", "50040 0"),
    ("八丁堀", "50030 1"),
    ("紙屋町", "50020 0"),
)
# A weekday both timetables are in force on.
DAY = "2026-06-10"


def _agency(pg_conn, name: str) -> int:
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agencies (agency_name, feed_url, ingest_strategy) VALUES (%s, %s, 'static_join') "
            "RETURNING agency_id",
            (name, f"http://example.com/{name}.pb"),
        )
        return cur.fetchone()[0]


@pytest.fixture
def hiroshima(pg_conn, ch_client) -> dict:
    ids = {}
    for name, feed in (("広島バス", "hirobus"), ("広島交通", "hirokoh")):
        agency_id = _agency(pg_conn, name)
        pg_conn.commit()
        load_static(str(_FIXTURES / f"{feed}_static.zip"), agency_id, pg_conn, ch_client=ch_client)
        static_archive.archive_loaded(pg_conn, ch_client, agency_id)
        stop_supply.rebuild(pg_conn, ch_client, agency_id, full=True)
        ids[feed] = agency_id
    stop_places.rebuild(pg_conn)
    with pg_conn.cursor() as cur:
        place_ids = []
        for _name, stop_id in EXAMPLE:
            cur.execute(
                "SELECT place_id FROM stop_place_members WHERE agency_id = %s AND stop_id = %s",
                (ids["hirobus"], stop_id),
            )
            place_ids.append(cur.fetchone()[0])
        cur.execute("INSERT INTO corridors (name, place_ids) VALUES ('広島駅–紙屋町', %s) RETURNING id", (place_ids,))
        corridor_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO corridor_points SELECT %s, u.ord - 1, m.agency_id, m.stop_id "
            "FROM unnest(%s::text[]) WITH ORDINALITY u(place_id, ord) JOIN stop_place_members m USING (place_id)",
            (corridor_id, place_ids),
        )
    pg_conn.commit()
    return {"id": corridor_id, **ids}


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


async def test_the_example_corridor_combines_both_operators_departures(hiroshima, pg_conn, api):
    response = await api.get(
        f"/api/corridors/{hiroshima['id']}",
        params={"date": DAY, "day_type": "weekday", "from": "2026-06-01", "to": "2026-06-07"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert [(p["name"], p["state"]) for p in body["points"]] == [(name, "ok") for name, _ in EXAMPLE]
    # Every point is one place across both operators where both stop there.
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT count(DISTINCT agency_id) FROM stop_place_members WHERE place_id = ANY(%s) GROUP BY place_id "
            "ORDER BY array_position(%s, place_id)",
            ([p["place_id"] for p in body["points"]], [p["place_id"] for p in body["points"]]),
        )
        assert [r[0] for r in cur.fetchall()] == [2, 1, 1, 2, 2]

    bus, kotsu = body["operators"]
    assert (bus["agency_name"], kotsu["agency_name"]) == ("広島バス", "広島交通")
    assert bus["planned"]["status"] == kotsu["planned"]["status"] == "ok"
    assert bus["planned"]["trips"] > 100 and kotsu["planned"]["trips"] > 50
    combined = body["combined"]
    assert combined["excluded"] == []
    assert combined["trips"] == bus["planned"]["trips"] + kotsu["planned"]["trips"]
    assert (
        sum(h["trips"] for h in combined["hours"]) + bus["planned"]["untimed"] + kotsu["planned"]["untimed"]
        == (combined["trips"])
    )

    pairs = {(p["from_position"], p["to_position"]): p["directions"] for p in body["pairs"]}
    assert list(pairs) == [(0, 1), (1, 2), (2, 3), (3, 4)]
    # 広島交通 runs only the last stretch; both run it, in both directions.
    for low in ((0, 1), (1, 2), (2, 3)):
        assert {o["agency_id"] for d in pairs[low].values() for o in d["operators"]} == {hiroshima["hirobus"]}
    last = pairs[(3, 4)]
    for direction in ("forward", "reverse"):
        assert {o["agency_id"] for o in last[direction]["operators"]} == {hiroshima["hirobus"], hiroshima["hirokoh"]}
        assert last[direction]["departures"] == sum(o["departures"] for o in last[direction]["operators"])

"""API tests for the route report card: GET /api/{agency_id}/routes/{route}/report-card
and GET /api/{agency_id}/report-cards, issuing and withdrawing a month's
cards under /api/admin/agencies/{agency_id}/report-card-issues, and the council
report's issued list, GET /api/{agency_id}/report-cards/council.

Seeds the Postgres aggregates the card reads directly, one planned day of a
closed month: the Routes table's ``agg_route_daily_dist``, the trips observed
in ``agg_route_daily``, the saved plan split by route, the trips reported not
run, and each high-frequency route's daily headways.
"""

import csv
import io
import json
from datetime import date

import httpx
import pytest
from httpx import ASGITransport

from api.middleware.ratelimit import limiter
from api.range import jst_today
from pipeline.cache import clear_all
from tests.conftest import _test_pool, confirm_rt_field_coverage
from tests.fixtures.route_dist import seed_route_dist_day
from tests.fixtures.users import seed_session

DAY = date(2026, 6, 1)
MONTH = "2026-06"
TRIPS = 1000

# 2000 stop events per route: (on time, early by two minutes, late by seven).
_DELAYS = {
    # Low-frequency, 85.0% on time and 5.0% early: B and C, so C.
    "LF": (1700, 100, 200),
    # 95.0% on time, 0.5% early, but 7% of its trips reported not run: capped at D.
    "TRUANT": (1900, 10, 90),
    # High-frequency: graded on its headways, not these.
    "HF": (1900, 10, 90),
    "OLDHF": (1900, 10, 90),
    # Half its planned trips observed.
    "LOWCOV": (1900, 10, 90),
}

# A day's scheduled headways: median, high-frequency, sum, sum of squares;
# ten even 8-minute gaps, a scheduled mean wait of 240 s.
_EVERY_8_MIN = (480.0, True, 4800.0, 2304000.0)


def _delays(on_time: int, early: int, late: int) -> list[int]:
    return [30] * on_time + [-120] * early + [420] * late


@pytest.fixture
async def card_client(apply_schema):
    from api.main import app

    clear_all()
    # Each test reads the cards more than once; another test's reads in the
    # same minute must not count against it.
    limiter.reset()
    pool = await _test_pool()
    app.state.pool = pool
    aid = await pool.fetchval(
        "INSERT INTO agencies (agency_name, feed_url, ingest_strategy) VALUES ($1, $2, 'static_join') "
        "RETURNING agency_id",
        "Report Card Test Agency",
        "http://report-card-test.example.com",
    )
    await confirm_rt_field_coverage(pool, aid)
    for route, counts in _DELAYS.items():
        await seed_route_dist_day(pool, aid, route, DAY, _delays(*counts))
    await seed_route_dist_day(pool, aid, "THIN", DAY, [30] * 40 + [420] * 10)
    observed = {route: (TRIPS, 2000) for route in _DELAYS} | {"LOWCOV": (TRIPS // 2, 2000), "THIN": (25, 50)}
    await pool.executemany(
        "INSERT INTO agg_route_daily (agency_id, date, route_code, service_type, avg_delay_sec, worst_delay_sec, "
        "trips_observed, samples, last_seen_at) VALUES ($1, $2, $3, '', 30, 30, $4, $5, NOW())",
        [(aid, DAY, route, trips, samples) for route, (trips, samples) in observed.items()],
    )
    # "=SUM(1)" is a feed's route code that opens like a spreadsheet formula,
    # planned but never observed.
    by_route = {route: TRIPS for route in _DELAYS} | {"THIN": 25, "=SUM(1)": 5}
    await pool.execute(
        "INSERT INTO planned_trips_daily (agency_id, service_date, planned_trips, planned_trips_by_route) "
        "VALUES ($1, $2, $3, $4::jsonb)",
        aid,
        DAY,
        sum(by_route.values()),
        json.dumps(by_route),
    )
    await pool.executemany(
        "INSERT INTO agg_service_delivered_daily (agency_id, date, route_code, non_executed_trips) "
        "VALUES ($1, $2, $3, $4)",
        [(aid, DAY, "TRUANT", 70), (aid, DAY, "HF", 10)],
    )
    # HF: ten gaps, one of them under a quarter of 480 s, whose mean wait is
    # 264 s: 24 s over the scheduled 240 s, an excess wait of 0.4 min (A),
    # and 10.0% bunched (B). OLDHF's day was built before bunching was counted.
    await pool.executemany(
        "INSERT INTO agg_route_headway_daily (agency_id, route_code, date, actual_headway_median_sec, "
        " actual_samples, actual_headway_sum_sec, actual_headway_sumsq_sec2, long_gap_count, "
        " scheduled_headway_median_sec, is_high_frequency, scheduled_headway_sum_sec, "
        " scheduled_headway_sumsq_sec2, bunched_count, bunching_judged) "
        "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)",
        [
            (aid, "HF", DAY, 480.0, 10, 4800.0, 2534400.0, 0, *_EVERY_8_MIN, 1, 10),
            (aid, "OLDHF", DAY, 480.0, 10, 4800.0, 2534400.0, 0, *_EVERY_8_MIN, None, None),
        ],
    )
    async with pool.acquire() as conn:
        admin = await seed_session(conn, role="admin")
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", cookies={"sid": admin.sid}
    ) as client:
        yield client, aid, pool
    async with pool.acquire() as conn:
        await conn.execute(
            "TRUNCATE users, agencies, agg_route_daily_dist, agg_route_daily, planned_trips_daily, "
            "agg_service_delivered_daily, agg_route_headway_daily, agg_feed_health, agg_table_state, "
            "report_card_issues, route_report_cards, admin_audit CASCADE"
        )
    await pool.close()
    clear_all()


async def _cards(client, aid, query=f"month={MONTH}"):
    r = await client.get(f"/api/{aid}/report-cards?{query}")
    assert r.status_code == 200, r.text
    return r.json(), {card["route_code"]: card for card in r.json()["cards"]}


def _figure(card, metric):
    return next(s for s in card["subscores"] if s["metric"] == metric)


async def test_a_low_frequency_route_takes_the_worse_of_on_time_and_early_departures(card_client):
    client, aid, _pool = card_client
    _body, cards = await _cards(client, aid)
    lf = cards["LF"]
    assert lf["frequency"] == "low"
    assert (_figure(lf, "on_time_pct")["value"], _figure(lf, "on_time_pct")["letter"]) == (85.0, "B")
    assert (_figure(lf, "early_pct")["value"], _figure(lf, "early_pct")["letter"]) == (5.0, "C")
    assert lf["grade"] == "C"
    assert lf["raise_to"] == [{"metric": "early_pct", "value": 5.0, "target": 2.0}]
    # The interval counts the route's trips, not its stop events.
    low, high = _figure(lf, "on_time_pct")["ci_low"], _figure(lf, "on_time_pct")["ci_high"]
    assert low < 85.0 < high and high - low > 4.0


async def test_a_high_frequency_route_is_graded_on_its_wait_and_bunching(card_client):
    client, aid, _pool = card_client
    _body, cards = await _cards(client, aid)
    hf = cards["HF"]
    assert hf["frequency"] == "high"
    assert _figure(hf, "ewt_min")["value"] == pytest.approx(0.4)
    # One pooled day is under the five a day-clustered interval needs.
    assert (_figure(hf, "ewt_min")["ci_low"], _figure(hf, "ewt_min")["ci_high"]) == (None, None)
    assert (_figure(hf, "bunching_pct")["ci_low"], _figure(hf, "bunching_pct")["ci_high"]) == (None, None)
    assert (_figure(hf, "bunching_pct")["value"], _figure(hf, "bunching_pct")["letter"]) == (10.0, "B")
    assert hf["grade"] == "B"
    assert hf["raise_to"] == [{"metric": "bunching_pct", "value": 10.0, "target": 5.0}]
    assert _figure(hf, "on_time_pct")["graded"] is False


async def test_a_route_pooling_five_days_gets_an_interval_for_its_wait_and_bunching(card_client):
    client, aid, pool = card_client
    days = [date(2026, 6, d) for d in range(1, 6)]
    await seed_route_dist_day(pool, aid, "HF5", DAY, _delays(1900, 10, 90))
    await pool.execute(
        "INSERT INTO agg_route_daily (agency_id, date, route_code, service_type, avg_delay_sec, worst_delay_sec, "
        "trips_observed, samples, last_seen_at) VALUES ($1, $2, 'HF5', '', 30, 30, $3, 2000, NOW())",
        aid,
        DAY,
        TRIPS,
    )
    # Ten gaps summing 4800 s a day, so five days sum 24000 s. Sums of squares
    # 2304000 + 96000 * m for m = 0, 2, 3, 3, 4 total 11520000 + 1152000 = 12672000,
    # a pooled wait of 12672000 / (2 * 24000) = 264 s against 240 s scheduled:
    # EWT 24 s, 0.4 min.
    # Bunched 0, 1, 2, 1, 1 of 10 gaps: 5 of 50, 10.0%.
    await pool.executemany(
        "INSERT INTO agg_route_headway_daily (agency_id, route_code, date, actual_headway_median_sec, "
        " actual_samples, actual_headway_sum_sec, actual_headway_sumsq_sec2, long_gap_count, "
        " scheduled_headway_median_sec, is_high_frequency, scheduled_headway_sum_sec, "
        " scheduled_headway_sumsq_sec2, bunched_count, bunching_judged) "
        "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)",
        [
            (aid, "HF5", day, 480.0, 10, 4800.0, 2304000.0 + 96000.0 * m, 0, *_EVERY_8_MIN, b, 10)
            for day, m, b in zip(days, [0, 2, 3, 3, 4], [0, 1, 2, 1, 1], strict=True)
        ],
    )
    clear_all()
    _body, cards = await _cards(client, aid)
    hf5, hf = cards["HF5"], cards["HF"]
    for metric, value in (("ewt_min", 0.4), ("bunching_pct", 10.0)):
        figure = _figure(hf5, metric)
        assert figure["value"] == pytest.approx(value)
        assert figure["ci_low"] is not None and figure["ci_high"] is not None
        assert figure["ci_low"] <= figure["value"] <= figure["ci_high"]
        # A tenth, printed as the card prints it.
        assert round(figure["ci_low"], 1) == figure["ci_low"] and round(figure["ci_high"], 1) == figure["ci_high"]
    # HF's single pooled day has none, and its figures and grade are as before.
    assert _figure(hf, "ewt_min")["ci_low"] is None and _figure(hf, "bunching_pct")["ci_high"] is None
    assert hf["grade"] == "B"


async def test_truancy_caps_an_otherwise_a_route_at_d(card_client):
    client, aid, _pool = card_client
    _body, cards = await _cards(client, aid)
    truant = cards["TRUANT"]
    assert (_figure(truant, "on_time_pct")["letter"], _figure(truant, "early_pct")["letter"]) == ("A", "A")
    assert _figure(truant, "service_delivered_pct")["value"] == 93.0
    assert truant["grade"] == "D"
    assert truant["raise_to"] == [{"metric": "service_delivered_pct", "value": 93.0, "target": 95.0}]


async def test_a_route_failing_the_gate_shows_no_grade_and_says_why(card_client):
    client, aid, _pool = card_client
    _body, cards = await _cards(client, aid)
    low = cards["LOWCOV"]
    assert low["grade"] is None
    assert low["not_graded"] == "coverage_low"
    assert low["coverage_pct"] == 50.0
    assert low["raise_to"] == []
    # A gate stops the grade and every letter beside the figures.
    assert [sub["letter"] for sub in low["subscores"]] == [None] * len(low["subscores"])
    thin = cards["THIN"]
    assert [sub["letter"] for sub in thin["subscores"]] == [None] * len(thin["subscores"])
    assert _figure(thin, "on_time_pct")["value"] == 80.0
    assert (thin["grade"], thin["not_graded"], thin["observations"], thin["floor"]) == (
        None,
        "too_few_observations",
        50,
        100,
    )


async def test_unmeasured_bunching_is_not_judged_never_read_as_zero(card_client):
    client, aid, _pool = card_client
    _body, cards = await _cards(client, aid)
    old = cards["OLDHF"]
    assert old["grade"] is None
    assert old["not_graded"] == "not_judged"
    assert old["missing"] == [{"metric": "bunching_pct", "reason": "not_measured"}]
    assert _figure(old, "bunching_pct")["value"] is None


async def test_a_feed_that_reports_no_trip_not_run_is_not_judged(card_client):
    client, aid, pool = card_client
    await pool.execute("DELETE FROM agg_service_delivered_daily WHERE agency_id = $1", aid)
    _body, cards = await _cards(client, aid)
    lf = cards["LF"]
    assert lf["grade"] is None
    assert lf["missing"] == [{"metric": "service_delivered_pct", "reason": "feed_reports_no_cancellations"}]


async def test_a_routes_card_matches_the_list_and_carries_three_months(card_client):
    client, aid, _pool = card_client
    _body, cards = await _cards(client, aid)
    r = await client.get(f"/api/{aid}/routes/HF/report-card?month={MONTH}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["card"] == cards["HF"]
    assert [m["month"] for m in body["history"]] == ["2026-04", "2026-05", "2026-06"]
    assert [m["grade"] for m in body["history"]] == [None, None, "B"]
    assert body["history"][0]["not_graded"] == "no_data"
    assert body["definition"]["value_basis"] == "feed_prediction"
    assert body["definition"]["preset"] == "standard_m1_p5"
    assert body["rules"]["bunching_pct_edges"] == [5.0, 10.0, 15.0, 20.0]
    # Its own month, none of the shared scope's conditions.
    assert not any(body["scope_applied"].values())


async def test_a_route_with_nothing_that_month_has_no_card(card_client):
    client, aid, _pool = card_client
    r = await client.get(f"/api/{aid}/routes/NOWHERE/report-card?month={MONTH}")
    assert r.status_code == 200
    assert r.json()["card"] is None


async def test_a_month_not_yet_closed_is_refused(card_client):
    client, aid, _pool = card_client
    r = await client.get(f"/api/{aid}/report-cards?month=2999-01")
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "month_not_closed"
    assert (await client.get(f"/api/{aid}/report-cards?month=2026-13")).status_code == 422


@pytest.mark.parametrize("month", ["0000-01", "0000-12", "0001-01", "0001-02", "1899-12"])
async def test_a_year_no_calendar_date_can_hold_is_refused_not_a_server_error(card_client, month):
    client, aid, _pool = card_client
    for path in (f"/api/{aid}/report-cards?month={month}", f"/api/{aid}/routes/HF/report-card?month={month}"):
        assert (await client.get(path)).status_code == 422, path


async def test_the_list_downloads_as_csv_with_the_reports_preamble(card_client):
    client, aid, _pool = card_client
    r = await client.get(f"/api/{aid}/report-cards?month={MONTH}&format=csv&lang=ja")
    assert r.status_code == 200
    rows = list(csv.reader(io.StringIO(r.text.lstrip("﻿"))))
    assert "値の根拠=" in rows[0][0] and "算出方法の説明=" in rows[0][0] and "算出方法=" in rows[0][0]
    assert rows[1][0].startswith("評価基準")
    header = next(i for i, row in enumerate(rows) if row and row[0] == "系統コード")
    by_route = {row[0]: row for row in rows[header + 1 :]}
    assert by_route["HF"][3] == "B"
    # A feed-written code that opens like a formula is written as text.
    assert "'=SUM(1)" in by_route and "=SUM(1)" not in by_route
    assert (by_route["LOWCOV"][3], by_route["LOWCOV"][4]) == ("", "coverage_low")


async def test_only_an_admin_reads_a_grade(card_client):
    """A grade waits on the publication process: a signed-in user who is not
    an admin, or no one, gets none."""
    from api.main import app

    _client, aid, pool = card_client
    async with pool.acquire() as conn:
        user = await seed_session(conn, role="user")
    for cookies in ({"sid": user.sid}, {}):
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test", cookies=cookies) as c:
            for path in (f"/api/{aid}/report-cards?month={MONTH}", f"/api/{aid}/routes/HF/report-card?month={MONTH}"):
                assert (await c.get(path)).status_code in (401, 403)


ORIGIN = {"Origin": "http://test"}


def _issues(aid):
    return f"/api/admin/agencies/{aid}/report-card-issues"


async def _aggregates_through(pool, aid, day):
    """A route aggregate row on *day*, observing nothing: the aggregates then
    reach it without changing a figure of any month before it."""
    await pool.execute(
        "INSERT INTO agg_route_daily (agency_id, date, route_code, service_type, avg_delay_sec, worst_delay_sec, "
        "trips_observed, samples, last_seen_at) VALUES ($1, $2, 'LF', '', 0, 0, 0, 0, NOW())",
        aid,
        day,
    )


async def _issue(client, aid, month=MONTH, **body):
    return await client.post(_issues(aid), json={"month": month, **body}, headers=ORIGIN)


async def _route_card(client, aid, route, month=MONTH):
    r = await client.get(f"/api/{aid}/routes/{route}/report-card?month={month}")
    assert r.status_code == 200, r.text
    return r.json()


async def _rebuilt(pool, aid):
    """What a re-analyze leaves behind: a newer build recorded, and caches a
    stamp would evict."""
    await pool.execute(
        "INSERT INTO agg_table_state (agency_id, table_name, fingerprint, built_at) "
        "VALUES ($1, 'agg_route_daily', 'rebuilt', now()) "
        "ON CONFLICT (agency_id, table_name) DO UPDATE SET fingerprint = 'rebuilt', built_at = now()",
        aid,
    )
    clear_all()


async def test_only_an_admin_issues_or_withdraws(card_client):
    from api.main import app

    _client, aid, pool = card_client
    await _aggregates_through(pool, aid, date(2026, 7, 1))
    async with pool.acquire() as conn:
        user = await seed_session(conn, role="user")
    for cookies in ({"sid": user.sid}, {}):
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test", cookies=cookies) as c:
            assert (await _issue(c, aid)).status_code in (401, 403)
            r = await c.post(f"{_issues(aid)}/1/withdraw", json={"reason": "r"}, headers=ORIGIN)
            assert r.status_code in (401, 403)
    assert await pool.fetchval("SELECT count(*) FROM report_card_issues") == 0


@pytest.mark.parametrize("headers", [{}, {"Origin": "https://evil.example"}])
async def test_an_issue_from_another_site_is_refused(card_client, headers):
    client, aid, pool = card_client
    await _aggregates_through(pool, aid, date(2026, 7, 1))
    r = await client.post(_issues(aid), json={"month": MONTH}, headers=headers)
    assert r.status_code == 403
    assert await pool.fetchval("SELECT count(*) FROM report_card_issues") == 0


async def test_an_open_month_is_not_issued(card_client):
    client, aid, _pool = card_client
    r = await _issue(client, aid, "2999-01")
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "month_not_closed"


async def test_a_month_the_aggregates_do_not_yet_reach_is_not_issued(card_client):
    client, aid, pool = card_client
    r = await _issue(client, aid)
    assert r.status_code == 409
    assert r.json()["detail"] == {"code": "aggregates_behind", "built_through": "2026-06-01", "month_end": "2026-06-30"}
    await _aggregates_through(pool, aid, date(2026, 6, 30))
    assert (await _issue(client, aid)).status_code == 201


async def test_an_issued_month_reads_as_issued_after_a_rebuild(card_client):
    client, aid, pool = card_client
    await _aggregates_through(pool, aid, date(2026, 7, 1))
    # June's 2nd and 3rd rest mostly on the live poller's rows, the 1st on the archive's.
    await pool.executemany(
        "INSERT INTO agg_feed_health (agency_id, date, raw_samples, clamp_count, total_rows, archive_rows, live_rows) "
        "VALUES ($1, $2, 1, 0, 1, $3, $4)",
        [(aid, date(2026, 6, 1), 9, 1), (aid, date(2026, 6, 2), 1, 9), (aid, date(2026, 6, 3), 5, 5)],
    )
    before, _ = await _cards(client, aid)
    assert before["issued"] is None

    r = await _issue(client, aid, note="  for the June council  ")
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["month"] == MONTH
    assert created["route_count"] == len(before["cards"])
    assert created["grade_counts"] == {"A": 0, "B": 1, "C": 1, "D": 1, "F": 0, "not_graded": 4}
    assert (created["live_sourced_days"], created["note"]) == (2, "for the June council")

    issued, cards = await _cards(client, aid)
    assert issued["cards"] == before["cards"]
    assert issued["issued"] == {key: created[key] for key in issued["issued"]}
    hf = await _route_card(client, aid, "HF")
    assert hf["issued"] == issued["issued"]

    # The figures move: LF's trips not run are no longer reported, and May gains a day.
    await pool.execute("DELETE FROM agg_service_delivered_daily WHERE agency_id = $1", aid)
    await seed_route_dist_day(pool, aid, "LF", date(2026, 5, 1), _delays(*_DELAYS["LF"]))
    await _rebuilt(pool, aid)

    after, after_cards = await _cards(client, aid)
    assert after["cards"] == issued["cards"] and after_cards["LF"]["grade"] == "C"
    assert after["definition"] == issued["definition"]
    assert after["issued"] == issued["issued"]
    lf = await _route_card(client, aid, "LF")
    assert lf["card"] == cards["LF"]
    assert lf["definition"] == issued["definition"]
    # May was never issued, so it is computed from the aggregates as they are now.
    assert lf["history"][0]["not_graded"] == "no_data"
    assert lf["history"][1]["not_graded"] != "no_data"
    may, may_cards = await _cards(client, aid, "month=2026-05")
    assert may["issued"] is None and "LF" in may_cards
    assert may["definition"]["built_at"] is not None
    # A later month's card shows June among its earlier months as issued.
    july = await _route_card(client, aid, "LF", "2026-07")
    assert july["history"][1] == {
        "month": MONTH,
        "grade": cards["LF"]["grade"],
        "not_graded": cards["LF"]["not_graded"],
    }


async def test_a_month_is_issued_once_until_its_issue_is_withdrawn(card_client):
    client, aid, pool = card_client
    await _aggregates_through(pool, aid, date(2026, 7, 1))
    first = (await _issue(client, aid)).json()
    again = await _issue(client, aid)
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "already_issued"
    assert again.json()["detail"]["issued"]["issue_id"] == first["issue_id"]

    withdraw = f"{_issues(aid)}/{first['issue_id']}/withdraw"
    for body in ({}, {"reason": "   "}, {"reason": "r" * 2001}):
        assert (await client.post(withdraw, json=body, headers=ORIGIN)).status_code == 422
    assert (await client.post(withdraw, json={"reason": "r"})).status_code == 403
    assert (await _cards(client, aid))[0]["issued"]["issue_id"] == first["issue_id"]

    await pool.execute("DELETE FROM agg_service_delivered_daily WHERE agency_id = $1", aid)
    await _rebuilt(pool, aid)
    r = await client.post(withdraw, json={"reason": "  trips not run were dropped from the feed  "}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert r.json()["issue_id"] == first["issue_id"] and r.json()["month"] == MONTH
    computed, cards = await _cards(client, aid)
    assert computed["issued"] is None and cards["LF"]["not_graded"] == "not_judged"
    assert (await client.post(withdraw, json={"reason": "again"}, headers=ORIGIN)).status_code == 409
    for missing in (
        f"{_issues(aid)}/{first['issue_id'] + 100}/withdraw",
        f"{_issues(aid + 1)}/{first['issue_id']}/withdraw",
    ):
        r = await client.post(missing, json={"reason": "r"}, headers=ORIGIN)
        assert r.status_code == 404 and r.json()["detail"]["code"] == "issue_not_found"

    second = await _issue(client, aid)
    assert second.status_code == 201
    assert second.json()["issue_id"] != first["issue_id"]
    assert second.json()["grade_counts"]["C"] == 0
    rows = await pool.fetch(
        "SELECT issue_id, withdrawn_at IS NOT NULL AS withdrawn, withdrawn_reason, "
        "(SELECT count(*) FROM route_report_cards c WHERE c.issue_id = i.issue_id) AS cards "
        "FROM report_card_issues i ORDER BY issue_id"
    )
    assert [(r["issue_id"], r["withdrawn"], r["withdrawn_reason"]) for r in rows] == [
        (first["issue_id"], True, "trips not run were dropped from the feed"),
        (second.json()["issue_id"], False, None),
    ]
    assert rows[0]["cards"] == rows[1]["cards"] == first["route_count"]

    audit = await pool.fetch(
        "SELECT action, target_type, target_id, after, reason FROM admin_audit "
        "WHERE action LIKE 'report_card.%' ORDER BY id"
    )
    assert [(a["action"], a["target_id"]) for a in audit] == [
        ("report_card.issue", str(first["issue_id"])),
        ("report_card.withdraw", str(first["issue_id"])),
        ("report_card.issue", str(second.json()["issue_id"])),
    ]
    assert {a["target_type"] for a in audit} == {"report_card_issue"}
    issued_after = json.loads(audit[0]["after"])
    assert issued_after["route_count"] == first["route_count"]
    assert issued_after["grade_counts"] == first["grade_counts"]
    assert "cards" not in issued_after
    assert audit[1]["reason"] == "trips not run were dropped from the feed"


async def test_the_csv_says_whether_the_month_was_issued(card_client):
    client, aid, pool = card_client

    async def preamble():
        r = await client.get(f"/api/{aid}/report-cards?month={MONTH}&format=csv&lang=ja")
        assert r.status_code == 200
        return list(csv.reader(io.StringIO(r.text.lstrip("\ufeff"))))

    rows = await preamble()
    assert rows[1][0].startswith("評価基準")
    assert rows[2] == ["未発行: 現在の集計から計算した評価"]
    await _aggregates_through(pool, aid, date(2026, 7, 1))
    created = (await _issue(client, aid)).json()
    rows = await preamble()
    assert rows[2][0].startswith("発行日: 20")
    assert f"（算出方法 {created['method_version']}）" in rows[2][0]
    assert "ライブ" not in rows[2][0]


async def test_an_issue_that_no_longer_reads_as_a_card_is_refused_not_served(card_client):
    client, aid, pool = card_client
    await _aggregates_through(pool, aid, date(2026, 7, 1))
    created = (await _issue(client, aid)).json()
    await pool.execute("UPDATE route_report_cards SET card = '{\"route_code\": \"HF\"}' WHERE route_code = 'HF'")
    r = await client.get(f"/api/{aid}/report-cards?month={MONTH}")
    assert r.status_code == 422
    assert r.json()["detail"] == {"code": "issue_unreadable", "issue_id": created["issue_id"]}
    # A later month's card reads June among its earlier months from the same issue,
    # and refuses rather than show June's letter as missing.
    r = await client.get(f"/api/{aid}/routes/HF/report-card?month=2026-07")
    assert r.status_code == 422
    assert r.json()["detail"] == {"code": "issue_unreadable", "issue_id": created["issue_id"]}


def _council(aid, start="2026-05-15", end="2026-06-10"):
    return f"/api/{aid}/report-cards/council?from={start}&to={end}"


async def _council_read(client, aid, **period):
    r = await client.get(_council(aid, **period))
    assert r.status_code == 200, r.text
    return r.json()


async def test_only_an_admin_reads_the_council_reports_grades(card_client):
    from api.main import app

    _client, aid, pool = card_client
    async with pool.acquire() as conn:
        user = await seed_session(conn, role="user")
    for cookies in ({"sid": user.sid}, {}):
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test", cookies=cookies) as c:
            assert (await c.get(_council(aid))).status_code in (401, 403)


async def test_a_period_inside_the_open_month_has_no_council_grades(card_client):
    client, aid, _pool = card_client
    today = jst_today()
    body = await _council_read(client, aid, start=today.replace(day=1).isoformat(), end=today.isoformat())
    assert body == {
        "state": "no_closed_month",
        "month": None,
        "issued": None,
        "cards": [],
        "definition": None,
        "rules": None,
    }


async def test_with_no_month_issued_the_council_report_names_the_newest_it_reaches(card_client):
    client, aid, pool = card_client
    await _aggregates_through(pool, aid, date(2026, 7, 1))
    body = await _council_read(client, aid)
    assert body == {
        "state": "not_issued",
        "month": MONTH,
        "issued": None,
        "cards": [],
        "definition": None,
        "rules": None,
    }
    # Nothing is computed for it.
    assert await pool.fetchval("SELECT count(*) FROM report_card_issues") == 0


async def test_the_council_report_lists_the_newest_current_issue_as_stored(card_client):
    client, aid, pool = card_client
    await _aggregates_through(pool, aid, date(2026, 7, 1))
    may = (await _issue(client, aid, month="2026-05")).json()
    june = (await _issue(client, aid)).json()
    listed, _ = await _cards(client, aid)

    body = await _council_read(client, aid)
    assert (body["state"], body["month"]) == ("issued", MONTH)
    assert body["issued"] == listed["issued"] and body["issued"]["issue_id"] == june["issue_id"]
    assert body["cards"] == listed["cards"]
    assert (body["definition"], body["rules"]) == (listed["definition"], listed["rules"])

    # The stored cards are served even once the aggregates move.
    await pool.execute("DELETE FROM agg_service_delivered_daily WHERE agency_id = $1", aid)
    await _rebuilt(pool, aid)
    assert (await _council_read(client, aid))["cards"] == listed["cards"]

    r = await client.post(f"{_issues(aid)}/{june['issue_id']}/withdraw", json={"reason": "r"}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    body = await _council_read(client, aid)
    assert (body["state"], body["month"], body["issued"]["issue_id"]) == ("issued", "2026-05", may["issue_id"])


async def test_a_council_issue_that_no_longer_reads_as_a_card_is_refused(card_client):
    client, aid, pool = card_client
    await _aggregates_through(pool, aid, date(2026, 7, 1))
    created = (await _issue(client, aid)).json()
    await pool.execute("UPDATE route_report_cards SET card = '{\"route_code\": \"HF\"}' WHERE route_code = 'HF'")
    r = await client.get(_council(aid))
    assert r.status_code == 422
    assert r.json()["detail"] == {"code": "issue_unreadable", "issue_id": created["issue_id"]}


async def test_a_malformed_council_period_is_refused(card_client):
    client, aid, _pool = card_client
    assert (await client.get(_council(aid, start="2026-13-01"))).status_code == 422

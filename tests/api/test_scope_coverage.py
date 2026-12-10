"""How many of a period's days the agency's feed holds data on."""

from datetime import date, timedelta

import pytest

from api.range import jst_today
from pipeline.reports.feed_coverage import compute_scope_coverage, feed_days


async def _trend(aconn, agency_id, day, route_code="R1", service="平日"):
    await aconn.execute(
        "INSERT INTO agg_daily_trend (agency_id, date, route_code, service_type, avg_min, samples, sum_delay_sec) "
        "VALUES ($1, $2, $3, $4, 1.0, 10, 600)",
        agency_id,
        day,
        route_code,
        service,
    )


@pytest.fixture
async def feed(aconn, aagency_id):
    # Data on 9/1, 9/2 (two routes) and 9/5; nothing on 9/3 and 9/4.
    await _trend(aconn, aagency_id, date(2026, 9, 1))
    await _trend(aconn, aagency_id, date(2026, 9, 2))
    await _trend(aconn, aagency_id, date(2026, 9, 2), route_code="R2")
    await _trend(aconn, aagency_id, date(2026, 9, 5))
    return aconn, aagency_id


@pytest.mark.asyncio
async def test_feed_days_are_the_dates_the_agencys_feed_holds_data_on(feed, aconn):
    conn, agency_id = feed
    other = await conn.fetchval(
        "INSERT INTO agencies (agency_name, feed_url) "
        "VALUES ('other', 'https://example.invalid/rt') RETURNING agency_id"
    )
    await _trend(conn, other, date(2026, 9, 3))
    assert await feed_days(agency_id, date(2026, 9, 1), date(2026, 9, 4), conn) == {date(2026, 9, 1), date(2026, 9, 2)}


@pytest.mark.asyncio
async def test_a_periods_days_split_into_observed_missing_and_pending(feed):
    conn, agency_id = feed
    body = await compute_scope_coverage(
        agency_id, date(2026, 9, 1), date(2026, 9, 6), conn, closed_through=date(2026, 9, 5)
    )
    assert body == {
        "days": 6,
        "observed_days": 3,
        "first_observed": date(2026, 9, 1),
        "last_observed": date(2026, 9, 5),
        "missing": [date(2026, 9, 3), date(2026, 9, 4)],
        "pending": [date(2026, 9, 6)],
    }
    assert body["observed_days"] + len(body["missing"]) + len(body["pending"]) == body["days"]


@pytest.mark.asyncio
async def test_a_period_the_feed_holds_nothing_on_is_all_missing(aconn, aagency_id):
    body = await compute_scope_coverage(
        aagency_id, date(2026, 9, 1), date(2026, 9, 3), aconn, closed_through=date(2026, 9, 30)
    )
    assert body["observed_days"] == 0
    assert body["first_observed"] is None and body["last_observed"] is None
    assert body["missing"] == [date(2026, 9, 1), date(2026, 9, 2), date(2026, 9, 3)]
    assert body["pending"] == []


@pytest.mark.asyncio
async def test_the_endpoint_counts_calendar_days_whatever_the_other_conditions(client, feed):
    _, agency_id = feed
    resp = await client.get(
        f"/api/{agency_id}/scope/coverage?from=2026-09-01&to=2026-09-05&dow=weekend&routes=R9&service=平日"
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["days"] == 5
    assert body["observed_days"] == 3
    assert body["first_observed"] == "2026-09-01"
    assert body["last_observed"] == "2026-09-05"
    assert body["missing"] == ["2026-09-03", "2026-09-04"]
    assert body["pending"] == []
    assert body["ctx"]["from"] == "2026-09-01" and body["ctx"]["to"] == "2026-09-05"
    applied = body["scope_applied"]
    assert applied["from"] is True and applied["to"] is True
    assert applied["dow"] is False and applied["routes"] is False and applied["service"] is False


@pytest.mark.asyncio
async def test_the_endpoint_holds_today_as_pending_not_missing(client, aconn, aagency_id):
    today = jst_today()
    yesterday = today - timedelta(days=1)
    await _trend(aconn, aagency_id, yesterday)
    resp = await client.get(f"/api/{aagency_id}/scope/coverage?from={yesterday.isoformat()}&to={today.isoformat()}")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["days"] == 2
    assert body["observed_days"] == 1
    assert body["missing"] == []
    assert body["pending"] == [today.isoformat()]


@pytest.mark.asyncio
async def test_the_endpoint_404s_an_unknown_agency(client, aconn):
    resp = await client.get("/api/999999/scope/coverage?from=2026-09-01&to=2026-09-05")
    assert resp.status_code == 404

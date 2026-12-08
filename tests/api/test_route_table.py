"""The Routes screen's one table: each route's average delay, on-time rate,
early-departure rate and share of departures over five minutes late, sorted by
whichever the reader picks."""

import io
from datetime import date

import pytest

from api.middleware.ratelimit import limiter
from pipeline.reports.rankings import MIN_GROUP_SAMPLES
from tests.api.test_reports import (  # noqa: F401 -- reports_app/reports_client are fixtures
    _load_for_path,
    _seed_route_at,
    reports_app,
    reports_client,
)
from tests.fixtures.observed_route import seed_observed_route
from tests.fixtures.report_csv import read_report_csv

DAY = "2026-05-14"


@pytest.fixture(autouse=True)
def _reset_limiter():
    """Each test asks for the table many ways; the per-minute limit is not what it tests."""
    limiter.reset()


# Spread so that each sort orders the four routes differently (on time under legacy_60s):
#   code   avg   on-time  over 5 (share, count)  samples
#   A     4.00    40.0%      60.0%  15             25
#   B     7.33    20.0%      40.0%  10             25
#   C     6.67    80.0%      20.0%   5             25
#   D     2.92    50.0%      50.0%  25             50
_ROUTES = {
    "A": [0] * 10 + [400] * 15,
    "B": [0] * 5 + [200] * 10 + [900] * 10,
    "C": [0] * 20 + [2000] * 5,
    "D": [0] * 25 + [350] * 25,
}

_WORST_FIRST = {
    "avg": ["B", "C", "A", "D"],
    "on_time": ["B", "A", "D", "C"],
    "late5_share": ["A", "D", "B", "C"],
    "late5_count": ["D", "A", "B", "C"],
}


async def _seed_table(pool, agency_id):
    for code, delays in _ROUTES.items():
        await _seed_route_at(pool, agency_id, code, "平日", DAY, "08:00", delays)


def _url(agency_id, band, query=""):
    return f"/api/{agency_id}/reports/route_table?from={DAY}&to={DAY}&include_sparse=1{band}{query}"


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["agg", "live"])
async def test_each_figure_is_the_one_its_own_report_shows(reports_client, ch_client, ch_async_client, path):  # noqa: F811
    """The average is the delay ranking's, the on-time rate and its margin the
    on-time list's, and the count the over-5-minutes list's, route by route;
    the share is that count over the route's observations."""
    client, agency_id, pool = reports_client
    await _seed_table(pool, agency_id)
    band = await _load_for_path(path, agency_id, ch_client, ch_async_client)
    window = f"from={DAY}&to={DAY}{band}"

    table = (await client.get(_url(agency_id, band))).json()
    ranking = (await client.get(f"/api/{agency_id}/reports/ranking?{window}&include_sparse=1")).json()
    on_time = (await client.get(f"/api/{agency_id}/reports/on_time?{window}")).json()
    worst = (await client.get(f"/api/{agency_id}/reports/worst_5min?{window}")).json()
    by_code = {r[0]: r for r in table["rows"]}
    assert set(by_code) == set(_ROUTES)
    for code, delays in _ROUTES.items():
        # (route_code, avg_min, on_time_pct, late5_pct, late5_count, samples, early_pct,
        #  low_confidence, margin_pp)
        row = by_code[code]
        avg = next(r for r in ranking["rows"] if r[0] == code)
        rate = next(r for r in on_time["rows"] if r[0] == code)
        late = next(r for r in worst["rows"] if r[0] == code)
        assert row[1] == avg[2], code
        assert row[2] == rate[2], code
        assert row[4] == late[2], code
        assert row[5] == avg[5] == rate[4] == late[4] == len(delays), code
        assert row[7:] == rate[5:], code
        assert float(row[3]) == round(100 * sum(d > 300 for d in delays) / len(delays), 1), code
        assert float(row[6]) == 0.0, code


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["agg", "live"])
async def test_every_sort_ranks_the_same_routes_worst_first_and_best_on_request(
    reports_client,  # noqa: F811
    ch_client,
    ch_async_client,
    path,
):
    client, agency_id, pool = reports_client
    await _seed_table(pool, agency_id)
    band = await _load_for_path(path, agency_id, ch_client, ch_async_client)

    for sort, worst_first in _WORST_FIRST.items():
        worst = (await client.get(_url(agency_id, band, f"&sort={sort}&preset=legacy_60s"))).json()
        assert [r[0] for r in worst["rows"]] == worst_first, sort
        assert worst["rows_total"] == 4, sort
        # The response names the order its rows are in.
        assert (worst["sort"], worst["order"]) == (sort, "worst")
        best = (await client.get(_url(agency_id, band, f"&sort={sort}&order=best&limit=2&preset=legacy_60s"))).json()
        assert [r[0] for r in best["rows"]] == worst_first[::-1][:2], sort
        assert best["rows_total"] == 4, sort
        assert (best["sort"], best["order"]) == (sort, "best")

    # The average leads when no sort is named.
    default = (await client.get(_url(agency_id, band))).json()
    assert [r[0] for r in default["rows"]] == _WORST_FIRST["avg"]
    assert (default["sort"], default["order"]) == ("avg", "worst")
    other = (await client.get(f"/api/{agency_id}/reports/on_time?from={DAY}&to={DAY}{band}")).json()
    assert (other["sort"], other["order"]) == (None, None)


@pytest.mark.asyncio
async def test_ties_break_on_the_route_code_in_either_order(reports_client):  # noqa: F811
    from tests.fixtures.route_dist import seed_route_dist_day

    client, agency_id, pool = reports_client
    for code in ("T2", "T1", "T3"):
        await seed_route_dist_day(pool, agency_id, code, date.fromisoformat(DAY), [120] * 100)
    for order in ("", "&order=best"):
        body = (await client.get(_url(agency_id, "", f"&sort=on_time{order}"))).json()
        assert [r[0] for r in body["rows"]] == ["T1", "T2", "T3"], order


@pytest.mark.asyncio
async def test_a_thinly_observed_route_joins_only_on_request(reports_client):  # noqa: F811
    """One observation floor for every sort: a route seen a few dozen times
    would otherwise top the share it reads off them."""
    from pipeline.reports.rankings import RANKING_MIN_SAMPLES
    from tests.fixtures.route_dist import seed_route_dist_day

    client, agency_id, pool = reports_client
    day = date.fromisoformat(DAY)
    await seed_route_dist_day(pool, agency_id, "THIN", day, [900] * 30)
    await seed_route_dist_day(pool, agency_id, "SOLID", day, [60] * RANKING_MIN_SAMPLES)
    window = f"from={DAY}&to={DAY}"

    for sort in _WORST_FIRST:
        body = (await client.get(f"/api/{agency_id}/reports/route_table?{window}&sort={sort}")).json()
        assert [r[0] for r in body["rows"]] == ["SOLID"], sort
        assert body["reliable_min_samples"] == RANKING_MIN_SAMPLES
    sparse = (await client.get(f"/api/{agency_id}/reports/route_table?{window}&include_sparse=1")).json()
    assert [r[0] for r in sparse["rows"]] == ["THIN", "SOLID"]


@pytest.mark.asyncio
async def test_left_out_codes_are_counted_over_every_ranked_route(reports_client):  # noqa: F811
    """The table says how many routes it leaves out whatever its sort or
    length, so the count and the routes listed always add up to every route
    it ranks."""
    client, agency_id, pool = reports_client
    await pool.execute(
        "INSERT INTO static_routes (agency_id, route_id) VALUES ($1, 'C1'), ($1, 'C2'), ($1, 'ZERO')",
        agency_id,
    )
    await seed_observed_route(pool, agency_id, "ZERO", "2026-09-24", "2026-10-23", delay=0)
    await seed_observed_route(pool, agency_id, "BOTH", "2026-09-24", "2026-09-30", delay=0)
    await seed_observed_route(pool, agency_id, "C1", "2026-09-24", "2026-10-23", delay=100)
    await seed_observed_route(pool, agency_id, "OLD", "2026-09-24", "2026-09-30", delay=200)
    await seed_observed_route(pool, agency_id, "C2", "2026-09-24", "2026-10-23", delay=300)
    window = "from=2026-09-24&to=2026-10-23"

    async def table(query):
        resp = await client.get(f"/api/{agency_id}/reports/route_table?{window}{query}")
        assert resp.status_code == 200, (query, resp.text)
        return resp.json()

    for sort in _WORST_FIRST:
        for order in ("", "&order=best"):
            for extra in ("&limit=1", "", "&limit=1&include_retired=1&include_zero_delay=1"):
                query = f"&sort={sort}{order}{extra}"
                body = await table(query)
                assert body["retired_rows"] == 2, query
                assert body["zero_delay_rows"] == 1, query
        current = await table(f"&sort={sort}")
        assert sorted(r[0] for r in current["rows"]) == ["C1", "C2"], sort
        assert current["rows_total"] == 2, sort

    totals = {"&include_retired=1": 4, "&include_zero_delay=1": 3, "&include_retired=1&include_zero_delay=1": 5}
    for toggles, total in totals.items():
        assert (await table(f"&limit=1{toggles}"))["rows_total"] == total, toggles


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["agg", "live"])
async def test_the_scopes_tolerance_moves_the_on_time_rate_and_never_the_five_minute_share(
    reports_client,  # noqa: F811
    ch_client,
    ch_async_client,
    path,
):
    client, agency_id, pool = reports_client
    await _seed_route_at(pool, agency_id, "TOL", "平日", DAY, "08:00", [90] * 20 + [400] * 5)
    band = await _load_for_path(path, agency_id, ch_client, ch_async_client)

    default = (await client.get(_url(agency_id, band))).json()
    narrower = (await client.get(_url(agency_id, band, "&late=60"))).json()
    assert float(default["rows"][0][2]) == 80.0
    assert float(narrower["rows"][0][2]) == 0.0
    for body in (default, narrower):
        assert float(body["rows"][0][3]) == 20.0
        assert body["rows"][0][4] == 5
    assert default["definition"]["late_tolerance_sec"] == 300
    assert narrower["definition"]["late_tolerance_sec"] == 60
    assert narrower["scope_applied"]["late"] is True


@pytest.mark.asyncio
async def test_the_table_takes_a_sort_no_other_report_does(reports_client):  # noqa: F811
    client, agency_id, _ = reports_client
    assert (await client.get(f"/api/{agency_id}/reports/ranking?sort=avg")).status_code == 400
    assert (await client.get(f"/api/{agency_id}/reports/route_table?sort=sideways")).status_code == 422
    assert (await client.get(f"/api/{agency_id}/reports/route_table?order=best")).status_code == 200


@pytest.mark.asyncio
async def test_the_csv_holds_every_figure_and_marks_a_wide_margin(reports_client):  # noqa: F811
    from tests.fixtures.route_dist import seed_route_dist_day

    client, agency_id, pool = reports_client
    await seed_route_dist_day(pool, agency_id, "W1", date.fromisoformat(DAY), [0] * 60 + [400] * 40)
    resp = await client.get(_url(agency_id, "", "&format=csv"))
    assert resp.status_code == 200
    assert resp.headers["content-disposition"] == f'attachment; filename="route_table_{DAY}_{DAY}.csv"'
    exported = read_report_csv(resp.text)
    assert exported.header == [
        "系統コード",
        "平均遅延(分)",
        "定時率(%)",
        "5分超の割合(%)",
        "5分超回数",
        "観測数",
        "早発率(%)",
        "誤差大",
        "誤差(±ポイント)",
        "過去90日(2026-02-13〜2026-05-13)の定時率(%)",
        "過去90日の定時率を示さない理由",
    ]
    # A 60% rate over 100 observations has a 95% interval wider than ±5 points;
    # the 90 days before the day hold no observation of the route.
    assert exported.rows[0] == ["W1", "2.67", "60.0", "40.0", "40", "100", "0.0", "誤差大", "9.5", "", "観測なし"]
    assert "早発率=60秒を超える早発の割合" in exported.preamble[0]


@pytest.mark.asyncio
async def test_the_summary_names_the_sort_in_the_requested_language(reports_client):  # noqa: F811
    from tests.fixtures.route_dist import seed_route_dist_day

    client, agency_id, pool = reports_client
    await seed_route_dist_day(pool, agency_id, "S1", date.fromisoformat(DAY), [0] * 75 + [400] * 25)
    ja = (await client.get(_url(agency_id, "", "&sort=late5_share"))).json()
    en = (await client.get(_url(agency_id, "", "&sort=late5_share"), headers={"Accept-Language": "en"})).json()
    assert ja["text"] == (
        "【系統一覧：5分超の割合が高い順】\n"
        "1位: 系統S1 平均1.7分、定時率75.0%、1分を超える早発0.0%、5分超25.0%（25件）、観測100件"
    )
    assert en["text"] == (
        "[Routes, highest share over 5 min first]\n"
        "#1 route S1 mean 1.7 min, on-time 75.0%, more than 1 min early 0.0%, over 5 min 25.0% (25), 100 observations"
    )


# 25 departures: ten more than a minute early, five exactly a minute early.
_EARLY = [-120] * 5 + [-61] * 5 + [-60] * 5 + [0] * 10


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["agg", "live"])
async def test_the_early_departure_rate_counts_departures_more_than_the_early_tolerance_early(
    reports_client,  # noqa: F811
    ch_client,
    ch_async_client,
    path,
):
    """The rate counts the departures more than the early tolerance early, a
    minute by default and with early departures counted as on time alike; a
    wider early tolerance moves it to that limit. A departure exactly at the
    limit is not early."""
    client, agency_id, pool = reports_client
    await _seed_route_at(pool, agency_id, "E", "平日", DAY, "08:00", _EARLY)
    band = await _load_for_path(path, agency_id, ch_client, ch_async_client)

    default = (await client.get(_url(agency_id, band))).json()
    legacy = (await client.get(_url(agency_id, band, "&preset=legacy_60s"))).json()
    limited = (await client.get(_url(agency_id, band, "&early=120"))).json()
    assert float(default["rows"][0][6]) == float(legacy["rows"][0][6]) == 40.0
    assert float(limited["rows"][0][6]) == 0.0
    assert default["definition"]["early_departure_sec"] == legacy["definition"]["early_departure_sec"] == 60
    assert limited["definition"]["early_departure_sec"] == 120
    # The on-time rate keeps its own rule beside it: the ten more than a
    # minute early are not on time by default, and are under legacy_60s.
    assert float(default["rows"][0][2]) == 60.0
    assert float(legacy["rows"][0][2]) == 100.0


# Whole-minute readings on the window's edges: exactly a minute early and
# exactly five minutes late are on time; two minutes early and 301 s late are not.
_EDGES = [-120] * 5 + [-60] * 5 + [0] * 5 + [300] * 5 + [301] * 5


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["agg", "live"])
@pytest.mark.parametrize(
    ("query", "preset", "on_time"),
    [
        ("", "standard_m1_p5", 60.0),
        ("&preset=standard_m1_p5", "standard_m1_p5", 60.0),
        ("&early=60&late=300", "standard_m1_p5", 60.0),
        ("&early=any&late=300", "custom", 80.0),
    ],
)
async def test_readings_on_the_windows_edges_count_exactly_on_both_paths(
    reports_client,  # noqa: F811
    ch_client,
    ch_async_client,
    path,
    query,
    preset,
    on_time,
):
    """The industry window, and the five-minute tolerance with early
    departures on time, count a departure exactly a minute early or exactly
    five minutes late the same way whether the aggregates or a live scan
    answer."""
    client, agency_id, pool = reports_client
    await _seed_route_at(pool, agency_id, "S", "平日", DAY, "08:00", _EDGES)
    band = await _load_for_path(path, agency_id, ch_client, ch_async_client)

    body = (await client.get(_url(agency_id, band, query))).json()
    row = body["rows"][0]
    assert float(row[2]) == on_time
    assert float(row[6]) == 20.0
    definition = body["definition"]
    assert definition["preset"] == preset
    assert definition["late_tolerance_sec"] == 300
    assert definition["early_departure_sec"] == 60


@pytest.mark.asyncio
async def test_the_workbook_holds_the_tables_figures_and_its_basis(reports_client):  # noqa: F811
    from openpyxl import load_workbook

    from tests.fixtures.route_dist import seed_route_dist_day

    client, agency_id, pool = reports_client
    await seed_route_dist_day(pool, agency_id, "W1", date.fromisoformat(DAY), [0] * 60 + [400] * 40)
    resp = await client.get(_url(agency_id, "", "&format=xlsx"))
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-disposition"] == f'attachment; filename="route_table_{DAY}_{DAY}.xlsx"'
    wb = load_workbook(io.BytesIO(resp.content))
    assert wb.sheetnames == ["系統", "definitions"]
    rows = [tuple(c.value for c in row) for row in wb["系統"].iter_rows()]
    head = next(i for i, r in enumerate(rows) if r[0] == "系統コード")
    row = dict(zip(rows[head], rows[head + 1], strict=False))
    assert row["定時率(%)"] == 60.0 and row["観測数"] == 100 and row["誤差大"] == "誤差大"
    # No observation in the reference window: the figure is empty and the reason is words.
    assert row["参照期間の定時率(%)"] is None and row["参照期間の値を示さない理由"] == "観測なし"
    header = {r[0]: r[1] for r in rows[:head] if r[0] is not None}
    # include_sparse lists every route the ranking's own floor keeps.
    assert header["一覧に載せる系統"] == f"観測{MIN_GROUP_SAMPLES}回以上の系統"
    assert "算出方法" in header


@pytest.mark.asyncio
async def test_a_preset_lays_out_the_workbook_and_an_unknown_one_is_a_422(reports_client):  # noqa: F811
    from openpyxl import load_workbook

    from tests.fixtures.route_dist import seed_route_dist_day

    client, agency_id, pool = reports_client
    await seed_route_dist_day(pool, agency_id, "W1", date.fromisoformat(DAY), [0] * 60 + [400] * 40)
    resp = await client.get(_url(agency_id, "", "&format=xlsx&layout=keikaku_hyoka"))
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-disposition"].endswith('_keikaku_hyoka.xlsx"')
    rows = [tuple(c.value for c in row) for row in load_workbook(io.BytesIO(resp.content)).worksheets[0].iter_rows()]
    head = next(i for i, r in enumerate(rows) if r[0] == "系統")
    assert rows[head][:2] == ("系統", "定時率（実績、％）") and rows[head + 1][:2] == ("W1", 60.0)
    for key in ("no_such_layout", "kotsu_kuhaku_monitoring"):
        refused = await client.get(_url(agency_id, "", f"&format=xlsx&layout={key}"))
        assert refused.status_code == 422 and refused.json()["detail"] == f"no routes layout named {key!r}"
    # A layout where none applies is a 400 before its key is looked up.
    for key in ("keikaku_hyoka", "no_such_layout"):
        for query in (f"&format=csv&layout={key}", f"&layout={key}"):
            assert (await client.get(_url(agency_id, "", query))).status_code == 400, query
        ranking = await client.get(f"/api/{agency_id}/reports/ranking?from={DAY}&to={DAY}&layout={key}")
        assert ranking.status_code == 400

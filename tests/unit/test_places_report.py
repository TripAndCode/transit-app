"""A place's figures without a database: the combined plan, the days a plan
can be read on, and the gate standing between an operator's counts and its
figures."""

from datetime import date
from decimal import Decimal

import pytest

from pipeline.reports.places import (
    DayPlan,
    ObservedDay,
    combined_hours,
    figures_shown,
    observed_figures,
    planned_by_day,
)
from pipeline.stop_supply import hour_cells


def test_planned_departures_add_up_across_operators_with_the_average_interval():
    hours = combined_hours({1: {6: 4, 7: 4}, 2: {7: 2, 8: 0}})
    assert hours == [
        {"hour": 6, "departures": 4, "interval_min": Decimal("15.0"), "longest_gap_min": None},
        {"hour": 7, "departures": 6, "interval_min": Decimal("10.0"), "longest_gap_min": None},
    ]
    assert combined_hours({1: {7: 7}})[0]["interval_min"] == Decimal("8.6")


def test_the_longest_wait_is_read_from_the_operators_merged_departure_times():
    # 07:00, 07:02 and 07:50 from one operator, 07:05 from the other: four
    # departures fifteen minutes apart on average, but a 45-minute wait after 07:05.
    merged = hour_cells([7 * 3600 + 60 * m for m in (0, 2, 50, 5)] + [8 * 3600])
    hours = combined_hours({1: {7: 3, 8: 1}, 2: {7: 1}}, merged)
    assert [(h["hour"], h["interval_min"], h["longest_gap_min"]) for h in hours] == [
        (7, Decimal("15.0"), Decimal("45.0")),
        (8, Decimal("60.0"), None),
    ]


@pytest.mark.parametrize(
    ("reason", "shown"),
    [
        (None, True),
        ("predicted_basis", True),
        ("no_data", False),
        ("coverage_unknown", False),
        ("coverage_low", False),
        ("ci_wide", False),
        ("clamp_high", False),
    ],
)
def test_only_a_check_on_ranking_lets_a_figure_through(reason, shown):
    assert figures_shown(reason) is shown


SEGMENTS = [(date(2026, 1, 1), date(2026, 2, 15), "v1", "c1"), (date(2026, 2, 16), date(2026, 12, 31), "v2", "c2")]


def test_each_day_reads_its_own_versions_typical_day_of_its_day_type():
    plans = {
        ("v1", "c1", "weekday"): DayPlan(date(2026, 1, 5), 60),
        ("v2", "c2", "weekday"): DayPlan(date(2026, 2, 16), 40),
        ("v1", "c1", "saturday"): DayPlan(None, 0),
        ("v2", "c2", "sunday_holiday"): DayPlan(date(2026, 2, 22), 5),
    }
    days = [date(2026, 2, 13), date(2026, 2, 14), date(2026, 2, 16), date(2026, 2, 23), date(2027, 1, 1)]
    # 2/14 is a Saturday v1 cannot tell: unknown, not zero. 2/23 is a holiday, read as
    # Sunday; 2027 has no version in force.
    assert planned_by_day(days, SEGMENTS, plans) == {
        date(2026, 2, 13): 60,
        date(2026, 2, 14): None,
        date(2026, 2, 16): 40,
        date(2026, 2, 23): 5,
    }
    assert planned_by_day([], SEGMENTS, plans) == {}


def _days(n: int, per_day: int, on_time: int) -> dict[date, ObservedDay]:
    return {date(2026, 3, 1 + i): ObservedDay(per_day, 30 * per_day, on_time, per_day - on_time, 0) for i in range(n)}


def test_an_operator_passing_every_check_on_its_data_shows_its_figures():
    observed = _days(20, 60, 48)
    planned = dict.fromkeys(observed, 60)
    figures = observed_figures(
        ingest_strategy="static_join", observed=observed, planned=planned, through=date(2026, 3, 20), clamp_pct=0.0
    )
    assert figures["shown"] and figures["reason"] == "predicted_basis"
    assert (figures["on_time_pct"], figures["avg_delay_min"], figures["coverage_pct"]) == (80.0, Decimal("0.5"), 100.0)


@pytest.mark.parametrize(
    ("observed", "planned_per_day", "strategy", "clamp", "reason"),
    [
        (_days(20, 60, 48), 60, "aomori_regex", 0.0, "coverage_unknown"),
        (_days(20, 30, 24), 60, "static_join", 0.0, "coverage_low"),
        (_days(2, 60, 48), 60, "static_join", 0.0, "ci_wide"),
        (_days(20, 60, 48), 60, "static_join", 9.0, "clamp_high"),
        ({}, 60, "static_join", None, "no_data"),
    ],
)
def test_a_failed_check_withholds_every_figure(observed, planned_per_day, strategy, clamp, reason):
    planned = {date(2026, 3, 1 + i): planned_per_day for i in range(max(len(observed), 1))}
    figures = observed_figures(
        ingest_strategy=strategy, observed=observed, planned=planned, through=date(2026, 3, 31), clamp_pct=clamp
    )
    assert (figures["shown"], figures["reason"]) == (False, reason)
    withheld = ("on_time", "on_time_pct", "ci_low", "ci_high", "avg_delay_min")
    assert [figures[k] for k in withheld] == [None] * len(withheld)
    # The interval's width stands, so a ci_wide reason can quote it.
    assert (figures["ci_half_width"] is not None) == (reason in ("ci_wide", "coverage_low", "clamp_high"))


def test_a_plan_no_day_can_be_read_is_unknown_never_zero():
    observed = _days(20, 60, 48)
    planned: dict[date, int | None] = dict.fromkeys(observed)
    figures = observed_figures(
        ingest_strategy="static_join", observed=observed, planned=planned, through=date(2026, 3, 20), clamp_pct=0.0
    )
    assert (figures["reason"], figures["delivered_missing"]) == ("coverage_unknown", "unreadable")
    assert (figures["coverage_planned_trips"], figures["planned_trips"]) == (None, None)


def test_a_plan_read_only_after_the_newest_observed_day_is_no_plan_for_the_days_observed():
    observed = _days(10, 60, 48)
    planned = {date(2026, 3, 20 + i): 60 for i in range(5)}
    figures = observed_figures(
        ingest_strategy="static_join", observed=observed, planned=planned, through=date(2026, 3, 10), clamp_pct=0.0
    )
    assert figures["reason"] == "coverage_unknown"
    assert (figures["coverage_planned_trips"], figures["planned_trips"], figures["delivered_missing"]) == (0, 300, None)


def test_days_past_the_newest_observed_one_count_toward_no_coverage():
    observed = _days(10, 60, 48)
    planned = {date(2026, 3, 1 + i): 60 for i in range(20)}
    through = date(2026, 3, 10)
    figures = observed_figures(
        ingest_strategy="static_join", observed=observed, planned=planned, through=through, clamp_pct=0.0
    )
    assert figures["coverage_planned_trips"] == 600 and figures["coverage_pct"] == 100.0
    assert figures["planned_trips"] == 1200

import json
from datetime import UTC, date, datetime
from pathlib import Path

from api.routers.report_cards import _issue_line
from pipeline.reports.definition import DefinitionMeta
from pipeline.reports.report_card import latest_closed_month
from pipeline.reports.report_card_issue import (
    CouncilMonth,
    GradingRules,
    IssuedOut,
    RouteCardOut,
    council_month,
    count_live_sourced,
    grade_counts,
)


def test_a_day_counts_as_live_sourced_when_live_rows_are_at_least_half():
    days = [
        (date(2026, 6, 1), 10, 0),
        (date(2026, 6, 2), 0, 10),
        (date(2026, 6, 3), 5, 5),
        (date(2026, 6, 4), 6, 5),
        (date(2026, 6, 5), 0, 0),
        (date(2026, 6, 6), None, None),
    ]
    assert count_live_sourced(days, None) == 2


def test_a_day_on_or_before_the_retention_floor_is_not_counted():
    days = [(date(2026, 6, 1), 0, 4), (date(2026, 6, 2), 0, 4), (date(2026, 6, 3), 0, 4)]
    assert count_live_sourced(days, date(2026, 6, 2)) == 1
    assert count_live_sourced(days, date(2026, 6, 30)) == 0


def _card(grade, not_graded=None) -> RouteCardOut:
    return RouteCardOut(
        route_code="R",
        month="2026-06",
        frequency="low",
        grade=grade,
        not_graded=not_graded,
        observations=0,
        floor=30,
        trips_observed=None,
        planned_trips=None,
        coverage_pct=None,
        on_time_ci_low=None,
        on_time_ci_high=None,
        missing=[],
        subscores=[],
        raise_to=[],
    )


def test_grade_counts_name_every_letter_and_the_cards_without_one():
    cards = [_card("B"), _card("B"), _card("F"), _card(None, "no_data")]
    assert grade_counts(cards) == {"A": 0, "B": 2, "C": 0, "D": 0, "F": 1, "not_graded": 1}


def test_the_csv_line_dates_an_issue_in_japan_time_and_counts_its_live_days():
    issued = IssuedOut(
        issue_id=1,
        issued_at=datetime(2026, 7, 1, 16, 0, tzinfo=UTC),
        method_version="v9",
        live_sourced_days=3,
        note=None,
    )
    assert _issue_line(issued) == "発行日: 2026-07-02（算出方法 v9）。発行時点で観測の大半がライブの経路だった日 3日間"
    assert _issue_line(issued.model_copy(update={"live_sourced_days": 0})) == "発行日: 2026-07-02（算出方法 v9）"
    assert _issue_line(None) == "未発行: 現在の集計から計算した評価"


def test_an_issue_stored_under_todays_models_still_reads():
    """An issued month is served from its stored cards, stamp and rules, so a
    model change that stops them validating turns every issued month into a
    refusal. A field added to one of these models needs a default; one
    removed, or a value dropped from a literal, needs the stored issues
    migrated in the same change."""
    stored = json.loads((Path(__file__).parents[1] / "fixtures" / "report_card_issue_stored.json").read_text())
    cards = [RouteCardOut.model_validate_json(json.dumps(card)) for card in stored["cards"]]
    definition = DefinitionMeta.model_validate_json(json.dumps(stored["definition"]))
    rules = GradingRules.model_validate_json(json.dumps(stored["rules"]))
    assert [card.grade for card in cards] == ["B", None]
    assert definition.source_mix is not None and definition.source_mix[0].live_days == 3
    assert rules.on_time_pct_edges == stored["rules"]["on_time_pct_edges"]


# The last closed day is 7 December, so the newest closed month is November.
LAST_CLOSED = date(2026, 12, 7)
LATEST = latest_closed_month(LAST_CLOSED)
OCT, NOV, DEC = date(2026, 10, 1), date(2026, 11, 1), date(2026, 12, 1)


def test_the_default_period_lists_the_closed_month_it_overlaps():
    """Thirty days to the last closed day hold no whole month, yet reach
    November, which is shown once issued."""
    period = (date(2026, 11, 8), LAST_CLOSED)
    assert council_month(*period, LATEST, {NOV}) == CouncilMonth("issued", NOV)
    assert council_month(*period, LATEST, set()) == CouncilMonth("not_issued", NOV)


def test_the_newest_issued_month_the_period_reaches_is_shown():
    period = (date(2026, 9, 20), date(2026, 11, 1))
    assert council_month(*period, LATEST, {date(2026, 9, 1), OCT, NOV}) == CouncilMonth("issued", NOV)
    assert council_month(*period, LATEST, {date(2026, 9, 1), OCT}) == CouncilMonth("issued", OCT)


def test_with_none_issued_the_newest_closed_month_awaits_its_issue():
    period = (date(2026, 9, 20), date(2026, 11, 15))
    assert council_month(*period, LATEST, set()) == CouncilMonth("not_issued", NOV)


def test_an_issued_month_outside_the_period_or_still_open_is_not_shown():
    period = (date(2026, 11, 8), LAST_CLOSED)
    assert council_month(*period, LATEST, {OCT, DEC}) == CouncilMonth("not_issued", NOV)


def test_a_period_inside_the_open_month_reaches_no_closed_month():
    assert council_month(DEC, LAST_CLOSED, LATEST, {NOV}) == CouncilMonth("no_closed_month", None)


def test_a_period_ending_on_a_months_last_day_reaches_that_month_once_it_closes():
    end = date(2026, 11, 30)
    assert council_month(date(2026, 11, 1), end, latest_closed_month(end), {NOV}) == CouncilMonth("issued", NOV)
    before = date(2026, 11, 29)
    assert council_month(date(2026, 11, 1), before, latest_closed_month(before), {NOV}) == CouncilMonth(
        "no_closed_month", None
    )

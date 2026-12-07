from datetime import date

from pipeline.reports.report_card_issue import RouteCardOut, count_live_sourced, grade_counts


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

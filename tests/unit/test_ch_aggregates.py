"""Pure helpers of pipeline.ch_aggregates."""

from datetime import date, datetime, timedelta, timezone

import pytest

from pipeline import ch_aggregates, static_archive
from pipeline.service_day import filed_capture_span


def test_months_of_names_each_month_once_in_order():
    days = [date(2027, 1, 3), date(2026, 12, 31), date(2026, 12, 1), date(2027, 1, 1)]
    assert ch_aggregates.months_of(days) == [202612, 202701]


@pytest.mark.parametrize(
    ("month", "bounds"),
    [
        (202609, (date(2026, 9, 1), date(2026, 10, 1))),
        (202612, (date(2026, 12, 1), date(2027, 1, 1))),
        (202802, (date(2028, 2, 1), date(2028, 3, 1))),
    ],
)
def test_month_bounds_run_from_the_first_to_the_next_months_first(month, bounds):
    assert ch_aggregates.month_bounds(month) == bounds


def test_month_where_selects_the_rows_filed_under_the_month():
    """Service day 2026-09-01 starts at 04:00 JST, which is 19:00 UTC the day
    before; a reading filed under it can be captured up to the filing reach
    either side of its span, from 00:00 JST that day to 08:00 JST on 1 October."""
    sql, params = ch_aggregates.month_where(202609)
    assert "u.captured_at >= {month_start:DateTime64}" in sql
    assert "u.captured_at < {month_end:DateTime64}" in sql
    assert f"{static_archive.FILED_DATE_SQL} BETWEEN {{month_first:Date}} AND {{month_last:Date}}" in sql
    assert params == {
        "month_start": datetime(2026, 8, 31, 15, 0, tzinfo=timezone.utc),
        "month_end": datetime(2026, 9, 30, 23, 0, tzinfo=timezone.utc),
        "month_first": date(2026, 9, 1),
        "month_last": date(2026, 9, 30),
    }


def test_days_where_ranges_once_per_run_of_consecutive_days():
    days = [date(2026, 9, 3), date(2026, 9, 1), date(2026, 9, 2), date(2026, 9, 7)]
    sql, params = ch_aggregates.days_where(days)
    assert params["filed_days"] == [date(2026, 9, 1), date(2026, 9, 2), date(2026, 9, 3), date(2026, 9, 7)]
    assert (params["day_start_0"], params["day_end_0"]) == (
        datetime(2026, 8, 31, 15, 0, tzinfo=timezone.utc),
        datetime(2026, 9, 3, 23, 0, tzinfo=timezone.utc),
    )
    assert (params["day_start_1"], params["day_end_1"]) == (
        datetime(2026, 9, 6, 15, 0, tzinfo=timezone.utc),
        datetime(2026, 9, 7, 23, 0, tzinfo=timezone.utc),
    )
    assert "day_start_2" not in params
    assert f"has({{filed_days:Array(Date)}}, {static_archive.FILED_DATE_SQL})" in sql


def test_days_where_tests_one_run_of_consecutive_days_against_its_ends():
    days = [date(2026, 9, 1) + timedelta(days=i) for i in range(400)]
    sql, params = ch_aggregates.days_where(days)
    assert f"{static_archive.FILED_DATE_SQL} BETWEEN {{run_first:Date}} AND {{run_last:Date}}" in sql
    assert "has(" not in sql
    assert (params["run_first"], params["run_last"]) == (days[0], days[-1])
    assert (params["day_start_0"], params["day_end_0"]) == filed_capture_span(days[0], days[-1])
    assert "day_start_1" not in params


def test_work_tables_are_named_per_agency_and_only_for_registered_tables():
    assert ch_aggregates.work_table("agg_hour_daily", 8) == "agg_hour_daily__work_a8"
    with pytest.raises(ValueError, match="Not a ClickHouse aggregate"):
        ch_aggregates.work_table("agg_nope", 8)


def test_agg_stop_hour_dailys_early_edge_is_the_default_windows():
    from pipeline.reports.rankings import DEFAULT_EARLY_TOLERANCE_SEC, early_departure_sec

    assert ch_aggregates.DEFAULT_WINDOW_EARLY_SEC == early_departure_sec(DEFAULT_EARLY_TOLERANCE_SEC)

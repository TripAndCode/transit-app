"""The daily-headway rows analyze stores, from the per-stop event times ClickHouse returns."""

from datetime import date
from statistics import median

from pipeline.headways import (
    FrequencyInputs,
    ScheduledHeadways,
    count_long_gaps,
    daily_headway_rows,
    dominant_contents,
    pool_daily_gaps,
)

D1 = date(2026, 4, 1)
D2 = date(2026, 4, 2)


def test_gaps_pool_per_route_and_day_across_stops():
    rows = [
        ("R1", "s1", D1, [600, 1200, 1800]),
        ("R1", "s2", D1, [660, 1260]),
        ("R1", "s1", D2, [600, 900]),
        ("R2", "s1", D1, [600, 1500]),
    ]
    assert pool_daily_gaps(rows) == {
        ("R1", D1): [600, 600, 600],
        ("R1", D2): [300],
        ("R2", D1): [900],
    }


def test_zero_and_negative_gaps_are_dropped():
    rows = [("R1", "s1", D1, [600, 600, 1200])]
    assert pool_daily_gaps(rows) == {("R1", D1): [600]}


def test_each_row_carries_the_moments_and_the_long_gap_count():
    pooled = {("R1", D1): [600.0, 600.0, 1800.0]}
    gaps = pooled[("R1", D1)]
    schedule = ScheduledHeadways(600.0, None, None, FrequencyInputs(600, 600, 4))
    assert daily_headway_rows(7, pooled, {("R1", D1): schedule}) == [
        (
            7,
            "R1",
            D1,
            median(gaps),
            3,
            sum(gaps),
            sum(g * g for g in gaps),
            count_long_gaps(gaps, 600),
            600.0,
            True,
            None,
            None,
            0,
            3,
        ),
    ]


def test_a_route_its_schedule_gives_no_median_counts_no_long_gaps():
    pooled = {("R9", D1): [600.0, 1200.0]}
    (row,) = daily_headway_rows(7, pooled, {("R9", D1): ScheduledHeadways(None, None, None)})
    assert row[7] == 0


def test_a_day_not_judged_has_no_long_gap_count():
    pooled = {("R9", D1): [600.0, 1200.0]}
    (row,) = daily_headway_rows(7, pooled, {("R9", D1): None})
    assert row[7] is None
    assert daily_headway_rows(7, pooled, {}) == [row]


def test_a_group_with_no_gaps_is_left_out():
    assert daily_headway_rows(7, {("R1", D1): []}, {("R1", D1): ScheduledHeadways(600.0, None, None)}) == []


def test_the_dominant_content_is_the_one_most_events_carry_across_stops():
    rows = [
        ("R1", "s1", D1, [600, 1200], (["a"], [2])),
        ("R1", "s2", D1, [660], (["b"], [1])),
        ("R2", "s1", D1, [600], (["b"], [1])),
    ]
    assert dominant_contents(rows, lambda stem: stem) == {("R1", D1): "a", ("R2", D1): "b"}


def test_a_tie_goes_to_the_lowest_content():
    rows = [("R1", "s1", D1, [600], (["b"], [1])), ("R1", "s2", D1, [660], (["a"], [1]))]
    assert dominant_contents(rows, lambda stem: stem) == {("R1", D1): "a"}


def test_each_events_name_is_mapped_to_its_content_before_counting():
    rows = [("R1", "s1", D1, [600, 1200, 1800], (["", "old", "x"], [1, 1, 1]))]
    loaded = {"old": "c_old"}
    assert dominant_contents(rows, lambda stem: loaded.get(stem, "c_loaded")) == {("R1", D1): "c_loaded"}


def test_the_pooled_gaps_ignore_the_names_column():
    assert pool_daily_gaps([("R1", "s1", D1, [600, 1200], (["a"], [2]))]) == {("R1", D1): [600]}


def test_a_name_counts_as_many_events_as_carry_it():
    rows = [("R1", "s1", D1, [600, 1200, 1800], (["a", "b"], [1, 2]))]
    assert dominant_contents(rows, lambda stem: stem) == {("R1", D1): "b"}


def test_a_daily_row_carries_its_own_timetables_high_frequency_test_and_scheduled_sums():
    pooled = {
        ("R1", 1): [600.0, 600.0],
        ("R1", 2): [600.0, 1500.0],
        ("R2", 1): [900.0, 900.0],
        ("R3", 1): [600.0, 600.0],
    }
    schedule = {
        ("R1", 1): ScheduledHeadways(720.0, 1440.0, 1036800.0, FrequencyInputs(1440, 1440, 3)),
        ("R1", 2): None,
        ("R2", 1): ScheduledHeadways(None, None, None),
        # A median gap of 12 minutes, yet frequent gaps cover too little of the
        # day and no stop sees five departures an hour: a morning burst.
        ("R3", 1): ScheduledHeadways(720.0, 1440.0, 1036800.0, FrequencyInputs(1440, 43_800, 0)),
    }
    rows = daily_headway_rows(9, pooled, schedule)

    assert rows == [
        (9, "R1", 1, 600.0, 2, 1200.0, 720000.0, 0, 720.0, True, 1440.0, 1036800.0, 0, 2),
        # Not judged: its timetable keeps no scheduled headways, so neither are
        # its long gaps nor bunching.
        (9, "R1", 2, 1050.0, 2, 2100.0, 2610000.0, None, None, None, None, None, None, None),
        # Judged, and not high-frequency: its timetable gives the route no gap,
        # so there is no headway to judge bunching against.
        (9, "R2", 1, 900.0, 2, 1800.0, 1620000.0, 0, None, False, None, None, None, None),
        (9, "R3", 1, 600.0, 2, 1200.0, 720000.0, 0, 720.0, False, 1440.0, 1036800.0, 0, 2),
    ]


def test_bunching_is_judged_against_the_days_own_schedule():
    pooled = {("R1", 1): [60.0, 179.0, 180.0, 600.0], ("R1", 2): [60.0, 600.0]}
    schedule = {("R1", 1): ScheduledHeadways(720.0, None, None), ("R1", 2): None}
    rows = daily_headway_rows(9, pooled, schedule)

    # A quarter of 720 s is 180 s: 60 and 179 are bunched, 180 is not.
    assert [row[-2:] for row in rows] == [(2, 4), (None, None)]

"""The 平日-vs-土日祝 compare's per-route rows and its overall answer, from
each route's raw sums."""

from decimal import Decimal

import pytest

from pipeline.reports.rankings import CompareSides, _day_mask, _printed_tenths, compare_rows, summarize_compare

# R1: 15 weekday departures 120 s late over days 0 and 1, 15 weekend ones 360 s
# late on day 0. R2: 20 each side, 60 s late, weekday days 1 and 2.
R1 = CompareSides(wd_sum_sec=1800, wd_n=15, wd_days=0b011, we_sum_sec=5400, we_n=15, we_days=0b1)
R2 = CompareSides(wd_sum_sec=1200, wd_n=20, wd_days=0b110, we_sum_sec=1200, we_n=20, we_days=0b1)
SIDES = {"R2": R2, "R1": R1}


def test_rows_carry_each_sides_mean_gap_and_count_largest_gap_first():
    assert compare_rows(SIDES, None) == [
        ("R1", Decimal("2.00"), Decimal("6.00"), Decimal("4.00"), Decimal("4.00"), 15, 15),
        ("R2", Decimal("1.00"), Decimal("1.00"), Decimal("0.00"), Decimal("0.00"), 20, 20),
    ]


def test_rows_stop_at_the_limit():
    assert [r[0] for r in compare_rows(SIDES, 1)] == ["R1"]


def test_rows_tied_on_the_gap_follow_route_code():
    tied = {"B": R2, "A": R2}
    assert [r[0] for r in compare_rows(tied, None)] == ["A", "B"]


def test_a_mean_on_an_exact_half_rounds_away_from_zero_as_postgres_does():
    # 603 s over 10 departures is 1.005 min.
    half = CompareSides(603, 10, 1, -603, 10, 1)
    [row] = compare_rows({"H": half}, None)
    assert row[1:5] == (Decimal("1.01"), Decimal("-1.01"), Decimal("2.01"), Decimal("-2.01"))


def test_the_summary_averages_every_listed_route_with_its_observations_as_weight():
    assert summarize_compare(SIDES, {"R1", "R2"}) == {
        "weekday_avg_min": 1.43,
        "weekend_avg_min": 3.14,
        "weekday_samples": 35,
        "weekend_samples": 35,
        "weekday_days": 3,
        "weekend_days": 1,
        "routes": 2,
        "weekday_later": 0,
        "weekend_later": 1,
        "even": 1,
    }


def test_the_summary_reads_only_the_routes_it_is_given():
    summary = summarize_compare(SIDES, {"R2"})
    assert summary is not None
    assert (summary["routes"], summary["weekday_avg_min"], summary["weekday_days"], summary["even"]) == (1, 1.0, 2, 1)


# Both routes run 0.2 min later on weekdays. BUSY is seen far more on weekdays,
# so pooling every departure would print weekday 4.64 against weekend 3.80, a
# 0.8 gap no route has; weighting each route by its observations on both sides
# together, the same on each side, keeps the gap to the routes' own 0.2:
# weekday (1300 x 5.0 + 200 x 1.0) / 1500 = 4.4667, weekend
# (1300 x 4.8 + 200 x 0.8) / 1500 = 4.2667.
BUSY = CompareSides(wd_sum_sec=300_000, wd_n=1000, wd_days=1, we_sum_sec=86_400, we_n=300, we_days=1)
QUIET = CompareSides(wd_sum_sec=6000, wd_n=100, wd_days=1, we_sum_sec=4800, we_n=100, we_days=1)


def test_a_route_seen_more_on_one_side_does_not_widen_the_overall_gap():
    summary = summarize_compare({"BUSY": BUSY, "QUIET": QUIET}, {"BUSY", "QUIET"})
    assert summary is not None
    assert (summary["weekday_avg_min"], summary["weekend_avg_min"]) == (4.47, 4.27)
    assert (summary["weekday_samples"], summary["weekend_samples"]) == (1100, 400)


def test_a_route_seen_more_on_one_side_does_not_flip_the_overall_gap():
    # Pooled, weekday 3.00 against weekend 4.44 would read weekend later while
    # both routes run later on weekdays. Weighted: weekday
    # (200 x 1.0 + 1100 x 5.0) / 1300 = 4.3846, weekend
    # (200 x 0.8 + 1100 x 4.8) / 1300 = 4.1846.
    late_weekend_mix = CompareSides(wd_sum_sec=30_000, wd_n=100, wd_days=1, we_sum_sec=288_000, we_n=1000, we_days=1)
    summary = summarize_compare({"A": QUIET, "B": late_weekend_mix}, {"A", "B"})
    assert summary is not None
    assert (summary["weekday_avg_min"], summary["weekend_avg_min"]) == (4.38, 4.18)
    assert (summary["weekday_later"], summary["weekend_later"]) == (2, 0)


@pytest.mark.parametrize("routes", [set(), {"GONE"}])
def test_no_compared_route_has_no_summary(routes):
    assert summarize_compare(SIDES, routes) is None


@pytest.mark.parametrize(
    ("value", "tenths"),
    [("1.15", 12), ("1.05", 11), ("1.14", 11), ("2.25", 23), ("-2.25", -23), ("0.05", 1), ("-0.04", 0)],
)
def test_a_figure_prints_to_the_tenth_as_the_screen_rounds_it(value, tenths):
    assert _printed_tenths(Decimal(value)) == tenths


def test_a_route_whose_sides_print_the_same_tenth_counts_as_even():
    # 1.12 and 1.08 min both print 1.1 on screen.
    close = CompareSides(672, 10, 1, 648, 10, 1)
    summary = summarize_compare({"C": close}, {"C"})
    assert summary is not None
    assert (summary["weekday_later"], summary["weekend_later"], summary["even"]) == (0, 0, 1)


def test_a_day_mask_sets_the_bit_of_each_observed_date():
    from datetime import date

    window = {d: i for i, d in enumerate([date(2026, 5, 18), date(2026, 5, 19), date(2026, 5, 20)])}
    assert _day_mask([date(2026, 5, 20), date(2026, 5, 18)], window) == 0b101
    assert _day_mask(None, window) == 0

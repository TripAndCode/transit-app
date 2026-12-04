"""Which stop pairs make a corridor stretch, and how one operator's weeks on
it read (pipeline.reports.corridor_segments)."""

from __future__ import annotations

from pipeline.reports.corridor_segments import StretchPair, stretch_figures, stretch_pairs
from pipeline.reports.slow_zones import MIN_WEEK_SAMPLES, WINDOW_WEEKS, SegmentWeek, slow_streak


def _week(run_p50_sec: float, *, samples: int = MIN_WEEK_SAMPLES, scheduled: float = 120.0) -> SegmentWeek:
    return SegmentWeek(samples=samples, days=1, run_p50_sec=run_p50_sec, run_p85_sec=None, scheduled_run_sec=scheduled)


def test_a_forward_pair_runs_from_the_lower_place_and_a_reverse_one_back():
    stops = {"H1": 1, "K1": 2, "S1": 0}

    assert stretch_pairs(stops, [1]) == [StretchPair("H1", "K1", 1, "forward"), StretchPair("K1", "H1", 1, "reverse")]


def test_every_stop_of_the_operator_at_each_place_pairs_with_every_one_at_the_next():
    stops = {"H1": 1, "H2": 1, "K1": 2, "S1": 0}

    pairs = stretch_pairs(stops, [0, 1])

    assert {(p.from_stop_id, p.to_stop_id) for p in pairs if p.direction == "forward"} == {
        ("S1", "H1"),
        ("S1", "H2"),
        ("H1", "K1"),
        ("H2", "K1"),
    }
    assert all(p.low == 0 for p in pairs if "S1" in (p.from_stop_id, p.to_stop_id))


def test_a_stretch_not_named_has_no_pair_even_with_stops_at_both_ends():
    assert stretch_pairs({"S1": 0, "H1": 1, "K1": 2}, [1]) == [
        StretchPair("H1", "K1", 1, "forward"),
        StretchPair("K1", "H1", 1, "reverse"),
    ]


def test_the_newest_week_gives_the_figures():
    series: list[SegmentWeek | None] = [None] * (WINDOW_WEEKS - 1) + [_week(200.0)]

    figures = stretch_figures(series, planned=True)

    assert figures["status"] == "read"
    assert (figures["run_p50_sec"], figures["scheduled_run_sec"], figures["excess_sec"]) == (200.0, 120.0, 80.0)
    assert figures["samples"] == MIN_WEEK_SAMPLES


def test_a_week_below_the_floor_shows_its_runs_and_no_figure():
    series: list[SegmentWeek | None] = [None] * (WINDOW_WEEKS - 1) + [_week(200.0, samples=MIN_WEEK_SAMPLES - 1)]

    figures = stretch_figures(series, planned=True)

    assert figures["status"] == "too_few_runs"
    assert figures["samples"] == MIN_WEEK_SAMPLES - 1
    assert figures["run_p50_sec"] is None and figures["scheduled_run_sec"] is None and figures["excess_sec"] is None


def test_no_run_in_the_newest_week_is_not_zero():
    series: list[SegmentWeek | None] = [_week(200.0)] + [None] * (WINDOW_WEEKS - 1)

    figures = stretch_figures(series, planned=False)

    assert (figures["status"], figures["samples"], figures["run_p50_sec"]) == ("no_runs_newest_week", None, None)


def test_no_pair_is_claimed_only_on_a_timetable_read_without_one():
    unobserved: list[SegmentWeek | None] = [None] * WINDOW_WEEKS

    assert stretch_figures(unobserved, planned=False)["status"] == "no_direct_pair"
    assert stretch_figures(unobserved, planned=True)["status"] == "no_observed_runs"
    assert stretch_figures(unobserved, planned=None)["status"] == "no_observed_runs"
    assert stretch_figures(unobserved, planned=None)["samples"] is None


def test_the_streak_is_slow_zones_own():
    """Slow, not slow, slow, slow: a streak of two, where a count of slow weeks would say three."""
    series: list[SegmentWeek | None] = [None] * (WINDOW_WEEKS - 4) + [
        _week(200.0),
        _week(120.0),
        _week(200.0),
        _week(200.0),
    ]

    assert stretch_figures(series, planned=True)["slow_weeks"] == slow_streak(series) == 2

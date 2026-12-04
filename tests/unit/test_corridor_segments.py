"""Which stop pairs make a corridor stretch, and how one operator's weeks on
it read (pipeline.reports.corridor_segments)."""

from __future__ import annotations

import asyncio
from datetime import date

from pipeline.reports import corridor_segments
from pipeline.reports.corridor_segments import (
    StretchPair,
    VersionCalls,
    direct_pair_planned,
    stretch_figures,
    stretch_pairs,
)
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


_FORWARD = [StretchPair("H1", "K1", 1, "forward")]
_ENDS = (["H1"], ["K1"])


def _version(called: set[str], pairs: set[tuple[str, str]]) -> VersionCalls:
    return VersionCalls(frozenset(called), frozenset(pairs))


def test_a_direct_call_in_any_version_plans_the_pair():
    versions = [_version({"H1", "K1"}, set()), _version({"H1", "K1"}, {("H1", "K1")})]

    assert direct_pair_planned(versions, _FORWARD, _ENDS) is True


def test_versions_calling_at_both_places_without_the_pair_plan_none():
    versions = [_version({"H1", "K1"}, {("K1", "H1")})]

    assert direct_pair_planned(versions, _FORWARD, _ENDS) is False


def test_a_version_calling_at_neither_stop_of_a_place_leaves_it_unknown():
    """Its stops at 紙屋町 were renumbered: whether it runs the pair cannot be told."""
    versions = [_version({"H1", "K1"}, set()), _version({"H1", "K7"}, {("H1", "K7")})]

    assert direct_pair_planned(versions, _FORWARD, _ENDS) is None
    assert direct_pair_planned([], _FORWARD, _ENDS) is None
    assert direct_pair_planned(None, _FORWARD, _ENDS) is None


def _in_force(segments):
    async def found(ch, agency_id):
        return segments

    return found


def test_a_failed_timetable_read_is_cached_briefly(monkeypatch):
    marks: list[bool] = []
    monkeypatch.setattr(corridor_segments, "cache_briefly", lambda: marks.append(True))
    monkeypatch.setattr(corridor_segments, "in_force", _in_force([(date(2026, 1, 1), date(2026, 12, 31), "v1", "c1")]))

    class Down:
        async def query(self, *args, **kwargs):
            raise ConnectionError("down")

    assert asyncio.run(corridor_segments._planned_calls(Down(), 1, ["H1", "K1"], [date(2026, 4, 7)])) is None
    assert marks == [True]


def test_no_timetable_in_force_is_unknown_and_cached_as_usual(monkeypatch):
    marks: list[bool] = []
    monkeypatch.setattr(corridor_segments, "cache_briefly", lambda: marks.append(True))
    monkeypatch.setattr(corridor_segments, "in_force", _in_force([]))

    assert asyncio.run(corridor_segments._planned_calls(object(), 1, ["H1", "K1"], [date(2026, 4, 7)])) is None
    assert marks == []

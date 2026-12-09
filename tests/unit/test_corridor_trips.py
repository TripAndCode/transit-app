"""The corridor's per-trip figure: which calls a serving trip is judged at,
one trip-day's share, and the operator's mean of them through the gate."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from fractions import Fraction

from pipeline.reports.comparability import trip_interval
from pipeline.reports.corridor_trips import TripDay, _mean_pct, serving_calls, trip_day, trip_figures

DAY = date(2026, 2, 2)
NEXT = date(2026, 2, 3)


def test_every_call_of_a_trip_through_neighbouring_places_serves_the_corridor():
    calls = [(0, 1, "a"), (1, 2, "b"), (2, 3, "c")]
    assert serving_calls(calls) == {(1, "a"), (2, "b"), (3, "c")}


def test_a_trip_at_two_places_that_are_not_neighbours_serves_nothing():
    assert serving_calls([(0, 1, "a"), (2, 2, "c")]) == frozenset()


def test_a_trip_crossing_the_corridor_at_one_place_serves_nothing():
    assert serving_calls([(3, 7, "d")]) == frozenset()


def test_a_call_before_the_trip_joins_the_corridor_does_not_count():
    calls = [(0, 1, "a"), (2, 2, "c"), (3, 3, "d"), (4, 4, "e")]
    assert serving_calls(calls) == {(2, "c"), (3, "d"), (4, "e")}


def test_a_trip_turning_back_counts_the_place_it_turns_at_once():
    calls = [(0, 1, "a"), (1, 2, "b"), (2, 3, "c"), (1, 4, "b"), (0, 5, "a")]
    assert serving_calls(calls) == {(1, "a"), (2, "b"), (3, "c"), (4, "b"), (5, "a")}


def test_calls_in_a_row_at_one_places_stops_are_one_visit_and_both_count():
    calls = [(0, 1, "a1"), (0, 2, "a2"), (1, 3, "b")]
    assert serving_calls(calls) == {(1, "a1"), (2, "a2"), (3, "b")}


def test_a_larger_k_asks_for_more_neighbours_in_a_row():
    calls = [(0, 1, "a"), (1, 2, "b")]
    assert serving_calls(calls, k=3) == frozenset()
    assert serving_calls([*calls, (2, 3, "c")], k=3) == {(1, "a"), (2, "b"), (3, "c")}


def test_a_departure_is_on_time_from_a_minute_early_to_five_minutes_late():
    serving = frozenset({(1, "a"), (2, "b"), (3, "c"), (4, "d")})
    departures = [(1, "a", -61), (2, "b", -60), (3, "c", 300), (4, "d", 301)]
    assert trip_day(DAY, departures, serving) == TripDay(DAY, 4, 2)


def test_only_departures_at_a_serving_call_by_its_sequence_and_stop_count():
    serving = frozenset({(1, "a"), (2, "b")})
    # Filed against another version's calls: stop b at sequence 3, and
    # sequence 2 at another stop.
    departures = [(1, "a", 0), (2, "x", 0), (3, "b", 900)]
    assert trip_day(DAY, departures, serving) == TripDay(DAY, 1, 1)


def test_a_trip_none_of_whose_serving_calls_was_observed_is_no_trip_day():
    assert trip_day(DAY, [(9, "z", 0)], frozenset({(1, "a")})) is None


def test_the_percentage_rounds_half_up_from_the_exact_mean():
    # 1/2 over 8 trip-days is exactly 6.25%; a float rounds it to 6.2.
    assert _mean_pct(Fraction(1, 2), 8) == Decimal("6.3")
    assert _mean_pct(Fraction(2, 3), 1) == Decimal("66.7")
    assert _mean_pct(Fraction(0), 5) == Decimal("0.0")


def _figures(trip_days, planned, through=DAY, clamp_pct=None):
    return trip_figures(
        ingest_strategy="static_join", trip_days=trip_days, planned=planned, through=through, clamp_pct=clamp_pct
    )


def test_each_trip_day_counts_once_however_many_places_it_calls_at():
    # Pooled, 10000 of 12000 departures were on time (83.3%); by trip, half
    # the trips ran on time all along and half never did.
    trip_days = [TripDay(DAY, 5, 5)] * 2000 + [TripDay(DAY, 1, 0)] * 2000
    found = _figures(trip_days, {DAY: 4000})
    assert found["shown"] is True
    assert found["on_time_pct"] == Decimal("50.0")
    assert found["samples"] == 4000
    assert found["calls"] == 12000
    assert found["days"] == 1


def test_the_interval_counts_trip_days_and_their_exact_share():
    trip_days = [TripDay(DAY, 2, 2)] * 900 + [TripDay(DAY, 2, 1)] * 300
    found = _figures(trip_days, {DAY: 1200})
    assert found["on_time_pct"] == Decimal("87.5")
    assert (found["ci_low"], found["ci_high"]) == trip_interval(1050, 1200, 1200)
    assert (found["ci_low"], found["ci_high"]) != trip_interval(2100, 2400, 2400)
    assert found["coverage_pct"] == 100.0


def test_coverage_counts_through_the_corridors_newest_observed_day():
    trip_days = [TripDay(DAY, 1, 1)] * 600 + [TripDay(NEXT, 1, 1)] * 300
    found = _figures(trip_days, {DAY: 600, NEXT: 600}, through=DAY)
    assert (found["observed_trips"], found["coverage_planned_trips"]) == (600, 600)
    assert found["planned_trips"] == 1200
    assert found["samples"] == 900
    assert found["days"] == 2


def test_an_unreadable_plan_is_unknown_and_withholds_the_figure():
    found = _figures([TripDay(DAY, 1, 1)] * 1200, {DAY: None})
    assert found["delivered_missing"] == "unreadable"
    assert (found["coverage_planned_trips"], found["planned_trips"]) == (None, None)
    assert found["shown"] is False
    assert found["reason"] == "coverage_unknown"
    assert found["on_time_pct"] is None


def test_too_few_trip_days_withhold_the_figure_but_say_how_many():
    found = _figures([TripDay(DAY, 1, 1)] * 10, {DAY: 10})
    assert found["reason"] == "ci_wide"
    assert found["on_time_pct"] is None
    assert (found["ci_low"], found["ci_high"]) == (None, None)
    assert found["samples"] == 10

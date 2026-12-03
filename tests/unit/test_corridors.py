"""A corridor's plan without a database: which trips run along it, when each
is counted, the points a rebuild of the places leaves behind, and the
operators' plans put together."""

from decimal import Decimal

from pipeline.reports.corridors import (
    MIN_CONSECUTIVE_PLACES,
    Call,
    PlanByOperator,
    TripCalls,
    corridor_hours,
    operator_plan,
    pair_plans,
    points,
    trip_on_corridor,
)


def _calls(*pairs: tuple[int, int | None]) -> list[Call]:
    return [Call(ordinal, sec) for ordinal, sec in pairs]


def test_k_is_two_so_a_trip_must_run_between_two_neighbouring_places():
    assert MIN_CONSECUTIVE_PLACES == 2


def test_a_trip_calling_at_one_corridor_place_does_not_serve_it():
    assert trip_on_corridor(_calls((2, 3600))) is None


def test_a_trip_calling_at_two_places_that_are_not_neighbours_does_not_serve_it():
    assert trip_on_corridor(_calls((0, 3600), (2, 3900))) is None


def test_a_trip_between_two_neighbours_serves_from_its_departure_at_the_first():
    trip = trip_on_corridor(_calls((0, 7 * 3600 + 60), (1, 7 * 3600 + 400)))
    assert trip is not None
    assert trip.start_sec == 7 * 3600 + 60
    assert trip.ordinals == frozenset({0, 1})
    assert [(t.low, t.direction, t.depart_sec, t.run_sec) for t in trip.traversals] == [
        (0, "forward", 7 * 3600 + 60, 340)
    ]


def test_a_trip_against_the_corridors_order_runs_in_reverse():
    trip = trip_on_corridor(_calls((3, 100), (2, 200), (1, 300)))
    assert trip is not None
    assert [(t.low, t.direction) for t in trip.traversals] == [(2, "reverse"), (1, "reverse")]


def test_two_stops_of_one_place_in_a_row_are_one_call_left_from_the_second():
    # 紙屋町 > 紙屋町 > 八丁堀: the bus leaves the place from its second stop.
    trip = trip_on_corridor(_calls((4, 1000), (4, 1100), (3, 1400)))
    assert trip is not None
    assert trip.start_sec == 1100
    assert [(t.depart_sec, t.run_sec) for t in trip.traversals] == [(1100, 300)]


def test_a_skipped_place_breaks_the_run_so_only_the_neighbours_count():
    # 広島駅 > 八丁堀 > 紙屋町 against 広島駅, 稲荷町, 銀山町, 八丁堀, 紙屋町.
    trip = trip_on_corridor(_calls((0, 100), (3, 900), (4, 1200)))
    assert trip is not None
    assert trip.start_sec == 900
    assert trip.ordinals == frozenset({3, 4})
    assert [t.low for t in trip.traversals] == [3]


def test_a_loop_counts_once_but_every_pass_between_two_places_is_a_departure_there():
    trip = trip_on_corridor(_calls((0, 0), (1, 10), (2, 20), (1, 30), (0, 40), (1, 50)))
    assert trip is not None
    assert trip.start_sec == 0
    assert [(t.low, t.direction, t.depart_sec) for t in trip.traversals] == [
        (0, "forward", 0),
        (1, "forward", 10),
        (1, "reverse", 20),
        (0, "reverse", 30),
        (0, "forward", 40),
    ]


def test_an_untimed_first_call_counts_the_trip_from_its_first_timed_departure():
    trip = trip_on_corridor(_calls((0, None), (1, 500), (2, 900)))
    assert trip is not None
    assert trip.start_sec == 500
    assert [(t.depart_sec, t.run_sec) for t in trip.traversals] == [(None, None), (500, 400)]


def test_a_larger_k_asks_for_more_neighbours_in_a_row():
    assert trip_on_corridor(_calls((0, 0), (1, 60)), k=3) is None
    assert trip_on_corridor(_calls((0, 0), (1, 60), (2, 120)), k=3) is not None


def test_points_number_the_places_and_leave_a_gap_where_one_cannot_be_found():
    found = points(["A", None, "B", "C"])
    assert [(p.state, p.ordinal) for p in found] == [("ok", 0), ("unresolved", None), ("ok", 2), ("ok", 3)]


def test_two_neighbouring_points_merged_into_one_place_read_as_one():
    found = points(["A", "B", "B", "C"])
    assert [(p.state, p.ordinal) for p in found] == [("ok", 0), ("ok", 1), ("merged", 1), ("ok", 2)]


def test_a_place_met_again_further_on_is_a_gap_not_a_second_ordinal():
    found = points(["A", "B", "A"])
    assert [(p.state, p.ordinal) for p in found] == [("ok", 0), ("ok", 1), ("repeated", None)]


def test_an_operators_plan_counts_each_serving_trip_once_in_its_starting_hour():
    plan = operator_plan(
        [
            TripCalls("R1", _calls((0, 7 * 3600), (1, 7 * 3600 + 300))),
            TripCalls("R1", _calls((1, 7 * 3600 + 1800), (0, 7 * 3600 + 2100))),
            TripCalls("R2", _calls((0, 8 * 3600), (1, 8 * 3600 + 240), (2, 8 * 3600 + 600))),
            # Crosses the corridor at one place only.
            TripCalls("X9", _calls((1, 9 * 3600))),
        ]
    )
    assert plan.trips == 3
    assert plan.hours == {7: 2, 8: 1}
    assert plan.routes == ["R1", "R2"]
    assert plan.ordinals == frozenset({0, 1, 2})
    assert plan.pairs[(0, "forward")].departures == [7 * 3600, 8 * 3600]
    assert plan.pairs[(0, "reverse")].departures == [7 * 3600 + 1800]


def test_the_corridors_hours_add_every_readable_operators_trips():
    one = operator_plan([TripCalls("A", _calls((0, 7 * 3600), (1, 7 * 3600 + 60)))])
    two = operator_plan([TripCalls("B", _calls((1, 7 * 3600 + 30), (2, 7 * 3600 + 90)))])
    assert corridor_hours({1: one, 2: two}) == [{"hour": 7, "trips": 2}]


def test_a_pairs_interval_is_every_operators_departures_in_one_direction_merged():
    a = operator_plan(
        [TripCalls("A", _calls((0, 7 * 3600 + m * 60), (1, 7 * 3600 + m * 60 + 300))) for m in (0, 20, 40)]
    )
    b = operator_plan(
        [TripCalls("B", _calls((0, 7 * 3600 + m * 60), (1, 7 * 3600 + m * 60 + 420))) for m in (1, 30)]
        + [TripCalls("B", _calls((1, 7 * 3600), (0, 7 * 3600 + 300)))]
    )
    plans: PlanByOperator = {1: a, 2: b}
    [pair] = pair_plans(plans, [0])
    forward = pair["directions"]["forward"]
    assert forward["departures"] == 5
    # 07:00, 07:01, 07:20, 07:30, 07:40: five an hour, twelve minutes apart on
    # average, but nineteen minutes the longest anyone waits.
    assert forward["hours"] == [
        {"hour": 7, "departures": 5, "interval_min": Decimal("12.0"), "longest_gap_min": Decimal("19.0")}
    ]
    assert forward["run_min_median"] == Decimal("5.0")
    assert [(o["agency_id"], o["departures"], o["run_min_median"]) for o in forward["operators"]] == [
        (1, 3, Decimal("5.0")),
        (2, 2, Decimal("7.0")),
    ]
    assert pair["directions"]["reverse"]["departures"] == 1


def test_with_no_readable_operator_a_pairs_departures_are_unknown_not_zero():
    [pair] = pair_plans({}, [0])
    assert pair["directions"]["forward"]["departures"] is None
    assert pair["directions"]["forward"]["hours"] == []
    read_none = operator_plan([TripCalls("X", _calls((0, 100)))])
    [pair] = pair_plans({1: read_none}, [0])
    assert pair["directions"]["forward"]["departures"] == 0


def test_an_untimed_second_stop_of_a_place_keeps_the_departure_from_the_first():
    trip = trip_on_corridor([Call(4, 1000), Call(4, None), Call(3, 7300)])
    assert trip is not None
    assert trip.start_sec == 1000
    assert [(t.depart_sec, t.run_sec) for t in trip.traversals] == [(1000, 6300)]


def test_the_running_time_ends_at_the_arrival_not_the_departure_after_a_dwell():
    # Leaves 八丁堀 at 1000, reaches 紙屋町 at 1240 and waits there till 1300.
    trip = trip_on_corridor([Call(3, 1000), Call(4, 1300, arrive_sec=1240)])
    assert trip is not None
    assert [t.run_sec for t in trip.traversals] == [240]


def test_a_clock_written_at_face_value_across_the_cutover_gives_no_running_time():
    # Leaves at 03:58 (a night's 27:58 on the service day) and arrives at 04:03.
    trip = trip_on_corridor([Call(0, 3 * 3600 + 58 * 60 + 86400), Call(1, 4 * 3600 + 3 * 60)])
    assert trip is not None
    assert [t.run_sec for t in trip.traversals] == [None]

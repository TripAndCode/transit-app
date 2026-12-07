"""The high-frequency test (pipeline.headways.is_high_frequency) and what it
reads of a route's scheduled departures (frequency_inputs): frequent gaps of
12 minutes or less covering half the gap time or more, and a median over the
stops of three or more consecutive hours with five departures or more each.
Departures are seconds on the service-day axis."""

from pipeline.headways import (
    HIGH_FREQUENCY_HEADWAY_SEC,
    FrequencyInputs,
    frequency_inputs,
    is_high_frequency,
    longest_frequent_run,
    with_frequency_class,
)


def _at(hour: int, minute: int = 0, second: int = 0) -> int:
    return hour * 3600 + minute * 60 + second


def _frequent(first_hour: int, hours: int) -> list[int]:
    """Every 12 minutes, :00 to :48, for *hours* hours from *first_hour*: five departures an hour."""
    return [_at(hour, minute) for hour in range(first_hour, first_hour + hours) for minute in range(0, 60, 12)]


def test_the_frequent_gap_is_twelve_minutes():
    assert HIGH_FREQUENCY_HEADWAY_SEC == 720


def test_three_hours_at_five_an_hour_is_high_frequency_at_both_edges():
    """07:00 to 09:48 every 12 minutes: fourteen gaps of 720 s, all frequent,
    and hours 7, 8 and 9 with five departures each, a run of exactly 3."""
    inputs = frequency_inputs([_frequent(7, 3)])
    assert inputs == FrequencyInputs(14 * 720, 14 * 720, 3)
    assert is_high_frequency(inputs) is True


def test_two_hours_at_five_an_hour_is_not():
    inputs = frequency_inputs([_frequent(7, 2)])
    assert inputs == FrequencyInputs(9 * 720, 9 * 720, 2)
    assert is_high_frequency(inputs) is False


def test_frequent_gaps_covering_exactly_half_the_gap_time_pass():
    """Then one more departure 10,080 s after 09:48, at 12:36: the frequent
    gaps cover 10,080 of 20,160 s, exactly half. A second later, less."""
    at_half = frequency_inputs([[*_frequent(7, 3), _at(12, 36)]])
    assert at_half == FrequencyInputs(10_080, 20_160, 3)
    assert at_half.coverage == 0.5
    assert is_high_frequency(at_half) is True

    under_half = frequency_inputs([[*_frequent(7, 3), _at(12, 36, 1)]])
    assert under_half == FrequencyInputs(10_080, 20_161, 3)
    assert is_high_frequency(under_half) is False


def test_the_thresholds_are_inclusive():
    assert is_high_frequency(FrequencyInputs(1, 2, 3)) is True
    assert is_high_frequency(FrequencyInputs(1, 2, 2.5)) is False
    assert is_high_frequency(FrequencyInputs(999, 2000, 3)) is False


def test_an_even_count_of_stops_takes_the_mean_of_the_middle_two_runs():
    """Runs of 2 and 4 hours have a median of 3; runs of 2 and 3, of 2.5."""
    assert frequency_inputs([_frequent(7, 2), _frequent(7, 4)]).median_run_hours == 3
    assert is_high_frequency(frequency_inputs([_frequent(7, 2), _frequent(7, 4)])) is True
    assert frequency_inputs([_frequent(7, 2), _frequent(7, 3)]).median_run_hours == 2.5
    assert is_high_frequency(frequency_inputs([_frequent(7, 2), _frequent(7, 3)])) is False


def test_two_trips_leaving_at_the_same_second_are_one_departure():
    """Each departure twice: the same gaps, none of them zero, and the same
    five an hour. Five departures at three distinct seconds are three."""
    assert frequency_inputs([_frequent(7, 3) * 2]) == frequency_inputs([_frequent(7, 3)])
    assert longest_frequent_run([_at(7), _at(7), _at(7, 12), _at(7, 12), _at(7, 24)]) == 0


def test_hours_after_midnight_continue_the_service_day():
    """23:00 to 25:48 every 12 minutes is a run of hours 23, 24 and 25; with
    no departure in hour 24, the hours either side are two runs of one."""
    assert longest_frequent_run(_frequent(23, 3)) == 3
    assert is_high_frequency(frequency_inputs([_frequent(23, 3)])) is True
    assert longest_frequent_run([*_frequent(23, 1), *_frequent(25, 1)]) == 1


def test_a_run_needs_every_hour_frequent():
    """Hours 7 and 8 frequent, 9 with four departures, 10 to 12 frequent: the longest run is 3."""
    departures = [*_frequent(7, 2), *_frequent(9, 1)[:4], *_frequent(10, 3)]
    assert longest_frequent_run(departures) == 3
    assert longest_frequent_run([*_frequent(7, 2), *_frequent(9, 1)[:4], *_frequent(10, 2)]) == 2


def test_every_stop_counts_toward_the_median_one_with_a_single_departure_too():
    """Two stops with runs of 3 and one with a single departure (no gap,
    run 0): the median is 3. A fourth single-departure stop makes it 1.5."""
    three = frequency_inputs([_frequent(7, 3), _frequent(7, 3), [_at(8)]])
    assert three == FrequencyInputs(28 * 720, 28 * 720, 3)
    assert is_high_frequency(three) is True
    four = frequency_inputs([_frequent(7, 3), _frequent(7, 3), [_at(8)], [_at(9)]])
    assert four.median_run_hours == 1.5
    assert is_high_frequency(four) is False


def test_a_morning_burst_is_not_high_frequency_though_its_median_gap_is_twelve_minutes():
    """Six trips 05:30 to 06:30 and one at 17:40: five gaps of 720 s and one
    of 40,200 s, a median gap of 720 s. The frequent gaps cover 3,600 of
    43,800 s, and hours 5 and 6 have three departures each, so no run."""
    burst = [_at(5, 30), _at(5, 42), _at(5, 54), _at(6, 6), _at(6, 18), _at(6, 30), _at(17, 40)]
    inputs = frequency_inputs([burst, [second + 120 for second in burst]])
    assert inputs == FrequencyInputs(2 * 3600, 2 * 43_800, 0)
    assert is_high_frequency(inputs) is False


def test_no_departure_or_no_gap_is_never_high_frequency():
    assert frequency_inputs([]) == FrequencyInputs(0, 0, 0)
    assert frequency_inputs([[_at(8)]]) == FrequencyInputs(0, 0, 0)
    assert frequency_inputs([[_at(8)]]).coverage is None
    assert is_high_frequency(FrequencyInputs(0, 0, 0)) is False
    assert is_high_frequency(None) is False


def test_rows_ending_in_their_stops_departures_end_in_their_class():
    rows = [("R1", 720.0, [_frequent(7, 3)]), ("R2", None, None), ("R3", 1800.0, [[_at(8), _at(8, 30)]])]
    assert with_frequency_class(rows) == [("R1", 720.0, True), ("R2", None, False), ("R3", 1800.0, False)]

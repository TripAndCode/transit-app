"""Which timetable, calendar and services judge each route-day's scheduled headways."""

from datetime import date

from pipeline.day_types import ServiceCalendar, WeeklyService
from pipeline.headways import FrequencyInputs, ScheduledHeadways
from pipeline.scheduled_headways import (
    DayServices,
    DayTimetable,
    day_schedules,
    day_services,
    day_timetables,
    read_headways,
    readers,
)

MON = date(2026, 11, 2)
TUE = date(2026, 11, 3)
SUN = date(2026, 11, 8)
LOADED = DayTimetable("v_loaded", "c_loaded")
WEEKDAYS = (True, True, True, True, True, False, False)


def test_a_mapped_name_stands_for_its_own_timetable_and_any_other_for_the_loaded_one():
    rows = [
        ("R1", "s1", MON, [600, 1200], (["v_old"], [2])),
        ("R1", "s2", MON, [660], ([""], [1])),
        ("R2", "s1", MON, [600], (["v_unmapped"], [1])),
    ]
    assert day_timetables(rows, {"v_old": "c_old"}, LOADED) == {
        ("R1", MON): DayTimetable("v_old", "c_old"),
        ("R2", MON): LOADED,
    }


def test_the_name_is_the_one_most_events_of_the_dominant_content_carry():
    rows = [
        ("R1", "s1", MON, [600, 1200, 1800], (["v_a", "v_b"], [1, 2])),
        ("R1", "s2", MON, [600, 1200], (["v_c"], [2])),
    ]
    mapped = {"v_a": "c_x", "v_b": "c_x", "v_c": "c_y"}
    # c_x has three events against c_y's two; of c_x's names, v_b carries two.
    assert day_timetables(rows, mapped, LOADED) == {("R1", MON): DayTimetable("v_b", "c_x")}


def test_names_tied_on_events_go_to_the_lowest():
    rows = [("R1", "s1", MON, [600, 1200, 1800], (["v_b", "v_a"], [1, 1]))]
    assert day_timetables(rows, {"v_a": "c_x", "v_b": "c_x"}, LOADED) == {("R1", MON): DayTimetable("v_a", "c_x")}


def _calendar() -> ServiceCalendar:
    return ServiceCalendar.of(
        [WeeklyService("WD", WEEKDAYS, MON, date(2026, 11, 30))], [("EXTRA", MON, 1), ("WD", TUE, 2)]
    )


def test_a_day_runs_every_service_its_calendar_runs_that_date():
    timetable = DayTimetable("v", "c")
    timetables = {("R1", MON): timetable, ("R1", TUE): timetable, ("R1", SUN): timetable}
    assert day_services(timetables, {timetable: _calendar()}, {"c"}) == {
        ("R1", MON): DayServices("c", frozenset({"WD", "EXTRA"})),
        ("R1", TUE): DayServices("c", frozenset()),
        ("R1", SUN): DayServices("c", frozenset()),
    }


def test_a_day_whose_calendar_schedule_or_coverage_is_missing_is_not_judged():
    kept = DayTimetable("v", "c")
    unscheduled = DayTimetable("v2", "c2")
    no_calendar = DayTimetable("v3", "c3")
    unknown = DayTimetable("v4", "c4")
    timetables = {
        ("R1", MON): unscheduled,
        ("R2", MON): no_calendar,
        ("R3", MON): unknown,
        ("R4", date(2026, 12, 1)): kept,
    }
    calendars = {kept: _calendar(), unscheduled: _calendar(), no_calendar: None}
    assert day_services(timetables, calendars, {"c", "c3", "c4"}) == dict.fromkeys(timetables)


def test_a_day_takes_its_routes_headways_under_its_services_and_no_gap_without_any():
    figures = ScheduledHeadways(300.0, 3600.0, 1_080_000.0)
    services = {
        ("R1", MON): DayServices("c", frozenset({"WD", "EXTRA"})),
        ("R2", MON): DayServices("c", frozenset({"WD", "EXTRA"})),
        ("R1", TUE): DayServices("c", frozenset()),
        ("R1", SUN): None,
    }
    assert day_schedules(services, {("c", frozenset({"WD", "EXTRA"}), "R1"): figures}) == {
        ("R1", MON): figures,
        ("R2", MON): ScheduledHeadways(None, None, None),
        ("R1", TUE): ScheduledHeadways(None, None, None),
        ("R1", SUN): None,
    }


class _Result:
    def __init__(self, rows):
        self.result_rows = rows


class _Client:
    def __init__(self, rows):
        self.rows = rows
        self.calls: list[dict] = []

    def query(self, _sql, parameters):
        self.calls.append(parameters)
        return _Result(self.rows)


def test_each_set_of_services_is_read_once_under_its_own_number():
    client = _Client(
        [
            (0, "R1", 600, 1200, 720000, [[28800, 29400, 30000]]),
            (1, "R1", 300, 900, 270000, [[28800, 29100, 29400], [28860, 29160]]),
        ]
    )
    sets = [frozenset({"WD", "EXTRA"}), frozenset({"SA"}), frozenset(), frozenset({"EXTRA", "WD"})]
    got = read_headways(client, 9, "c", sets)
    # Sorted, the sets are {EXTRA, WD} (0) and {SA} (1); the empty one runs nothing.
    assert client.calls == [{"agency": 9, "content": "c", "set_ids": [0, 0, 1], "set_services": ["EXTRA", "WD", "SA"]}]
    assert got == {
        (frozenset({"WD", "EXTRA"}), "R1"): ScheduledHeadways(600.0, 1200.0, 720000.0, FrequencyInputs(1200, 1200, 0)),
        (frozenset({"SA"}), "R1"): ScheduledHeadways(300.0, 900.0, 270000.0, FrequencyInputs(900, 900, 0)),
    }


def test_no_set_that_runs_anything_reads_nothing():
    client = _Client([])
    assert read_headways(client, 9, "c", [frozenset()]) == {}
    assert client.calls == []


def test_the_daily_headways_are_the_tables_a_kept_calendar_rebuilds():
    assert readers() == ["agg_route_headway_daily"]

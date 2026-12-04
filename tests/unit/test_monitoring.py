"""The places-to-monitor list (pipeline.reports.monitoring): the longest gap
across several stops from their hourly cells, the two tests, operators whose
timetable cannot be read, and the change against a comparison date."""

from __future__ import annotations

import random
from decimal import Decimal

import pytest

from pipeline.reports.monitoring import (
    Change,
    Operator,
    PlaceDay,
    PlaceStatus,
    Reading,
    SupplyDay,
    Thresholds,
    band_of,
    change,
    fold,
    judge,
    monitoring_places,
    place_days,
    reading_figures,
)
from pipeline.stop_supply import band_supply, hour_cells

FROM, TO = 10, 16
DEFAULT = Thresholds(60, Decimal(2))
A, B = Operator(1, "A交通"), Operator(2, "Bバス")


def _secs(*clocks: str) -> list[int]:
    out = []
    for clock in clocks:
        hh, mm = clock.split(":")
        out.append(int(hh) * 3600 + int(mm) * 60)
    return out


def _every(minutes: int, start: str = "06:00", end: str = "22:00") -> list[int]:
    first, last = _secs(start, end)
    return list(range(first, last + 1, minutes * 60))


def _merged(stops, from_hour: int, to_hour: int):
    return band_of(fold(stops), from_hour, to_hour)


def _true_gap(stops: list[list[int]], from_hour: int, to_hour: int) -> int:
    return band_supply(hour_cells([s for stop in stops for s in stop]), from_hour, to_hour).longest_gap_sec


def _random_stop(rng: random.Random, dense: bool) -> list[int]:
    count = rng.randint(0, 40 if dense else 8)
    return [rng.randint(5 * 3600, 26 * 3600) for _ in range(count)]


def test_one_stop_reads_as_the_supply_map():
    rng = random.Random(1528)
    for _ in range(500):
        secs = _random_stop(rng, dense=rng.random() < 0.5)
        from_hour = rng.randint(5, 20)
        to_hour = rng.randint(from_hour + 1, 27)
        band = _merged([hour_cells(secs)], from_hour, to_hour)
        expected = band_supply(hour_cells(secs), from_hour, to_hour)
        assert band.longest_gap_sec == expected.longest_gap_sec
        assert band.departures == expected.departures


def test_stops_together_bound_the_gap_and_an_hour_or_more_is_exact():
    rng = random.Random(2026)
    bounded = 0
    for _ in range(2000):
        stops = [_random_stop(rng, dense=rng.random() < 0.6) for _ in range(rng.randint(2, 4))]
        from_hour = rng.randint(5, 20)
        to_hour = rng.randint(from_hour + 1, 27)
        band = _merged([hour_cells(s) for s in stops], from_hour, to_hour)
        true = _true_gap(stops, from_hour, to_hour)
        assert band.gap_low_sec <= true <= band.gap_high_sec
        assert band.departures == sum(from_hour * 3600 <= s < to_hour * 3600 for stop in stops for s in stop)
        if true >= 3600:
            assert band.longest_gap_sec == true
        if band.longest_gap_sec is None:
            bounded += 1
            assert band.gap_high_sec < 3600
    assert bounded > 0, "no case left the gap bounded; the test no longer reaches the bound"


def test_stops_departing_at_most_twice_an_hour_give_the_gap_exactly():
    north = _secs("10:05", "10:50", "11:20")
    south = _secs("10:20", "10:30", "11:55")
    band = _merged([hour_cells(north), hour_cells(south)], FROM, 12)
    assert band.longest_gap_sec == _true_gap([north, south], FROM, 12) == 35 * 60


def test_first_and_last_are_the_whole_days_and_keep_past_midnight():
    band = _merged([hour_cells(_secs("06:10", "12:00")), hour_cells(_secs("09:00", "24:40"))], FROM, TO)
    assert (band.first_sec, band.last_sec) == (_secs("06:10")[0], _secs("24:40")[0])


def _place(readable=(), excluded=(), name: str | None = "停留所") -> PlaceDay:
    cells = [(op, [hour_cells(s) for s in stops]) for op, stops in readable]
    return PlaceDay(
        name,
        34.4,
        132.4,
        fold(c for _op, stops in cells for c in stops),
        tuple((op, fold(stops)) for op, stops in cells),
        excluded,
    )


def test_a_place_listed_only_by_the_tests_it_trips():
    # Every 30 minutes over 10–16 is 12 departures, exactly two an hour, and
    # no gap longer than 30 minutes: a count at the threshold does not trip it.
    assert judge(_place([(A, [_every(30)])]), FROM, TO, DEFAULT).status == PlaceStatus.CLEAR
    # A gap of exactly the threshold does not pass it.
    hourly = judge(_place([(A, [_every(60)] * 2)]), FROM, TO, DEFAULT)
    assert hourly.band.longest_gap_sec == 3600
    assert hourly.tripped == [] and hourly.status == PlaceStatus.CLEAR
    # Two a minute apart each hour: twelve departures, gaps of 59 minutes.
    paired = sorted(_every(60) + [s + 60 for s in _every(60)])
    assert judge(_place([(A, [paired])]), FROM, TO, DEFAULT).status == PlaceStatus.CLEAR
    # One gap of 61 minutes between departures every 20 minutes.
    gapped = [s for s in _every(20) if not _secs("12:00")[0] < s < _secs("13:01")[0]] + _secs("13:01")
    reading = judge(_place([(A, [sorted(gapped)])]), FROM, TO, DEFAULT)
    assert (reading.status, reading.tripped) == (PlaceStatus.LISTED, ["gap"])
    # Every 40 minutes: no gap over an hour, but under two an hour.
    reading = judge(_place([(A, [_every(40)])]), FROM, TO, DEFAULT)
    assert (reading.status, reading.tripped) == (PlaceStatus.LISTED, ["departures"])
    # The same place clears a looser departures test.
    assert judge(_place([(A, [_every(40)])]), FROM, TO, Thresholds(60, Decimal("1.5"))).status == PlaceStatus.CLEAR


def test_two_operators_together_clear_what_either_alone_trips():
    north, south = _every(60), [s + 1800 for s in _every(60)]
    alone = judge(_place([(A, [north])]), FROM, TO, DEFAULT)
    assert alone.status == PlaceStatus.LISTED
    both = judge(_place([(A, [north]), (B, [south])]), FROM, TO, DEFAULT)
    assert (both.status, both.band.departures, both.band.longest_gap_sec) == (PlaceStatus.CLEAR, 12, 1800)
    figures = reading_figures(both, _place([(A, [north]), (B, [south])]), FROM, TO, {})
    assert [(o["agency_name"], o["departures"], o["longest_gap_min"]) for o in figures["operators"]] == [
        ("A交通", 6, 60.0),
        ("Bバス", 6, 60.0),
    ]


def _row(place_id: str, name: str, agency_id: int, stop_id: str, hours: list | None) -> dict:
    """A row of _PLACES_SQL; *hours* None for a stop of an operator with no
    version read, which departs from nothing the query knows."""
    return {
        "place_id": place_id,
        "name_ja": name,
        "lat": 34.4,
        "lon": 132.4,
        "agency_id": agency_id,
        "stop_id": stop_id,
        "departs": hours is not None,
        "hours": hours or [],
    }


def test_an_operator_that_cannot_be_read_is_never_no_departures():
    agencies = [
        {"agency_id": 1, "agency_name": "A交通", "status": "ok"},
        {"agency_id": 2, "agency_name": "Bバス", "status": "not_built"},
    ]
    hourly = [[h, 1, h * 3600, h * 3600, None] for h in range(6, 22)]
    frequent = [[h, 6, h * 3600, h * 3600 + 3000, 600] for h in range(6, 22)]
    rows = [
        _row("p1", "東", 1, "e", hourly),
        _row("p1", "東", 2, "E", None),
        _row("p2", "西", 1, "w", frequent),
        _row("p2", "西", 2, "W", None),
        _row("p3", "南", 2, "S", None),
    ]
    day = SupplyDay(tuple(agencies), place_days(rows, agencies))
    assert day.places["p1"].excluded == (B,)
    places = {p["place_id"]: p for p in monitoring_places(day, None, FROM, TO, DEFAULT)}
    # A's one an hour trips the departures test, but B's could clear it.
    assert places["p1"]["status"] == "unknown"
    assert places["p1"]["tripped"] == ["departures"]
    assert places["p1"]["departures"] == 6
    assert places["p1"]["excluded"] == [{"agency_id": 2, "agency_name": "Bバス", "reason": "not_built"}]
    # A alone already clears both tests, which B's departures cannot undo.
    assert "p2" not in places
    # A place of B's alone has no figure to judge: the timetables sheet names B.
    assert "p3" not in places


def _day(places: dict[str, PlaceDay], excluded: frozenset[int] = frozenset()) -> SupplyDay:
    agencies = tuple(
        {
            "agency_id": op.agency_id,
            "agency_name": op.agency_name,
            "status": "not_built" if op.agency_id in excluded else "ok",
        }
        for op in (A, B)
    )
    return SupplyDay(agencies, places)


def test_the_change_against_the_comparison_date():
    clear, sparse, sparser = [_every(20)], [_every(90)], [_every(120)]
    now = _day(
        {
            "new": _place([(A, sparse)]),
            "gone": _place([(A, clear)]),
            "wider": _place([(A, sparser)]),
            "same": _place([(A, sparse)]),
            "fresh": _place([(A, sparse)]),
            "dark": _place([], (B,)),
        },
        excluded=frozenset({2}),
    )
    before = _day(
        {
            "new": _place([(A, clear)]),
            "gone": _place([(A, sparse)]),
            "wider": _place([(A, sparse)]),
            "same": _place([(A, sparse)]),
            "ended": _place([(A, clear)]),
            "dark": _place([(B, sparse)]),
        }
    )
    rows = {p["place_id"]: p for p in monitoring_places(now, before, FROM, TO, DEFAULT)}
    assert {k: r["change"] for k, r in rows.items()} == {
        "new": "newly_listed",
        "gone": "no_longer_listed",
        "wider": "gap_widened",
        "same": "gap_unchanged",
        "fresh": "not_served_before",
        "ended": "no_departures",
        "dark": "unknown",
    }
    assert rows["wider"]["longest_gap_min"] == 120.0 and rows["wider"]["compare"]["longest_gap_min"] == 90.0
    assert rows["ended"]["status"] == "not_served" and rows["ended"]["departures"] is None
    assert rows["fresh"]["compare"]["status"] == "not_served"


@pytest.mark.parametrize(
    ("now", "before", "expected"),
    [
        (PlaceStatus.CLEAR, PlaceStatus.CLEAR, None),
        (PlaceStatus.NOT_SERVED, PlaceStatus.NOT_SERVED, None),
        (PlaceStatus.CLEAR, PlaceStatus.NOT_SERVED, None),
        (PlaceStatus.LISTED, PlaceStatus.UNKNOWN, Change.UNKNOWN),
    ],
)
def test_changes_that_put_no_place_on_the_list(now, before, expected):
    band = _merged([], FROM, TO)
    assert change(Reading(now, [], band, True, ()), Reading(before, [], band, True, ())) == expected


def test_a_gap_threshold_under_an_hour_is_refused():
    # An hour cell spans under an hour, so a shorter threshold could be
    # passed inside one, where the cells only bound the gap.
    with pytest.raises(ValueError, match="under 60"):
        Thresholds(59, Decimal(2))


def test_a_place_with_no_name_sorts_beside_named_ones():
    sparse = [_every(90)]
    day = _day({"p1": _place([(A, sparse)], name=None), "p2": _place([(A, sparse)], name="東")})
    rows = monitoring_places(day, None, FROM, TO, DEFAULT)
    assert [(r["place_id"], r["name"]) for r in rows] == [("p1", None), ("p2", "東")]

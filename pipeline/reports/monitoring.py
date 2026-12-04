"""Places to monitor (要モニタリング地点): the places (pipeline.stop_places)
whose planned departures over a band of hours fall short of a threshold, read
across every operator from the supply aggregates (pipeline.stop_supply), for
a date and a day type, optionally beside a comparison date.

A place's figures are every operator's departures there added together, as
the place screen adds them (pipeline.reports.places): the departures in the
band, their mean per hour, the longest stretch of the band without one, and
the day's first and last. A place is listed when either test trips:

- its longest gap is longer than the gap threshold;
- its departures per hour are fewer than the departures threshold.

The longest gap across several stops comes from their hourly cells: the gaps
at the band's edges and between hours are exact, and so is a gap inside an
hour when one stop departs in it or when every stop departing in it departs
at most twice, since then every departure is a cell's first or last. Inside
an hour where several stops depart more often, only a bound is known, always
under an hour. A gap threshold of an hour or more (MIN_GAP_THRESHOLD_MIN)
therefore decides the gap test exactly, and a gap the cells cannot pin down
is left unknown rather than estimated.

An operator whose timetable cannot be read for the date and day type
(pipeline.reports.stop_supply.AgencyStatus) is excluded, never counted as no
departures. Its departures could only add to a place's, shortening the gaps
and raising the count, so a place whose readable operators already clear
both tests is clear, and one whose readable operators trip a test is
unknown rather than listed.

Only stops the version in force departs from on some day type count, as on
the supply map: a stop where every trip ends departs nothing on any day and
says nothing about service there. A place with no such stop and no excluded
operator is not served on the date.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum
from itertools import pairwise
from typing import Any

from pipeline.cache import async_lru_cache
from pipeline.reports.stop_supply import AgencyStatus, agency_statuses
from pipeline.stop_supply import HourCell, SupplyDayType

#: The shortest gap threshold: an hour cell spans less than an hour, so a
#: longer gap always runs between hours or from a band edge, where the hourly
#: cells give it exactly.
MIN_GAP_THRESHOLD_MIN = 60
#: The supply map's highlighted gap.
DEFAULT_GAP_THRESHOLD_MIN = 60
#: The app's own default: under two departures an hour, one class below the
#: three an hour the ministry's 実質化 guidance gives as the frequency at which
#: riders need no timetable, so the list flags service a rider must plan
#: around rather than every stop short of a trunk line.
DEFAULT_MIN_DEPARTURES = Decimal(2)
MAX_MIN_DEPARTURES = 12
# Five decimals of a degree are about a metre, finer than a stop pole.
_COORD_DECIMALS = 5


class PlaceStatus(str, Enum):
    LISTED = "listed"
    CLEAR = "clear"
    # The readable operators trip a test, but an excluded one could clear it.
    UNKNOWN = "unknown"
    # No readable operator departs there and none is excluded.
    NOT_SERVED = "not_served"


class Change(str, Enum):
    NEWLY_LISTED = "newly_listed"
    NO_LONGER_LISTED = "no_longer_listed"
    GAP_WIDENED = "gap_widened"
    GAP_NARROWED = "gap_narrowed"
    GAP_UNCHANGED = "gap_unchanged"
    # Listed on both dates without both gaps known to the minute.
    STILL_LISTED = "still_listed"
    # Departed from on the comparison date, from nowhere on the date.
    NO_DEPARTURES = "no_departures"
    # Listed on the date, not served on the comparison date.
    NOT_SERVED_BEFORE = "not_served_before"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Band:
    """Departures over a band of hours, at one or more stops together.

    ``gap_low_sec`` and ``gap_high_sec`` bound the longest stretch of the
    band without a departure; ``longest_gap_sec`` is it when they meet, else
    None. ``first_sec`` and ``last_sec`` are the whole day's first and last
    departure in service-day seconds, None with none."""

    departures: int
    gap_low_sec: int
    gap_high_sec: int
    first_sec: int | None
    last_sec: int | None

    @property
    def longest_gap_sec(self) -> int | None:
        return self.gap_low_sec if self.gap_low_sec == self.gap_high_sec else None


def _inside_hour(cells: Sequence[HourCell]) -> tuple[int, int]:
    """Bounds on the longest wait between two consecutive departures of one
    hour, at stops whose departures in it are *cells*."""
    if len(cells) == 1:
        gap = cells[0].max_gap_sec or 0
        return gap, gap
    if all(cell.departures <= 2 for cell in cells):
        times = sorted({cell.first_sec for cell in cells} | {cell.last_sec for cell in cells})
        gap = max((b - a for a, b in pairwise(times)), default=0)
        return gap, gap
    first = min(cell.first_sec for cell in cells)
    last = max(cell.last_sec for cell in cells)
    departures = sum(cell.departures for cell in cells)
    # The departures' n - 1 waits span last - first, so the longest is at
    # least their mean. Each stop's own departures cut its span into waits no
    # longer than its longest, which bounds the rest from above.
    low = -(-(last - first) // (departures - 1))
    high = min(max(cell.max_gap_sec or 0, cell.first_sec - first, last - cell.last_sec) for cell in cells)
    return low, high


def merged_band(stops: Iterable[Mapping[int, HourCell]], from_hour: int, to_hour: int) -> Band:
    """The departures of every stop of *stops* together over service-day
    hours [*from_hour*, *to_hour*), with the longest gap as
    pipeline.stop_supply.band_supply measures one stop's: between two
    consecutive departures within the band, from its start to the first, or
    from the last to its end, and the whole band with none."""
    if to_hour <= from_hour:
        raise ValueError(f"empty band [{from_hour}, {to_hour})")
    start, end = from_hour * 3600, to_hour * 3600
    by_hour: dict[int, list[HourCell]] = {}
    first_sec: int | None = None
    last_sec: int | None = None
    for cells in stops:
        for hour, cell in cells.items():
            first_sec = cell.first_sec if first_sec is None else min(first_sec, cell.first_sec)
            last_sec = cell.last_sec if last_sec is None else max(last_sec, cell.last_sec)
            if from_hour <= hour < to_hour:
                by_hour.setdefault(hour, []).append(cell)
    hours = sorted(by_hour)
    if not hours:
        return Band(0, end - start, end - start, first_sec, last_sec)
    firsts = {hour: min(c.first_sec for c in by_hour[hour]) for hour in hours}
    lasts = {hour: max(c.last_sec for c in by_hour[hour]) for hour in hours}
    exact = [firsts[hours[0]] - start, end - lasts[hours[-1]]]
    exact += [firsts[later] - lasts[earlier] for earlier, later in pairwise(hours)]
    low = high = max(exact)
    for hour in hours:
        inside_low, inside_high = _inside_hour(by_hour[hour])
        low, high = max(low, inside_low), max(high, inside_high)
    departures = sum(c.departures for hour in hours for c in by_hour[hour])
    return Band(departures, low, high, first_sec, last_sec)


@dataclass(frozen=True)
class Thresholds:
    max_gap_min: int
    min_departures: Decimal


def tripped(band: Band, hours: int, thresholds: Thresholds) -> tuple[list[str], bool]:
    """The tests *band* trips, "gap" then "departures", and whether the gap
    test could not be decided from the hourly cells."""
    limit = thresholds.max_gap_min * 60
    out: list[str] = []
    undecided = False
    if band.gap_low_sec > limit:
        out.append("gap")
    elif band.gap_high_sec > limit:
        undecided = True
    if band.departures < thresholds.min_departures * hours:
        out.append("departures")
    return out, undecided


@dataclass(frozen=True)
class Operator:
    agency_id: int
    agency_name: str


@dataclass(frozen=True)
class PlaceDay:
    """One place on one date as the aggregates hold it: each readable
    operator's departing stops' hourly cells, and the operators at the place
    whose timetable cannot be read."""

    name: str
    lat: float | None
    lon: float | None
    readable: tuple[tuple[Operator, tuple[Mapping[int, HourCell], ...]], ...]
    excluded: tuple[Operator, ...]


@dataclass(frozen=True)
class SupplyDay:
    """Every place on one date and day type, and each operator's status."""

    agencies: tuple[Mapping[str, Any], ...]
    places: Mapping[str, PlaceDay]


# Every member stop of a live operator: its place, and for an operator with a
# version chosen, the stop's hours on the day type when the version departs
# from it on any day type, as the supply map reads them (version_stops).
_PLACES_SQL = """
    WITH chosen AS (
        SELECT * FROM unnest($1::int[], $2::text[], $3::text[]) AS c(agency_id, stem, content)
    ),
    version_stops AS (
        SELECT DISTINCT h.agency_id, h.stop_id
        FROM agg_stop_supply_hourly h
        JOIN chosen c ON c.agency_id = h.agency_id AND c.stem = h.static_version_id AND c.content = h.content_hash
    )
    SELECT m.place_id, p.name_ja, ST_Y(p.geom) AS lat, ST_X(p.geom) AS lon, m.agency_id, m.stop_id,
           v.stop_id IS NOT NULL AS departs,
           COALESCE(
               array_agg(ARRAY[h.hour, h.departures, h.first_sec, h.last_sec, h.max_gap_sec] ORDER BY h.hour)
                   FILTER (WHERE h.hour IS NOT NULL),
               '{}'
           ) AS hours
    FROM stop_place_members m
    JOIN agencies a ON a.agency_id = m.agency_id AND a.deleted_at IS NULL
    JOIN stop_places p ON p.place_id = m.place_id
    LEFT JOIN version_stops v ON v.agency_id = m.agency_id AND v.stop_id = m.stop_id
    LEFT JOIN chosen c ON c.agency_id = m.agency_id
    LEFT JOIN agg_stop_supply_hourly h
      ON v.stop_id IS NOT NULL AND h.agency_id = c.agency_id AND h.static_version_id = c.stem
     AND h.content_hash = c.content AND h.day_type = $4 AND h.stop_id = m.stop_id
    GROUP BY m.place_id, p.name_ja, p.geom, m.agency_id, m.stop_id, v.stop_id
    ORDER BY m.place_id, m.agency_id, m.stop_id
"""


def _coord(value: float | None) -> float | None:
    return None if value is None else round(value, _COORD_DECIMALS)


def place_days(rows: Iterable[Mapping[str, Any]], agencies: Sequence[Mapping[str, Any]]) -> dict[str, PlaceDay]:
    """_PLACES_SQL's *rows* as PlaceDays, the operators of *agencies*
    (agency_statuses') that are not OK excluded wherever they have a stop."""
    operators = {a["agency_id"]: Operator(a["agency_id"], a["agency_name"]) for a in agencies}
    ok = {a["agency_id"] for a in agencies if a["status"] == AgencyStatus.OK.value}
    gathered: dict[str, dict[str, Any]] = {}
    for r in rows:
        place = gathered.setdefault(
            r["place_id"],
            {"name": r["name_ja"], "lat": _coord(r["lat"]), "lon": _coord(r["lon"]), "readable": {}, "excluded": {}},
        )
        agency_id = r["agency_id"]
        if agency_id not in operators:
            continue
        if agency_id not in ok:
            place["excluded"][agency_id] = operators[agency_id]
        elif r["departs"]:
            cells = {hour: HourCell(n, first, last, gap) for hour, n, first, last, gap in r["hours"]}
            place["readable"].setdefault(agency_id, []).append(cells)
    return {
        place_id: PlaceDay(
            p["name"],
            p["lat"],
            p["lon"],
            tuple((operators[a], tuple(stops)) for a, stops in sorted(p["readable"].items())),
            tuple(p["excluded"][a] for a in sorted(p["excluded"])),
        )
        for place_id, p in gathered.items()
        if p["readable"] or p["excluded"]
    }


@async_lru_cache(maxsize=8, ttl_seconds=300)
async def read_supply_day(conn, ch, day: date, day_type: SupplyDayType) -> SupplyDay:
    """Every place's departing stops' hours on *day_type* from each operator's
    version in force on *day*, whatever the band and thresholds, so a change
    of either reads nothing again. Cached like the supply map and dropped by
    every analyze rebuild; the result is shared and must not be modified."""
    agencies, readable = await agency_statuses(conn, ch, day, day_type)
    ids = list(readable)
    rows = await conn.fetch(_PLACES_SQL, ids, [readable[a][0] for a in ids], [readable[a][1] for a in ids], day_type)
    places = await asyncio.to_thread(place_days, rows, agencies)
    return SupplyDay(tuple(agencies), places)


@dataclass(frozen=True)
class Reading:
    """A place judged on one date: its status, the tests its readable
    operators trip, their departures together and one by one, and the
    operators excluded there."""

    status: PlaceStatus
    tripped: list[str]
    band: Band
    operators: list[tuple[Operator, Band]]
    excluded: tuple[Operator, ...]


def judge(place: PlaceDay | None, from_hour: int, to_hour: int, thresholds: Thresholds) -> Reading:
    """*place* on one date, None for a place absent from that date's
    readings (no departing stop and no excluded operator)."""
    hours = to_hour - from_hour
    readable = () if place is None else place.readable
    excluded = () if place is None else place.excluded
    stops = [cells for _operator, operator_stops in readable for cells in operator_stops]
    band = merged_band(stops, from_hour, to_hour)
    operators = [(operator, merged_band(s, from_hour, to_hour)) for operator, s in readable]
    if not readable and not excluded:
        return Reading(PlaceStatus.NOT_SERVED, [], band, operators, excluded)
    trips, undecided = tripped(band, hours, thresholds)
    if excluded:
        status = PlaceStatus.CLEAR if not trips and not undecided else PlaceStatus.UNKNOWN
    elif trips:
        status = PlaceStatus.LISTED
    else:
        status = PlaceStatus.UNKNOWN if undecided else PlaceStatus.CLEAR
    return Reading(status, trips, band, operators, excluded)


def _qualifies(reading: Reading) -> bool:
    """Whether a reading puts its place on the list by itself: listed, or
    unknown with a readable operator departing there. A place every one of
    whose operators is excluded is left to the operators' sheet."""
    return reading.status == PlaceStatus.LISTED or (reading.status == PlaceStatus.UNKNOWN and bool(reading.operators))


def change(now: Reading, before: Reading) -> Change | None:
    """How a place moved from the comparison date's reading *before* to the
    date's *now*; None when neither date puts it on the list."""
    if PlaceStatus.UNKNOWN in (now.status, before.status):
        return Change.UNKNOWN
    if now.status == PlaceStatus.NOT_SERVED:
        return None if before.status == PlaceStatus.NOT_SERVED else Change.NO_DEPARTURES
    if now.status == PlaceStatus.LISTED:
        if before.status == PlaceStatus.NOT_SERVED:
            return Change.NOT_SERVED_BEFORE
        if before.status == PlaceStatus.CLEAR:
            return Change.NEWLY_LISTED
        gap_now, gap_before = now.band.longest_gap_sec, before.band.longest_gap_sec
        if gap_now is None or gap_before is None:
            return Change.STILL_LISTED
        if gap_now == gap_before:
            return Change.GAP_UNCHANGED
        return Change.GAP_WIDENED if gap_now > gap_before else Change.GAP_NARROWED
    return Change.NO_LONGER_LISTED if before.status == PlaceStatus.LISTED else None


def _minutes(sec: int | None) -> float | None:
    return None if sec is None else round(sec / 60, 1)


def _band_figures(band: Band, hours: int) -> dict[str, Any]:
    return {
        "departures": band.departures,
        "per_hour": round(band.departures / hours, 2),
        "longest_gap_min": _minutes(band.longest_gap_sec),
        "first_sec": band.first_sec,
        "last_sec": band.last_sec,
    }


def _operator(operator: Operator) -> dict[str, Any]:
    return {"agency_id": operator.agency_id, "agency_name": operator.agency_name}


_NO_FIGURES = dict.fromkeys(("departures", "per_hour", "longest_gap_min", "first_sec", "last_sec"))


def reading_figures(reading: Reading, hours: int, reasons: Mapping[int, str]) -> dict[str, Any]:
    """A reading as the response states it. The figures are the readable
    operators' alone, and None with no readable operator departing there:
    a timetable with no departure from the place's stops may know them by
    other ids, so that is not stated as none. *reasons* name each excluded
    operator's status."""
    return {
        "status": reading.status.value,
        "tripped": reading.tripped,
        **(_band_figures(reading.band, hours) if reading.operators else _NO_FIGURES),
        "operators": [{**_operator(operator), **_band_figures(band, hours)} for operator, band in reading.operators],
        "excluded": [{**_operator(o), "reason": reasons[o.agency_id]} for o in reading.excluded],
    }


_ORDER = {PlaceStatus.LISTED: 0, PlaceStatus.UNKNOWN: 1, PlaceStatus.CLEAR: 2, PlaceStatus.NOT_SERVED: 3}


def monitoring_places(
    day: SupplyDay,
    compare: SupplyDay | None,
    from_hour: int,
    to_hour: int,
    thresholds: Thresholds,
) -> list[dict[str, Any]]:
    """The listed places of *day* and, with *compare*, those listed on
    either date or no longer departed from, each with the comparison date's
    reading and the change between them. Listed first, then unknown, then
    the rest, each by name and place id."""
    hours = to_hour - from_hour
    reasons = {a["agency_id"]: a["status"] for a in day.agencies}
    before_reasons = {} if compare is None else {a["agency_id"]: a["status"] for a in compare.agencies}
    ids = set(day.places) | (set() if compare is None else set(compare.places))
    out = []
    for place_id in ids:
        place = day.places.get(place_id)
        now = judge(place, from_hour, to_hour, thresholds)
        row: dict[str, Any]
        if compare is None:
            if not _qualifies(now):
                continue
            before_figures, moved = None, None
        else:
            old = compare.places.get(place_id)
            before = judge(old, from_hour, to_hour, thresholds)
            moved = change(now, before)
            if not (_qualifies(now) or _qualifies(before) or moved == Change.NO_DEPARTURES):
                continue
            before_figures = reading_figures(before, hours, before_reasons)
            place = place or old
        assert place is not None
        row = {
            "place_id": place_id,
            "name": place.name,
            "lat": place.lat,
            "lon": place.lon,
            **reading_figures(now, hours, reasons),
            "compare": before_figures,
            "change": None if moved is None else moved.value,
        }
        out.append((_ORDER[now.status], place.name, place_id, row))
    out.sort(key=lambda item: item[:3])
    return [row for *_key, row in out]

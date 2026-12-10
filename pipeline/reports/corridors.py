"""A corridor: an ordered run of places (pipeline.stop_places) an admin names,
read across every operator serving it.

**Which trips serve it.** A trip serves the corridor when it calls at
:data:`MIN_CONSECUTIVE_PLACES` or more of its places in a row, in the
corridor's order or against it. Its calls at the corridor's places are read
in its stop order, calls at other stops between them ignored, and two calls
in a row at stops of one place are one call there. "In a row" means
neighbouring points of the corridor, so a trip that passes a point without
calling there runs along the corridor only from that point on. Two is the
least that excludes a route crossing the corridor at one place while
keeping one that joins it for a single stretch, which a rider on that
stretch can take, and it is the most a two-place corridor allows.

**When a trip is counted.** Each serving trip counts once along the
corridor, in the service-day hour of its departure from the first place of
its first serving run, so a loop passing the corridor twice is one trip
(:func:`trip_on_corridor`); with no time there, in the hour of its first
timed departure along that run, and with none along it, in the total and in
no hour. Between two neighbouring places every pass is a departure there in
its direction, a loop's second pass included: that is what a rider waiting
at the place sees. An untimed pass counts likewise in the total alone.

**Planned figures** are each operator's timetable version in force on a
date, read on its typical day of a day type: the same version and typical
day as the place screen and the supply map
(:func:`pipeline.reports.stop_supply.agency_statuses`). The trips come from
that version's archived stop times on the services its kept calendar runs
that day, so an operator the place screen reads can still go unread here:
``calendar_missing`` when no calendar is kept for the version, ``read_failed``
when reading it failed. They are counts of timetables, so they may be added
across operators. An operator whose timetable cannot be read is listed with
its reason, never counted as zero, and named wherever it has stops: at each
place and on each stretch between two places it has stops at both ends of.
A stretch only unread operators could run has no count.

**Observed figures** are the place screen's own, operator by operator and
place by place (:func:`pipeline.reports.places.observed_at`): every
departure of that operator at that place, its other routes included, for
each place a serving trip of the operator calls at. Beside each is the
figure of the serving routes alone there (:func:`_serving_at`): the
departures at the place of every route a serving trip calling there runs
on, per agg_route_stop_daily, against those routes' departures the
timetables plan there. It is a figure of routes, not of trips: it takes
those routes' trips that turn short of the corridor or leave it on a branch
as well, and it is no part of the place's figure, which counts only
departures with a scheduled time, so its count can exceed that one's. The
routes are the plan's on the typical day read, by route code; a route
whose code changes across timetable versions is matched under the code it
has there. Neither figure is pooled across operators or places.

**Points.** A corridor keeps, for each of its points, the stops its place
held when it was written (corridor_points), and each read takes the point's
place to be the one holding most of them now, so a rebuild that moves a
place's id leaves the corridor on its place (:func:`points`).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from itertools import pairwise
from statistics import median
from typing import Any, Literal, NamedTuple, Protocol, TypeVar

from pipeline import static_archive
from pipeline.reports import comparability
from pipeline.reports.places import (
    DayPlan,
    FeedCounts,
    ObservedDay,
    feed_counts,
    observed_at,
    observed_figures,
    observed_through_each,
    planned_by_day,
)
from pipeline.reports.stop_supply import CALENDAR_MISSING, READ_FAILED, agency_statuses, in_force
from pipeline.route_catalog import ROUTE_CODE_PATTERN, ROUTE_CODE_REPLACEMENT
from pipeline.service_day import service_day_offset, service_day_offset_ch
from pipeline.stop_supply import SupplyDayType, hour_cells
from pipeline.strategies._time import parse_departure_time
from pipeline.timetable_sampling import DAY_TYPES, service_calendar, stop_departures

logger = logging.getLogger(__name__)

#: How many neighbouring places a trip must call at in a row to serve a corridor.
MIN_CONSECUTIVE_PLACES = 2

#: The most points a corridor has, as the table's check holds it.
MAX_POINTS = 30

Direction = Literal["forward", "reverse"]
PointState = Literal["ok", "merged", "repeated", "unresolved"]
#: The states of a point no trip runs across, which break the corridor there.
BREAKING_STATES: frozenset[PointState] = frozenset({"repeated", "unresolved"})


class Call(NamedTuple):
    """A trip's call at a stop of the corridor: its point's ordinal, its
    departure in service-day seconds, None where the timetable gives none,
    and its arrival, the departure where the timetable gives no arrival."""

    ordinal: int
    sec: int | None
    arrive_sec: int | None = None

    @property
    def arrival(self) -> int | None:
        return self.sec if self.arrive_sec is None else self.arrive_sec


class _Visit(NamedTuple):
    ordinal: int
    arrive_sec: int | None
    depart_sec: int | None


class Traversal(NamedTuple):
    """A trip's run between the neighbouring places *low* and *low* + 1:
    its departure from the first of them in its direction, and the planned
    seconds to the second, None when either end is untimed."""

    low: int
    direction: Direction
    depart_sec: int | None
    run_sec: int | None


class TripOnCorridor(NamedTuple):
    start_sec: int | None
    ordinals: frozenset[int]
    traversals: tuple[Traversal, ...]


def _visits(calls: Iterable[Call]) -> list[_Visit]:
    """*calls* with each run of calls at one place made one visit, arriving
    at its first timed arrival and leaving at its last timed departure: an
    untimed call at a place's second stop says nothing of when the bus left."""
    out: list[_Visit] = []
    for call in calls:
        if out and out[-1].ordinal == call.ordinal:
            visit = out[-1]
            out[-1] = visit._replace(
                arrive_sec=visit.arrive_sec if visit.arrive_sec is not None else call.arrival,
                depart_sec=call.sec if call.sec is not None else visit.depart_sec,
            )
        else:
            out.append(_Visit(call.ordinal, call.arrival, call.sec))
    return out


class _AtPoint(Protocol):
    @property
    def ordinal(self) -> int: ...


_V = TypeVar("_V", bound=_AtPoint)


def _runs(visits: Sequence[_V]) -> list[tuple[list[_V], int]]:
    """The visits in runs stepping one point at a time, each run one way (its
    step +1 or -1, 0 for a single visit). A trip turning back starts its next
    run at the place it turns at."""
    if not visits:
        return []
    out: list[tuple[list[_V], int]] = []
    run, step = [visits[0]], 0
    for visit in visits[1:]:
        delta = visit.ordinal - run[-1].ordinal
        if abs(delta) == 1 and step in (0, delta):
            run.append(visit)
            step = delta
            continue
        out.append((run, step))
        run, step = ([run[-1], visit], delta) if abs(delta) == 1 else ([visit], 0)
    out.append((run, step))
    return out


def trip_on_corridor(calls: Sequence[Call], k: int = MIN_CONSECUTIVE_PLACES) -> TripOnCorridor | None:
    """The trip's place on the corridor from its *calls* at it, in stop
    order; None unless it calls at *k* neighbouring places in a row."""
    serving = [(run, step) for run, step in _runs(_visits(calls)) if len(run) >= k]
    if not serving:
        return None
    first, _ = serving[0]
    traversals = []
    for run, step in serving:
        direction: Direction = "forward" if step > 0 else "reverse"
        for a, b in pairwise(run):
            # A clock written at face value across the 04:00 cutover (03:58
            # then 04:03) reads as running backwards; it gives no time.
            run_sec = None
            if a.depart_sec is not None and b.arrive_sec is not None and b.arrive_sec >= a.depart_sec:
                run_sec = b.arrive_sec - a.depart_sec
            traversals.append(Traversal(min(a.ordinal, b.ordinal), direction, a.depart_sec, run_sec))
    return TripOnCorridor(
        start_sec=next((v.depart_sec for v in first if v.depart_sec is not None), None),
        ordinals=frozenset(v.ordinal for run, _ in serving for v in run),
        traversals=tuple(traversals),
    )


class Point(NamedTuple):
    """A corridor point as read now: its place, and its ordinal along the
    corridor, which neighbouring points differ in by one. A point whose
    place cannot be found, or whose place an earlier point that is not its
    neighbour already has, has none and leaves a gap no trip runs across;
    one whose place its neighbour before it has merged into is that
    neighbour."""

    position: int
    place_id: str | None
    state: PointState
    ordinal: int | None


def points(place_ids: Sequence[str | None]) -> list[Point]:
    """The points of a corridor whose positions resolve to *place_ids* now,
    None where no place holds any of a point's stops."""
    out: list[Point] = []
    seen: set[str] = set()
    ordinal = 0
    for position, place in enumerate(place_ids):
        before = out[-1] if out else None
        if place is not None and before is not None and before.place_id == place and before.ordinal is not None:
            out.append(Point(position, place, "merged", before.ordinal))
        elif place is None or place in seen:
            out.append(Point(position, place, "unresolved" if place is None else "repeated", None))
            ordinal += 1
        else:
            out.append(Point(position, place, "ok", ordinal))
            seen.add(place)
            ordinal += 1
    return out


class TripCalls(NamedTuple):
    """A trip of the typical day: its route code (None where the timetable
    names no route), its calls at the corridor's stops, in stop order, and
    the service it runs on."""

    route_code: str | None
    calls: list[Call]
    service: str | None = None


class PairPlan(NamedTuple):
    departures: list[int]
    untimed: int
    runs: list[int]


class OperatorPlan(NamedTuple):
    """One operator's serving trips on the typical day: how many, by the hour
    each is counted in (``untimed`` none of whose calls on its first run has
    a time), their routes, the ordinals of the places they call at, their
    passes between each pair of neighbouring places, keyed (low ordinal,
    direction), and the routes of those calling at each ordinal."""

    trips: int
    hours: dict[int, int]
    untimed: int
    routes: list[str]
    ordinals: frozenset[int]
    pairs: dict[tuple[int, Direction], PairPlan]
    routes_at: dict[int, list[str]]


PlanByOperator = Mapping[int, OperatorPlan]


def operator_plan(trips: Iterable[TripCalls], k: int = MIN_CONSECUTIVE_PLACES) -> OperatorPlan:
    count, untimed = 0, 0
    hours: dict[int, int] = {}
    routes: set[str] = set()
    ordinals: set[int] = set()
    routes_at: dict[int, set[str]] = {}
    departures: dict[tuple[int, Direction], list[int]] = {}
    untimed_passes: dict[tuple[int, Direction], int] = {}
    runs: dict[tuple[int, Direction], list[int]] = {}
    for trip in trips:
        found = trip_on_corridor(trip.calls, k)
        if found is None:
            continue
        count += 1
        if found.start_sec is None:
            untimed += 1
        else:
            hours[found.start_sec // 3600] = hours.get(found.start_sec // 3600, 0) + 1
        if trip.route_code is not None:
            routes.add(trip.route_code)
            for ordinal in found.ordinals:
                routes_at.setdefault(ordinal, set()).add(trip.route_code)
        ordinals |= found.ordinals
        for t in found.traversals:
            key = (t.low, t.direction)
            departures.setdefault(key, [])
            runs.setdefault(key, [])
            if t.depart_sec is None:
                untimed_passes[key] = untimed_passes.get(key, 0) + 1
            else:
                departures[key].append(t.depart_sec)
            if t.run_sec is not None:
                runs[key].append(t.run_sec)
    return OperatorPlan(
        trips=count,
        hours=dict(sorted(hours.items())),
        untimed=untimed,
        routes=sorted(routes),
        ordinals=frozenset(ordinals),
        pairs={
            key: PairPlan(sorted(departures[key]), untimed_passes.get(key, 0), sorted(runs[key]))
            for key in sorted(departures)
        },
        routes_at={ordinal: sorted(codes) for ordinal, codes in sorted(routes_at.items())},
    )


def _tenth(value: float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def _median_min(run_secs: Sequence[int]) -> Decimal | None:
    return None if not run_secs else _tenth(median(run_secs) / 60)


def corridor_hours(plans: PlanByOperator) -> list[dict[str, int]]:
    """Every readable operator's serving trips together, by the hour each is counted in."""
    total: dict[int, int] = {}
    for plan in plans.values():
        for hour, trips in plan.hours.items():
            total[hour] = total.get(hour, 0) + trips
    return [{"hour": hour, "trips": n} for hour, n in sorted(total.items())]


def _merged_hours(departures: Sequence[int]) -> list[dict[str, Any]]:
    """Each hour of the merged *departures*: how many, the average interval
    (sixty minutes over their count) and the longest wait between two of the
    hour's departures, None with one."""
    return [
        {
            "hour": hour,
            "departures": cell.departures,
            "interval_min": _tenth(60 / cell.departures),
            "longest_gap_min": None if cell.max_gap_sec is None else _tenth(cell.max_gap_sec / 60),
        }
        for hour, cell in sorted(hour_cells(departures).items())
    ]


def pair_plans(plans: PlanByOperator, lows: Iterable[int]) -> list[dict[str, Any]]:
    """For each pair of neighbouring places starting at ordinal *lows*, each
    direction's passes by every readable operator merged into one timeline,
    and each operator's own, with the median planned running time. With no
    readable operator the count of passes is None, never zero."""
    out = []
    for low in lows:
        directions: dict[str, Any] = {}
        for direction in ("forward", "reverse"):
            mine = {agency_id: plan.pairs.get((low, direction)) for agency_id, plan in plans.items()}
            merged = sorted(sec for pair in mine.values() if pair is not None for sec in pair.departures)
            runs = sorted(sec for pair in mine.values() if pair is not None for sec in pair.runs)
            directions[direction] = {
                # Unknown, not zero, when no operator's timetable could be read.
                "departures": None
                if not plans
                else sum(len(p.departures) + p.untimed for p in mine.values() if p is not None),
                "hours": _merged_hours(merged),
                "run_min_median": _median_min(runs),
                "operators": [
                    {
                        "agency_id": agency_id,
                        "departures": len(pair.departures) + pair.untimed,
                        "hours": [
                            {"hour": h, "departures": c.departures}
                            for h, c in sorted(hour_cells(pair.departures).items())
                        ],
                        "run_min_median": _median_min(pair.runs),
                    }
                    for agency_id, pair in mine.items()
                    if pair is not None
                ],
            }
        out.append({"low": low, "directions": directions})
    return out


# Each point's place now: the place holding most of the stops its place held
# when the corridor was written, the lowest id in code-point order on a tie.
# A point none of whose stops has a place has no row.
RESOLVED_SQL = """
    SELECT DISTINCT ON (p.corridor_id, p.position) p.corridor_id, p.position, m.place_id
    FROM corridor_points p
    JOIN stop_place_members m USING (agency_id, stop_id)
    WHERE p.corridor_id = ANY($1::int[])
    GROUP BY p.corridor_id, p.position, m.place_id
    ORDER BY p.corridor_id, p.position, count(*) DESC, m.place_id COLLATE "C"
"""

_PLACES_SQL = """
    SELECT place_id, name_ja, ST_Y(geom) AS lat, ST_X(geom) AS lon FROM stop_places WHERE place_id = ANY($1::text[])
"""

_MEMBERS_SQL = """
    SELECT m.place_id, m.agency_id, a.agency_name, a.ingest_strategy, m.stop_id
    FROM stop_place_members m
    JOIN agencies a ON a.agency_id = m.agency_id AND a.deleted_at IS NULL
    WHERE m.place_id = ANY($1::text[])
    ORDER BY a.agency_name, m.agency_id, m.stop_id
"""


def _route_code_ch(route_id: str) -> str:
    """The route code of the timetable's *route_id* column, as the route catalog writes it."""
    return (
        f"if({route_id} IS NULL, NULL, "
        f"replaceRegexpOne(assumeNotNull({route_id}), {{pattern:String}}, {{replacement:String}}))"
    )


_AT_THE_STOPS = (
    f"SELECT trip_id, stop_sequence, stop_id, arrival_time FROM {static_archive.ARCHIVE} "
    "WHERE agency_id = {agency:Int32} AND content_hash = {content:String} AND has({stops:Array(String)}, stop_id)"
)

# Every trip running on any of the services that calls two or more times at
# the stops, one row each: its route code, its service and its calls there, in
# stop order, as (stop_id, departure in service-day seconds, arrival as the
# timetable writes it). A trip's every call is read, its last stop's and
# untimed ones included. The schedule is narrowed to those trips by trip_id,
# its sort key, before the join.
_TRIP_CALLS_SQL = f"""
    SELECT s.trip_id, any({_route_code_ch("s.route_id")}) AS route_code, any(assumeNotNull(s.service_type)) AS service,
           arrayMap(c -> (c.2, c.3, c.4), arraySort(c -> c.1, groupArray((st.stop_sequence, st.stop_id,
               {service_day_offset_ch("s.scheduled_sec")}, st.arrival_time)))) AS calls
    FROM {static_archive.SCHEDULE} AS s
    INNER JOIN ({_AT_THE_STOPS}) AS st ON st.trip_id = s.trip_id AND st.stop_sequence = s.stop_sequence
    WHERE s.agency_id = {{agency:Int32}} AND s.content_hash = {{content:String}}
      AND s.trip_id IN (SELECT DISTINCT trip_id FROM ({_AT_THE_STOPS}))
      AND s.service_type IS NOT NULL AND has({{services:Array(String)}}, assumeNotNull(s.service_type))
    GROUP BY s.trip_id
    HAVING count() >= 2
"""


# Each departure a typical day plans at the stops, counted by its day type's
# index, its stop and its route code.
_ROUTE_DEPARTURES_SQL = f"""
    SELECT dt, stop_id, {_route_code_ch("route_id")} AS route_code, toInt64(count())
    FROM ({stop_departures(trips=True, at_stops=True)})
    GROUP BY dt, stop_id, route_code
"""

# Each version and day type built for the agency: its typical day, NULL when
# the version cannot tell it.
_TYPICAL_DAYS_SQL = """
    SELECT d.static_version_id, d.content_hash, d.day_type, d.typical_day
    FROM agg_stop_supply_days d
    JOIN unnest($2::text[], $3::text[]) AS v(stem, content)
      ON v.stem = d.static_version_id AND v.content = d.content_hash
    WHERE d.agency_id = $1
"""

# The operator's departures by the routes at the stops, by (stop, route, date),
# over every service type and time band; counted is false where the row's
# on-time counts are NULL (a day built before the table kept them).
_ROUTE_OBSERVED_SQL = """
    SELECT stop_id, route_code, date, SUM(samples)::bigint, SUM(delay_sum)::bigint,
           SUM(on_time_count)::bigint, SUM(late5_count)::bigint, SUM(early_count)::bigint,
           bool_and(on_time_count IS NOT NULL AND late5_count IS NOT NULL AND early_count IS NOT NULL)
    FROM agg_route_stop_daily
    WHERE agency_id = $1 AND stop_id = ANY($2::text[]) AND route_code = ANY($3::text[])
      AND date BETWEEN $4 AND $5
    GROUP BY stop_id, route_code, date
"""


def _arrival(raw: str | None) -> int | None:
    """A timetable's arrival as ingest parses a departure, in service-day seconds."""
    sec = parse_departure_time(raw)[2]
    return None if sec is None else service_day_offset(sec)


async def resolve(conn, corridors: Mapping[int, int]) -> dict[int, list[str | None]]:
    """Each of *corridors* {id: number of points}'s place per point now, None
    where none can be found."""
    rows = await conn.fetch(RESOLVED_SQL, list(corridors))
    found = {(r["corridor_id"], r["position"]): r["place_id"] for r in rows}
    return {cid: [found.get((cid, position)) for position in range(n)] for cid, n in corridors.items()}


async def _place_names(conn, place_ids: Iterable[str]) -> dict[str, dict[str, Any]]:
    rows = await conn.fetch(_PLACES_SQL, sorted(set(place_ids)))
    return {r["place_id"]: dict(r) for r in rows}


def _point_rows(found: list[Point], places: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for point in found:
        place = places.get(point.place_id) if point.place_id is not None else None
        out.append(
            {
                "position": point.position,
                "place_id": point.place_id if place is not None else None,
                "state": point.state if place is not None or point.state != "ok" else "unresolved",
                "name": None if place is None else place["name_ja"],
                "lat": None if place is None else place["lat"],
                "lon": None if place is None else place["lon"],
            }
        )
    return out


async def points_now(conn, corridors: Mapping[int, int]) -> dict[int, list[dict[str, Any]]]:
    """Each of *corridors* {id: number of points}'s points as read now, in one snapshot."""
    async with conn.transaction(isolation="repeatable_read", readonly=True):
        resolved = await resolve(conn, corridors)
        places = await _place_names(conn, (p for ids in resolved.values() for p in ids if p is not None))
    return {cid: _point_rows(points(ids), places) for cid, ids in resolved.items()}


async def list_corridors(conn, *, place_id: str | None = None, active_only: bool = True) -> list[dict[str, Any]]:
    """The corridors by name, each with its points as read now; only those
    with a point at *place_id* when given."""
    async with conn.transaction(isolation="repeatable_read", readonly=True):
        rows = await conn.fetch(
            "SELECT id, name, cardinality(place_ids) AS n, active FROM corridors "
            "WHERE active OR NOT $1 ORDER BY name, id",
            active_only,
        )
        resolved = await resolve(conn, {r["id"]: r["n"] for r in rows})
        places = await _place_names(conn, (p for ids in resolved.values() for p in ids if p is not None))
    out = []
    for r in rows:
        ids = resolved[r["id"]]
        if place_id is not None and place_id not in ids:
            continue
        rows_of_points = _point_rows(points(ids), places)
        out.append({"id": r["id"], "name": r["name"], "active": r["active"], "points": rows_of_points})
    return out


async def _trip_calls(
    ch, agency_id: int, content: str, services: Iterable[str], stops: Mapping[str, int]
) -> list[TripCalls]:
    services = sorted(services)
    if not services or not stops:
        return []
    parameters = {
        "agency": agency_id,
        "content": content,
        "services": services,
        "stops": sorted(stops),
        "pattern": ROUTE_CODE_PATTERN,
        "replacement": ROUTE_CODE_REPLACEMENT,
    }
    rows = (await ch.query(_TRIP_CALLS_SQL, parameters=parameters)).result_rows
    return [
        TripCalls(
            route,
            [
                Call(stops[stop_id], None if sec is None else int(sec), _arrival(arrival))
                for stop_id, sec, arrival in calls
            ],
            service,
        )
        for _trip, route, service, calls in rows
    ]


class _Corridor(NamedTuple):
    """An active corridor as read now: its points, its places, the stops of
    every operator at them, and each operator's stops by the ordinal of
    their place."""

    id: int
    name: str
    found: list[Point]
    places: dict[str, dict[str, Any]]
    members: list[Any]
    agencies: dict[int, tuple[str, str | None]]
    stops: dict[int, dict[str, int]]


async def _resolved(conn, corridor_id: int) -> _Corridor | None:
    # One snapshot, so a rebuild of the places committing between the reads
    # cannot pair a point with another build's members.
    async with conn.transaction(isolation="repeatable_read", readonly=True):
        row = await conn.fetchrow(
            "SELECT id, name, cardinality(place_ids) AS n FROM corridors WHERE id = $1 AND active", corridor_id
        )
        if row is None:
            return None
        ids = (await resolve(conn, {corridor_id: row["n"]}))[corridor_id]
        places = await _place_names(conn, (p for p in ids if p is not None))
        members = await conn.fetch(_MEMBERS_SQL, sorted(places))
    found = points([p if p in places else None for p in ids])
    ordinal_of = {p.place_id: p.ordinal for p in found if p.ordinal is not None and p.state == "ok"}
    agencies = {m["agency_id"]: (m["agency_name"], m["ingest_strategy"]) for m in members}
    stops: dict[int, dict[str, int]] = {}
    for m in members:
        stops.setdefault(m["agency_id"], {})[m["stop_id"]] = ordinal_of[m["place_id"]]
    return _Corridor(row["id"], row["name"], found, places, list(members), agencies, stops)


class _Plans(NamedTuple):
    """One day type's reading of a corridor: each operator's status row (the
    supply map's, or CALENDAR_MISSING or READ_FAILED) and the plans read."""

    status_of: dict[int, dict[str, Any]]
    plans: dict[int, OperatorPlan]


async def _read_plans(
    conn, ch, corridors: Sequence[_Corridor], day: date, day_types: Sequence[SupplyDayType]
) -> dict[tuple[int, SupplyDayType], _Plans]:
    """Every operator's plan on each of *corridors* on a typical day of each
    of *day_types* of its version in force on *day*, keyed (corridor id, day
    type). Each operator's status is read once per day type and its kept
    calendar once, whatever the corridors; its trips once per corridor, over
    every day type's services together, and split by service."""
    agency_ids = sorted({a for c in corridors for a in c.agencies})
    status_of: dict[SupplyDayType, dict[int, dict[str, Any]]] = {}
    readable: dict[SupplyDayType, dict[int, tuple[str, str]]] = {}
    for day_type in day_types:
        statuses, readable[day_type] = await agency_statuses(conn, ch, day, day_type, agency_ids)
        status_of[day_type] = {s["agency_id"]: s for s in statuses}
    # The version in force on *day* is one whatever the day type; only the
    # typical day differs.
    versions = {a: v for found in readable.values() for a, v in found.items()}

    async def services_of(agency_id: int) -> dict[SupplyDayType, frozenset[str]] | str:
        """The services each readable day type's typical day runs, or
        CALENDAR_MISSING, or READ_FAILED."""
        try:
            kept = await static_archive.archived_calendar_async(ch, agency_id, *versions[agency_id])
            if kept is None:
                return CALENDAR_MISSING
            calendar = service_calendar(kept)
            return {
                day_type: calendar.running(date.fromisoformat(status_of[day_type][agency_id]["typical_day"]))
                for day_type in day_types
                if agency_id in readable[day_type]
            }
        except Exception:
            logger.exception(f"agency {agency_id}'s kept calendar could not be read")
            return READ_FAILED

    found_services = dict(zip(versions, await asyncio.gather(*(services_of(a) for a in versions)), strict=True))

    async def trips_of(corridor: _Corridor, agency_id: int) -> list[TripCalls] | str:
        services = found_services[agency_id]
        assert not isinstance(services, str)
        try:
            union = frozenset().union(*services.values())
            return await _trip_calls(ch, agency_id, versions[agency_id][1], union, corridor.stops[agency_id])
        except Exception:
            logger.exception(f"corridor {corridor.id}: agency {agency_id}'s timetable could not be read")
            return READ_FAILED

    out: dict[tuple[int, SupplyDayType], _Plans] = {}
    for corridor in corridors:
        # Only the ClickHouse reads run together; members' order is kept below.
        read = [a for a in corridor.agencies if isinstance(found_services.get(a), dict)]
        found_trips = dict(zip(read, await asyncio.gather(*(trips_of(corridor, a) for a in read)), strict=True))
        for day_type in day_types:
            rows: dict[int, dict[str, Any]] = {}
            plans: dict[int, OperatorPlan] = {}
            for agency_id in corridor.agencies:
                status = dict(status_of[day_type][agency_id])
                services = found_services.get(agency_id)
                trips = found_trips.get(agency_id)
                if agency_id in readable[day_type]:
                    if isinstance(services, str):
                        status["status"] = services
                    elif isinstance(trips, str):
                        status["status"] = trips
                    elif services is not None and trips is not None:
                        running = services[day_type]
                        plans[agency_id] = operator_plan(t for t in trips if t.service in running)
                rows[agency_id] = status
            out[(corridor.id, day_type)] = _Plans(rows, plans)
    return out


async def _planned(
    conn, ch, corridor: _Corridor, day: date, day_type: SupplyDayType
) -> tuple[list[dict[str, Any]], dict[int, OperatorPlan]]:
    """Each operator's planned row on a typical *day_type* of its version in
    force on *day*, in members' order, and the plans that could be read."""
    found = (await _read_plans(conn, ch, [corridor], day, [day_type]))[(corridor.id, day_type)]
    operators = []
    for agency_id, (name, _strategy) in corridor.agencies.items():
        status = found.status_of[agency_id]
        plan = found.plans.get(agency_id)
        operators.append(
            {
                "agency_id": agency_id,
                "agency_name": name,
                "planned": {
                    "status": status["status"],
                    "static_version_id": status["static_version_id"],
                    "typical_day": status["typical_day"] if plan is not None else None,
                    "trips": None if plan is None else plan.trips,
                    "untimed": None if plan is None else plan.untimed,
                    "hours": None if plan is None else [{"hour": h, "trips": n} for h, n in plan.hours.items()],
                    "routes": None if plan is None else plan.routes,
                },
            }
        )
    return operators, found.plans


def _combined_trips(plans: PlanByOperator) -> int | None:
    """Every readable operator's trips along the corridor; None, unknown and
    never zero, when no operator's can be read."""
    return sum(p.trips for p in plans.values()) if plans else None


def _could_run(corridor: _Corridor) -> list[int]:
    """The operators with stops at both ends of a pair of neighbouring
    places: those whose trips could run along the corridor, in members' order."""
    at_ordinal = {a: set(by_stop.values()) for a, by_stop in corridor.stops.items()}
    pairs = _pairs(corridor.found)
    return [a for a in corridor.agencies if any({x.ordinal, y.ordinal} <= at_ordinal[a] for x, y in pairs)]


async def read_corridor(
    conn, ch, corridor_id: int, day: date, day_type: SupplyDayType, first: date, last: date
) -> dict[str, Any] | None:
    """The active corridor's points, each operator's serving trips on a
    typical *day_type* of its version in force on *day*, every readable
    operator's together and between each pair of neighbouring places, and
    each operator's observed figures at each place its serving trips call at
    over [*first*, *last*]. None for no such active corridor."""
    corridor = await _resolved(conn, corridor_id)
    if corridor is None:
        return None
    found, agencies = corridor.found, corridor.agencies
    operators, plans = await _planned(conn, ch, corridor, day, day_type)
    neighbours = _pairs(found)
    lows = [a.ordinal for a, _ in neighbours if a.ordinal is not None]
    status_now = {o["agency_id"]: o["planned"]["status"] for o in operators}
    at_ordinal = {a: set(by_stop.values()) for a, by_stop in corridor.stops.items()}
    pairs = []
    for pair, (a, b) in zip(pair_plans(plans, lows), neighbours, strict=True):
        both = [x for x in agencies if {a.ordinal, b.ordinal} <= at_ordinal[x]]
        unread = [_unread(x, agencies, status_now) for x in both if x not in plans]
        for direction in pair["directions"].values():
            direction["not_read"] = unread
            if unread and not any(x in plans for x in both):
                direction["departures"] = None
        pairs.append({"from_position": a.position, "to_position": b.position, **pair})
    serving = {a: p.ordinals for a, p in plans.items()}
    routes_at = {a: p.routes_at for a, p in plans.items()}
    observed = []
    for point, rows in await _observed(conn, ch, corridor, serving, first, last, routes_at=routes_at):
        here = dict.fromkeys(m["agency_id"] for m in corridor.members if m["place_id"] == point.place_id)
        unread = [_unread(a, agencies, status_now) for a in here if a not in plans]
        observed.append({"position": point.position, "place_id": point.place_id, "operators": rows, "not_read": unread})
    return {
        "id": corridor.id,
        "name": corridor.name,
        "min_consecutive_places": MIN_CONSECUTIVE_PLACES,
        "date": day.isoformat(),
        "day_type": day_type,
        "from": first.isoformat(),
        "to": last.isoformat(),
        "points": _point_rows(found, corridor.places),
        "operators": operators,
        "combined": {
            "hours": corridor_hours(plans),
            "trips": _combined_trips(plans),
            "excluded": [o["agency_id"] for o in operators if o["agency_id"] not in plans],
        },
        "pairs": pairs,
        "observed": observed,
    }


async def _touching(conn, agency_id: int) -> list[tuple[int, bool]]:
    """The active corridors, by name, that *agency_id* has stops at two
    neighbouring points of now, or had when the corridor was written at two
    consecutive points one of which no longer resolves or now repeats an
    earlier one (:data:`BREAKING_STATES`), so a break between the operator's
    own places does not hide the corridor. Each with whether only such a
    break keeps it."""
    async with conn.transaction(isolation="repeatable_read", readonly=True):
        rows = await conn.fetch("SELECT id, cardinality(place_ids) AS n FROM corridors WHERE active ORDER BY name, id")
        resolved = await resolve(conn, {r["id"]: r["n"] for r in rows})
        held = {
            r["place_id"]
            for r in await conn.fetch(
                "SELECT DISTINCT place_id FROM stop_place_members WHERE agency_id = $1 AND place_id = ANY($2::text[])",
                agency_id,
                sorted({p for ids in resolved.values() for p in ids if p is not None}),
            )
        }
        written = {
            (r["corridor_id"], r["position"])
            for r in await conn.fetch(
                "SELECT DISTINCT corridor_id, position FROM corridor_points WHERE agency_id = $1", agency_id
            )
        }
    out = []
    for r in rows:
        found = points(resolved[r["id"]])
        now = any(a.place_id in held and b.place_id in held for a, b in _pairs(found))
        then = any(
            (r["id"], p.position) in written
            and (r["id"], p.position + 1) in written
            and BREAKING_STATES & {p.state, found[p.position + 1].state}
            for p in found[:-1]
        )
        if now or then:
            out.append((r["id"], then and not now))
    return out


async def council_corridors(conn, ch, agency_id: int, day: date, first: date, last: date) -> list[dict[str, Any]]:
    """The active corridors *agency_id* runs along, by name and never by a
    figure, for its council report.

    A corridor is listed when the operator has stops at two neighbouring
    places of it and either its trips run along it on a typical day of some
    day type or its timetable cannot be read on one (so whether it runs there
    is unknown); or when a break between two of the operator's own places
    when the corridor was written leaves it no such pair now
    (:func:`_touching`), while it still has stops at one of its places. For
    each day type, on the typical day of each operator's version in force on
    *day*: every readable operator's trips together, the operator's own, and
    its share of them. The share is None, never a guess, while the
    operator's plan or that of any operator with stops at two neighbouring
    places cannot be read, since the total would leave the unread trips out.
    The operator's own observed figures are read only at the places its
    trips along the corridor call at, as the corridor screen reads them; the
    other operators running along it are named and nothing of theirs is
    read."""
    touching = await _touching(conn, agency_id)
    found = [(c, across) for cid, across in touching if (c := await _resolved(conn, cid)) is not None]
    # With no stop at any of a broken corridor's places now, the operator
    # runs along none of it as read: there is nothing of its own to show.
    found = [(c, across) for c, across in found if agency_id in c.agencies]
    plans_of = await _read_plans(conn, ch, [c for c, _ in found], day, DAY_TYPES)
    feeds: dict[int, FeedCounts] = {}
    out = []
    for corridor, across_break in found:
        could_run = _could_run(corridor)
        planned = []
        running: set[int] = set()
        ordinals: frozenset[int] = frozenset()
        unknown = False
        for day_type in DAY_TYPES:
            status_of, plans = plans_of[(corridor.id, day_type)]
            own = plans.get(agency_id)
            combined = _combined_trips(plans)
            status = {a: row["status"] for a, row in status_of.items()}
            not_read = [_unread(a, corridor.agencies, status) for a in could_run if a not in plans]
            share = None
            if own is not None and combined and not not_read:
                share = float(_tenth(own.trips * 100 / combined))
            planned.append(
                {
                    "day_type": day_type,
                    "trips": combined,
                    "own_trips": None if own is None else own.trips,
                    "own_share_pct": share,
                    "not_read": not_read,
                }
            )
            running |= {a for a, plan in plans.items() if plan.trips}
            if own is None:
                unknown = unknown or agency_id in could_run
            else:
                ordinals |= own.ordinals
        if not (across_break or unknown or agency_id in running):
            continue
        observed = await _observed(conn, ch, corridor, {agency_id: ordinals}, first, last, feeds) if ordinals else []
        out.append(
            {
                "id": corridor.id,
                "name": corridor.name,
                "points": _point_rows(corridor.found, corridor.places),
                "broken": any(p.state in BREAKING_STATES for p in corridor.found),
                "planned": planned,
                "observed": [
                    {"position": point.position, "place_id": point.place_id, "observed": rows[0]["observed"]}
                    for point, rows in observed
                    if rows
                ],
                "others": [
                    {"agency_id": a, "agency_name": corridor.agencies[a][0]}
                    for a in corridor.agencies
                    if a in running and a != agency_id
                ],
            }
        )
    return out


def _neighbours(a: Point, b: Point) -> bool:
    return a.state == "ok" and b.state == "ok" and a.ordinal is not None and b.ordinal == a.ordinal + 1


def _pairs(found: Sequence[Point]) -> list[tuple[Point, Point]]:
    """Each pair of neighbouring points along the corridor, a merged point
    standing for the one it merged into."""
    ok = [p for p in found if p.state == "ok"]
    return [(a, b) for a, b in pairwise(ok) if _neighbours(a, b)]


def _unread(agency_id: int, agencies: Mapping[int, tuple[str, str | None]], status: Mapping[int, str]) -> dict:
    return {"agency_id": agency_id, "agency_name": agencies[agency_id][0], "status": status[agency_id]}


class _RouteReads(NamedTuple):
    """An operator's departures by route at its stops along a corridor over a
    period. ``observed`` by (stop, route, date), None where the day's on-time
    counts are not kept; ``planned`` by the typical day of each version in
    force and day type built (``typical``), by (stop, route), for those
    whose services could be read."""

    observed: dict[tuple[str, str, date], ObservedDay | None]
    segments: list[tuple[date, date, str, str]]
    typical: dict[tuple[str, str, str], date | None]
    planned: dict[tuple[str, str, str], dict[tuple[str, str | None], int]]


async def _route_departures(
    ch, agency_id: int, version: tuple[str, str], days: Mapping[str, date | None], stops: Sequence[str]
) -> dict[str, dict[tuple[str, str | None], int]]:
    """The departures *version* plans at *stops* on each day type's typical
    day of *days*, by (stop, route), as agg_stop_supply_hourly counts them;
    none for a version that keeps no calendar or whose read failed, which
    leaves its plan unknown, never zero."""
    try:
        kept = await static_archive.archived_calendar_async(ch, agency_id, *version)
        if kept is None:
            return {}
        calendar = service_calendar(kept)
        known = {dt: day for dt, day in days.items() if day is not None}
        out: dict[str, dict[tuple[str, str | None], int]] = {dt: {} for dt in known}
        services = [sorted(calendar.running(known[dt])) if dt in known else [] for dt in DAY_TYPES]
        if not any(services) or not stops:
            return out
        parameters = {
            "agency": agency_id,
            "content": version[1],
            "services": services,
            "stops": sorted(stops),
            "pattern": ROUTE_CODE_PATTERN,
            "replacement": ROUTE_CODE_REPLACEMENT,
        }
        for index, stop_id, route, n in (await ch.query(_ROUTE_DEPARTURES_SQL, parameters=parameters)).result_rows:
            out[DAY_TYPES[index - 1]][(stop_id, route)] = int(n)
        return out
    except Exception:
        logger.exception(f"agency {agency_id}'s departures by route could not be read")
        return {}


async def _route_reads(
    conn, ch, agency_id: int, stops: Sequence[str], routes: Sequence[str], first: date, last: date
) -> _RouteReads:
    rows = await conn.fetch(_ROUTE_OBSERVED_SQL, agency_id, sorted(stops), sorted(routes), first, last)
    observed = {(r[0], r[1], r[2]): ObservedDay(*(int(v) for v in r[3:8])) if r[8] else None for r in rows}
    segments = await in_force(ch, agency_id)
    versions = sorted({(stem, content) for start, end, stem, content in segments if start <= last and end >= first})
    typical = {
        (r["static_version_id"], r["content_hash"], r["day_type"]): r["typical_day"]
        for r in await conn.fetch(_TYPICAL_DAYS_SQL, agency_id, [v[0] for v in versions], [v[1] for v in versions])
    }

    def days_of(version: tuple[str, str]) -> dict[str, date | None]:
        return {dt: day for (stem, content, dt), day in typical.items() if (stem, content) == version}

    found = await asyncio.gather(*(_route_departures(ch, agency_id, v, days_of(v), stops) for v in versions))
    planned = {
        (*version, dt): by for version, by_type in zip(versions, found, strict=True) for dt, by in by_type.items()
    }
    return _RouteReads(observed, segments, typical, planned)


def _serving_at(
    reads: _RouteReads,
    *,
    ingest_strategy: str | None,
    stops: Iterable[str],
    routes: Iterable[str],
    first: date,
    last: date,
    through: date | None,
    clamp_pct: float | None,
) -> dict[str, Any]:
    """The figures of the operator's departures by *routes* alone at its
    *stops* of one place, judged as the place's own are
    (:func:`pipeline.reports.places.observed_at`). A day whose on-time counts
    are not kept is left out of the observed days and the planned ones
    alike, and counted in ``uncounted_days``."""
    here, wanted = frozenset(stops), frozenset(routes)
    if not wanted:
        return {"routes": [], "observed": None, "uncounted_days": 0}
    observed: dict[date, ObservedDay] = {}
    uncounted: set[date] = set()
    for (stop, route, day), seen in reads.observed.items():
        if stop not in here or route not in wanted:
            continue
        if seen is None:
            uncounted.add(day)
        elif (before := observed.get(day)) is None:
            observed[day] = seen
        else:
            observed[day] = ObservedDay(*(a + b for a, b in zip(before, seen, strict=True)))
    plans = {
        key: DayPlan(reads.typical[key], sum(n for (stop, route), n in by.items() if stop in here and route in wanted))
        for key, by in reads.planned.items()
    }
    period = (first + timedelta(days=i) for i in range((last - first).days + 1))
    figures = observed_figures(
        ingest_strategy=ingest_strategy,
        observed={day: v for day, v in observed.items() if day not in uncounted},
        planned=planned_by_day((day for day in period if day not in uncounted), reads.segments, plans),
        through=through,
        clamp_pct=clamp_pct,
    )
    return {"routes": sorted(wanted), "observed": figures, "uncounted_days": len(uncounted)}


async def _observed(
    conn,
    ch,
    corridor: _Corridor,
    serving: Mapping[int, frozenset[int]],
    first: date,
    last: date,
    feeds: dict[int, FeedCounts] | None = None,
    routes_at: Mapping[int, Mapping[int, Sequence[str]]] | None = None,
) -> list[tuple[Point, list[dict[str, Any]]]]:
    """For each place, each operator of *serving* (the ordinals its serving
    trips call at) that calls there, with its figures at the place exactly
    as the place's own screen reads them: judged through the newest day any
    operator at the place was observed, whichever of them are read. *feeds*,
    each operator's feed counts over the period, is filled as they are read,
    so a caller reading several corridors reads each operator's once. With
    *routes_at*, each operator's routes of its serving trips calling at each
    ordinal, each row also carries ``serving``: the figures of those routes
    alone at the place (:func:`_serving_at`)."""
    through_each = await observed_through_each(conn, list(corridor.agencies), first, last)
    feeds = {} if feeds is None else feeds
    reads: dict[int, _RouteReads] = {}
    out: list[tuple[Point, list[dict[str, Any]]]] = []
    for point in (p for p in corridor.found if p.state == "ok"):
        at = [m for m in corridor.members if m["place_id"] == point.place_id]
        here = list(dict.fromkeys(m["agency_id"] for m in at))
        calling = [a for a in here if a in serving and point.ordinal in serving[a]]
        rows = []
        through = max((through_each[a] for a in here if a in through_each), default=None)
        for agency_id in calling:
            if agency_id not in feeds:
                feeds[agency_id] = await feed_counts(conn, agency_id, first, last)
            name, strategy = corridor.agencies[agency_id]
            agency_stops = [m["stop_id"] for m in at if m["agency_id"] == agency_id]
            figures = await observed_at(
                conn, ch, agency_id, strategy, agency_stops, first, last, through, feeds[agency_id]
            )
            row = {"agency_id": agency_id, "agency_name": name, "observed": figures}
            if routes_at is not None:
                by_ordinal = routes_at.get(agency_id, {})
                if agency_id not in reads:
                    every = sorted({r for codes in by_ordinal.values() for r in codes})
                    reads[agency_id] = await _route_reads(
                        conn, ch, agency_id, list(corridor.stops[agency_id]), every, first, last
                    )
                feed = feeds[agency_id]
                row["serving"] = _serving_at(
                    reads[agency_id],
                    ingest_strategy=strategy,
                    stops=agency_stops,
                    routes=by_ordinal.get(point.ordinal, []) if point.ordinal is not None else [],
                    first=first,
                    last=last,
                    through=through,
                    clamp_pct=comparability.clamp_pct(feed.clamped, feed.raw),
                )
            rows.append(row)
        out.append((point, rows))
    return out

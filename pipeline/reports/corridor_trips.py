"""How often a corridor's serving trips (pipeline.reports.corridors) run on
time along it, operator by operator.

**The figure.** A trip-day is one serving trip on one service date. Its
share is how many of its departures at the corridor's places were on time,
by the stop-level definition every on-time figure uses (the default window),
and the operator's figure is the mean of those shares over its trip-days in
the period. Each trip-day counts once however many places it calls at, so a
trip calling at five places weighs no more than one calling at two: the
figure answers how a rider's trip along the corridor goes, where the place
figures answer how a place's departures go. The departures are
trip_departures', the stop events analyze files with their trip and call,
which only a strategy whose trip_ids are the timetable's produces; any other
operator is ``unmatched``.

**Which departures count.** Only a trip's calls on its serving runs, as the
corridor defines them: a call at a corridor stop before the trip joins the
corridor or after it leaves it does not count, and a place the trip turns
back at counts once. The serving calls are those of the timetable version in
force on the trip-day's date (:func:`pipeline.reports.stop_supply.in_force`),
and a departure counts only where its stop sequence and stop are one of that
version's serving calls, so a row filed against another version's sequences
is never read by this one's. A trip-day none of whose serving calls was
observed is no trip-day.

**Gate.** The figure is judged as the place figures are
(:func:`pipeline.reports.places.observed_figures`), with trip-days in place
of departures: coverage is the trip-days observed of the serving trips the
timetables plan, each version read on its typical day of each date's day
type, through the newest day any of the corridor's operators was observed;
the interval counts trip-days as its sample size. A version whose calendar
is not kept, or cannot be read, leaves its days' plans unknown, and a failed
read of the operator's timetables, departures or feed counts leaves the
operator ``read_failed`` rather than a figure from part of them. Nothing is pooled
across operators.
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Any, Literal, NamedTuple

from pipeline import perf, static_archive
from pipeline.cache import async_lru_cache, cache_briefly
from pipeline.ch_aggregates import TRIP_DEPARTURES
from pipeline.reports import comparability
from pipeline.reports.comparability import assess, ci_half_width_as_printed, trips_matchable
from pipeline.reports.corridors import (
    _AT_THE_STOPS,
    _TYPICAL_DAYS_SQL,
    MIN_CONSECUTIVE_PLACES,
    _could_run,
    _resolved,
    _runs,
)
from pipeline.reports.places import DayPlan, feed_counts, figures_shown, observed_through, planned_by_day
from pipeline.reports.rankings import DEFAULT_EARLY_TOLERANCE_SEC, DEFAULT_LATE_TOLERANCE_SEC
from pipeline.reports.stop_supply import in_force, version_on
from pipeline.timetable_sampling import service_calendar

logger = logging.getLogger(__name__)

TripStatus = Literal["ok", "unmatched", "no_timetable", "read_failed"]

#: A call of a trip as the timetable and trip_departures both key it: its
#: stop sequence and its stop.
ServingCall = tuple[int, str]

# Every trip of the version with a service calling at the stops often enough
# to serve the corridor: its service and its calls there in stop order, as
# (stop sequence, stop id). A trip without a service is never planned, so it is
# not read as observed either.
_SERVING_CALLS_SQL = f"""
    SELECT s.trip_id, any(assumeNotNull(s.service_type)) AS service,
           arraySort(c -> c.1, groupArray((st.stop_sequence, st.stop_id))) AS calls
    FROM {static_archive.SCHEDULE} AS s
    INNER JOIN ({_AT_THE_STOPS}) AS st ON st.trip_id = s.trip_id AND st.stop_sequence = s.stop_sequence
    WHERE s.agency_id = {{agency:Int32}} AND s.content_hash = {{content:String}}
      AND s.trip_id IN (SELECT DISTINCT trip_id FROM ({_AT_THE_STOPS}))
      AND s.service_type IS NOT NULL
    GROUP BY s.trip_id
    HAVING count() >= {MIN_CONSECUTIVE_PLACES}
"""

# Each trip-date's departures at the stops. Read by stop rather than by the
# serving trips' ids, which can run to thousands; the agency's partitions of
# the period are scanned either way.
_TRIP_DEPARTURES_SQL = f"""
    SELECT trip_id, date, groupArray((stop_sequence, stop_id, dep_delay))
    FROM {TRIP_DEPARTURES}
    WHERE agency_id = {{agency:Int32}} AND date BETWEEN {{first:Date}} AND {{last:Date}}
      AND has({{stops:Array(String)}}, stop_id)
    GROUP BY trip_id, date
"""


class _CallsAt(NamedTuple):
    ordinal: int
    calls: tuple[ServingCall, ...]


def serving_calls(calls: Iterable[tuple[int, int, str]], k: int = MIN_CONSECUTIVE_PLACES) -> frozenset[ServingCall]:
    """A trip's calls on its serving runs along the corridor, from its
    *calls* at the corridor's stops in stop order as (ordinal, stop
    sequence, stop id): every call of each visit to a place on a run of *k*
    or more neighbouring places, calls in a row at one place's stops being
    one visit (:func:`pipeline.reports.corridors.trip_on_corridor`). Empty
    for a trip that does not serve the corridor."""
    visits: list[_CallsAt] = []
    for ordinal, sequence, stop_id in calls:
        if visits and visits[-1].ordinal == ordinal:
            visits[-1] = _CallsAt(ordinal, (*visits[-1].calls, (sequence, stop_id)))
        else:
            visits.append(_CallsAt(ordinal, ((sequence, stop_id),)))
    return frozenset(call for run, _ in _runs(visits) if len(run) >= k for visit in run for call in visit.calls)


def _on_time(delay: int) -> bool:
    early = DEFAULT_EARLY_TOLERANCE_SEC
    return (early is None or -early <= delay) and delay <= DEFAULT_LATE_TOLERANCE_SEC


class TripDay(NamedTuple):
    """One serving trip on one service date: its serving calls observed, and
    how many of them were on time."""

    day: date
    calls: int
    on_time: int


def trip_day(day: date, departures: Iterable[tuple[int, str, int]], serving: frozenset[ServingCall]) -> TripDay | None:
    """The trip-day of a trip's *departures* on *day*, as (stop sequence,
    stop id, delay in seconds), at its *serving* calls; None when none of
    them was observed."""
    counted = [delay for sequence, stop_id, delay in departures if (sequence, stop_id) in serving]
    if not counted:
        return None
    return TripDay(day, len(counted), sum(1 for delay in counted if _on_time(delay)))


def _mean_pct(total: Fraction, n: int) -> Decimal:
    """*total* of *n* as a percentage to a tenth, half up from the exact value."""
    return Decimal(math.floor(total * 1000 / n + Fraction(1, 2))).scaleb(-1)


def trip_figures(
    *,
    ingest_strategy: str | None,
    trip_days: Sequence[TripDay],
    planned: Mapping[date, int | None],
    through: date | None,
    clamp_pct: float | None,
) -> dict[str, Any]:
    """An operator's figure over *trip_days* against the serving trips
    *planned* on each date, judged by the gate as the place figures are
    (:func:`pipeline.reports.places.observed_figures`), trip-days standing
    for departures, and withheld unless :func:`figures_shown`."""
    readable = {day: n for day, n in planned.items() if n is not None}
    unreadable = not readable and any(n is None for n in planned.values())
    samples = len(trip_days)
    shares = sum((Fraction(t.on_time, t.calls) for t in trip_days), Fraction(0))
    covered = {day for day in readable if through is not None and day <= through}
    gate = assess(
        ingest_strategy=ingest_strategy,
        observed_trips=sum(1 for t in trip_days if t.day in covered),
        coverage_planned_trips=None if unreadable else sum(readable[day] for day in covered),
        on_time_count=float(shares),
        samples=samples,
        clamp_pct=clamp_pct,
    )
    shown = figures_shown(gate.comparable_reason)
    half = None if gate.ci_low is None or gate.ci_high is None else ci_half_width_as_printed(gate.ci_low, gate.ci_high)
    return {
        "samples": samples,
        "days": len({t.day for t in trip_days}),
        "calls": sum(t.calls for t in trip_days),
        "shown": shown,
        "reason": gate.comparable_reason,
        "on_time_pct": _mean_pct(shares, samples) if shown else None,
        "ci_low": gate.ci_low if shown else None,
        "ci_high": gate.ci_high if shown else None,
        "ci_half_width": half,
        "observed_trips": gate.observed_trips,
        "coverage_planned_trips": gate.coverage_planned_trips,
        "planned_trips": None if unreadable else sum(readable.values()),
        "delivered_missing": "unreadable" if unreadable else None,
        "coverage_pct": gate.coverage_pct,
        "clamp_pct": clamp_pct,
    }


#: A version's serving trips by trip_id: each one's service and serving calls.
ServingTrips = dict[str, tuple[str, frozenset[ServingCall]]]


async def _serving_trips(ch, agency_id: int, content: str, stops: Mapping[str, int]) -> ServingTrips:
    parameters = {"agency": agency_id, "content": content, "stops": sorted(stops)}
    out: ServingTrips = {}
    for trip_id, service, calls in (await ch.query(_SERVING_CALLS_SQL, parameters=parameters)).result_rows:
        found = serving_calls((stops[stop_id], int(sequence), stop_id) for sequence, stop_id in calls)
        if found:
            out[trip_id] = (service, found)
    return out


async def _version_plans(
    ch, agency_id: int, version: tuple[str, str], days: Mapping[str, date | None], trips: ServingTrips
) -> dict[tuple[str, str, str], DayPlan]:
    """The serving trips *version* plans on each day type's typical day of
    *days*; none for a version that keeps no calendar or whose calendar
    cannot be read, which leaves its plan unknown, never zero."""
    try:
        kept = await static_archive.archived_calendar_async(ch, agency_id, *version)
    except Exception:
        logger.exception(f"agency {agency_id}'s kept calendar could not be read for its corridor trips")
        cache_briefly()
        return {}
    if kept is None:
        return {}
    calendar = service_calendar(kept)
    out: dict[tuple[str, str, str], DayPlan] = {}
    for day_type, typical in days.items():
        running = calendar.running(typical) if typical is not None else frozenset()
        out[(*version, day_type)] = DayPlan(typical, sum(1 for service, _ in trips.values() if service in running))
    return out


@async_lru_cache(maxsize=64, ttl_seconds=300, agency_arg="agency_id")
async def _operator_trips(
    agency_id: int,
    conn,
    ch,
    *,
    strategy: str | None,
    stops: tuple[tuple[str, int], ...],
    first: date,
    last: date,
    through: date | None,
) -> tuple[TripStatus, dict[str, Any] | None]:
    if not trips_matchable(strategy):
        return "unmatched", None
    at = dict(stops)
    try:
        segments = await in_force(ch, agency_id)
        versions = sorted({(stem, content) for start, end, stem, content in segments if start <= last and end >= first})
        if not versions:
            return "no_timetable", None
        contents = sorted({content for _, content in versions})
        found = await asyncio.gather(*(_serving_trips(ch, agency_id, c, at) for c in contents))
        serving = dict(zip(contents, found, strict=True))
        parameters = {"agency": agency_id, "first": first, "last": last, "stops": sorted(at)}
        rows = (await ch.query(_TRIP_DEPARTURES_SQL, parameters=parameters)).result_rows
        typical = await conn.fetch(_TYPICAL_DAYS_SQL, agency_id, [v[0] for v in versions], [v[1] for v in versions])
        feed = await feed_counts(conn, agency_id, first, last)
    except Exception:
        logger.exception(f"agency {agency_id}'s trips along a corridor could not be read")
        cache_briefly()
        return "read_failed", None

    def days_of(version: tuple[str, str]) -> dict[str, date | None]:
        return {
            r["day_type"]: r["typical_day"] for r in typical if (r["static_version_id"], r["content_hash"]) == version
        }

    plans: dict[tuple[str, str, str], DayPlan] = {}
    for by_version in await asyncio.gather(
        *(_version_plans(ch, agency_id, v, days_of(v), serving[v[1]]) for v in versions)
    ):
        plans |= by_version
    trip_days = []
    for trip_id, day, departures in rows:
        version = version_on(segments, day)
        trip = serving[version[1]].get(trip_id) if version is not None and version[1] in serving else None
        if trip is None:
            continue
        found_day = trip_day(day, ((int(s), stop_id, int(d)) for s, stop_id, d in departures), trip[1])
        if found_day is not None:
            trip_days.append(found_day)
    period = (first + timedelta(days=i) for i in range((last - first).days + 1))
    return "ok", trip_figures(
        ingest_strategy=strategy,
        trip_days=trip_days,
        planned=planned_by_day(period, segments, plans),
        through=through,
        clamp_pct=comparability.clamp_pct(feed.clamped, feed.raw),
    )


@perf.timed("reports.corridor_trips")
async def read_corridor_trips(conn, ch, corridor_id: int, first: date, last: date) -> dict[str, Any] | None:
    """Each operator whose trips could run along the active corridor, in
    members' order, with its status and its figure over [*first*, *last*]
    when read. None for no such active corridor."""
    corridor = await _resolved(conn, corridor_id)
    if corridor is None:
        return None
    through = await observed_through(conn, list(corridor.agencies), first, last)
    operators = []
    for agency_id in _could_run(corridor):
        name, strategy = corridor.agencies[agency_id]
        status, figures = await _operator_trips(
            agency_id,
            conn,
            ch,
            strategy=strategy,
            stops=tuple(sorted(corridor.stops[agency_id].items())),
            first=first,
            last=last,
            through=through,
        )
        operators.append({"agency_id": agency_id, "agency_name": name, "status": status, "observed": figures})
    return {
        "id": corridor.id,
        "name": corridor.name,
        "min_consecutive_places": MIN_CONSECUTIVE_PLACES,
        "from": first.isoformat(),
        "to": last.isoformat(),
        "operators": operators,
    }

"""Corridors: an ordered run of places read across every operator serving it
(pipeline.reports.corridors). Outside any agency's scope, read-only."""

from datetime import date, datetime, timezone
from typing import Annotated, Literal

import asyncpg
from clickhouse_connect.driver.asyncclient import AsyncClient
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from api.deps import get_ch, get_conn
from api.middleware.ratelimit import DEFAULT_LIMIT, limiter
from api.range import clamp_range_ctx, last_closed_jst_day
from api.routers.network import COMPARABILITY_THRESHOLDS, ComparabilityThresholds
from api.routers.places import PLACE_ID_MAX_LEN, OperatorObserved, observed_definition
from api.routers.segments import SlowZoneThresholds, TimeBand, _round
from pipeline.reports.comparability import ComparableReason
from pipeline.reports.corridor_segments import StretchStatus, read_corridor_segments
from pipeline.reports.corridor_trips import TripStatus, read_corridor_trips
from pipeline.reports.corridors import list_corridors, read_corridor
from pipeline.reports.definition import DefinitionMeta, forget_stale_builds
from pipeline.reports.slow_zones import (
    MIN_SCHEDULED_SEC,
    MIN_SLOW_WEEKS,
    MIN_WEEK_SAMPLES,
    SLOW_EXCESS_SEC,
    SlowZoneDayType,
)
from pipeline.service_day import service_date_of
from pipeline.stop_supply import SupplyDayType

router = APIRouter(prefix="/api/corridors", tags=["corridors"])


class CorridorPoint(BaseModel):
    position: int
    # The place the point's stops are in now; None when none is
    # (pipeline.reports.corridors.points names the states).
    place_id: str | None
    state: str
    name: str | None
    lat: float | None
    lon: float | None


class CorridorSummary(BaseModel):
    id: int
    name: str
    points: list[CorridorPoint]


class CorridorList(BaseModel):
    corridors: list[CorridorSummary]


class TripHour(BaseModel):
    hour: int
    trips: int


CorridorStatus = Literal["ok", "no_timetable", "not_built", "unknown_day", "calendar_missing", "read_failed"]


class NotRead(BaseModel):
    """An operator with stops here whose plan is not read, by its status."""

    agency_id: int
    agency_name: str
    status: CorridorStatus


class CorridorPlanned(BaseModel):
    # Whether its timetable can be read for the date and day type
    # (pipeline.reports.stop_supply.AgencyStatus), "calendar_missing" when no
    # calendar is kept for its version, or "read_failed" when reading it
    # failed; only "ok" has trips, and an operator that is "ok"
    # with no trip along the corridor has trips 0.
    status: CorridorStatus
    static_version_id: str | None
    typical_day: str | None
    trips: int | None
    # Serving trips no call of whose first run along the corridor has a time,
    # counted in trips but in no hour.
    untimed: int | None
    hours: list[TripHour] | None
    routes: list[str] | None


class CorridorOperator(BaseModel):
    agency_id: int
    agency_name: str
    planned: CorridorPlanned
    # The on-time definition, the timetables and sources over the period, and
    # the operator's prediction validation; None without an observed day at
    # any place of the corridor.
    definition: DefinitionMeta | None = None


class CorridorCombined(BaseModel):
    hours: list[TripHour]
    # None when no operator's timetable can be read: unknown, not zero.
    trips: int | None
    # Operators whose timetable cannot be read for the date and day type,
    # left out of every combined figure rather than counted as zero.
    excluded: list[int]


class PairHour(BaseModel):
    hour: int
    departures: int
    interval_min: float
    longest_gap_min: float | None


class OperatorHour(BaseModel):
    hour: int
    departures: int


class PairOperator(BaseModel):
    agency_id: int
    departures: int
    hours: list[OperatorHour]
    run_min_median: float | None


class PairDirection(BaseModel):
    # None when no operator with stops at both places can be read: unknown, not zero.
    departures: int | None
    # Operators with stops at both places whose plan is not read.
    not_read: list[NotRead]
    hours: list[PairHour]
    run_min_median: float | None
    operators: list[PairOperator]


class PairDirections(BaseModel):
    # forward runs in the corridor's order, from the pair's first place;
    # reverse against it, from its second.
    forward: PairDirection
    reverse: PairDirection


class CorridorPair(BaseModel):
    from_position: int
    to_position: int
    directions: PairDirections


class ServingObserved(BaseModel):
    # By route code: the routes the operator's serving trips calling at the
    # place run on, on the typical day of the plan read.
    routes: list[str]
    # Every departure of those routes at the place, judged as the place's own
    # figures are; their trips that turn short of the corridor or leave it on
    # a branch are in it too, so it is no part of the place's figures and can
    # count more departures. None when no serving trip there names a route.
    observed: OperatorObserved | None
    # Days of the period whose on-time counts are not kept for those routes,
    # left out of the observed days and the planned ones alike.
    uncounted_days: int


class PlaceOperatorObserved(BaseModel):
    agency_id: int
    agency_name: str
    observed: OperatorObserved
    serving: ServingObserved


class PlaceObserved(BaseModel):
    position: int
    place_id: str
    # By operator name: each one a serving trip of which calls at the place,
    # with every departure of its at the place, as the place's screen reads it.
    operators: list[PlaceOperatorObserved]
    # Operators with stops at the place whose plan is not read, so whether
    # their trips run along the corridor is unknown.
    not_read: list[NotRead]


class CorridorResponse(BaseModel):
    id: int
    name: str
    min_consecutive_places: int
    date: str
    day_type: SupplyDayType
    from_: str = Field(serialization_alias="from")
    to: str
    points: list[CorridorPoint]
    # By operator name, never by a figure.
    operators: list[CorridorOperator]
    combined: CorridorCombined
    pairs: list[CorridorPair]
    observed: list[PlaceObserved]
    comparability: ComparabilityThresholds


class CouncilCorridorDay(BaseModel):
    day_type: SupplyDayType
    # Every readable operator's trips along the corridor on its typical day;
    # None when none can be read: unknown, not zero.
    trips: int | None
    # The report's agency's own; None when its timetable cannot be read.
    own_trips: int | None
    # own_trips of trips; None while the agency's or any operator's in
    # not_read leaves the total short of trips no one could read, or when no
    # operator has a trip along it that day.
    own_share_pct: float | None
    # Operators with stops at two neighbouring places whose plan is not
    # read, the report's agency included.
    not_read: list[NotRead]


class CouncilCorridorObserved(BaseModel):
    position: int
    place_id: str
    # The report's agency's own figures at the place, as the corridor screen
    # reads them: every departure of its there, its other routes included.
    observed: OperatorObserved


class OperatorName(BaseModel):
    agency_id: int
    agency_name: str


class CouncilCorridor(BaseModel):
    id: int
    name: str
    points: list[CorridorPoint]
    # A point unresolved or repeated, which breaks the corridor there.
    broken: bool
    # In weekday, saturday, sunday_holiday order.
    planned: list[CouncilCorridorDay]
    # Each place the agency's trips along the corridor call at.
    observed: list[CouncilCorridorObserved]
    # The other operators whose trips run along it, by name and nothing else.
    others: list[OperatorName]


class CouncilCorridors(BaseModel):
    """The council report's corridor section
    (pipeline.reports.corridors.council_corridors)."""

    # Each operator's timetable version in force on this date is read on its
    # typical day of each day type.
    date: str
    min_consecutive_places: int
    # By name, never by a figure; None when they could not be read, which
    # says nothing of whether the agency runs along any.
    corridors: list[CouncilCorridor] | None
    # The stamp of the agency's observed figures here, which read the
    # default on-time window; None without an observed day at any place.
    definition: DefinitionMeta | None = None
    comparability: ComparabilityThresholds = COMPARABILITY_THRESHOLDS


class StretchOperator(BaseModel):
    """One operator's running time on a stretch in one direction, over its
    stop pairs running directly between the two places. The figures are the
    newest complete week's, None unless ``status`` is "read";
    ``samples`` is that week's runs, None without one. ``slow_weeks`` is
    the newest weeks slow in a row by the slow-zone rule."""

    agency_id: int
    agency_name: str
    status: StretchStatus
    # Set when status is "unavailable" (pipeline.strategies.static_join.CoverageGap).
    unavailable_reason: str | None
    last_checked: str | None
    value_basis: str
    samples: int | None
    run_p50_sec: float | None
    scheduled_run_sec: float | None
    excess_sec: float | None
    slow_weeks: int
    # The routes with an observed run in the newest week.
    routes: list[str]


class StretchDirection(BaseModel):
    # Each operator with stops at both places, by name, never by a figure.
    operators: list[StretchOperator]


class StretchDirections(BaseModel):
    forward: StretchDirection
    reverse: StretchDirection


class CorridorStretch(BaseModel):
    from_position: int
    to_position: int
    directions: StretchDirections


class CorridorSegmentsResponse(BaseModel):
    """``weeks`` are the Mondays of the complete weeks read, oldest first."""

    id: int
    name: str
    day_type: SlowZoneDayType
    time_band: TimeBand
    weeks: list[date]
    thresholds: SlowZoneThresholds
    points: list[CorridorPoint]
    stretches: list[CorridorStretch]


class TripShareObserved(BaseModel):
    """An operator's serving trips along the corridor over the period
    (pipeline.reports.corridor_trips): ``samples`` trip-days, one serving
    trip on one service date with a departure observed at one of its calls
    along the corridor, over ``days`` dates and judged at ``calls``
    departures. ``on_time_pct`` is the mean over trip-days of each one's
    share of on-time departures there, each trip-day counted once."""

    samples: int
    days: int
    calls: int
    # Whether the figures below pass the gate's checks on this operator's
    # trip-days; when not, reason names the first check failed and the
    # on-time figures are None.
    shown: bool
    reason: ComparableReason | None
    on_time_pct: float | None
    # The interval counts trip-days as its sample size.
    ci_low: float | None
    ci_high: float | None
    ci_half_width: float | None
    # Trip-days observed of serving trips planned on the readable days
    # through the newest day any of the corridor's operators was observed,
    # beside the whole period's readable plan; both plans None when no day's
    # can be read, which delivered_missing then says.
    observed_trips: int | None
    coverage_planned_trips: int | None
    planned_trips: int | None
    delivered_missing: Literal["unreadable"] | None
    coverage_pct: float | None
    clamp_pct: float | None


class CorridorTripOperator(BaseModel):
    agency_id: int
    agency_name: str
    # "unmatched" when its feed's trip_ids are not the timetable's, so no
    # departure is filed with its trip; "no_timetable" when no version is in
    # force over the period; "read_failed" when reading its timetables,
    # departures or feed counts failed. Only "ok" has observed.
    status: TripStatus
    observed: TripShareObserved | None
    # The on-time definition, the timetables and sources over the period, and
    # the operator's prediction validation; None without an observed trip-day.
    definition: DefinitionMeta | None = None


class CorridorTripsResponse(BaseModel):
    id: int
    name: str
    min_consecutive_places: int
    from_: str = Field(serialization_alias="from")
    to: str
    # Each operator whose trips could run along the corridor, by name, never
    # by a figure; nothing is pooled across them.
    operators: list[CorridorTripOperator]
    comparability: ComparabilityThresholds


@router.get("", response_model=CorridorList)
@limiter.limit(DEFAULT_LIMIT)
async def corridors(
    request: Request,
    place_id: Annotated[str | None, Query(max_length=PLACE_ID_MAX_LEN)] = None,
    conn: asyncpg.Connection = Depends(get_conn),
) -> CorridorList:
    """The active corridors by name; only those with a point at *place_id* when given."""
    found = await list_corridors(conn, place_id=place_id)
    return CorridorList(corridors=[CorridorSummary(id=c["id"], name=c["name"], points=c["points"]) for c in found])


@router.get("/{corridor_id}", response_model=CorridorResponse, responses={404: {"description": "No such corridor"}})
@limiter.limit(DEFAULT_LIMIT)
async def corridor(
    request: Request,
    corridor_id: int,
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
    day: date | None = Query(None, alias="date"),
    day_type: SupplyDayType = Query("weekday"),
    from_: str | None = Query(None, alias="from"),
    to: str | None = Query(None),
) -> CorridorResponse:
    """The corridor's points, each operator's serving trips on a typical
    *day_type* of its timetable in force on *date* (today's service date by
    default), every readable operator's together and between each pair of
    neighbouring places, and each operator's own observed figures at each
    place over [from, to] (the default period by default), and those of its
    serving routes alone there, gated and stamped one by one."""
    ctx = clamp_range_ctx(from_=from_, to=to)
    day = day or service_date_of(datetime.now(timezone.utc))
    await forget_stale_builds(conn)
    found = await read_corridor(conn, ch, corridor_id, day, day_type, ctx.from_date, ctx.to_date)
    if found is None:
        raise HTTPException(status_code=404, detail="no such corridor")
    seen = {
        o["agency_id"]
        for place in found["observed"]
        for o in place["operators"]
        if o["observed"]["days"] or (o["serving"]["observed"] or {}).get("days")
    }
    for operator in found["operators"]:
        if operator["agency_id"] in seen:
            operator["definition"] = await observed_definition(conn, operator["agency_id"], ctx.from_date, ctx.to_date)
    found["from_"] = found.pop("from")
    return CorridorResponse(**found, comparability=COMPARABILITY_THRESHOLDS)


@router.get(
    "/{corridor_id}/slow-segments",
    response_model=CorridorSegmentsResponse,
    responses={404: {"description": "No such corridor"}},
)
@limiter.limit(DEFAULT_LIMIT)
async def corridor_segments(
    request: Request,
    corridor_id: int,
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
    time_band: TimeBand = Query("morning", description="The band of the scheduled departure from the first place."),
    day_type: SlowZoneDayType = Query("weekday", description="Dates by the calendar: weekdays, or 土日祝."),
) -> CorridorSegmentsResponse:
    """Each stretch between neighbouring places of the corridor, in each
    direction, with every operator's running time over the timetable in the
    complete weeks ending by the last closed day and its slow streak, side
    by side and never pooled."""
    found = await read_corridor_segments(
        conn, ch, corridor_id, last_day=last_closed_jst_day(), day_type=day_type, time_band=time_band
    )
    if found is None:
        raise HTTPException(status_code=404, detail="no such corridor")
    for stretch in found["stretches"]:
        for direction in stretch["directions"].values():
            for operator in direction["operators"]:
                for key in ("run_p50_sec", "scheduled_run_sec", "excess_sec"):
                    operator[key] = _round(operator[key])
    return CorridorSegmentsResponse(
        **found,
        thresholds=SlowZoneThresholds(
            excess_sec=SLOW_EXCESS_SEC,
            min_scheduled_sec=MIN_SCHEDULED_SEC,
            min_weeks=MIN_SLOW_WEEKS,
            min_samples=MIN_WEEK_SAMPLES,
        ),
    )


@router.get(
    "/{corridor_id}/trips",
    response_model=CorridorTripsResponse,
    responses={404: {"description": "No such corridor"}},
)
@limiter.limit(DEFAULT_LIMIT)
async def corridor_trips(
    request: Request,
    corridor_id: int,
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
    from_: str | None = Query(None, alias="from"),
    to: str | None = Query(None),
) -> CorridorTripsResponse:
    """How often each operator's serving trips ran on time along the
    corridor over [from, to] (the default period by default): each trip-day's
    share of on-time departures at its calls along the corridor, averaged
    over its trip-days, gated and stamped one operator at a time."""
    ctx = clamp_range_ctx(from_=from_, to=to)
    await forget_stale_builds(conn)
    found = await read_corridor_trips(conn, ch, corridor_id, ctx.from_date, ctx.to_date)
    if found is None:
        raise HTTPException(status_code=404, detail="no such corridor")
    for operator in found["operators"]:
        if (operator["observed"] or {}).get("samples"):
            operator["definition"] = await observed_definition(conn, operator["agency_id"], ctx.from_date, ctx.to_date)
    found["from_"] = found.pop("from")
    return CorridorTripsResponse(**found, comparability=COMPARABILITY_THRESHOLDS)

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
from api.range import clamp_range_ctx
from api.routers.network import COMPARABILITY_THRESHOLDS, ComparabilityThresholds
from api.routers.places import PLACE_ID_MAX_LEN, OperatorObserved
from pipeline.reports.corridors import list_corridors, read_corridor
from pipeline.reports.definition import DefinitionMeta, forget_stale_builds, resolve_definition_meta, stamp_build
from pipeline.reports.rankings import DEFAULT_EARLY_TOLERANCE_SEC, DEFAULT_LATE_TOLERANCE_SEC
from pipeline.reports.schedule_revision import read_schedule_days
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


class PlaceOperatorObserved(BaseModel):
    agency_id: int
    agency_name: str
    observed: OperatorObserved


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
    place over [from, to] (the default period by default), gated and stamped
    one by one."""
    ctx = clamp_range_ctx(from_=from_, to=to)
    day = day or service_date_of(datetime.now(timezone.utc))
    await forget_stale_builds(conn)
    found = await read_corridor(conn, ch, corridor_id, day, day_type, ctx.from_date, ctx.to_date)
    if found is None:
        raise HTTPException(status_code=404, detail="no such corridor")
    meta = resolve_definition_meta("on_time", DEFAULT_EARLY_TOLERANCE_SEC, DEFAULT_LATE_TOLERANCE_SEC)
    seen = {o["agency_id"] for place in found["observed"] for o in place["operators"] if o["observed"]["days"]}
    for operator in found["operators"]:
        if operator["agency_id"] in seen:
            schedule = await read_schedule_days(conn, operator["agency_id"], ctx.from_date, ctx.to_date)
            operator["definition"] = await stamp_build(conn, meta, operator["agency_id"], schedule)
    found["from_"] = found.pop("from")
    return CorridorResponse(**found, comparability=COMPARABILITY_THRESHOLDS)

"""Places: one stop as every operator serving it sees it
(pipeline.reports.places). Outside any agency's scope, read-only."""

from datetime import date, datetime, timezone
from typing import Annotated, Literal

import asyncpg
from clickhouse_connect.driver.asyncclient import AsyncClient
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from api.deps import get_ch, get_conn
from api.middleware.ratelimit import DEFAULT_LIMIT, limiter
from api.range import MAX_STOP_ID_LEN, clamp_range_ctx
from api.routers.network import COMPARABILITY_THRESHOLDS, ComparabilityThresholds
from pipeline.reports.comparability import ComparableReason
from pipeline.reports.definition import DefinitionMeta, forget_stale_builds, resolve_definition_meta, stamp_build
from pipeline.reports.places import place_of_stop, read_place, search_places
from pipeline.reports.rankings import DEFAULT_EARLY_TOLERANCE_SEC, DEFAULT_LATE_TOLERANCE_SEC
from pipeline.reports.schedule_revision import read_schedule_days
from pipeline.reports.stop_supply import AgencyStatus
from pipeline.service_day import service_date_of
from pipeline.stop_supply import SupplyDayType

router = APIRouter(prefix="/api/places", tags=["places"])

# The longest place id a request may name, well above the ids
# pipeline.stop_places makes, so a malformed one is refused before a query.
PLACE_ID_MAX_LEN = 64
_SEARCH_LEN = 64


class PlaceHit(BaseModel):
    place_id: str
    name: str | None
    agencies: list[str]
    operators: int = Field(description="Operators serving the place; two may share one name in agencies.")
    stops: int


class PlaceSearch(BaseModel):
    places: list[PlaceHit]
    truncated: bool = Field(description="More places matched than the search returns.")


class PlaceOfStop(BaseModel):
    place_id: str


class PlaceMember(BaseModel):
    agency_id: int
    agency_name: str
    stop_id: str
    # False for a stop a static load has removed since the places were built,
    # which then has no name or position.
    in_timetable: bool
    stop_name: str | None
    lat: float | None
    lon: float | None
    # stops.txt's platform_code; null where the feed leaves it empty.
    platform_code: str | None


class PlannedHour(BaseModel):
    hour: int
    departures: int


class OperatorPlanned(BaseModel):
    # Whether its timetable can be read for the date and day type; only "ok"
    # has hours.
    status: AgencyStatus
    static_version_id: str | None
    typical_day: str | None
    departures: int | None
    hours: list[PlannedHour] | None


class OperatorObserved(BaseModel):
    samples: int
    days: int
    # Whether the figures below pass the gate's checks on this operator's
    # data; when not, reason names the first check failed and the on-time and
    # delay figures are None.
    shown: bool
    reason: ComparableReason | None
    on_time: int | None
    on_time_pct: float | None
    ci_low: float | None
    ci_high: float | None
    # The on-time interval's half-width as printed, shown with the figures
    # withheld too, so a ci_wide reason quotes it without the bounds.
    ci_half_width: float | None
    avg_delay_min: float | None
    observed_trips: int | None
    # The plan coverage divides by (the readable days through the newest day
    # observed at the place) and the whole period's readable plan, both None
    # when no day's plan can be read, which delivered_missing then says.
    coverage_planned_trips: int | None
    planned_trips: int | None
    delivered_missing: Literal["unreadable"] | None
    coverage_pct: float | None
    clamp_pct: float | None


class PlaceOperator(BaseModel):
    agency_id: int
    agency_name: str
    stop_ids: list[str]
    planned: OperatorPlanned
    observed: OperatorObserved
    # The on-time definition, the timetables and sources over the period, and
    # the operator's prediction validation; None without an observed day.
    definition: DefinitionMeta | None = None


class CombinedHour(BaseModel):
    hour: int
    departures: int
    interval_min: float
    # Between two consecutive departures of the hour, every operator's
    # departure times together; None with one departure, or while any
    # readable operator's departure times are unread.
    longest_gap_min: float | None


class GapsUnread(BaseModel):
    agency_id: int
    reason: Literal["read_failed", "calendar_missing"]


class PlaceCombined(BaseModel):
    hours: list[CombinedHour]
    # Operators whose timetable cannot be read for the date and day type,
    # left out of the combined hours rather than counted as zero.
    excluded: list[int]
    # Readable operators whose departure times could not be read, so no
    # hour's longest wait is told.
    gaps_unread: list[GapsUnread]


class PlaceResponse(BaseModel):
    place_id: str
    name: str | None
    name_en: str | None
    lat: float
    lon: float
    date: str
    day_type: SupplyDayType
    from_: str = Field(serialization_alias="from")
    to: str
    observed_through: str | None
    members: list[PlaceMember]
    # By operator name, never by a figure.
    operators: list[PlaceOperator]
    combined: PlaceCombined
    # The thresholds each operator's gate applied, so a withheld figure's
    # reason quotes the one it missed.
    comparability: ComparabilityThresholds


@router.get("", response_model=PlaceSearch)
@limiter.limit(DEFAULT_LIMIT)
async def places_search(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=_SEARCH_LEN)],
    conn: asyncpg.Connection = Depends(get_conn),
) -> PlaceSearch:
    """The places whose name or whose stops' names hold *q*, those served by
    more operators first."""
    text = q.strip()
    if not text:
        raise HTTPException(status_code=422, detail="q must not be blank")
    found = await search_places(conn, text)
    return PlaceSearch(places=[PlaceHit(**hit) for hit in found["places"]], truncated=found["truncated"])


@router.get(
    "/of-stop",
    response_model=PlaceOfStop,
    responses={404: {"description": "The stop has no place, or its operator is deleted"}},
)
@limiter.limit(DEFAULT_LIMIT)
async def place_of_a_stop(
    request: Request,
    agency_id: int,
    stop_id: Annotated[str, Query(min_length=1, max_length=MAX_STOP_ID_LEN)],
    conn: asyncpg.Connection = Depends(get_conn),
) -> PlaceOfStop:
    """The place an operator's stop belongs to."""
    found = await place_of_stop(conn, agency_id, stop_id)
    if found is None:
        raise HTTPException(status_code=404, detail="no place for this stop")
    return PlaceOfStop(place_id=found)


async def observed_definition(conn: asyncpg.Connection, agency_id: int, first: date, last: date) -> DefinitionMeta:
    """The stamp of an operator's observed figures at a place over [*first*,
    *last*], which always read the default on-time window."""
    meta = resolve_definition_meta("on_time", DEFAULT_EARLY_TOLERANCE_SEC, DEFAULT_LATE_TOLERANCE_SEC)
    return await stamp_build(conn, meta, agency_id, await read_schedule_days(conn, agency_id, first, last))


@router.get("/{place_id}", response_model=PlaceResponse, responses={404: {"description": "No such place"}})
@limiter.limit(DEFAULT_LIMIT)
async def place(
    request: Request,
    place_id: Annotated[str, Path(max_length=PLACE_ID_MAX_LEN)],
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
    day: date | None = Query(None, alias="date"),
    day_type: SupplyDayType = Query("weekday"),
    from_: str | None = Query(None, alias="from"),
    to: str | None = Query(None),
) -> PlaceResponse:
    """The place's stops, each operator's planned departures per hour on a
    typical *day_type* of its timetable in force on *date* (today's service
    date by default), every readable operator's together with their average
    interval, and each operator's own observed figures over [from, to] (the
    default period by default), gated and stamped one by one."""
    ctx = clamp_range_ctx(from_=from_, to=to)
    day = day or service_date_of(datetime.now(timezone.utc))
    await forget_stale_builds(conn)
    found = await read_place(conn, ch, place_id, day, day_type, ctx.from_date, ctx.to_date)
    if found is None:
        raise HTTPException(status_code=404, detail="no such place")
    for operator in found["operators"]:
        if operator["observed"]["days"]:
            operator["definition"] = await observed_definition(conn, operator["agency_id"], ctx.from_date, ctx.to_date)
    found["from_"] = found.pop("from")
    return PlaceResponse(**found, comparability=COMPARABILITY_THRESHOLDS)

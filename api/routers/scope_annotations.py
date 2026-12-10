"""``GET /api/places/{place_id}/annotations`` and
``GET /api/corridors/{corridor_id}/annotations``: the annotations that qualify
the figures at a place or along a corridor (pipeline.reports.place_annotations).
Public, outside any agency's scope."""

from __future__ import annotations

from datetime import date
from typing import Annotated

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel

from api.deps import get_conn, get_locale
from api.middleware.ratelimit import DEFAULT_LIMIT, limiter
from api.routers.annotations import AnnotationOut, AnnotationThresholds, clamp_annotation_range
from api.routers.places import PLACE_ID_MAX_LEN
from pipeline.reports.annotations import FEED_GAP_SHARE, HEAVY_RAIN_PRECIP_MM, AnnotationKind
from pipeline.reports.place_annotations import (
    ScopedAnnotations,
    corridor_stops,
    place_stops,
    read_scoped_annotations,
)
from pipeline.weather import attribution as weather_attribution

router = APIRouter(tags=["annotations"])


class ScopedAnnotationOut(AnnotationOut):
    # The operators the mark belongs to; empty for a holiday.
    agency_ids: list[int]
    # The serving routes a route-scoped note or alert names, sorted.
    routes: list[str]


class ScopedAgency(BaseModel):
    agency_id: int
    name: str


class ScopedFailureOut(BaseModel):
    agency_id: int
    kind: AnnotationKind


class ScopedAnnotationsResponse(BaseModel):
    annotations: list[ScopedAnnotationOut]
    # Every operator read, so a mark can tell whether it names them all.
    agencies: list[ScopedAgency]
    from_date: date
    to_date: date
    thresholds: AnnotationThresholds
    weather_attribution: str | None
    # Reads that failed and are missing from `annotations`, by operator.
    failed: list[ScopedFailureOut]


def _response(found: ScopedAnnotations, from_date: date, to_date: date, locale: str) -> ScopedAnnotationsResponse:
    return ScopedAnnotationsResponse(
        annotations=[
            ScopedAnnotationOut(**i.annotation._asdict(), agency_ids=list(i.agency_ids), routes=list(i.routes))
            for i in found.annotations
        ],
        agencies=[ScopedAgency(agency_id=a, name=n) for a, n in found.agencies],
        from_date=from_date,
        to_date=to_date,
        thresholds=AnnotationThresholds(heavy_rain_mm=HEAVY_RAIN_PRECIP_MM, feed_gap_share=FEED_GAP_SHARE),
        weather_attribution=(
            weather_attribution(locale)
            if any(i.annotation.kind == "weather_extreme" for i in found.annotations)
            else None
        ),
        failed=[ScopedFailureOut(agency_id=f.agency_id, kind=f.kind) for f in found.failed],
    )


@router.get(
    "/api/places/{place_id}/annotations",
    response_model=ScopedAnnotationsResponse,
    responses={404: {"description": "No such place"}},
)
@limiter.limit(DEFAULT_LIMIT)
async def place_annotations(
    request: Request,
    place_id: Annotated[str, Path(max_length=PLACE_ID_MAX_LEN)],
    from_: Annotated[date, Query(alias="from")],
    to: date,
    conn: asyncpg.Connection = Depends(get_conn),
    locale: str = Depends(get_locale),
) -> ScopedAnnotationsResponse:
    """Every annotation overlapping [from, to] for the operators at the place,
    clamped as the agency endpoint clamps it."""
    from_date, to_date = clamp_annotation_range(from_, to)
    stops = await place_stops(conn, place_id)
    if stops is None:
        raise HTTPException(status_code=404, detail="no such place")
    return _response(await read_scoped_annotations(conn, stops, from_date, to_date), from_date, to_date, locale)


@router.get(
    "/api/corridors/{corridor_id}/annotations",
    response_model=ScopedAnnotationsResponse,
    responses={404: {"description": "No such active corridor"}},
)
@limiter.limit(DEFAULT_LIMIT)
async def corridor_annotations(
    request: Request,
    corridor_id: int,
    from_: Annotated[date, Query(alias="from")],
    to: date,
    conn: asyncpg.Connection = Depends(get_conn),
    locale: str = Depends(get_locale),
) -> ScopedAnnotationsResponse:
    """Every annotation overlapping [from, to] for the operators at the
    corridor's places, clamped as the agency endpoint clamps it."""
    from_date, to_date = clamp_annotation_range(from_, to)
    stops = await corridor_stops(conn, corridor_id)
    if stops is None:
        raise HTTPException(status_code=404, detail="no such corridor")
    return _response(await read_scoped_annotations(conn, stops, from_date, to_date), from_date, to_date, locale)

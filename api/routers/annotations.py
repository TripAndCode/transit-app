"""``GET /api/{agency_id}/annotations``: the annotations an agency's trend
charts draw over a date range (pipeline.reports.annotations). Public, like the
charts; admins write the manual notes through api/routers/admin_annotations.py."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from api.deps import get_agency, get_conn, get_locale
from api.middleware.ratelimit import DEFAULT_LIMIT, limiter
from api.range import MAX_RANGE_DAYS
from pipeline.reports.annotations import (
    FEED_GAP_SHARE,
    HEAVY_RAIN_PRECIP_MM,
    AnnotationKind,
    AnnotationScope,
    read_annotations,
)
from pipeline.weather import attribution as weather_attribution

router = APIRouter(prefix="/api/{agency_id}", tags=["annotations"])

ROUTE_CODE_MAX_LEN = 128


class AnnotationOut(BaseModel):
    kind: AnnotationKind
    start_date: date
    end_date: date
    scope: AnnotationScope
    scope_id: str | None
    title: str | None
    body: str | None
    value: float | None
    id: int | None


class AnnotationThresholds(BaseModel):
    heavy_rain_mm: float
    feed_gap_share: float


class AnnotationsResponse(BaseModel):
    annotations: list[AnnotationOut]
    from_date: date
    to_date: date
    # The rules the automatic kinds were judged by, so a chart can state them.
    thresholds: AnnotationThresholds
    # The weather source's attribution, which travels with any weather_extreme
    # mark; None when there is none.
    weather_attribution: str | None
    # Kinds whose read failed and are missing from `annotations`.
    failed_kinds: list[AnnotationKind]


@router.get("/annotations", response_model=AnnotationsResponse)
@limiter.limit(DEFAULT_LIMIT)
async def get_annotations(
    request: Request,
    from_: Annotated[date, Query(alias="from")],
    to: date,
    route: Annotated[str | None, Query(min_length=1, max_length=ROUTE_CODE_MAX_LEN)] = None,
    agency_id: int = Depends(get_agency),
    conn: asyncpg.Connection = Depends(get_conn),
    locale: str = Depends(get_locale),
) -> AnnotationsResponse:
    """Every annotation overlapping [from, to]. A range wider than the reports
    allow is clamped at its start, as theirs is (api.range.get_range_ctx)."""
    if to < from_:
        raise HTTPException(status_code=422, detail="from must not be after to")
    from_date = max(from_, to - timedelta(days=MAX_RANGE_DAYS - 1))
    found, failed = await read_annotations(conn, agency_id, from_date, to, route)
    return AnnotationsResponse(
        annotations=[AnnotationOut(**a._asdict()) for a in found],
        from_date=from_date,
        to_date=to,
        thresholds=AnnotationThresholds(heavy_rain_mm=HEAVY_RAIN_PRECIP_MM, feed_gap_share=FEED_GAP_SHARE),
        weather_attribution=(weather_attribution(locale) if any(a.kind == "weather_extreme" for a in found) else None),
        failed_kinds=failed,
    )

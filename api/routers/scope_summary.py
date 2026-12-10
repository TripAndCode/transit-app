"""``GET /api/{agency_id}/scope/summary``: the data the scope controls draw,
and ``GET /api/{agency_id}/scope/coverage``: how many of a period's days the
feed holds data on.

See :mod:`pipeline.reports.scope_summary` for what each summary section covers
and which condition it deliberately ignores, and
:mod:`pipeline.reports.feed_coverage` for what a day without data is.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from api.deps import get_agency, get_conn
from api.middleware.ratelimit import DEFAULT_LIMIT, limiter
from api.range import RangeCtx, ctx_payload, get_range_ctx, last_closed_jst_day
from api.routers.reports import ReportCtx, scope_early
from api.scope_applied import scope_applied
from pipeline.day_types import DayType
from pipeline.reports.feed_coverage import compute_scope_coverage
from pipeline.reports.rankings import EarlyTolerance, on_time_window
from pipeline.reports.scope_summary import compute_scope_summary

router = APIRouter(prefix="/api/{agency_id}", tags=["scope"])

# The aggregate holds (date, route, service) rows, so the hour of day, the
# stop and the direction are not representable. The tolerance curve answers
# `late` rather than being filtered by it; `early` bounds the curve.
_SCOPE_SUMMARY_SCOPE = scope_applied("from", "to", "dow", "service", "routes", "early")
# Coverage counts calendar days, so a weekday or timetable filter never reads
# as missing data.
_SCOPE_COVERAGE_SCOPE = scope_applied("from", "to")


class ScopeDay(BaseModel):
    date: date
    avg_min: float
    samples: int


class ScopeWeekday(BaseModel):
    dow: str
    avg_min: float
    samples: int


class ScopeRoute(BaseModel):
    route_code: str
    avg_min: float
    samples: int


class ScopeTolerance(BaseModel):
    late_sec: int
    on_time_pct: float


class ScopeSummaryResponse(BaseModel):
    earliest: date | None
    latest: date | None
    # The first day `days` covers, so a client draws the window the server
    # chose instead of re-deriving it.
    window_from: date | None
    days: list[ScopeDay]
    weekdays: list[ScopeWeekday]
    routes: list[ScopeRoute]
    tolerance: list[ScopeTolerance]
    # The agency's day-type buckets over the period and the `days` strip
    # together, in display order (pipeline.day_types):
    # weekday / saturday / sunday_holiday, or weekday / weekend_holiday.
    day_types: list[DayType]
    # The dates from `window_from` to `latest` the agency's feed holds no
    # data on, by the same rule as /scope/coverage.
    feed_missing: list[date]
    ctx: ReportCtx
    scope_applied: dict[str, bool]


class ScopeCoverageResponse(BaseModel):
    days: int
    observed_days: int
    first_observed: date | None
    last_observed: date | None
    missing: list[date]
    # Days after the last closed day: no data can have arrived for them yet.
    pending: list[date]
    ctx: ReportCtx
    scope_applied: dict[str, bool]


@router.get("/scope/summary", response_model=ScopeSummaryResponse)
@limiter.limit(DEFAULT_LIMIT)
async def scope_summary(
    request: Request,
    agency_id: int = Depends(get_agency),
    ctx: RangeCtx = Depends(get_range_ctx),
    early: EarlyTolerance = Depends(scope_early),
    conn: asyncpg.Connection = Depends(get_conn),
) -> dict[str, Any]:
    early_sec, _ = on_time_window(None, early, None)
    body = await compute_scope_summary(agency_id, ctx, conn, early_sec=early_sec)
    return {**body, "ctx": ReportCtx.model_validate(ctx_payload(ctx)), "scope_applied": _SCOPE_SUMMARY_SCOPE}


@router.get("/scope/coverage", response_model=ScopeCoverageResponse)
@limiter.limit(DEFAULT_LIMIT)
async def scope_coverage(
    request: Request,
    agency_id: int = Depends(get_agency),
    ctx: RangeCtx = Depends(get_range_ctx),
    conn: asyncpg.Connection = Depends(get_conn),
) -> dict[str, Any]:
    body = await compute_scope_coverage(
        agency_id, ctx.from_date, ctx.to_date, conn, closed_through=last_closed_jst_day()
    )
    return {**body, "ctx": ReportCtx.model_validate(ctx_payload(ctx)), "scope_applied": _SCOPE_COVERAGE_SCOPE}

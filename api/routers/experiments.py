"""Experiments (実証運行): each treated and control route read before, during
and after an admin's named period (pipeline.reports.experiments). Outside any
agency's scope, read-only."""

from datetime import date, datetime, timezone
from typing import Annotated, Any, Literal

import asyncpg
from clickhouse_connect.driver.asyncclient import AsyncClient
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from api.deps import get_ch, get_conn, get_locale
from api.middleware.ratelimit import DEFAULT_LIMIT, limiter
from api.office_files import LAYOUT_QUERY_DESCRIPTION, OFFICE_MEDIA_TYPES, resolve_layout, workbook_response
from api.range import last_closed_jst_day
from api.routers.network import COMPARABILITY_THRESHOLDS, ComparabilityThresholds, feed_credits
from pipeline.reports import experiments as report
from pipeline.reports.definition import (
    DefinitionMeta,
    forget_stale_builds,
    format_definition_footnotes,
    resolve_definition_meta,
    stamp_build,
)
from pipeline.reports.experiment_layout import DEFAULT_LAYOUT as EXPERIMENT_LAYOUT
from pipeline.reports.experiment_layout import experiment_document
from pipeline.reports.monitoring import places_built
from pipeline.reports.rankings import DEFAULT_PRESET, ON_TIME_PRESETS
from pipeline.reports.schedule_revision import read_schedule_days
from pipeline.reports.stop_supply import FIRST_HOUR, LAST_HOUR

router = APIRouter(prefix="/api/experiments", tags=["experiments"])

Preset = Literal["standard_m1_p5", "legacy_60s"]


class ExperimentSummary(BaseModel):
    id: int
    name: str
    start_date: date
    end_date: date


class ExperimentList(BaseModel):
    experiments: list[ExperimentSummary]


class ExperimentPeriod(BaseModel):
    key: report.PeriodKey
    from_: date = Field(serialization_alias="from")
    # The last date read: the period's own, or the last closed day while it
    # runs on (status "partial"); requested_to is always the period's own.
    to: date
    requested_to: date
    status: report.PeriodStatus
    days: int


class Cell(BaseModel):
    """One route over one period. The on-time and delay figures and their
    bounds are None unless shown; reason then names the gate's first failed
    check, or zero_delay_feed. on_time_ci_half_width is the one exception: it
    stays with the figures withheld, so a ci_wide reason quotes the width the
    gate judged. Planned trips and the service-delivered share stand on their
    own reasons. None is unknown, never zero."""

    samples: int
    days_observed: int
    shown: bool
    reason: str | None
    on_time_pct: float | None
    on_time_ci_low: float | None
    on_time_ci_high: float | None
    on_time_ci_half_width: float | None
    avg_delay_min: float | None
    avg_delay_ci_low: float | None
    avg_delay_ci_high: float | None
    observed_trips: int | None
    coverage_planned_trips: int | None
    coverage_pct: float | None
    clamp_pct: float | None
    planned_trips: int | None
    plan_days: int
    planned_trips_per_day: float | None
    planned_reason: str | None
    service_delivered_pct: float | None
    service_delivered_ci_low: float | None
    service_delivered_ci_high: float | None
    service_delivered_reason: str | None


class ExperimentRouteRow(BaseModel):
    route_code: str
    # The loaded timetable's names, which frontend/src/api/routeDisplayName.ts
    # turns into the one label every screen gives a route; None for a route it
    # has retired.
    route_short_name: str | None
    route_long_name: str | None
    role: report.Role
    # Keyed by period; None for a period not defined or not started.
    cells: dict[report.PeriodKey, Cell | None]


class ExperimentOperator(BaseModel):
    agency_id: int
    agency_name: str
    routes: list[ExperimentRouteRow]
    # The on-time definition, method and timetables over the periods read,
    # stamped for this operator alone, and the same as the printed footnote
    # lines, in the request's language.
    definition: DefinitionMeta | None = None
    footnotes: list[str] = []


class RouteRef(BaseModel):
    agency_id: int
    route_code: str


class Difference(BaseModel):
    value: float | None
    ci_low: float | None
    ci_high: float | None
    reason: report.DiffReason | None


class ExperimentPair(BaseModel):
    treated: RouteRef
    control: RouteRef
    same_operator: bool
    # From the pre-period to each later period, per figure (report.DIFFERENCES).
    differences: dict[report.PeriodKey, dict[str, Difference]]


class HubStop(BaseModel):
    agency_id: int
    stop_id: str


class HubCell(BaseModel):
    # None when any day of the period is unknown (unknown_days by reason).
    gap_hours_per_day: float | None
    days: int
    unknown_days: dict[str, int]


class ExperimentHub(BaseModel):
    # The place holding most of the kept stops now; None when none does.
    place_id: str | None
    name: str | None
    stops: list[HubStop]
    cells: dict[report.PeriodKey, HubCell | None]


class ExperimentResponse(BaseModel):
    id: int
    name: str
    start_date: date
    end_date: date
    pre_days: int
    post_days: int | None
    preset: Preset
    early_tolerance_sec: int | None
    late_tolerance_sec: int
    from_hour: int
    to_hour: int
    gap_threshold_min: int
    min_interval_days: int
    periods: list[ExperimentPeriod]
    operators: list[ExperimentOperator]
    pairs: list[ExperimentPair]
    hub: ExperimentHub | None
    comparability: ComparabilityThresholds = COMPARABILITY_THRESHOLDS


@router.get("", response_model=ExperimentList)
@limiter.limit(DEFAULT_LIMIT)
async def experiments(request: Request, conn: asyncpg.Connection = Depends(get_conn)) -> ExperimentList:
    """The active experiments, newest period first."""
    rows = await conn.fetch(
        "SELECT id, name, start_date, end_date FROM experiments WHERE active ORDER BY start_date DESC, id"
    )
    return ExperimentList(experiments=[ExperimentSummary(**dict(r)) for r in rows])


@router.get(
    "/{experiment_id}",
    response_model=ExperimentResponse,
    responses={404: {"description": "No such experiment"}, 200: {"content": {OFFICE_MEDIA_TYPES["xlsx"]: {}}}},
)
@limiter.limit(DEFAULT_LIMIT)
async def experiment(
    request: Request,
    experiment_id: Annotated[int, Path(ge=1)],
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
    locale: str = Depends(get_locale),
    preset: Preset = Query(DEFAULT_PRESET),
    from_hour: int = Query(report.DEFAULT_FROM_HOUR, ge=FIRST_HOUR, lt=LAST_HOUR),
    to_hour: int = Query(report.DEFAULT_TO_HOUR, gt=FIRST_HOUR, le=LAST_HOUR),
    format: Literal["json", "xlsx"] = Query("json", description="json, or xlsx for the comparison as a workbook."),
    lang: Literal["ja", "en"] | None = Query(
        None, description="format=xlsx only: the workbook's language, Japanese unless it names English."
    ),
    layout: str | None = Query(None, description=f"format=xlsx only. {LAYOUT_QUERY_DESCRIPTION}"),
) -> Any:
    """One active experiment's comparison under *preset*, with gap time at
    its hub over service-day hours [from_hour, to_hour); with
    ``format=xlsx``, the same comparison as a workbook
    (pipeline.reports.experiment_layout)."""
    if format == "json" and (lang is not None or layout is not None):
        raise HTTPException(status_code=400, detail="lang and layout only apply to format=xlsx")
    columns = resolve_layout(layout, "experiment", EXPERIMENT_LAYOUT)
    if to_hour <= from_hour:
        raise HTTPException(status_code=422, detail="to_hour must be after from_hour")
    file_locale = lang or "ja"
    found = await _comparison(
        conn,
        ch,
        experiment_id,
        preset,
        from_hour,
        to_hour,
        footnote_locale=file_locale if format == "xlsx" else locale,
    )
    if format == "json":
        return found
    credits = await feed_credits(conn, [o.agency_id for o in found.operators], file_locale)
    document = experiment_document(
        found.model_dump(mode="json", by_alias=True),
        credits=credits,
        rendered_at=datetime.now(timezone.utc).isoformat(),
        locale=file_locale,
        layout=columns,
    )
    return await workbook_response(document)


async def _comparison(
    conn: asyncpg.Connection,
    ch: AsyncClient,
    experiment_id: int,
    preset: Preset,
    from_hour: int,
    to_hour: int,
    *,
    footnote_locale: str,
) -> ExperimentResponse:
    """The experiment's cached comparison, each operator stamped with its
    definition and its footnotes in *footnote_locale*; 404 for none."""
    await forget_stale_builds(conn)
    fresh = await report.freshness(conn, experiment_id)
    if fresh is None:
        raise HTTPException(status_code=404, detail="no such experiment")
    window = ON_TIME_PRESETS[preset]
    cached = await report.compare_cached(
        conn,
        ch,
        experiment_id,
        *fresh,
        await places_built(conn),
        last_closed_jst_day(),
        window,
        from_hour,
        to_hour,
    )
    if cached is None:
        raise HTTPException(status_code=404, detail="no such experiment")
    # The cached comparison is shared, so each operator's stamp and footnotes,
    # which follow the request's language, go on copies.
    operators = [dict(o) for o in cached["operators"]]
    read = [p for p in cached["periods"] if p["status"] != "not_started"]
    if read:
        first, last = min(p["from_"] for p in read), max(p["to"] for p in read)
        meta = resolve_definition_meta("on_time", *window)
        for operator in operators:
            schedule = await read_schedule_days(conn, operator["agency_id"], first, last)
            operator["definition"] = await stamp_build(conn, meta, operator["agency_id"], schedule)
            operator["footnotes"] = format_definition_footnotes(operator["definition"], footnote_locale)
    found = cached["experiment"]
    result = {k: v for k, v in cached.items() if k != "experiment"} | {"operators": operators}
    return ExperimentResponse(
        **found,
        preset=preset,
        early_tolerance_sec=window[0],
        late_tolerance_sec=window[1],
        from_hour=from_hour,
        to_hour=to_hour,
        gap_threshold_min=report.GAP_THRESHOLD_SEC // 60,
        min_interval_days=report.MIN_DELAY_INTERVAL_DAYS,
        **result,
    )

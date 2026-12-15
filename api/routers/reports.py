"""Reports endpoints: queries scoped to the user's RangeCtx.

Each report is computed per request so the global time-range / DOW /
time-band filter changes the numbers. Most reports read precomputed ``agg_*``
tables and fall back to scanning ClickHouse ``updates`` only for a narrowed
time band (or, for on-time, a custom tolerance); others (dwell/run, forecast,
headway, performance) read aggregates only, and ``delay_certificate`` and the
passenger delay record (``/delay_record/*``) always scan ClickHouse.
``rendered_at`` reflects the moment the request was served.
"""

import csv
import io
import logging
from datetime import date, datetime, timezone
from typing import Any, Literal

import asyncpg
from clickhouse_connect.driver.asyncclient import AsyncClient
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from api.csv_cells import inert
from api.deps import get_agency, get_agency_range_ctx, get_ch, get_conn, get_locale
from api.middleware.ratelimit import DEFAULT_LIMIT, limiter
from api.office_files import (
    LAYOUT_QUERY_DESCRIPTION,
    OFFICE_FORMATS,
    office_response,
    resolve_layout,
    workbook_response,
)
from api.range import RangeCtx, ctx_payload, get_range_ctx
from api.routers.corridors import CouncilCorridors
from api.routers.network import COMPARABILITY_THRESHOLDS, ComparabilityThresholds
from api.routers.places import observed_definition
from api.scope_applied import ALL_SIX, scope_applied
from pipeline.data_sources import credit_line
from pipeline.day_types import DayType
from pipeline.flags import aflag
from pipeline.query.formatter import (
    format_annotation_footnotes,
    format_council_corridors,
    format_council_corridors_csv,
    format_council_summary_footnotes,
    format_council_summary_text,
    format_delay_certificate_footnotes,
    format_delay_certificate_text,
    format_dwell_run_text,
    format_result,
    format_trend_text,
)
from pipeline.reports import (
    DEFAULT_DELAY_CERTIFICATE_THRESHOLD_SEC,
    DEFAULT_ROUTE_TABLE_SORT,
    MIN_GROUP_SAMPLES,
    ON_TIME_PRESETS,
    RANKING_MIN_SAMPLES,
    ROUTE_TABLE_SORTS,
    DefinitionMeta,
    compare_rows,
    compare_sides,
    compute_council_summary,
    compute_delay_certificate,
    compute_dwell_run_decomposition,
    compute_headway_quality_report,
    compute_hourly_heatmap,
    compute_on_time,
    compute_performance_standards,
    compute_rain_delay,
    compute_ranking,
    compute_route_table,
    compute_trend_series,
    compute_worst_5min,
    delay_certificate_observed,
    format_definition_csv_line,
    observation_disclaimer,
    read_standards,
    resolve_definition_meta,
    simulation_disclaimer,
    sort_route_table,
    stamp_build,
    summarize_compare,
)
from pipeline.reports.annotations import read_annotations
from pipeline.reports.comparability import ComparableReason
from pipeline.reports.corridors import MIN_CONSECUTIVE_PLACES, council_corridors
from pipeline.reports.council import DELIVERED_HONOURS as COUNCIL_DELIVERED_HONOURS
from pipeline.reports.council import ON_TIME_HONOURS as COUNCIL_ON_TIME_HONOURS
from pipeline.reports.council_layout import council_document
from pipeline.reports.delay_record import compute_record_stops, compute_record_trips
from pipeline.reports.filters import _service_label
from pipeline.reports.forecast import (
    RECENT_DAYS,
    hourly_cells_to_dow_band,
    recent_window,
    summarize_agency_overview,
    summarize_expected_delay_heatmap,
)
from pipeline.reports.network import compute_agency_feed_quality, feed_quality_of
from pipeline.reports.rankings import DEFAULT_PRESET, EARLY_ANY, EarlyTolerance, on_time_window, report_reads_aggregates
from pipeline.reports.reference import REFERENCE_MIN_SAMPLES, ReferenceReason
from pipeline.reports.report_stamp import report_definition, scanned_schedule
from pipeline.reports.route_table import RouteTableOrder, compute_route_references, route_references_for
from pipeline.reports.route_table_layout import DEFAULT_LAYOUT as ROUTE_TABLE_LAYOUT
from pipeline.reports.route_table_layout import route_table_document
from pipeline.reports.service_delivered import DeliveredMissing
from pipeline.route_catalog import (
    RETIRED,
    ZERO_DELAY,
    kept_rows,
    left_out_counts,
    left_out_route_codes,
    route_list,
    rows_to_fetch,
)
from pipeline.stats import annotate_on_time_pct_confidence, on_time_pct_low_confidence, on_time_pct_margin_pp
from pipeline.strategies.static_join import CoverageGapReason
from pipeline.weather import attribution as weather_attribution

_log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/{agency_id}", tags=["reports"])

# Pooled average delay plus the number of observations that average rests on,
# for any aggregate carrying `sum_delay_sec`/`samples`. A row can carry a
# sample count with no delay sum behind it, so the numerator, the denominator
# AND the reported count are all FILTERed to the same row population: such a
# row must neither inflate the denominator nor be counted as evidence behind
# `avg_min`. One definition reused at every call site, so the two figures
# cannot drift apart.
_POOLED_DELAY_PROJECTION_SQL = (
    "(SUM(sum_delay_sec) FILTER (WHERE sum_delay_sec IS NOT NULL)::numeric "
    "    / NULLIF(SUM(samples) FILTER (WHERE sum_delay_sec IS NOT NULL), 0) / 60.0) AS avg_min, "
    "SUM(samples) FILTER (WHERE sum_delay_sec IS NOT NULL)::int AS samples "
)

# A published forecast older than this many days is dropped in favor of the
# seasonal baseline -- matches the parent spec's own freshness rule (the VPS
# workbench's daily predict job republishes well inside this window, so a
# stale row here means the job itself has stopped running, not a slow day).
_ML_FRESHNESS_DAYS = 2

# Mirrors ml.training.HORIZON_DAYS, duplicated (not imported) since this
# module runs in the production image, which never installs the optional
# `ml` group. Bounding service_date to this window (not just origin_date to
# recency) keeps each (route, weekday) slot to at most one row -- an older
# run's still origin-fresh leftover outside its own horizon would otherwise
# share a weekday with the new horizon's row for that slot.
_ML_HORIZON_DAYS = 7

# The rows the heatmap overlays: inside the horizon, from the latest publish
# (a slot it dropped still holds a superseded model's row), and below hour 24.
# The model counts any run before the service-day cutover past 24, the past
# averages only a time its feed writes past 24:00, so those hours do not meet.
# Built from the constants above, never from input.
_ML_FRESH_ROWS = (
    "service_date > now()::date "
    f"AND service_date <= now()::date + {_ML_HORIZON_DAYS} "
    f"AND origin_date >= now()::date - {_ML_FRESHNESS_DAYS} "
    "AND hour < 24 "
    "AND generated_at = (SELECT MAX(generated_at) FROM agg_route_forecast_ml)"
)


# Each forecast row's own route-hour history, which the agency overview
# weights a band's forecast rows by. Columns are renamed so the shared
# predicate's bare names (hour, service_date, ...) mean only the forecast's.
_ML_PAST_JOIN = (
    "LEFT JOIN ("
    "  SELECT route_code AS past_route, dow AS past_dow, hour AS past_hour, "
    "    SUM(samples) FILTER (WHERE sum_delay_sec IS NOT NULL)::int AS past_samples, "
    "    SUM(sum_delay_sec) FILTER (WHERE sum_delay_sec IS NOT NULL) AS past_sum_delay_sec "
    "  FROM agg_route_hour_dow WHERE agency_id = $1 AND avg_min IS NOT NULL AND samples > 0 "
    "  GROUP BY route_code, dow, hour"
    ") past ON past.past_route = route_code AND past.past_dow = EXTRACT(ISODOW FROM service_date) "
    "  AND past.past_hour = hour "
)


async def _fetch_ml_cells(conn: asyncpg.Connection, agency_id: int, route_code: str | None) -> list[dict[str, Any]]:
    """Fresh `agg_route_forecast_ml` rows for this agency (and route, if
    given), as plain dicts with `dow`/`hour`/`mean_min`/`q10`/`q90`/
    `service_date`. Returns a list of
    rows rather than a (dow, hour)-keyed mapping: when `route_code` is
    `None` (the agency-wide overview), more than one route can share a
    (dow, hour) slot, and collapsing them into one dict entry per key would
    silently drop every route but the last one fetched.

    Only the agency-wide read (`route_code` `None`) also carries each row's
    own route-hour history from `agg_route_hour_dow`, which its bands weight
    the row by: `samples` (0 where that route-hour has none) and
    `sum_delay_sec` (null there). A single route's heatmap weights by its own
    baseline cells, so its read skips that join.

    Never raises: this overlay is additive and flag-gated, so a DB failure
    here (a migration not yet applied, a transient error) degrades to no
    overlay rather than 500ing a response that would otherwise have served
    a perfectly good baseline.
    """
    if not await aflag("ml_forecast"):
        return []
    agency_wide = route_code is None
    try:
        if agency_wide:
            rows = await conn.fetch(
                "SELECT service_date, hour, mean_min, q10, q90, past.past_samples, past.past_sum_delay_sec "
                f"FROM agg_route_forecast_ml {_ML_PAST_JOIN}WHERE agency_id = $1 AND {_ML_FRESH_ROWS}",
                agency_id,
            )
        else:
            rows = await conn.fetch(
                "SELECT service_date, hour, mean_min, q10, q90 FROM agg_route_forecast_ml "
                f"WHERE agency_id = $1 AND route_code = $2 AND {_ML_FRESH_ROWS}",
                agency_id,
                route_code,
            )
    except Exception:
        _log.warning("_fetch_ml_cells: could not read agg_route_forecast_ml -- degrading to no overlay", exc_info=True)
        return []
    cells: list[dict[str, Any]] = []
    for row in rows:
        cell = {
            "dow": row["service_date"].isoweekday(),
            "hour": row["hour"],
            "mean_min": row["mean_min"],
            "q10": row["q10"],
            "q90": row["q90"],
            "service_date": row["service_date"],
        }
        if agency_wide:
            cell["samples"] = row["past_samples"] or 0
            cell["sum_delay_sec"] = row["past_sum_delay_sec"]
        cells.append(cell)
    return cells


async def _fetch_span(conn: asyncpg.Connection, sql: str, *args: Any) -> tuple[date | None, date | None]:
    """`sql`'s `first`/`last` day. Never raises: a span only labels figures,
    so a failed read degrades to no dates rather than 500ing a response whose
    figures are fine."""
    try:
        row = await conn.fetchrow(sql, *args)
    except Exception:
        _log.warning("_fetch_span: could not read a forecast date span -- degrading to no dates", exc_info=True)
        return None, None
    return row["first"], row["last"]


async def _fetch_history_span(conn: asyncpg.Connection, agency_id: int) -> tuple[date | None, date | None]:
    """The days the overview's past averages pool. agg_route_hour_dow keeps no
    date; agg_hour_daily keeps the same rows it pools (those with a scheduled
    time), so its first and last day bound them."""
    return await _fetch_span(
        conn, "SELECT MIN(date) AS first, MAX(date) AS last FROM agg_hour_daily WHERE agency_id = $1", agency_id
    )


async def _fetch_route_span(
    conn: asyncpg.Connection, agency_id: int, route_code: str
) -> tuple[date | None, date | None]:
    """First and last analyzed day of one route, from agg_route_daily: no
    dated aggregate keeps exactly the rows agg_route_hour_dow pools per route,
    so this bounds them from the outside. route_code is not a prefix of that
    table's key, so the read walks the agency's index range until it finds
    the route; the caller skips it for a route with no pooled rows."""
    return await _fetch_span(
        conn,
        "SELECT MIN(date) AS first, MAX(date) AS last FROM agg_route_daily WHERE agency_id = $1 AND route_code = $2",
        agency_id,
        route_code,
    )


async def fetch_live_ml_agencies(conn: asyncpg.Connection) -> set[int]:
    """Agencies with any row `_fetch_ml_cells` would overlay while the
    `ml_forecast` flag is on; the flag check is the caller's. Never raises,
    for the same reason: a failed read reports no agency live."""
    try:
        rows = await conn.fetch(f"SELECT DISTINCT agency_id FROM agg_route_forecast_ml WHERE {_ML_FRESH_ROWS}")
    except Exception:
        _log.warning("fetch_live_ml_agencies: could not read agg_route_forecast_ml -- none live", exc_info=True)
        return set()
    return {row["agency_id"] for row in rows}


#: The most rows a report lists in one response (the client's
#: ``REPORT_ROWS_MAX`` in ``frontend/src/api/hooks.ts``). A route's page asks
#: the agency's route lists at this length and reads a shorter list as
#: complete, so a list stored for its snapshot is asked at the same length.
REPORT_ROWS_MAX = 500

# Static metadata for the listing endpoint. Ordered for sidebar display.
_REPORT_TYPES = (
    "route_table",
    "ranking",
    "ranking_best",
    "on_time",
    "worst_5min",
    "trend",
    "compare_ranking",
    "route_delay",
    "dwell_run",
    "council_summary",
    "delay_certificate",
)

_RANKING_TYPES = frozenset({"ranking", "ranking_best"})
# The reports that leave out routes observed fewer than RANKING_MIN_SAMPLES
# times unless include_sparse asks for them.
_FLOORED_TYPES = _RANKING_TYPES | {"route_table"}
# The reports that list one row per route, route_code first.
_ROUTE_LIST_TYPES = frozenset(
    {
        "route_table",
        "ranking",
        "ranking_best",
        "on_time",
        "worst_5min",
        "compare_ranking",
        "route_delay",
    }
)
_ORDERED_TYPES = frozenset({"on_time", "route_table"})
_EARLY_TOLERANCE_TYPES = frozenset({"on_time", "route_table", "council_summary"})
_LATE_TOLERANCE_TYPES = frozenset({"on_time", "route_table", "worst_5min", "council_summary"})
# The scope's `late` is the on-time tolerance. worst_5min's late cutoff, and
# route_table's over-5-min share, keep their own over-5-min threshold, so the
# scope never moves them.
_SCOPE_LATE_TYPES = frozenset({"on_time", "route_table", "council_summary"})

# What each report's rows actually filter on. compare_ranking fixes
# dow/service itself; dwell_run cannot split by time band.
_REPORT_HONOURS: dict[str, tuple[str, ...]] = {
    "route_table": ALL_SIX,
    "ranking": ALL_SIX,
    "ranking_best": ALL_SIX,
    "on_time": ALL_SIX,
    "worst_5min": ALL_SIX,
    "trend": ALL_SIX,
    "compare_ranking": ("from", "to", "time_band", "routes"),
    "route_delay": ALL_SIX,
    "dwell_run": ("from", "to", "dow", "service", "routes"),
    "council_summary": COUNCIL_ON_TIME_HONOURS,
    "delay_certificate": ALL_SIX,
}


def report_scope_applied(report_type: str) -> dict[str, bool]:
    honoured = list(_REPORT_HONOURS[report_type])
    if report_type in _SCOPE_LATE_TYPES:
        honoured.append("late")
    if report_type in _EARLY_TOLERANCE_TYPES:
        honoured.append("early")
    return scope_applied(*honoured)


def _preset_window(
    preset: str | None, early_tolerance_sec: EarlyTolerance, late_tolerance_sec: int | None
) -> tuple[int | None, int]:
    """The (early, late) on-time window a request names
    (:func:`pipeline.reports.rankings.on_time_window`): its *preset*'s, or
    each tolerance it names and the default preset's for the rest. A 400 for
    a preset :data:`~pipeline.reports.rankings.ON_TIME_PRESETS` lacks, or one
    beside an explicit tolerance it would override."""
    if preset is not None:
        if early_tolerance_sec is not None or late_tolerance_sec is not None:
            raise HTTPException(status_code=400, detail="preset cannot be combined with an early or late tolerance")
        if preset not in ON_TIME_PRESETS:
            raise HTTPException(status_code=400, detail=f"Unknown preset '{preset}'")
    return on_time_window(preset, early_tolerance_sec, late_tolerance_sec)


_MAX_EARLY_SEC = 3600


def scope_early(
    early: str | None = Query(
        default=None,
        pattern=f"^({EARLY_ANY}|[0-9]{{1,4}})$",
        description="The scope's early tolerance: how many seconds early a departure may still be on time, "
        f"up to {_MAX_EARLY_SEC}, or '{EARLY_ANY}' for every early departure. Unset, it is the default "
        "preset's (pipeline.reports.rankings.DEFAULT_PRESET).",
    ),
) -> EarlyTolerance:
    """The scope's ``early`` as :func:`pipeline.reports.rankings.on_time_window`
    reads it, shared by every endpoint that takes it."""
    if early is None:
        return None
    if early == EARLY_ANY:
        return EARLY_ANY
    seconds = int(early)
    if seconds > _MAX_EARLY_SEC:
        raise HTTPException(status_code=422, detail=f"early must be at most {_MAX_EARLY_SEC} seconds or '{EARLY_ANY}'")
    return seconds


# What each panel endpoint filters on: headway_quality's aggregate carries
# neither service nor time band; performance_standards reads dates only,
# except for its on-time targets, which read the Routes table's scope less its
# route filter; the forecast endpoints read all-time aggregates, the heatmap for the scope's one route.
_HEADWAY_SCOPE = scope_applied("from", "to", "dow", "routes")
_STANDARDS_SCOPE = scope_applied("from", "to")
_ON_TIME_STANDARDS_SCOPE = scope_applied("from", "to", "dow", "time_band", "service", "late", "early")
_WEATHER_SCOPE = scope_applied("from", "to", "dow", "service", "routes")
_FORECAST_HEATMAP_SCOPE = scope_applied("routes")
_FORECAST_OVERVIEW_SCOPE = scope_applied()
_COUNCIL_DELIVERED_SCOPE = scope_applied(*COUNCIL_DELIVERED_HONOURS)
# The delay record reads the one day its own `date` names, for one route.
_DELAY_RECORD_SCOPE = scope_applied("routes")


class ReportMeta(BaseModel):
    """Listing entry returned by ``GET /reports``."""

    report_type: str
    rendered_at: datetime


class ReportCtx(BaseModel):
    """Typed mirror of :func:`api.range.ctx_payload` — the range echo every
    endpoint returns, with the wire-level ``from``/``to`` key names."""

    from_: str = Field(alias="from")
    to: str
    dow: str
    time_band: str
    service: str = "all"
    routes: list[str] = []
    hour: str | None = None
    stop: str | None = None
    dir: int | None = None

    model_config = {"populate_by_name": True}


class CouncilComparability(BaseModel):
    """Whether the agencies board would rank this agency over the report's
    dates, with the figures the gate judged and its thresholds; see
    pipeline.reports.comparability and docs/features/network-tab.md. It
    judges the board's figures (the whole agency, on the board's on-time
    definition), so no filter or tolerance on the report changes it."""

    comparable: bool
    # The first check the gate fails, or None beside comparable.
    reason: ComparableReason | None
    coverage_pct: float | None
    observed_trips: int | None
    coverage_planned_trips: int | None
    ci_low: float | None
    ci_high: float | None
    clamp_pct: float | None
    # The board's own plan figures for the agency, which say why coverage
    # could not be measured, so a verdict's reason comes from one read.
    planned_trips: int
    delivered_missing: DeliveredMissing | None
    thresholds: ComparabilityThresholds


class RouteReference(BaseModel):
    """One route's on-time rate and average delay over its reference window,
    as the Routes table computes them; both are None whenever ``reason``
    names why the window cannot stand as the route's usual level."""

    on_time_pct: float | None
    avg_min: float | None
    #: The share of the route's observations more than five minutes late: the
    #: Routes table's own `late5_pct` column.
    late5_pct: float | None
    samples: int
    reason: ReferenceReason | None


class RouteReferences(BaseModel):
    """The ``days`` days before the period, under the report's scope and
    on-time window (pipeline.reports.route_table.compute_route_references),
    and each listed route's figures over them.

    ``days_selected`` counts the window's days the scope's day-of-week and
    service filters keep, ``days_collected`` those the agency's feed holds
    data on, and ``min_days`` / ``min_samples`` the floors a figure needs.
    ``samples`` and ``reason`` judge the scope's observations together:
    ``not_aggregated`` reads nothing, so its counts are 0, and a reason here
    withholds every route's figure.
    """

    samples: int
    window_from: str  # ISO date
    window_to: str  # ISO date
    days: int
    days_selected: int
    days_collected: int
    min_days: int
    min_samples: int
    reason: ReferenceReason | None
    routes: dict[str, RouteReference]


class CompareSummary(BaseModel):
    """The weekday and weekend means over every route the compare list keeps,
    not only the rows it shows, each route weighted the same on both sides,
    and how many of those routes run later on each day type or print no gap
    (pipeline.reports.rankings.summarize_compare)."""

    weekday_avg_min: float
    weekend_avg_min: float
    weekday_samples: int
    weekend_samples: int
    weekday_days: int
    weekend_days: int
    routes: int
    weekday_later: int
    weekend_later: int
    even: int


class ReportResponse(BaseModel):
    """Payload returned by ``GET /reports/{report_type}`` in JSON mode."""

    report_type: str
    rendered_at: datetime
    text: str
    rows: list
    ctx: ReportCtx
    # Which on-time/late tolerance (and the shared dedup/exclusion rule) this
    # response's rows actually used -- see pipeline.reports.definition. Always
    # present, even for report types with no tolerance concept (fields None),
    # so a caller comparing two responses can check the definition matches
    # instead of assuming it does.
    definition: DefinitionMeta
    scope_applied: dict[str, bool]
    # council_summary only (None elsewhere): the scope its planned/executed/
    # service-delivered figures and data-quality caveat honoured. `scope_applied`
    # is the scope of its on-time figures, which follow the whole filter.
    delivered_scope_applied: dict[str, bool] | None = None
    # council_summary only (None elsewhere): of the period's window_days, the
    # covered_days a timetable plans, the only days its planned and executed
    # trips count; and, beside a missing service-delivered rate, why it is
    # missing (pipeline.reports.service_delivered.DeliveredMissing).
    covered_days: int | None = None
    window_days: int | None = None
    delivered_missing: DeliveredMissing | None = None
    # council_summary only (None elsewhere, and while the cached agencies
    # board does not list the agency yet or the board cannot be built):
    # whether the board ranks this agency over the same dates.
    comparability: CouncilComparability | None = None
    # council_summary only (None elsewhere): the active corridors the agency
    # runs along, read over the period alone, whatever the filter or
    # tolerance, and a snapshot taken before the section existed has none.
    corridors: CouncilCorridors | None = None
    # How many routes (delay_certificate: trips) qualified before `limit` cut
    # the list (route_table, ranking, ranking_best, on_time, compare_ranking,
    # route_delay and delay_certificate; None elsewhere), and, for route_table,
    # ranking and ranking_best only, the observation count below which a
    # route's figures are too thin to trust.
    rows_total: int | None = None
    reliable_min_samples: int | None = None
    # delay_certificate only (None elsewhere): whether the scope holds any
    # observed departure, so an empty list can say "no data" rather than
    # "nothing left late".
    observed: bool | None = None
    # Route lists only (None elsewhere): how many of the list's own rows are
    # retired route codes (pipeline.route_catalog.retired_route_codes), left
    # out by default and kept on include_retired. The same in every mode.
    # route_table counts them over every route it ranks, so the count stays
    # the same whatever its sort or limit.
    retired_rows: int | None = None
    # Route lists only (None elsewhere): how many of the list's own rows are
    # routes whose feed reports no delay at all
    # (pipeline.route_catalog.zero_delay_route_codes), left out by default and
    # kept on include_zero_delay. The same in every mode, and counted as
    # retired_rows is.
    zero_delay_rows: int | None = None
    # route_table only (None elsewhere): the sort and order its rows are in,
    # so a screen still showing this response while another sort loads can
    # label the rows it holds rather than the ones it asked for.
    sort: str | None = None
    order: str | None = None
    # route_table and on_time only (None elsewhere): each listed route's own
    # figures over the 90 days before the period, under the same scope and
    # on-time window, so a screen can say whether its figure is usual for it.
    reference: RouteReferences | None = None
    # compare_ranking only (None elsewhere, and when the list keeps no route
    # observed enough on both day types): the answer over every route the
    # list keeps, whatever `limit` shows.
    compare_summary: CompareSummary | None = None


def _report_ctx(ctx: RangeCtx) -> ReportCtx:
    """Typed wrapper over the shared echo so these responses keep a schema."""
    return ReportCtx.model_validate(ctx_payload(ctx))


@router.get("/reports", response_model=list[ReportMeta])
@limiter.limit(DEFAULT_LIMIT)
async def list_reports(
    request: Request,
    agency_id: int = Depends(get_agency),
) -> list[dict[str, Any]]:
    """Static list of report types. ``rendered_at`` is request time."""
    now = datetime.now(timezone.utc)
    return [{"report_type": rt, "rendered_at": now} for rt in _REPORT_TYPES]


class HeadwayQualityRow(BaseModel):
    """One route's pooled Excess Waiting Time / coefficient of variation /
    long-gap rate over the days in the request's range that it is
    high-frequency on, each by the timetable in force that day, and of its
    ``day_type`` — see ``pipeline.reports.headway_quality.compute_headway_quality_report``.

    ``ewt_sec``/``cov``/``long_gap_rate`` are independently nullable, not
    nullable together: a route can appear here (a day's timetable classes it
    high-frequency) yet still have no resolvable metric for the requested
    range slice (e.g. a pooled day's timetable was kept before its scheduled
    sums were, which leaves ``ewt_sec`` null). ``cov`` alone additionally
    requires at least two pooled samples, so a route pooled from a
    single-sample day can have a resolvable ``ewt_sec``/``long_gap_rate``
    with a null ``cov``.
    """

    route_code: str
    ewt_sec: float | None
    cov: float | None
    long_gap_rate: float | None
    samples: int
    # The class of day pooled (the route's dominant timetable's), or None for every day.
    day_type: DayType | None = None
    # Gaps shorter than a quarter of their day's scheduled headway, of the gaps
    # judged, and their share: None when a pooled day was not measured (built
    # before the counts were stored, or before the retention floor), never 0.
    bunched: int | None = None
    bunching_judged: int | None = None
    bunching_rate: float | None = None


class HeadwayQualityResponse(BaseModel):
    """Payload for ``GET /headway_quality`` — a second, narrower metric
    panel restricted to high-frequency routes, meant to render alongside
    (not instead of) the ``on_time`` report for the same range.

    ``unavailable_reason`` says why ``rows`` is bound to be empty (see
    ``pipeline.reports.headway_quality.compute_headway_quality_report``),
    and ``last_checked`` is the JST day of the feed check behind a coverage
    reason; both are None when the rows are worth reading."""

    rows: list[HeadwayQualityRow]
    # High-frequency routes with data in range, none of it on a day of their class.
    routes_off_timetable: int = 0
    # Days in range run under a timetable whose scheduled headways aren't kept, left out.
    days_timetable_not_kept: int = 0
    # Days pooled under a timetable kept without its scheduled wait, which hides the routes' excess wait.
    days_scheduled_wait_not_kept: int = 0
    unavailable_reason: Literal["no_high_frequency_routes"] | CoverageGapReason | None = None
    last_checked: date | None = None
    ctx: ReportCtx
    scope_applied: dict[str, bool]


@router.get("/headway_quality", response_model=HeadwayQualityResponse)
@limiter.limit(DEFAULT_LIMIT)
async def get_headway_quality(
    request: Request,
    agency_id: int = Depends(get_agency),
    conn: asyncpg.Connection = Depends(get_conn),
    ctx: RangeCtx = Depends(get_range_ctx),
) -> HeadwayQualityResponse:
    """Excess Waiting Time / CoV / long-gap rate, high-frequency routes only.

    Not part of the generic ``/reports/{report_type}`` dispatcher above
    (no CSV/definition-metadata concept applies to a route subset filtered
    server-side by classification, not by a ranking/threshold the caller
    chose) — a dedicated endpoint, like ``/forecast/overview`` below.
    """
    return await render_headway_quality(agency_id, ctx, conn)


async def render_headway_quality(agency_id: int, ctx: RangeCtx, conn: asyncpg.Connection) -> HeadwayQualityResponse:
    """``GET /headway_quality``'s whole computation, for a caller that holds
    the request's scope already: a Routes table snapshot stores exactly what
    the panel beside the table was served."""
    report = await compute_headway_quality_report(agency_id, ctx, conn)
    return HeadwayQualityResponse(
        rows=[HeadwayQualityRow(**r) for r in report.rows],
        routes_off_timetable=report.routes_off_timetable,
        days_timetable_not_kept=report.days_timetable_not_kept,
        days_scheduled_wait_not_kept=report.days_scheduled_wait_not_kept,
        **report.unavailable,
        ctx=_report_ctx(ctx),
        scope_applied=_HEADWAY_SCOPE,
    )


class NotJudged(BaseModel):
    """Why an `on_time_pct`, `service_delivered_pct` or
    `vehicle_km_delivered_pct` row has no figure to judge
    (`pipeline.reports.performance_standard.on_time_reading` and
    `delivered_reading`): `too_few_observations` gives the route's
    `observations` in the scope and the `floor` a verdict needs, and
    `too_few_planned_trips` its `planned_trips` and that `floor`.
    `route_plan_unknown` says a planned day of the period has no saved split
    by route, `no_shapes` that the timetable has no route shapes for vehicle-km,
    and the agency's own reasons for having no service-delivered rate
    (`pipeline.reports.service_delivered.DeliveredMissing`) stand for each of
    its routes. Those, and `zero_delay_feed`, give no count."""

    reason: Literal[
        "too_few_observations",
        "zero_delay_feed",
        "too_few_planned_trips",
        "route_plan_unknown",
        "no_shapes",
        "no_plan",
        "feed_cannot_report",
        "feed_unverified",
        "feed_reports_no_cancellations",
    ]
    observations: int | None
    floor: int | None
    planned_trips: int | None = None


class PerformanceStandardRow(BaseModel):
    """One configured `route_performance_standards` row, joined
    against the current actual value of its `metric_type` and the resulting
    achievement rate / estimated bonus-or-deduction -- see
    `pipeline.reports.performance_standard.compute_performance_standards`
    for the exact formula.

    `actual_value`/`achievement_rate`/`estimated_bonus_deduction` are always
    `None` together: a route can be configured (it has a row here) yet still
    have no resolvable actual figure for the requested range (e.g. an
    `ewt_sec` standard on a route not classified high-frequency), or a
    `threshold_value` of exactly 0 makes the relative-deviation ratio
    undefined. Every figure is the route's own. An `on_time_pct` row reads the
    Routes table's on-time figure for the route (see
    `PerformanceStandardsResponse.on_time_definition`); a
    `service_delivered_pct` or `vehicle_km_delivered_pct` row reads the
    route's service-delivered rate over the dates.
    """

    route_code: str
    metric_type: str
    threshold_value: float
    bonus_malus_rate: float
    actual_value: float | None
    achievement_rate: float | None
    estimated_bonus_deduction: float | None
    #: Whether `actual_value` is at least as good as `threshold_value`;
    #: `None` exactly when `actual_value` is.
    meets: bool | None
    #: Why an `on_time_pct`, `service_delivered_pct` or
    #: `vehicle_km_delivered_pct` row is not judged; `None` on a judged row and
    #: on every `ewt_sec` row.
    not_judged: NotJudged | None = None


class PerformanceStandardsResponse(BaseModel):
    """Payload for `GET /performance_standards`. `disclaimer` is a
    server-rendered, already-localized caveat that MUST be surfaced
    verbatim wherever these figures are shown -- this is an internal
    simulation/estimate, never an actual invoice or contractual output.

    `on_time_definition` is the on-time definition the `on_time_pct` rows were
    judged on, which a reader needs to read their target; `None` when no such
    row came back. With one, `scope_applied` names the Routes table's scope,
    which those rows follow; the other rows read the dates only."""

    rows: list[PerformanceStandardRow]
    ctx: ReportCtx
    disclaimer: str
    on_time_definition: DefinitionMeta | None
    scope_applied: dict[str, bool]


@router.get("/performance_standards", response_model=PerformanceStandardsResponse)
@limiter.limit(DEFAULT_LIMIT)
async def get_performance_standards(
    request: Request,
    preset: str | None = Query(
        default=None,
        description="The on-time preset the on_time_pct targets are judged on (ON_TIME_PRESETS), as the "
        "route_table report takes it; unset, the default preset's window. Mutually exclusive with late/early.",
    ),
    late: int | None = Query(
        default=None, ge=0, le=3600, description="The scope's on-time late tolerance in seconds, for on_time_pct."
    ),
    early: EarlyTolerance = Depends(scope_early),
    route: str | None = Query(
        default=None,
        description="One route's own page: only this route's standards, each judged on figures read for it "
        "alone. Unlike the scope's routes filter, which never narrows the standards returned.",
    ),
    agency_id: int = Depends(get_agency),
    ctx: RangeCtx = Depends(get_agency_range_ctx),
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
    locale: str = Depends(get_locale),
) -> PerformanceStandardsResponse:
    """Per-route minimum-performance-standard achievement rate and
    estimated bonus/deduction -- an internal simulation only (see
    `PerformanceStandardsResponse.disclaimer`), never a real invoice.

    Like `/headway_quality`, a dedicated endpoint rather than a
    `/reports/{report_type}` dispatcher entry: this reads a manually
    populated config table joined against other reports' own compute
    functions, not a single `agg_*` table scan.
    """
    return await render_performance_standards(
        agency_id, ctx, conn, ch, locale=locale, route=route, preset=preset, late=late, early=early
    )


async def render_performance_standards(
    agency_id: int,
    ctx: RangeCtx,
    conn: asyncpg.Connection,
    ch: AsyncClient,
    *,
    locale: str,
    route: str | None = None,
    preset: str | None = None,
    late: int | None = None,
    early: EarlyTolerance = None,
) -> PerformanceStandardsResponse:
    """``GET /performance_standards``'s whole computation, for a caller that
    resolved the request's parameters itself: a snapshot stores exactly what
    the panel was served. Each argument means what the
    endpoint's parameter of the same name means."""
    early_tolerance_sec, late_tolerance_sec = _preset_window(preset, early, late)
    standards = await read_standards(conn, agency_id, route)
    judges_on_time = any(r["metric_type"] == "on_time_pct" for r in standards)
    on_time_definition = None
    if judges_on_time:
        # Stamped before the rows are computed, as get_report does: a rebuild
        # since this process last looked clears the caches the rows read.
        live = not report_reads_aggregates(
            "route_table", ctx, early_tolerance_sec=early_tolerance_sec, late_tolerance_sec=late_tolerance_sec
        )
        schedule, joined = await scanned_schedule(conn, ch, agency_id, ctx, live)
        on_time_definition = await stamp_build(
            conn,
            resolve_definition_meta("on_time", early_tolerance_sec, late_tolerance_sec, live=live),
            agency_id,
            schedule,
            joined,
        )
    rows = await compute_performance_standards(
        agency_id,
        ctx,
        conn,
        standards,
        route=route,
        ch=ch,
        early_tolerance_sec=early_tolerance_sec,
        late_tolerance_sec=late_tolerance_sec,
    )
    return PerformanceStandardsResponse(
        rows=[PerformanceStandardRow(**r) for r in rows],
        ctx=_report_ctx(ctx),
        disclaimer=simulation_disclaimer(locale),
        on_time_definition=on_time_definition,
        scope_applied=_ON_TIME_STANDARDS_SCOPE if judges_on_time else _STANDARDS_SCOPE,
    )


class WeatherStation(BaseModel):
    """The one documented representative observation station an agency's
    weather comparison is keyed to (`agency_weather_stations`). `note` is the
    operator's own record of WHY this station represents this service area, so
    the figure can state what it is actually keyed to instead of implying
    service-area-wide weather. Like the rest of this response it is public --
    returned verbatim to unauthenticated callers -- which is what the column's
    contract states it is for; it never carries internal-only content."""

    station_id: str
    station_name: str
    note: str | None


class WeatherDelayGroup(BaseModel):
    """One side of the rain-vs-dry comparison.

    `avg_delay_sec` is pooled over every delay measurement on that side's days
    (exact raw-seconds sum over sample count), and is `None` exactly when the
    side has no days/samples. `avg_precip_mm` counts each matched day once,
    however many routes ran on it."""

    days: int
    samples: int
    avg_delay_sec: float | None
    avg_precip_mm: float | None


class WeatherDelayBucket(BaseModel):
    """One precipitation bucket (`pipeline.reports.weather.RAIN_BUCKET_LABELS`)
    of the additive breakdown alongside the wet/dry split -- same pooling rule
    as `WeatherDelayGroup.avg_delay_sec`, but bucketed by that day's own
    rainfall rather than the `wet_day_threshold_mm` cutoff."""

    label: str
    days: int
    samples: int
    avg_delay_sec: float | None


class WeatherDelayResponse(BaseModel):
    """Payload for `GET /weather_delay` -- observed rainfall matched to service
    days, NOT a forecast and NOT a causal claim; `disclaimer` says both in
    plain language and MUST be surfaced verbatim wherever these figures are.
    `attribution` carries the observation source AND the fact that the daily
    figures are this application's own aggregation of it, which the source's
    public-data terms require to travel with any derived figure.

    `available` is False when the agency has no representative station
    configured, or when no in-range service day could be matched to an
    observation -- callers render nothing at all in that case. `delta_sec`
    (rainy minus non-rainy, seconds) is `None` when either side has no days,
    e.g. a window with no rainy days, which is a real answer rather than
    missing data; `low_confidence` is set whenever either side is thin enough
    that the difference should not be read as a stable effect. `buckets` is a
    finer, additive breakdown of the same matched days and does not affect
    `wet`/`dry`/`delta_sec`/`low_confidence`.
    """

    available: bool
    station: WeatherStation | None
    wet_day_threshold_mm: float
    wet: WeatherDelayGroup
    dry: WeatherDelayGroup
    delta_sec: float | None
    low_confidence: bool
    buckets: list[WeatherDelayBucket]
    ctx: ReportCtx
    disclaimer: str
    attribution: str
    scope_applied: dict[str, bool]


@router.get("/weather_delay", response_model=WeatherDelayResponse)
@limiter.limit(DEFAULT_LIMIT)
async def get_weather_delay(
    request: Request,
    agency_id: int = Depends(get_agency),
    ctx: RangeCtx = Depends(get_agency_range_ctx),
    conn: asyncpg.Connection = Depends(get_conn),
    locale: str = Depends(get_locale),
) -> WeatherDelayResponse:
    """Average delay on observed-rainy service days vs non-rainy ones.

    Like `/headway_quality` and `/performance_standards`, a dedicated endpoint
    rather than a `/reports/{report_type}` dispatcher entry: it joins an
    external observation table to the daily aggregates and answers with a
    two-group comparison, not a route ranking with tolerance/CSV semantics.
    """
    result = await compute_rain_delay(agency_id, ctx, conn)
    return WeatherDelayResponse(
        **result,
        ctx=_report_ctx(ctx),
        disclaimer=observation_disclaimer(locale),
        attribution=weather_attribution(locale),
        scope_applied=_WEATHER_SCOPE,
    )


class DelayRecordTrip(BaseModel):
    """One trip a route ran on the record's day, as
    ``pipeline.reports.delay_record.record_trips`` labels it."""

    trip_id: str
    departure_sec: int | None = Field(
        description=(
            "Seconds since the service day's 00:00 (past 24h for an after-midnight departure). "
            "The trip's origin departure when `matched`; otherwise the schedule of its earliest "
            "recorded stop, which need not be where it began."
        )
    )
    terminal: str | None = Field(
        description="Where the trip runs to: its last stop's name, without platform notes. Null unless `matched`."
    )
    headsign: str | None = Field(
        description="The feed's trip_headsign (often a via point or line name), when it says more than "
        "`terminal`. Null unless `matched`."
    )
    matched: bool = Field(description="Whether the loaded timetable runs this trip on the record's day.")
    observed_stops: int = Field(description="How many of its stops have a departure reading.")


class DelayRecordTripsResponse(BaseModel):
    """Payload for ``GET /delay_record/trips``: every trip of ``route`` with a
    departure reading on ``date``, ordered by departure. Empty when the feed
    recorded none of them that day."""

    date: str
    route: str
    trips: list[DelayRecordTrip]
    scope_applied: dict[str, bool]


class DelayRecordStop(BaseModel):
    """One stop of the trip, in stop order. ``dep_delay`` is the latest
    plausible departure reading, the same one every other surface keeps, or
    null when the stop has none; ``scheduled_sec`` is the schedule that
    reading was measured against, else the timetable's departure."""

    stop_sequence: int
    stop_name: str | None = Field(description="Null when the loaded timetable does not name it for this day.")
    scheduled_sec: int | None
    dep_delay: int | None


class DelayRecordStopsResponse(BaseModel):
    """Payload for ``GET /delay_record/stops``: the chosen trip and its stops,
    from which a record is read at any one of them. ``trip`` is null and
    ``stops`` empty when the trip has no reading that day."""

    date: str
    route: str
    agency_name: str
    trip: DelayRecordTrip | None
    stops: list[DelayRecordStop]
    scope_applied: dict[str, bool]


@router.get("/delay_record/trips", response_model=DelayRecordTripsResponse)
@limiter.limit(DEFAULT_LIMIT)
async def get_delay_record_trips(
    request: Request,
    day: date = Query(alias="date", description="The service day travelled on."),
    route: str = Query(min_length=1, max_length=300, description="The route_code travelled on."),
    agency_id: int = Depends(get_agency),
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
) -> DelayRecordTripsResponse:
    """Step 3 of the passenger delay record: the trips to choose from.

    A dedicated endpoint, not a ``/reports/{report_type}`` entry: it answers
    one passenger's day and route with the trips to pick from, not a list of
    late departures with a threshold and a CSV.
    """
    trips = await compute_record_trips(agency_id, day, route, conn, ch)
    return DelayRecordTripsResponse(
        date=day.isoformat(),
        route=route,
        trips=[DelayRecordTrip(**t) for t in trips],
        scope_applied=_DELAY_RECORD_SCOPE,
    )


@router.get("/delay_record/stops", response_model=DelayRecordStopsResponse)
@limiter.limit(DEFAULT_LIMIT)
async def get_delay_record_stops(
    request: Request,
    day: date = Query(alias="date", description="The service day travelled on."),
    route: str = Query(min_length=1, max_length=300, description="The route_code travelled on."),
    trip: str = Query(min_length=1, max_length=300, description="The trip_id chosen from /delay_record/trips."),
    agency_id: int = Depends(get_agency),
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
) -> DelayRecordStopsResponse:
    """Step 4 of the passenger delay record: the trip's stops, each with the
    departure delay it recorded, so the record can be read at the stop the
    passenger boarded."""
    agency_row = await conn.fetchrow("SELECT agency_name FROM agencies WHERE agency_id = $1", agency_id)
    record = await compute_record_stops(agency_id, day, route, trip, conn, ch)
    return DelayRecordStopsResponse(
        date=day.isoformat(),
        route=route,
        agency_name=agency_row["agency_name"] if agency_row else str(agency_id),
        trip=None if record["trip"] is None else DelayRecordTrip(**record["trip"]),
        stops=[DelayRecordStop(**s) for s in record["stops"]],
        scope_applied=_DELAY_RECORD_SCOPE,
    )


class ForecastHeatmapCell(BaseModel):
    """One day-of-week × hour cell of the forecast heatmap."""

    dow: int
    hour: int
    expected_avg_min: float | None
    samples: int
    low_confidence: bool
    source: Literal["ml", "baseline"]
    # The forecast's 10th-90th percentile range, each bound the mean over the
    # slot's trips; null on a cell that shows a past average.
    q10: float | None = None
    q90: float | None = None


class ForecastDay(BaseModel):
    """A weekday row whose cells come from the forecast model, and the
    service date that model run forecasts for it."""

    dow: int
    service_date: date


class ForecastHeatmapResponse(BaseModel):
    """Payload for ``GET /forecast/heatmap`` — the full day×hour grid, 7×24 and
    wider when the route runs past midnight on its service day's clock.
    `forecast_days` names the dates this route's ML cells forecast, oldest
    first; `history_from`/`history_to` bound the analyzed days of this
    route that its past averages pool (null for a route with none)."""

    route: str
    cells: list[ForecastHeatmapCell]
    forecast_days: list[ForecastDay]
    history_from: date | None
    history_to: date | None
    disclaimer: str
    scope_applied: dict[str, bool]


@router.get("/forecast/heatmap", response_model=ForecastHeatmapResponse)
@limiter.limit(DEFAULT_LIMIT)
async def forecast_heatmap(
    request: Request,
    route: str = Query(..., min_length=1),
    agency_id: int = Depends(get_agency),
    conn: asyncpg.Connection = Depends(get_conn),
    locale: str = Depends(get_locale),
) -> dict[str, Any]:
    """Expected delay by day-of-week (ISODOW 1=Mon..7=Sun) × hour (0..23, then 24
    and on for a departure after midnight on its service day's clock) for a
    route, pooled across service types (sample-weighted = exact pooled mean).
    Seasonal-naive baseline, NOT a prediction; carries a disclaimer.
    """
    rows = await conn.fetch(
        "SELECT dow, hour, " + _POOLED_DELAY_PROJECTION_SQL + "FROM agg_route_hour_dow "
        "WHERE agency_id = $1 AND route_code = $2 AND avg_min IS NOT NULL AND samples > 0 "
        "GROUP BY dow, hour ORDER BY dow, hour",
        agency_id,
        route,
    )
    ml_cells = await _fetch_ml_cells(conn, agency_id, route)
    history_from, history_to = await _fetch_route_span(conn, agency_id, route) if rows else (None, None)
    return {
        **summarize_expected_delay_heatmap(rows, route, locale, ml_cells=ml_cells),
        "history_from": history_from,
        "history_to": history_to,
        "scope_applied": _FORECAST_HEATMAP_SCOPE,
    }


class ForecastOverviewGridCell(BaseModel):
    """One day-of-week × time-band cell of the agency overview grid."""

    dow: int
    band: str
    expected_avg_min: float | None
    samples: int
    low_confidence: bool
    source: Literal["ml", "baseline"]


class ForecastOverviewWorst(BaseModel):
    """The single worst (highest pooled delay) window agency-wide. `source` is
    its band's: an "ml" figure is a forecast model's point, not an average."""

    dow: int
    band: str
    expected_avg_min: float
    samples: int
    source: Literal["ml", "baseline"]


class ForecastOverviewRoute(BaseModel):
    """One route in the delay-ranked list."""

    route_code: str
    route_name: str
    expected_avg_min: float
    samples: int
    low_confidence: bool
    # The last RECENT_DAYS analyzed calendar days' average delay for this
    # route, oldest first (from agg_route_daily — a different, seasonally-pooled source
    # than expected_avg_min above). Empty when the route has no recent
    # agg_route_daily rows (e.g. it hasn't run in the last week).
    recent_daily: list[float] = []


class ForecastOverviewResponse(BaseModel):
    """Payload for ``GET /forecast/overview`` — agency-wide landing view.
    `forecast_days` names the dates the grid's ML cells forecast, oldest
    first. `history_from`/`history_to` bound the analyzed days the past
    averages pool (the baseline cells and every route's figure), and
    `recent_from`/`recent_to` the window `recent_daily` draws from. Each
    pair is null for an agency with no analyzed day."""

    grid: list[ForecastOverviewGridCell]
    worst: ForecastOverviewWorst | None
    routes: list[ForecastOverviewRoute]
    forecast_days: list[ForecastDay]
    history_from: date | None
    history_to: date | None
    recent_from: date | None
    recent_to: date | None
    disclaimer: str
    scope_applied: dict[str, bool]


async def _fetch_recent_daily_rows(
    conn: asyncpg.Connection, agency_id: int
) -> tuple[list[asyncpg.Record], date | None, date | None]:
    """The last RECENT_DAYS analyzed calendar days per route, from
    agg_route_daily (real per-date rows) — a different table than route_rows
    in forecast_overview (which pools ALL time from the seasonal
    agg_route_hour_dow) — with the first and last day of that window. Powers
    each route's sparkline. NULL MAX(date) (brand-new agency, no agg rows yet)
    makes the WHERE clause's date comparisons false, so this safely returns
    zero rows and no window rather than erroring.
    """
    rows = await conn.fetch(
        "WITH span AS ("
        "  SELECT MIN(date) AS first, MAX(date) AS last FROM agg_route_daily WHERE agency_id = $1"
        ") "
        # sum_delay_sec is nullable (unlike samples); FILTER both sides to the
        # same row population — see forecast_heatmap's identical rationale.
        "SELECT d.date, d.route_code, span.first AS span_first, span.last AS span_last, "
        "  (SUM(d.sum_delay_sec) FILTER (WHERE d.sum_delay_sec IS NOT NULL)::numeric "
        "      / NULLIF(SUM(d.samples) FILTER (WHERE d.sum_delay_sec IS NOT NULL), 0) / 60.0) AS avg_min "
        "FROM agg_route_daily d, span "
        f"WHERE d.agency_id = $1 AND d.date > span.last - {RECENT_DAYS} AND d.date <= span.last "
        "GROUP BY d.date, d.route_code, span.first, span.last "
        "ORDER BY d.route_code, d.date",
        agency_id,
    )
    if not rows:
        return [], None, None
    return rows, *recent_window(rows[0]["span_first"], rows[0]["span_last"])


@router.get("/forecast/overview", response_model=ForecastOverviewResponse)
@limiter.limit(DEFAULT_LIMIT)
async def forecast_overview(
    request: Request,
    agency_id: int = Depends(get_agency),
    conn: asyncpg.Connection = Depends(get_conn),
    locale: str = Depends(get_locale),
) -> dict[str, Any]:
    """Agency-wide expected delay: a 7-day × time-band grid (pooled across all
    routes), the worst window, and a delay-ranked route list. Seasonal-naive
    baseline, NOT a prediction; carries a disclaimer. Re-pools agg_route_hour_dow
    (no dedicated aggregate — the table is small enough to pool on read).
    """
    grid_rows = await conn.fetch(
        "SELECT dow, hour, " + _POOLED_DELAY_PROJECTION_SQL + "FROM agg_route_hour_dow "
        "WHERE agency_id = $1 AND avg_min IS NOT NULL AND samples > 0 "
        "GROUP BY dow, hour",
        agency_id,
    )
    route_rows = await conn.fetch(
        "WITH ra AS ("
        "  SELECT route_code, " + _POOLED_DELAY_PROJECTION_SQL + "  FROM agg_route_hour_dow "
        "  WHERE agency_id = $1 AND avg_min IS NOT NULL AND samples > 0 "
        "  GROUP BY route_code"
        "), labels AS ("
        "  SELECT DISTINCT ON (route_code) route_code, route_short_name, route_long_name FROM ("
        "    SELECT regexp_replace(route_id, '.*\\((\\d+)\\)$', '\\1') AS route_code, "
        "           route_short_name, route_long_name "
        "    FROM static_routes WHERE agency_id = $1"
        "  ) s ORDER BY route_code, route_short_name"
        ") "
        "SELECT ra.route_code, ra.avg_min, ra.samples, "
        "  COALESCE(NULLIF(l.route_short_name, ''), NULLIF(l.route_long_name, ''), ra.route_code) AS route_name "
        "FROM ra LEFT JOIN labels l USING (route_code)",
        agency_id,
    )
    # Purely decorative (unlike grid_rows/route_rows above), so a failure here
    # degrades to no sparklines, and so no sparkline window, instead of
    # 500ing the whole response.
    recent_from: date | None
    recent_to: date | None
    try:
        recent_daily_rows, recent_from, recent_to = await _fetch_recent_daily_rows(conn, agency_id)
    except Exception:
        _log.warning(
            "forecast_overview: recent-daily sparkline fetch failed for agency %s — degrading to no sparklines",
            agency_id,
            exc_info=True,
        )
        recent_daily_rows, recent_from, recent_to = [], None, None
    ml_cells = await _fetch_ml_cells(conn, agency_id, None)
    history_from, history_to = await _fetch_history_span(conn, agency_id)
    return {
        **summarize_agency_overview(grid_rows, route_rows, recent_daily_rows, locale, ml_cells=ml_cells),
        "history_from": history_from,
        "history_to": history_to,
        "recent_from": recent_from,
        "recent_to": recent_to,
        "scope_applied": _FORECAST_OVERVIEW_SCOPE,
    }


# Marker for an "on_time" or "route_table" row's `low_confidence` flag in the
# CSV export: the caveat mark ReportTable.tsx's on-time column and
# frontend/src/tabs/ask/RichResult.tsx show for the same signal (a short mark
# when true, blank when false), never the raw Python bool's str() form. The
# flag measures the percentage's interval, not its observation count, and the
# mark says so.
_LOW_CONFIDENCE_CSV_MARK = "誤差大"

# Column headers used when emitting CSV. Japanese labels for operator-facing
# downloads. Must match the row tuple shape produced by each compute_*.
_REPORT_CSV_COLUMNS: dict[str, list[str]] = {
    "route_table": [
        "系統コード",
        "平均遅延(分)",
        "定時率(%)",
        "5分超の割合(%)",
        "5分超回数",
        "観測数",
        "早発率(%)",
        "誤差大",
        "誤差(±ポイント)",
    ],
    "ranking": ["系統コード", "種別", "平均遅延(分)", "中央値(分)", "p90(分)", "観測数"],
    "ranking_best": ["系統コード", "種別", "平均遅延(分)", "中央値(分)", "p90(分)", "観測数"],
    "on_time": ["系統コード", "種別", "定時率(%)", "平均遅延(分)", "観測数", "誤差大", "誤差(±ポイント)"],
    "worst_5min": ["系統コード", "種別", "5分超回数", "平均遅延(分)", "観測数"],
    "compare_ranking": ["系統コード", "平日(分)", "土日祝(分)", "差(絶対値)", "差(符号付き)"],
    "route_delay": ["系統コード", "種別", "平均遅延(分)", "中央値(分)", "p90(分)", "観測数"],
    "trend": ["日付", "平均遅延(分)", "7日移動平均(分)", "観測数", "悪化系統トップ3"],
    "dwell_run": ["系統コード", "種別", "滞留観測数", "滞留平均(秒)", "走行観測数", "走行平均(秒)"],
    "council_summary": [
        "定時率(%)",
        "平均遅延(分)",
        "観測数",
        "計画本数",
        "運行本数",
        "運行実績率(%)",
        "早発率(%)",
        "他事業者と比較できる",
        "比較できない理由",
        "観測カバー率(%)",
        "定時率95%信頼区間下限(%)",
        "定時率95%信頼区間上限(%)",
    ],
    "delay_certificate": [
        "事業者名",
        "系統コード",
        "種別",
        "日付",
        "定刻",
        "実績時刻",
        "遅延(秒)",
        "記録した停留所",
        "始発の停留所",
    ],
}

# Why a route's reference has no figure, in the route table's CSV.
_REFERENCE_REASON_CSV: dict[str, str] = {
    "no_data": "観測なし",
    "insufficient_days": "データのある日が{days_collected}日で、必要な{min_days}日に満たない",
    "insufficient_samples": "観測が{samples}回で、必要な{min_samples}回に満たない",
    "not_aggregated": "集計のない条件のため比べない",
}


def _reference_csv_columns(reference: dict) -> list[str]:
    days = reference["days"]
    return [
        f"過去{days}日({reference['window_from']}〜{reference['window_to']})の定時率(%)",
        f"過去{days}日の定時率を示さない理由",
    ]


def _reference_csv_cells(reference: dict, route_code: str) -> list:
    """A route's reference rate and, where it has none, why, in the words of
    the rules the screen states."""
    entry = reference["routes"][route_code]
    if entry["reason"] is None:
        return [entry["on_time_pct"], ""]
    reason = _REFERENCE_REASON_CSV[entry["reason"]].format(
        days_collected=reference["days_collected"],
        min_days=reference["min_days"],
        samples=entry["samples"],
        min_samples=REFERENCE_MIN_SAMPLES,
    )
    return ["", reason]


# A downloaded file's name, where the report's user-facing name differs from
# its type identifier: the delay_certificate type is shown to users as a
# delay record, which is not an official certificate.
_CSV_FILE_STEMS: dict[str, str] = {"delay_certificate": "delay_record"}


async def _csv_annotation_rows(conn: asyncpg.Connection, agency_id: int, ctx: RangeCtx) -> list[str]:
    """The CSV preamble's annotation rows for the request's period
    (``pipeline.query.formatter.format_annotation_footnotes``), Japanese like
    the definition line. A route's own notes and alerts come only when the
    request selects exactly that one route."""
    route = ctx.routes[0] if len(ctx.routes) == 1 else None
    found, failed = await read_annotations(conn, agency_id, ctx.from_date, ctx.to_date, route)
    filtered = (
        ctx.dow != "all"
        or ctx.time_band != "all"
        or ctx.service != "all"
        or ctx.hour is not None
        or ctx.stop is not None
        or ctx.direction is not None
    )
    return format_annotation_footnotes(
        found, failed, from_date=ctx.from_date, to_date=ctx.to_date, route=route, filtered=filtered, locale="ja"
    )


def _csv_response(
    report_type: str,
    rows: list,
    ctx: RangeCtx,
    definition: DefinitionMeta,
    *,
    credit: str | None,
    annotations: list[str],
    unavailable_message: str | None = None,
    extra_footnotes: list[str] | None = None,
    reference: dict | None = None,
    after_rows: list[list] | None = None,
) -> StreamingResponse:
    """Stream a UTF-8 BOM CSV (BOM lets Excel auto-detect Japanese encoding).

    The first data row (before the column header) is a single-cell
    definition-metadata preamble (see
    ``pipeline.reports.definition.format_definition_csv_line``) so a CSV
    exported with non-default tolerances shows those exact values instead of
    silently reading as the default. `extra_footnotes`, when
    given, adds one single-cell preamble row per string AFTER that line and
    BEFORE the column header -- the council_summary report type's
    freshness/quality caveats (see
    ``pipeline.query.formatter.format_council_summary_footnotes``), kept
    Japanese-only here (like the definition-metadata line itself) rather
    than locale-switched, matching this CSV export's existing operator-facing
    convention.

    `annotations` follow, one row each, written inert since they carry note
    titles and operator alert text: what happened on the period's days
    (:func:`_csv_annotation_rows`). Required, so no export can leave them
    out; empty adds no row.

    `credit` is the last preamble row, right before the column header: the
    open-data credit for the agency's feed (``pipeline.data_sources``), in
    the reader's language because it is the licence's attribution to
    whoever reads the file -- the request's `lang` (the app's UI language),
    else its Accept-Language. Required, so no export can leave it out; None
    only when no credited source covers the feed, which adds no row.

    `unavailable_message`, when given, replaces the (otherwise empty) data
    rows with a single explanatory row instead -- for a report type whose
    JSON/text rendering already distinguishes "genuinely zero observations"
    from "this agency/filter can't produce this report at all"
    (`dwell_run`'s `available`/`time_band_supported` flags), an empty CSV
    with only a header row would silently collapse that same distinction
    back into a misleading blank/zero.

    `reference`, the route table's (``RouteReferences``), adds each route's
    reference rate and why it has none as the last two columns.

    `after_rows` follow the data rows after one blank row: the council
    report's corridor section. Its cells and every `extra_footnotes` row,
    the corridor notes among them, are written inert, since they name
    corridors, places and operators.
    """
    with_reference = reference if report_type == "route_table" else None
    cols = _REPORT_CSV_COLUMNS.get(report_type, []) + (_reference_csv_columns(with_reference) if with_reference else [])
    buf = io.StringIO()
    buf.write("﻿")  # BOM
    w = csv.writer(buf)
    w.writerow([format_definition_csv_line(definition)])
    for line in [*(extra_footnotes or []), *annotations]:
        w.writerow([inert(line)])
    if credit is not None:
        w.writerow([credit])
    w.writerow(cols)
    if unavailable_message is not None:
        w.writerow([unavailable_message])
    elif report_type == "trend":
        for d in rows:
            offenders = "; ".join(o.get("route_code", "") for o in (d.get("top_offenders") or []))
            w.writerow([d.get("date"), d.get("avg_min"), d.get("avg_min_smoothed"), d.get("samples"), offenders])
    elif report_type in ("on_time", "route_table"):
        for r in rows:
            *lead, low_confidence, margin_pp = r
            tail = _reference_csv_cells(with_reference, r[0]) if with_reference else []
            w.writerow([*lead, _LOW_CONFIDENCE_CSV_MARK if low_confidence else "", margin_pp, *tail])
    elif report_type == "delay_certificate":
        # A stop the loaded timetable does not name is left blank, not called
        # a non-origin: whether the trip starts there is unknown.
        for r in rows:
            *lead, stop_name, stop_is_first = r
            first = "" if stop_is_first is None else ("はい" if stop_is_first else "いいえ")
            w.writerow([*lead, stop_name or "", first])
    elif report_type == "dwell_run":
        for r in rows:
            w.writerow(
                [
                    r.get("route_code"),
                    r.get("service_type") or "",
                    r.get("dwell_samples"),
                    r.get("dwell_avg_sec"),
                    r.get("run_samples"),
                    r.get("run_avg_sec"),
                ]
            )
    elif report_type == "compare_ranking":
        # The per-side sample counts ride on the rows for the screen only.
        for r in rows:
            w.writerow(list(r[:5]))
    else:
        for r in rows:
            w.writerow(list(r))
    if after_rows:
        w.writerow([])
        for r in after_rows:
            w.writerow([inert(cell) for cell in r])
    buf.seek(0)
    fname = f"{_CSV_FILE_STEMS.get(report_type, report_type)}_{ctx.from_date}_{ctx.to_date}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/reports/{report_type}", response_model=ReportResponse)
@limiter.limit(DEFAULT_LIMIT)
async def get_report(
    request: Request,
    report_type: str,
    limit: int | None = Query(default=None, ge=1, le=REPORT_ROWS_MAX),
    format: str | None = Query(
        default=None,
        pattern="^(json|csv|xlsx|pptx)$",
        description="json (the default) or csv for every report; xlsx (a workbook) for council_summary and "
        "route_table; pptx (three slides) for council_summary only.",
    ),
    preset: str | None = Query(
        default=None,
        description="Named on-time window (pipeline.reports.rankings.ON_TIME_PRESETS): 'standard_m1_p5', "
        "the default (no more than 60s early and 300s late), or 'legacy_60s' (up to 60s late, any early "
        "departure on time), which only the on_time, route_table and council_summary reports take; the "
        "default changes nothing on the others. Mutually exclusive with the tolerances.",
    ),
    early_tolerance_sec: int | None = Query(
        default=None,
        ge=0,
        description="on_time/route_table/council_summary only: how many seconds early a departure may still "
        "be 'on time'; unset, the default preset's 60s, and early=any counts every early departure. On "
        "route_table/council_summary it is also how early a departure must be to count in the "
        "early-departure rate, 60s with no early bound.",
    ),
    late_tolerance_sec: int | None = Query(
        default=None,
        ge=0,
        description="on_time/route_table/worst_5min/council_summary: the late-side cutoff (default 300s, "
        "the default preset's, and worst_5min's own five minutes). An on-time count is exact for "
        "60s or 300s with no early tolerance or one on a whole minute up to 300s "
        "(pipeline.histogram.exact_window), and a histogram estimate otherwise; worst_5min's count is "
        "a histogram estimate. A cutoff of 1800s or more, or an early tolerance over 300s, is scanned "
        "live, past the histogram's open end buckets.",
    ),
    late: int | None = Query(
        default=None,
        ge=0,
        le=3600,
        description="The scope's on-time late tolerance in seconds. Applied by on_time, route_table and "
        "council_summary; otherwise ignored and reported false in scope_applied (worst_5min's "
        "threshold stays its own late_tolerance_sec).",
    ),
    early: EarlyTolerance = Depends(scope_early),
    threshold_sec: int | None = Query(
        default=None,
        ge=0,
        description="delay_certificate only: a departure's dep_delay must STRICTLY EXCEED this "
        "many seconds to be included. Defaults to "
        "pipeline.reports.council.DEFAULT_DELAY_CERTIFICATE_THRESHOLD_SEC.",
    ),
    include_sparse: bool = Query(
        default=False,
        description="route_table/ranking/ranking_best only: also rank routes observed fewer than "
        "reliable_min_samples times in the period.",
    ),
    include_retired: bool = Query(
        default=False,
        description="Route lists only: keep route codes the current timetable no longer runs "
        "(see pipeline.route_catalog.retired_route_codes), which are left out by default.",
    ),
    include_zero_delay: bool = Query(
        default=False,
        description="Route lists only: keep routes whose every observation reads exactly 0 seconds of "
        "delay (see pipeline.route_catalog.zero_delay_route_codes), which are left out by default.",
    ),
    order: str | None = Query(
        default=None,
        pattern="^(worst|best)$",
        description="on_time and route_table only: 'worst' (the default) lists the routes that need "
        "attention first (on_time: the lowest on-time rate); 'best' the other end first.",
    ),
    sort: str | None = Query(
        default=None,
        pattern=f"^({'|'.join(ROUTE_TABLE_SORTS)})$",
        description="route_table only: the figure the table is sorted by, the average delay "
        f"('{DEFAULT_ROUTE_TABLE_SORT}') unless named.",
    ),
    lang: str | None = Query(
        default=None,
        pattern="^(ja|en)$",
        description="format=csv/xlsx/pptx only. In a CSV: the language of the rows written to the file's "
        "reader, the data-source credit and dwell_run's message standing in for its rows; no other row reads "
        "it; unset, they follow Accept-Language, as a download link sends the browser's language rather "
        "than the app's, so the app sets it to its UI language. In a workbook or slides: the language of "
        "the whole file, Japanese unless it names English.",
    ),
    layout: str | None = Query(
        default=None, description=f"route_table with format=xlsx only. {LAYOUT_QUERY_DESCRIPTION}"
    ),
    agency_id: int = Depends(get_agency),
    ctx: RangeCtx = Depends(get_agency_range_ctx),
    conn: asyncpg.Connection = Depends(get_conn),
    ch: AsyncClient = Depends(get_ch),
    locale: str = Depends(get_locale),
) -> ReportResponse | Response:
    """Compute the named report live and render it."""
    return await render_report(
        report_type,
        limit=limit,
        format=format,
        preset=preset,
        early_tolerance_sec=early_tolerance_sec,
        late_tolerance_sec=late_tolerance_sec,
        late=late,
        early=early,
        threshold_sec=threshold_sec,
        include_sparse=include_sparse,
        include_retired=include_retired,
        include_zero_delay=include_zero_delay,
        order=order,
        sort=sort,
        lang=lang,
        layout=layout,
        agency_id=agency_id,
        ctx=ctx,
        conn=conn,
        ch=ch,
        locale=locale,
    )


async def _listed_references(
    agency_id: int,
    ctx: RangeCtx,
    conn: asyncpg.Connection,
    rows: list,
    early_tolerance_sec: int | None,
    late_tolerance_sec: int | None,
) -> dict | None:
    """The reference of each route ``rows`` lists, under the rows' own window,
    or None when it cannot be read: it is context beside the rows, so a failed
    read leaves the list standing without it."""
    try:
        references = await compute_route_references(
            agency_id, ctx, conn, early_tolerance_sec=early_tolerance_sec, late_tolerance_sec=late_tolerance_sec
        )
    except Exception:
        _log.exception("route references: could not read agency %s's trailing window", agency_id)
        return None
    return route_references_for(references, [r[0] for r in rows])


async def council_corridor_section(conn: asyncpg.Connection, ch: AsyncClient, agency_id: int, ctx: RangeCtx) -> dict:
    """The council report's corridor section over ``ctx``'s dates, the
    timetables those in force on its last day. A failed read leaves the
    report standing with ``corridors`` None, which says they could not be
    read rather than that the agency runs along none; a failed stamp leaves
    the corridors standing without it."""
    section: dict[str, Any] = {
        "date": ctx.to_date.isoformat(),
        "min_consecutive_places": MIN_CONSECUTIVE_PLACES,
        "corridors": None,
        "definition": None,
    }
    try:
        section["corridors"] = await council_corridors(conn, ch, agency_id, ctx.to_date, ctx.from_date, ctx.to_date)
    except Exception:
        _log.warning("council summary: corridors unavailable for agency %s", agency_id, exc_info=True)
        return section
    if any(row["observed"]["days"] for corridor in section["corridors"] for row in corridor["observed"]):
        try:
            section["definition"] = await observed_definition(conn, agency_id, ctx.from_date, ctx.to_date)
        except Exception:
            _log.warning("council summary: corridor stamp unavailable for agency %s", agency_id, exc_info=True)
    return section


async def render_report(
    report_type: str,
    *,
    agency_id: int,
    ctx: RangeCtx,
    conn: asyncpg.Connection,
    ch: AsyncClient,
    locale: str,
    limit: int | None = None,
    format: str | None = None,
    preset: str | None = None,
    early_tolerance_sec: int | None = None,
    late_tolerance_sec: int | None = None,
    late: int | None = None,
    early: EarlyTolerance = None,
    threshold_sec: int | None = None,
    include_sparse: bool = False,
    include_retired: bool = False,
    include_zero_delay: bool = False,
    order: str | None = None,
    sort: str | None = None,
    lang: str | None = None,
    layout: str | None = None,
    corridors: dict | None = None,
) -> ReportResponse | Response:
    """``GET /reports/{report_type}``'s whole computation, for a caller that
    has resolved the request's parameters itself: a frozen snapshot stores
    exactly what the endpoint would serve. Each argument means what the
    endpoint's parameter of the same name means; the endpoint also bounds
    ``limit``, ``late`` and the ``sort``/``order``/``lang`` values, which a
    caller of this function checks itself. ``corridors``, for
    ``council_summary`` only, is a :func:`council_corridor_section` the caller
    read once for several renders, so every language a snapshot stores holds
    the same section; without it the section is read here."""
    if report_type not in _REPORT_TYPES:
        raise HTTPException(status_code=404, detail=f"Unknown report type '{report_type}'")

    if late is not None and late_tolerance_sec is not None:
        raise HTTPException(status_code=400, detail="late and late_tolerance_sec set the same tolerance; pass one")
    if early is not None and early_tolerance_sec is not None:
        raise HTTPException(status_code=400, detail="early and early_tolerance_sec set the same tolerance; pass one")
    if late is not None and report_type in _SCOPE_LATE_TYPES:
        late_tolerance_sec = late
    early_tolerance: EarlyTolerance = early_tolerance_sec
    if early is not None and report_type in _EARLY_TOLERANCE_TYPES:
        early_tolerance = early

    if preset is not None and report_type not in _EARLY_TOLERANCE_TYPES:
        _preset_window(preset, early_tolerance, late_tolerance_sec)
        # The default overrides nothing, so it stays accepted everywhere. Any
        # other preset is an on-time window, which worst_5min (whose late
        # tolerance is its own over-5-minute cutoff) and the reports without
        # a tolerance would otherwise misread or reject under another name.
        if preset != DEFAULT_PRESET:
            raise HTTPException(
                status_code=400,
                detail=f"preset '{preset}' only applies to the on_time/route_table/council_summary reports",
            )
    if report_type in _EARLY_TOLERANCE_TYPES:
        # The one place a report's on-time window is resolved, so the rows
        # and the definition beside them read the same pair.
        early_tolerance_sec, late_tolerance_sec = _preset_window(preset, early_tolerance, late_tolerance_sec)
    elif early_tolerance is not None:
        raise HTTPException(
            status_code=400,
            detail="early_tolerance_sec only applies to the on_time/route_table/council_summary reports",
        )
    if late_tolerance_sec is not None and report_type not in _LATE_TOLERANCE_TYPES:
        raise HTTPException(
            status_code=400,
            detail="late_tolerance_sec only applies to the on_time/route_table/worst_5min/council_summary reports",
        )
    if threshold_sec is not None and report_type != "delay_certificate":
        raise HTTPException(status_code=400, detail="threshold_sec only applies to the delay_certificate report")
    if include_sparse and report_type not in _FLOORED_TYPES:
        raise HTTPException(
            status_code=400, detail="include_sparse only applies to the ranking and route_table reports"
        )
    if include_retired and report_type not in _ROUTE_LIST_TYPES:
        raise HTTPException(status_code=400, detail="include_retired only applies to the route lists")
    if include_zero_delay and report_type not in _ROUTE_LIST_TYPES:
        raise HTTPException(status_code=400, detail="include_zero_delay only applies to the route lists")
    if order is not None and report_type not in _ORDERED_TYPES:
        raise HTTPException(status_code=400, detail="order only applies to the on_time and route_table reports")
    if sort is not None and report_type != "route_table":
        raise HTTPException(status_code=400, detail="sort only applies to the route_table report")
    office = format in OFFICE_FORMATS
    route_workbook = report_type == "route_table" and format == "xlsx"
    if office and report_type != "council_summary" and not route_workbook:
        raise HTTPException(
            status_code=400,
            detail="format=xlsx only applies to the council_summary and route_table reports"
            if format == "xlsx"
            else f"format={format} only applies to the council_summary report",
        )
    if layout is not None and not route_workbook:
        raise HTTPException(status_code=400, detail="layout only applies to the route_table report with format=xlsx")
    columns = resolve_layout(layout, "routes", ROUTE_TABLE_LAYOUT)
    if lang is not None and format != "csv" and not office:
        raise HTTPException(status_code=400, detail="lang only applies to format=csv, xlsx or pptx")

    # Resolved from the same (now-validated) params compute_on_time/
    # compute_worst_5min themselves consume below, so this can never show a
    # tolerance different from the one the rows were actually computed with.
    definition, _schedule = await report_definition(
        conn,
        ch,
        agency_id,
        ctx,
        report_type,
        early_tolerance_sec=early_tolerance_sec,
        late_tolerance_sec=late_tolerance_sec,
        csv=format == "csv",
        # The council report states the figures its verdict reads instead.
        read_feed_quality=report_type != "council_summary",
    )
    # A CSV's credit is written to its reader; a workbook or deck is one
    # language throughout, Japanese unless the request names English.
    file_locale = (lang or "ja") if office else (lang or locale)
    credit = (
        credit_line(await conn.fetchval("SELECT feed_url FROM agencies WHERE agency_id=$1", agency_id), file_locale)
        if format == "csv" or office
        else None
    )
    # The council report is frozen: its CSV gains no rows.
    annotations = (
        await _csv_annotation_rows(conn, agency_id, ctx) if format == "csv" and report_type != "council_summary" else []
    )

    n = limit or 100
    intent: dict = {}
    rows: list
    rows_total: int | None = None
    left_out: dict[str, frozenset[str]] = {}
    if report_type in _ROUTE_LIST_TYPES:
        left_out = await left_out_route_codes(conn, agency_id, ctx)
    kept = {reason for reason, keep in ((RETIRED, include_retired), (ZERO_DELAY, include_zero_delay)) if keep}
    n_fetch = rows_to_fetch(n, left_out)
    left_out_rows = dict.fromkeys(left_out, 0)
    table_sort: str | None = None
    table_order: RouteTableOrder | None = None
    reference: dict | None = None
    compare_summary: dict | None = None

    def listed(route_rows: list) -> list:
        """pipeline.route_catalog.route_list over this request, recording each
        reason's count for the response."""
        shown, counts = route_list(route_rows, n, left_out, kept)
        left_out_rows.update(counts)
        return shown

    def listed_total(route_rows: list) -> int:
        return len(kept_rows(route_rows, left_out, kept))

    if report_type == "route_table":
        table_sort = sort or DEFAULT_ROUTE_TABLE_SORT
        table_order = "best" if order == "best" else "worst"
        table = sort_route_table(
            await compute_route_table(
                agency_id,
                ctx,
                conn,
                ch=ch,
                min_samples=MIN_GROUP_SAMPLES if include_sparse else RANKING_MIN_SAMPLES,
                early_tolerance_sec=early_tolerance_sec,
                late_tolerance_sec=late_tolerance_sec,
            ),
            table_sort,
            table_order,
        )
        rows_total = listed_total(table)
        rows = [(*r, on_time_pct_low_confidence(r[2], r[5]), on_time_pct_margin_pp(r[2], r[5])) for r in listed(table)]
        left_out_rows.update(left_out_counts(table, left_out))
        reference = await _listed_references(agency_id, ctx, conn, rows, early_tolerance_sec, late_tolerance_sec)
        intent = {
            "query_type": "route_table",
            "sort": table_sort,
            "order": table_order,
            "service": _service_label(ctx),
            "early_departure_sec": definition.early_departure_sec,
        }
    elif report_type in _RANKING_TYPES:
        sort_order = "asc" if report_type == "ranking_best" else "desc"
        ranked = await compute_ranking(
            agency_id,
            ctx,
            conn,
            ch=ch,
            sort_order=sort_order,
            limit=None,
            min_samples=MIN_GROUP_SAMPLES if include_sparse else RANKING_MIN_SAMPLES,
        )
        rows_total = listed_total(ranked)
        rows = listed(ranked)
        intent = {"query_type": "ranking", "sort_order": sort_order, "service": _service_label(ctx)}
    elif report_type == "on_time":
        sort_order = "desc" if order == "best" else "asc"
        rated = await compute_on_time(
            agency_id,
            ctx,
            conn,
            ch=ch,
            limit=None,
            sort_order=sort_order,
            early_tolerance_sec=early_tolerance_sec,
            late_tolerance_sec=late_tolerance_sec,
        )
        rows_total = listed_total(rated)
        # Appends `low_confidence` (95% Wilson interval too wide to trust the
        # percentage) and `margin_pp` (that interval's half-width) as a
        # display-layer annotation — doesn't change compute_on_time's own
        # 5-tuple contract, so the Ask tools' columns are unaffected. See
        # annotate_on_time_pct_confidence.
        rows = [(*r, on_time_pct_margin_pp(r[2], r[4])) for r in annotate_on_time_pct_confidence(listed(rated))]
        intent = {"query_type": "on_time", "sort_order": sort_order, "service": _service_label(ctx)}
        # The on-time list's CSV writes no reference, so it reads none.
        if format != "csv":
            reference = await _listed_references(agency_id, ctx, conn, rows, early_tolerance_sec, late_tolerance_sec)
    elif report_type == "worst_5min":
        rows = await compute_worst_5min(
            agency_id, ctx, conn, ch=ch, limit=n_fetch, late_tolerance_sec=late_tolerance_sec
        )
        rows = listed(rows)
        intent = {"query_type": "worst_5min", "service": _service_label(ctx)}
    elif report_type == "compare_ranking":
        sides = await compare_sides(agency_id, ctx, conn, ch=ch)
        compared = compare_rows(sides, None)
        kept_compared = kept_rows(compared, left_out, kept)
        rows_total = len(kept_compared)
        if format != "csv":
            compare_summary = summarize_compare(sides, {r[0] for r in kept_compared})
        rows = listed(compared)
        intent = {"query_type": "compare_ranking"}
    elif report_type == "route_delay":
        # Floors at the group minimum, not the ranking's league-table minimum,
        # so the list keeps its routes when the scope narrows to one timetable.
        listed_routes = await compute_ranking(
            agency_id, ctx, conn, ch=ch, sort_order="desc", limit=None, min_samples=MIN_GROUP_SAMPLES
        )
        rows_total = listed_total(listed_routes)
        rows = listed(listed_routes)
        intent = {"query_type": "ranking", "sort_order": "desc", "service": _service_label(ctx)}
    elif report_type == "trend":
        # Daily series + hour-of-day heatmap for the granular Trend tab.
        series = await compute_trend_series(agency_id, ctx, conn, ch=ch)
        hourly = await compute_hourly_heatmap(agency_id, ctx, conn, ch=ch)
        dow_band = hourly_cells_to_dow_band(hourly, locale=locale)
        days = series["days"]
        if format == "csv":
            return _csv_response(report_type, days, ctx, definition, credit=credit, annotations=annotations)
        text = format_trend_text(days, ctx.from_date, ctx.to_date, locale=locale)
        return ReportResponse(
            report_type=report_type,
            rendered_at=datetime.now(timezone.utc),
            text=text,
            rows=[{"days": days, "hourly": hourly, "dow_band": dow_band}],
            ctx=_report_ctx(ctx),
            definition=definition,
            scope_applied=report_scope_applied(report_type),
        )
    elif report_type == "dwell_run":
        payload = await compute_dwell_run_decomposition(agency_id, ctx, conn)
        # format_dwell_run_text itself is the single source of truth for the
        # available/time_band_supported "not a real zero" messages -- reusing
        # it here (rather than re-deriving the same two strings a second
        # time) is what guarantees the CSV export can never drift from the
        # JSON/text response's own wording for these two states. In a CSV it
        # stands in for the rows, written to the reader like the credit.
        text = format_dwell_run_text(payload, locale=lang or locale)
        if format == "csv":
            if (
                not payload["available"]
                or not payload.get("time_band_supported", True)
                or payload["unavailable_reason"]
            ):
                return _csv_response(
                    report_type,
                    [],
                    ctx,
                    definition,
                    unavailable_message=text,
                    credit=credit,
                    annotations=annotations,
                )
            return _csv_response(
                report_type, payload["routes"], ctx, definition, credit=credit, annotations=annotations
            )
        return ReportResponse(
            report_type=report_type,
            rendered_at=datetime.now(timezone.utc),
            text=text,
            rows=[payload],
            ctx=_report_ctx(ctx),
            definition=definition,
            scope_applied=report_scope_applied(report_type),
        )
    elif report_type == "council_summary":
        assert late_tolerance_sec is not None  # resolved with the window above
        agency_row = await conn.fetchrow("SELECT agency_name FROM agencies WHERE agency_id = $1", agency_id)
        agency_name = agency_row["agency_name"] if agency_row else str(agency_id)
        payload = await compute_council_summary(
            agency_id,
            ctx,
            conn,
            ch,
            early_tolerance_sec=early_tolerance_sec,
            late_tolerance_sec=late_tolerance_sec,
        )
        row = (
            payload["on_time_pct"],
            payload["avg_delay_min"],
            payload["samples"],
            payload["planned_trips"],
            payload["executed_trips"],
            payload["service_delivered_pct"],
            payload["early_departure_pct"],
        )
        gate = payload["comparability"]
        # The figures the verdict judges, from the board's cached row, so the
        # document states one coverage and one clamp share; without a verdict,
        # this agency's own, read the board's way.
        quality = (
            feed_quality_of(agency_id, gate, observed=gate["reason"] != "no_data")
            if gate
            else await compute_agency_feed_quality(conn, agency_id, ctx.from_date, ctx.to_date)
        )
        definition = definition.model_copy(update={"feed_quality": None if quality is None else [quality]})
        if corridors is None:
            corridors = await council_corridor_section(conn, ch, agency_id, ctx)
        if format == "csv":
            # The CSV's caveat rows stay Japanese-only (see _csv_response's own
            # docstring), matching format_definition_csv_line's existing
            # convention -- unlike the JSON `text` body below, which honors
            # the request's locale. The verdict's reason stays its code, which
            # the caveat rows put in words; no verdict leaves its columns blank.
            verdict = ("", "", "", "", "")
            if gate:
                comparable = "はい" if gate["comparable"] else "いいえ"
                verdict = (comparable, gate["reason"] or "", gate["coverage_pct"], gate["ci_low"], gate["ci_high"])
            csv_row = (*row, *verdict)
            footnotes = format_council_summary_footnotes(definition, payload, locale="ja")
            footnotes += format_council_corridors(corridors, definition, payload, locale="ja")[1]
            return _csv_response(
                report_type,
                [csv_row],
                ctx,
                definition,
                extra_footnotes=footnotes,
                credit=credit,
                annotations=annotations,
                after_rows=format_council_corridors_csv(corridors, locale="ja"),
            )
        text_locale = file_locale if office else locale
        text = format_council_summary_text(
            payload, definition, agency_name, ctx.from_date, ctx.to_date, locale=text_locale, corridors=corridors
        )
        council = ReportResponse(
            report_type=report_type,
            rendered_at=datetime.now(timezone.utc),
            text=text,
            rows=[row],
            ctx=_report_ctx(ctx),
            definition=definition,
            scope_applied=report_scope_applied(report_type),
            delivered_scope_applied=_COUNCIL_DELIVERED_SCOPE,
            covered_days=payload["covered_days"],
            window_days=payload["window_days"],
            delivered_missing=payload["delivered_missing"],
            comparability=CouncilComparability(**gate, thresholds=COMPARABILITY_THRESHOLDS) if gate else None,
            corridors=CouncilCorridors.model_validate(corridors),
        )
        if office:
            assert format in OFFICE_FORMATS
            report = council.model_dump(mode="json", by_alias=True)
            document = council_document(report, agency_name=agency_name, credit=credit, locale=text_locale)
            return await office_response(format, document)
        return council
    elif report_type == "delay_certificate":
        threshold = DEFAULT_DELAY_CERTIFICATE_THRESHOLD_SEC if threshold_sec is None else threshold_sec
        # The CSV's rows and day markers are Japanese-only, matching
        # council_summary's CSV branch and format_definition_csv_line.
        rows, rows_total = await compute_delay_certificate(
            agency_id, ctx, conn, ch, threshold_sec=threshold, limit=n, locale="ja" if format == "csv" else locale
        )
        if format == "csv":
            footnotes = format_delay_certificate_footnotes(threshold, len(rows), rows_total, locale="ja")
            return _csv_response(
                report_type,
                rows,
                ctx,
                definition,
                extra_footnotes=footnotes,
                credit=credit,
                annotations=annotations,
            )
        observed: bool | None = True
        if rows_total == 0:
            # Only tells an empty list's two causes apart, so a failed probe
            # leaves that unknown rather than failing a complete response.
            try:
                observed = await delay_certificate_observed(agency_id, ctx, conn, ch)
            except Exception:
                _log.warning("delay_certificate: observed probe failed for agency %s", agency_id, exc_info=True)
                observed = None
        text = format_delay_certificate_text(
            rows, threshold, rows_total, locale=locale, observed=observed, definition=definition
        )
        return ReportResponse(
            report_type=report_type,
            rendered_at=datetime.now(timezone.utc),
            text=text,
            rows=rows,
            ctx=_report_ctx(ctx),
            definition=definition,
            scope_applied=report_scope_applied(report_type),
            rows_total=rows_total,
            observed=observed,
        )
    else:
        raise HTTPException(status_code=500, detail="unreachable")

    if format == "csv":
        return _csv_response(
            report_type, rows, ctx, definition, credit=credit, annotations=annotations, reference=reference
        )

    text = format_result(intent["query_type"], rows, intent, locale=locale)
    response = ReportResponse(
        report_type=report_type,
        rendered_at=datetime.now(timezone.utc),
        text=text,
        rows=rows,
        ctx=_report_ctx(ctx),
        definition=definition,
        scope_applied=report_scope_applied(report_type),
        rows_total=rows_total,
        reliable_min_samples=RANKING_MIN_SAMPLES if report_type in _FLOORED_TYPES else None,
        retired_rows=left_out_rows.get(RETIRED),
        zero_delay_rows=left_out_rows.get(ZERO_DELAY),
        sort=table_sort if report_type == "route_table" else None,
        order=table_order if report_type == "route_table" else None,
        reference=RouteReferences.model_validate(reference) if reference is not None else None,
        compare_summary=CompareSummary.model_validate(compare_summary) if compare_summary is not None else None,
    )
    if route_workbook:
        agency_name = await conn.fetchval("SELECT agency_name FROM agencies WHERE agency_id = $1", agency_id)
        routes_document = route_table_document(
            response.model_dump(mode="json", by_alias=True),
            agency_name=agency_name or str(agency_id),
            credit=credit,
            min_samples=MIN_GROUP_SAMPLES if include_sparse else RANKING_MIN_SAMPLES,
            include_retired=include_retired,
            include_zero_delay=include_zero_delay,
            locale=file_locale,
            layout=columns,
        )
        return await workbook_response(routes_document)
    return response

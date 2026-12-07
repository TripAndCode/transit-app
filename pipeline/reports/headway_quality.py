"""Excess Waiting Time / coefficient of variation / long-gap rate / bunching
rate for high-frequency routes, built on `agg_route_headway_daily`.

Each day is judged by the timetable in force on it: `agg_route_headway_daily`
carries, per (route, date), that timetable's scheduled median, high-frequency
test and scheduled sums (see `pipeline.analyze`'s builder and
`pipeline.static_headways`), and only the days a route is high-frequency on
are pooled. A route high-frequency on no day in range has nothing meaningful
to compare an "excess" wait against, so it is omitted from this report
entirely, not returned with null metrics. A day whose timetable keeps no
scheduled headways is not judged by another timetable in its place: it is
left out, and the answer counts it. This is a second, narrower panel
alongside the existing `on_time` report (see `api/routers/reports.py`'s
dedicated `/headway_quality` endpoint), not a replacement for it -- a
non-high-frequency route's `on_time` row is completely unaffected.

See `pipeline.headways` for the shared reconstruction/formula module both
`pipeline.analyze`'s two headway builders and the query-time pooling below
depend on.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import NamedTuple

from api.range import RangeCtx, dow_clause
from pipeline.day_types import agrees, load_day_types, load_dominant_day_types
from pipeline import static_headways
from pipeline.headways import coefficient_of_variation_from_pooled
from pipeline.stats import bunching_interval_pct, ewt_interval_min, ewt_sec_of_days, sum_present
from pipeline.strategies.static_join import rt_field_coverage_gap


def _daily_filter(ctx: RangeCtx, next_param: int) -> tuple[str, list, int]:
    """WHERE fragment for `agg_route_headway_daily.date` -- date range + DOW
    + optional route filter.

    No service_type/time_band predicate: `agg_route_headway_daily` has
    neither dimension (a day's gaps are pooled across every service type
    and stop the route runs, see `pipeline.analyze`'s builder docstring), so
    a caller with a `time_band`/`service` filter set still gets an
    unfiltered-on-those-dimensions answer here -- there is nothing narrower
    to fall back to.

    `d.date` is a native DATE column (migration 0039), so -- like
    `pipeline.reports.filters._dist_filter` -- the cast lives on the
    parameter side to stay sargable, not on the column.
    """
    parts = [f"d.date >= (${next_param}::text)::date AND d.date <= (${next_param + 1}::text)::date"]
    params: list = [str(ctx.from_date), str(ctx.to_date)]
    n = next_param + 2

    frag, p, n = dow_clause("d.date", ctx, n)
    if frag != "TRUE":
        parts.append(frag)
        params.extend(p)

    if ctx.routes:
        parts.append(f"d.route_code = ANY(${n}::text[])")
        params.append(list(ctx.routes))
        n += 1

    return " AND ".join(parts), params, n


def _sum_of_all(values: list) -> float | None:
    """The sum, or None when any value is: a total missing one day's part is no total."""
    return None if any(v is None for v in values) else sum(values)


# How many of the agency's routes the static timetable loaded now classified,
# and how many of those as high-frequency: the stand-in for what the
# timetables in force over a range leave unknown.
_FREQUENCY_SQL = """
    SELECT count(*) AS routes, count(*) FILTER (WHERE is_high_frequency) AS high_frequency
    FROM agg_route_headway
    WHERE agency_id = $1
"""

# The timetables in force over a range, as analyze last recorded them
# (pipeline.analyze._record_in_force), in date order.
_IN_FORCE_SQL = """
    SELECT first_day, last_day, content_hash FROM agg_timetable_in_force
    WHERE agency_id = $1 AND first_day <= $3::date AND last_day >= $2::date
    ORDER BY first_day
"""

# Of the contents named, how many keep their routes' classes, and how many of
# their routes they class, and class as high-frequency: the class each one kept
# for every route it plans, at the current version of agg_route_headway
# (pipeline.static_headways). A content kept only at an older version, or with
# any route's class NULL, is unknown, as one keeping nothing is: a class it
# would give now cannot be read from it.
_KEPT_CLASSES_SQL = """
    WITH classes AS (
        SELECT content_hash,
               count(scheduled_headway_median_sec) AS classified,
               count(*) FILTER (WHERE is_high_frequency) AS high_frequency
        FROM route_headway_by_content
        WHERE agency_id = $1 AND content_hash = ANY($2::text[]) AND logic_version = $3
        GROUP BY content_hash
        HAVING bool_and(is_high_frequency IS NOT NULL)
    )
    SELECT count(*) AS kept,
           coalesce(sum(classified), 0) AS classified,
           coalesce(sum(high_frequency), 0) AS high_frequency
    FROM classes
"""

_AVAILABLE = {"unavailable_reason": None, "last_checked": None}
_NO_HIGH_FREQUENCY = {"unavailable_reason": "no_high_frequency_routes", "last_checked": None}


class HeadwayQualityReport(NamedTuple):
    """:func:`compute_headway_quality_report`'s answer."""

    rows: list[dict]
    # High-frequency routes with data in range, none of it on a day of their class.
    routes_off_timetable: int
    # Days in range holding a route-day whose timetable keeps no scheduled headways.
    days_timetable_not_kept: int
    # Days pooled whose timetable keeps its median but not its scheduled sums,
    # which leaves the excess wait of every route pooling one of them None.
    days_scheduled_wait_not_kept: int
    # {"unavailable_reason", "last_checked"}
    unavailable: dict
    # route_code -> {"ewt_min": (low, high) | None, "bunching_pct": (low, high) | None}:
    # 95% intervals clustered by pooled day, kept apart from `rows` so their
    # shape (the endpoint's response) does not change.
    intervals: dict[str, dict[str, tuple[float, float] | None]]


def _covers(segments: list, first: date, last: date) -> bool:
    """Whether *segments*, in date order, leave no day from *first* to *last* uncovered."""
    day = first
    for segment in segments:
        if segment["first_day"] > day:
            return False
        day = max(day, segment["last_day"] + timedelta(days=1))
    return day > last


async def _no_high_frequency_route(agency_id: int, ctx: RangeCtx, conn) -> bool:
    """Whether no timetable in force over *ctx*'s dates classes any route
    high-frequency, while one classes some route.

    Read from the class each timetable in force keeps for every route it
    plans, whether or not the route has a day in range. A day no recorded
    timetable covers, or a timetable in force that keeps no class at the
    current version, is unknown, and the timetable loaded now stands in for
    it: then the loaded one must also class routes but none as high-frequency.
    """
    segments = await conn.fetch(_IN_FORCE_SQL, agency_id, ctx.from_date, ctx.to_date)
    contents = sorted({segment["content_hash"] for segment in segments})
    kept = (
        await conn.fetchrow(_KEPT_CLASSES_SQL, agency_id, contents, static_headways.logic_version())
        if contents
        else None
    )
    if kept is not None and kept["high_frequency"]:
        return False
    if kept is not None and kept["kept"] == len(contents) and _covers(segments, ctx.from_date, ctx.to_date):
        return bool(kept["classified"])
    frequency = await conn.fetchrow(_FREQUENCY_SQL, agency_id)
    return bool(frequency["routes"]) and not frequency["high_frequency"]


async def compute_headway_quality(agency_id: int, ctx: RangeCtx, conn) -> list[dict]:
    """:func:`compute_headway_quality_report`'s rows."""
    return (await compute_headway_quality_report(agency_id, ctx, conn)).rows


async def compute_headway_quality_report(agency_id: int, ctx: RangeCtx, conn) -> HeadwayQualityReport:
    """Per-route EWT / CoV / long-gap-rate over the days each route is
    high-frequency on, how many routes had such days in range but none of
    their class, how many days in range were not judged, and why the panel is
    empty when it is bound to be.

    Each day is judged by the timetable in force on it (its row's scheduled
    columns, see the module docstring). A day whose timetable keeps no
    scheduled headways (`is_high_frequency` NULL) is pooled for no route and
    counted in `days_timetable_not_kept`, by its date.

    The unavailable value is ``{"unavailable_reason", "last_checked"}``. The
    reason is ``no_high_frequency_routes`` when no timetable in force over the
    range classes any route high-frequency, for every route it plans and not
    only those with a day in range (:func:`_no_high_frequency_route`, which
    lets the timetable loaded now stand in where the range's timetables are
    unknown). It is never told while a day in range is not judged. It comes
    from timetables alone, so no renewed feed check could fill the panel, and
    it is told ahead of any coverage gap. Otherwise it is the agency's
    ``pipeline.strategies.static_join.CoverageGap`` when the feed's fields
    are not trusted, and None when the rows are worth reading. The
    timetables' classification is read only to explain an empty answer, so
    a response with rows never pays for it.

    Pools `agg_route_headway_daily`'s per-day sufficient statistics
    (`actual_headway_sum_sec` / `actual_headway_sumsq_sec2` /
    `long_gap_count`) over the in-range days pooled (below), summed as SQL SUM
    would sum them -- additive across any partition of the same gap population
    (see `pipeline.headways`'s module docstring), so this is bit-for-bit the
    same as computing the formulas directly over those days' gaps
    concatenated. EWT compares the pooled actual mean wait against the
    scheduled mean wait of the same days, pooled from each day's own
    timetable's sums (`scheduled_headway_sum_sec` /
    `scheduled_headway_sumsq_sec2`) -- the SAME mean-wait formula applied to
    the timetables' own headway distributions -- an apples-to-apples
    comparison, not actual-vs-median. A pooled day whose timetable was kept
    before its sums were leaves EWT None: its median judges it high-frequency
    and its gaps count, but the scheduled wait would be missing its part.
    `days_scheduled_wait_not_kept` counts such days, by their date.

    The bunching rate pools each pooled day's bunched gaps over the gaps it
    judged (`bunched_count` / `bunching_judged`), exact counts summed. One
    pooled day without them, built before they were stored or before the
    retention floor, leaves the route's rate, and both its counts, None: not
    measured over the range, never a rate over fewer days than its excess
    wait.

    Each day's scheduled side is every service its own timetable runs that
    day (`pipeline.scheduled_headways`). Only the days whose day type
    (`pipeline.day_types`) agrees with the class of the loaded timetable's
    dominant service (`pipeline.headways.dominant_service_ctes`) are pooled, and `day_type`
    names the class. A route whose dominant service has no class is pooled
    over every day, with `day_type` None.

    A route with no high-frequency `agg_route_headway_daily` row in range (no
    RT-reconstructed headway data has accumulated yet, or no day's timetable
    runs it often enough), or none on a day of its class, is omitted entirely
    rather than returned with null metrics -- there is nothing yet to report
    for it.

    `agg_route_headway_daily` is materialized (see `pipeline.analyze`'s
    builder) for any `ingest_strategy` that CAN populate `stop_id`, which is
    a necessary but not sufficient condition -- an agency sharing that wire
    shape without being confirmed to actually populate `stop_id` on its own
    live feed would otherwise get its rows pooled here as if trustworthy.
    This additionally requires a live RT field-coverage verdict for the
    agency (via `pipeline.strategies.static_join.
    rt_field_coverage_gap`) before returning anything, returning no
    rows and a zero count for an unconfirmed agency rather than a
    possibly-empty-but-still-queried result.
    """
    gap = await rt_field_coverage_gap(agency_id, conn)
    if gap is not None:
        if await _no_high_frequency_route(agency_id, ctx, conn):
            return HeadwayQualityReport([], 0, 0, 0, dict(_NO_HIGH_FREQUENCY), {})
        return HeadwayQualityReport([], 0, 0, 0, gap.payload(), {})

    frag, params, _ = _daily_filter(ctx, 2)
    # One scan for the days pooled (high-frequency) and the days not judged
    # (NULL), told apart below.
    judged = await conn.fetch(
        f"""
        SELECT d.route_code, d.date, d.is_high_frequency, d.actual_samples, d.actual_headway_sum_sec,
               d.actual_headway_sumsq_sec2, d.long_gap_count, d.scheduled_headway_sum_sec,
               d.scheduled_headway_sumsq_sec2, d.bunched_count, d.bunching_judged
        FROM agg_route_headway_daily d
        WHERE d.agency_id = $1 AND d.is_high_frequency IS NOT FALSE AND {frag}
        ORDER BY d.route_code, d.date
        """,
        agency_id,
        *params,
    )
    rows = [r for r in judged if r["is_high_frequency"]]
    days_not_kept = len({r["date"] for r in judged if r["is_high_frequency"] is None})
    if not rows and not days_not_kept and await _no_high_frequency_route(agency_id, ctx, conn):
        return HeadwayQualityReport([], 0, 0, 0, dict(_NO_HIGH_FREQUENCY), {})
    classes = await load_dominant_day_types(conn, agency_id) if rows else {}
    day_types = (
        await load_day_types(conn, agency_id, ctx.from_date, ctx.to_date)
        if any(c is not None for c in classes.values())
        else None
    )

    by_route: dict[str, list] = {}
    for r in rows:
        cls = classes.get(r["route_code"])
        if cls is None or day_types is None or agrees(cls, day_types.of(r["date"])):
            by_route.setdefault(r["route_code"], []).append(r)

    out: list[dict] = []
    intervals: dict[str, dict[str, tuple[float, float] | None]] = {}
    for route_code, days in by_route.items():
        n = sum(d["actual_samples"] for d in days)
        sum_sec = sum_present([d["actual_headway_sum_sec"] for d in days])
        sumsq_sec2 = sum_present([d["actual_headway_sumsq_sec2"] for d in days])
        ewt_sec = ewt_sec_of_days(days)
        cov = coefficient_of_variation_from_pooled(n, sum_sec, sumsq_sec2)
        long_gap_count = sum_present([d["long_gap_count"] for d in days])
        long_gap_rate = None if not n or long_gap_count is None else long_gap_count / n
        bunched = _sum_of_all([d["bunched_count"] for d in days])
        bunching_judged = _sum_of_all([d["bunching_judged"] for d in days])
        bunching_rate = None if bunched is None or not bunching_judged else bunched / bunching_judged
        intervals[route_code] = {
            "ewt_min": ewt_interval_min(days),
            "bunching_pct": bunching_interval_pct([(d["bunched_count"], d["bunching_judged"]) for d in days]),
        }
        out.append(
            {
                "route_code": route_code,
                "ewt_sec": ewt_sec,
                "cov": cov,
                "long_gap_rate": long_gap_rate,
                "bunched": bunched,
                "bunching_judged": bunching_judged,
                "bunching_rate": bunching_rate,
                "samples": n,
                "day_type": classes.get(route_code),
            }
        )
    off_timetable = len({r["route_code"] for r in rows} - by_route.keys())
    wait_not_kept = {
        d["date"]
        for days in by_route.values()
        for d in days
        if d["scheduled_headway_sum_sec"] is None or d["scheduled_headway_sumsq_sec2"] is None
    }
    return HeadwayQualityReport(out, off_timetable, days_not_kept, len(wait_not_kept), dict(_AVAILABLE), intervals)

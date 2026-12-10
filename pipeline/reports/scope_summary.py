"""The data behind the scope controls' visuals.

Every section of figures reads ``agg_route_daily_dist`` alone: it has a true
DATE column for a sargable range scan and a 37-bin delay histogram, so the
controls never wait on a live ClickHouse scan. The aggregate has no hour of
day, stop or direction, so ``time_band``, ``hour``, ``stop`` and ``dir`` are
not applied here; the endpoint's ``scope_applied`` says so.

Each section drops the one condition it exists to choose:

- ``days``: the last :data:`DAYS_WINDOW` days of data, ignoring the period
  and the weekday filter, so the brush can move the period anywhere.
- ``weekdays``: the selected period, ignoring the weekday filter.
- ``routes``: the selected period, ignoring the routes filter.
- ``tolerance``: the whole scope, as the on-time share at each late
  tolerance under the scope's early bound (the default preset's unless the
  scope names one), counted as the screens count it
  (:func:`pipeline.histogram.count_on_time`): exact at one and five minutes
  when the early bound, if any, is on a bucket edge, a histogram estimate
  elsewhere. An early bound below the histogram's floor
  leaves it empty: only the observations themselves could count it, and the
  controls never wait on that scan.

``day_types`` is not a section of figures: it lists the day-type buckets the
agency's calendar splits the agency into, the choices the timetable control
offers. Every section reads one day-type resolution, over the period and the
``days`` strip together (:class:`api.range.ServiceDates`), so the choices, the
strip and the period's sections never split the agency two ways.

``feed_missing`` lists the ``days`` window's dates the agency's feed holds
no data on, read from ``agg_daily_trend`` by
:func:`pipeline.reports.feed_coverage.feed_days`: a day the strip leaves empty
because the scope's routes did not run is not one of them.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from typing import Any

from api.range import RangeCtx, day_types_for, resolve_service_dates
from pipeline.histogram import N_BUCKETS, count_on_time, within_histogram
from pipeline.reports.feed_coverage import days_without, feed_days
from pipeline.reports.filters import _dist_filter
from pipeline.reports.rankings import DEFAULT_EARLY_TOLERANCE_SEC

DAYS_WINDOW = 90
TOLERANCE_STEPS_SEC = tuple(range(0, 601, 60))
_ISO_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _avg_min(sum_delay_sec: Any, samples: Any) -> float:
    return round(float(sum_delay_sec) / float(samples) / 60.0, 2)


async def _grouped(agency_id: int, ctx: RangeCtx, conn: Any, key_sql: str) -> list:
    where, params, _ = _dist_filter(ctx, next_param=2)
    sql = (
        f"SELECT {key_sql} AS key, SUM(samples) AS samples, SUM(sum_delay_sec) AS sum_delay_sec "
        f"FROM agg_route_daily_dist WHERE agency_id = $1 AND {where} "
        "GROUP BY 1 HAVING SUM(samples) > 0 ORDER BY 1"
    )
    return await conn.fetch(sql, agency_id, *params)


# One pass of element sums rather than unnest, which would expand every
# row N_BUCKETS times before regrouping.
_HIST_SUMS_SQL = ", ".join(f"COALESCE(SUM(hist[{i}]), 0) AS h{i}" for i in range(1, N_BUCKETS + 1))


async def _merged_hist(agency_id: int, ctx: RangeCtx, conn: Any) -> tuple[list[int], int, int, int]:
    """The scope's merged histogram, its sample count and its exact on-time
    (delay of at most one minute) and over-five-minutes counts."""
    where, params, _ = _dist_filter(ctx, next_param=2)
    sql = (
        "SELECT COALESCE(SUM(samples), 0) AS samples, COALESCE(SUM(on_time_count), 0) AS on_time, "
        f"COALESCE(SUM(late5_count), 0) AS late5, {_HIST_SUMS_SQL} "
        f"FROM agg_route_daily_dist WHERE agency_id = $1 AND {where}"
    )
    row = await conn.fetchrow(sql, agency_id, *params)
    return (
        [int(row[f"h{i}"]) for i in range(1, N_BUCKETS + 1)],
        int(row["samples"]),
        int(row["on_time"]),
        int(row["late5"]),
    )


async def compute_scope_summary(
    agency_id: int, ctx: RangeCtx, conn: Any, *, early_sec: int | None = DEFAULT_EARLY_TOLERANCE_SEC
) -> dict:
    span = await conn.fetchrow(
        "SELECT MIN(date) AS earliest, MAX(date) AS latest FROM agg_route_daily_dist WHERE agency_id = $1",
        agency_id,
    )
    earliest, latest = span["earliest"], span["latest"]
    if latest is None:
        day_types = await day_types_for(ctx, conn, agency_id)
        return {
            "earliest": None,
            "latest": None,
            "window_from": None,
            "days": [],
            "weekdays": [],
            "routes": [],
            "tolerance": [],
            "day_types": list(day_types.buckets),
            "feed_missing": [],
        }

    window_from = max(earliest, latest - timedelta(days=DAYS_WINDOW - 1))
    ctx = await resolve_service_dates(ctx, conn, agency_id, from_date=window_from, to_date=latest)
    day_types = await day_types_for(ctx, conn, agency_id, from_date=window_from, to_date=latest)
    window = replace(ctx, from_date=window_from, to_date=latest, dow="all")
    days = [
        {"date": r["key"], "avg_min": _avg_min(r["sum_delay_sec"], r["samples"]), "samples": int(r["samples"])}
        for r in await _grouped(agency_id, window, conn, "date")
    ]
    weekdays = [
        {
            "dow": _ISO_WEEKDAYS[int(r["key"]) - 1],
            "avg_min": _avg_min(r["sum_delay_sec"], r["samples"]),
            "samples": int(r["samples"]),
        }
        for r in await _grouped(agency_id, replace(ctx, dow="all"), conn, "EXTRACT(ISODOW FROM date)::int")
    ]
    routes = [
        {"route_code": r["key"], "avg_min": _avg_min(r["sum_delay_sec"], r["samples"]), "samples": int(r["samples"])}
        for r in await _grouped(agency_id, replace(ctx, routes=()), conn, "route_code")
    ]

    hist, samples, on_time, late5 = await _merged_hist(agency_id, ctx, conn)
    tolerance: list[dict[str, Any]] = []
    if samples and within_histogram(early_sec, max(TOLERANCE_STEPS_SEC)):
        for late in TOLERANCE_STEPS_SEC:
            count = count_on_time(hist, early_sec, late, samples=samples, on_time_count=on_time, late5_count=late5)
            tolerance.append({"late_sec": late, "on_time_pct": round(count * 100.0 / samples, 1)})
    return {
        "earliest": earliest,
        "latest": latest,
        "window_from": window_from,
        "days": days,
        "weekdays": weekdays,
        "routes": routes,
        "tolerance": tolerance,
        "day_types": list(day_types.buckets),
        "feed_missing": days_without(window_from, latest, await feed_days(agency_id, window_from, latest, conn)),
    }

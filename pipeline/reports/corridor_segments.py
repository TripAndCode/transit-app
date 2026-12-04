"""Running time along a corridor (pipeline.reports.corridors), stretch by
stretch and operator by operator, from the running time per timetable segment
(`agg_route_segment_runtime`) and slow zones' weekly rule
(pipeline.reports.slow_zones).

**Which segments make a stretch.** Between two neighbouring places, an
operator's stretch is every stop pair of its timetable that runs directly
from one of its stops at the first place to one at the second, in that
direction (:func:`stretch_pairs`). Its runs over those pairs are pooled, as
slow zones pool a pair over its routes. A trip calling at a stop between the
two places has no such pair, and its stretch is not measured: the aggregate
keeps each pair's runs with no trip, so the runs of two pairs in a row cannot
be put back together into one run, a sum of the pairs' medians is not the
median of a run across both, and the second pair's time band is that of the
departure from the stop between. Slow zones' thresholds are set for one stop
pair, not for such a sum.

**Nothing is pooled across operators.** Each operator's figures stand side by
side, ordered by its name, each gated on its own field coverage and its own
run floor, each week read under its own timetable. Nothing is ranked: running
times are the feed's prediction (``value_basis``), and ranking stretches by
minutes lost waits for an observed-position basis.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any, Literal, NamedTuple

from api.range import TIME_BAND_RANGES
from pipeline import perf
from pipeline.reports.corridors import Direction, _pairs, _point_rows, _resolved
from pipeline.reports.definition import VALUE_BASIS
from pipeline.reports.slow_zones import (
    SegmentWeek,
    SlowZoneDayType,
    WeekWindow,
    slow_streak,
    week_series,
    week_window,
    weekly_ctes,
)
from pipeline.strategies.static_join import rt_field_coverage_gap

#: ``unavailable``: the operator's arrivals are not trusted. ``no_direct_pair``:
#: no run of a stop pair directly between the two places in the band and day
#: type over the window. ``no_runs``: such pairs, but no observed run in the
#: newest week. ``too_few_runs``: fewer runs in the newest week than the floor.
StretchStatus = Literal["measured", "too_few_runs", "no_runs", "no_direct_pair", "unavailable"]


class StretchPair(NamedTuple):
    from_stop_id: str
    to_stop_id: str
    low: int
    direction: Direction


def stretch_pairs(stops: Mapping[str, int], lows: Iterable[int]) -> list[StretchPair]:
    """Every stop pair of one operator, whose *stops* are keyed to their
    place's ordinal, running directly between the neighbouring places *low*
    and *low* + 1: ``forward`` from a stop at the first to one at the second,
    ``reverse`` the other way."""
    at: dict[int, list[str]] = {}
    for stop_id, ordinal in sorted(stops.items()):
        at.setdefault(ordinal, []).append(stop_id)
    out = []
    for low in lows:
        for a in at.get(low, []):
            for b in at.get(low + 1, []):
                out.append(StretchPair(a, b, low, "forward"))
                out.append(StretchPair(b, a, low, "reverse"))
    return out


_SQL = (
    "WITH stretch AS (\n"
    "    SELECT * FROM unnest($6::text[], $7::text[], $8::int[], $9::text[])\n"
    "        AS m(from_stop_id, to_stop_id, low, direction)\n"
    "),\n"
    + weekly_ctes(
        "SELECT s.*, m.low, m.direction, date_trunc('week', s.date)::date AS week_start "
        "FROM agg_route_segment_runtime s JOIN stretch m USING (from_stop_id, to_stop_id) "
        "WHERE s.agency_id = $1 AND s.date = ANY($2::date[]) AND s.time_band = $5",
        agency="$1",
        weeks="$3::date[]",
        last_days="$4::date[]",
        by=("low", "direction"),
    )
    + """
SELECT p.low, p.direction, p.week_start, p.run_days, p.scheduled_samples, p.scheduled_sum_sec, p.routes,
       COALESCE(r.samples, 0) AS samples, r.p50, r.p85
FROM pooled p
LEFT JOIN runs r USING (low, direction, week_start)
"""
)


def stretch_figures(series: list[SegmentWeek | None], *, read: bool) -> dict[str, Any]:
    """One operator's figures on one stretch in one direction from its
    *series* (one entry per window week), *read* whether any direct pair of
    it had a row in the window. The figures are the newest week's, withheld
    below the run floor; the streak is slow zones' own."""
    latest = series[-1] if series else None
    status: StretchStatus
    if latest is None:
        status = "no_runs" if read else "no_direct_pair"
    elif not latest.enough_samples:
        status = "too_few_runs"
    else:
        status = "measured"
    shown = latest if status == "measured" else None
    return {
        "status": status,
        "samples": None if latest is None else latest.samples,
        "run_p50_sec": None if shown is None else shown.run_p50_sec,
        "scheduled_run_sec": None if shown is None else shown.scheduled_run_sec,
        "excess_sec": None if shown is None else shown.excess_sec,
        "slow_weeks": slow_streak(series),
    }


async def _operator_stretches(
    conn, agency_id: int, stops: Mapping[str, int], lows: list[int], window: WeekWindow, time_band: str
) -> dict[tuple[int, Direction], dict[str, Any]]:
    pairs = stretch_pairs(stops, lows)
    rows = await conn.fetch(
        _SQL,
        agency_id,
        window.dates,
        window.read_weeks,
        window.last_days,
        time_band,
        [p.from_stop_id for p in pairs],
        [p.to_stop_id for p in pairs],
        [p.low for p in pairs],
        [p.direction for p in pairs],
    )
    grouped: dict[tuple[int, Direction], list] = {}
    for r in rows:
        grouped.setdefault((r["low"], r["direction"]), []).append(r)
    out = {}
    for low in lows:
        direction: Direction
        for direction in ("forward", "reverse"):
            found = grouped.get((low, direction), [])
            series = week_series(found, window.weeks)
            newest = [r for r in found if r["week_start"] == window.weeks[-1] and r["samples"]]
            out[(low, direction)] = {
                **stretch_figures(series, read=bool(found)),
                "routes": sorted({route for r in newest for route in r["routes"]}),
            }
    return out


_UNAVAILABLE: dict[str, Any] = {
    "status": "unavailable",
    "samples": None,
    "run_p50_sec": None,
    "scheduled_run_sec": None,
    "excess_sec": None,
    "slow_weeks": 0,
    "routes": [],
}


@perf.timed("reports.corridor_segments")
async def read_corridor_segments(
    conn, corridor_id: int, *, last_day: date, day_type: SlowZoneDayType, time_band: str
) -> dict[str, Any] | None:
    """The active corridor's stretches between neighbouring places, each
    direction with every operator that has stops at both places, by name,
    and its running time over the ``WINDOW_WEEKS`` complete weeks by
    *last_day* on *day_type* dates in *time_band*. None for no such active
    corridor."""
    if time_band not in TIME_BAND_RANGES:
        raise ValueError(f"unknown time band: {time_band}")
    corridor = await _resolved(conn, corridor_id)
    if corridor is None:
        return None
    window = week_window(last_day, day_type)
    neighbours = _pairs(corridor.found)
    lows = [a.ordinal for a, _ in neighbours if a.ordinal is not None]
    at_ordinal = {a: set(by_stop.values()) for a, by_stop in corridor.stops.items()}
    gaps: dict[int, dict[str, Any]] = {}
    figures: dict[int, dict[tuple[int, Direction], dict[str, Any]]] = {}
    for agency_id in corridor.agencies:
        mine = [low for low in lows if {low, low + 1} <= at_ordinal[agency_id]]
        if not mine:
            continue
        gap = await rt_field_coverage_gap(agency_id, conn)
        if gap is not None:
            gaps[agency_id] = gap.payload()
            continue
        figures[agency_id] = await _operator_stretches(
            conn, agency_id, corridor.stops[agency_id], mine, window, time_band
        )

    def operators(low: int, direction: Direction) -> list[dict[str, Any]]:
        out = []
        for agency_id, (name, _strategy) in corridor.agencies.items():
            if not {low, low + 1} <= at_ordinal[agency_id]:
                continue
            row: dict[str, Any] = {"agency_id": agency_id, "agency_name": name, "value_basis": VALUE_BASIS}
            if agency_id in gaps:
                row |= {**_UNAVAILABLE, **gaps[agency_id]}
            else:
                row |= {"unavailable_reason": None, "last_checked": None, **figures[agency_id][(low, direction)]}
            out.append(row)
        return out

    return {
        "id": corridor.id,
        "name": corridor.name,
        "day_type": day_type,
        "time_band": time_band,
        "weeks": window.weeks,
        "points": _point_rows(corridor.found, corridor.places),
        "stretches": [
            {
                "from_position": a.position,
                "to_position": b.position,
                "directions": {d: {"operators": operators(low, d)} for d in ("forward", "reverse")},
            }
            for (a, b), low in zip(neighbours, lows, strict=True)
        ],
    }

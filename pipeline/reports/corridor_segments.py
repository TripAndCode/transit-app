"""Running time along a corridor (pipeline.reports.corridors), stretch by
stretch and operator by operator, from the running time per timetable segment
(`agg_route_segment_runtime`) and slow zones' weekly rule
(pipeline.reports.slow_zones).

**Which segments make a stretch.** Between two neighbouring places, an
operator's stretch is every stop pair of its timetable that runs directly
from one of its stops at the first place to one at the second, in that
direction (:func:`stretch_pairs`). Its runs over those pairs are pooled, as
slow zones pool a pair over its routes. A trip calling at a stop between the
two places has no such pair, and its stretch is not read: the aggregate
keeps each pair's runs with no trip, so the runs of two pairs in a row cannot
be put back together into one run, a sum of the pairs' medians is not the
median of a run across both, and the second pair's time band is that of the
departure from the stop between. Slow zones' thresholds are set for one stop
pair, not for such a sum.

**What the timetable says.** A stretch with no observed run says why only
from the operator's archived timetables in force over the window: a stretch
none of them runs directly is ``no_direct_pair``; one some of them run, or
whose timetables cannot be read, is ``no_observed_runs``. A timetable whose
trips call at no stop of one of the two places, as when stops are renumbered
between versions, cannot say either and counts as unread. The aggregate alone
cannot tell the two apart, since a direct pair no run of which was observed,
or whose rows are under another timetable than the week's, leaves no row.

**Nothing is pooled across operators.** Each operator's figures stand side by
side, ordered by its name, each gated on its own field coverage and its own
run floor, each week read under its own timetable. Nothing is ranked: running
times are the feed's prediction (``value_basis``), and ranking stretches by
minutes lost waits for an observed-position basis.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from typing import Any, Literal, NamedTuple

from api.range import TIME_BAND_RANGES
from pipeline import perf, static_archive
from pipeline.cache import async_lru_cache, cache_briefly
from pipeline.reports.corridors import Direction, _pairs, _point_rows, _resolved
from pipeline.reports.definition import VALUE_BASIS
from pipeline.reports.slow_zones import (
    SegmentWeek,
    SlowZoneDayType,
    slow_streak,
    week_series,
    week_window,
    weekly_ctes,
)
from pipeline.reports.stop_supply import in_force, version_on
from pipeline.strategies.static_join import coverage_gap, rt_field_coverage_states

logger = logging.getLogger(__name__)

#: ``read``: the newest week's figures. ``too_few_runs``: fewer runs in the
#: newest week than the floor. ``no_runs_newest_week``: an observed run in an
#: earlier window week and none in the newest. ``no_observed_runs``: no
#: observed run of a direct stop pair over the window, while the timetables
#: in force run one or cannot be read. ``no_direct_pair``: none of those
#: timetables runs a stop pair directly between the two places, and no run of
#: one was observed. ``unavailable``: the operator's arrivals are not trusted.
StretchStatus = Literal[
    "read", "too_few_runs", "no_runs_newest_week", "no_observed_runs", "no_direct_pair", "unavailable"
]
Directions = tuple[Direction, Direction]
_DIRECTIONS: Directions = ("forward", "reverse")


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
    for low in sorted(lows):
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

# Over the trips of one archived timetable calling at any of the stops: each
# of the stops they call at (``call``), and each pair of consecutive calls
# between two of them (``pair``), whatever stop a trip calls at before or
# after it. The stops are matched as rows after ARRAY JOIN, never inside a
# lambda.
_DIRECT_PAIRS_SQL = f"""
    WITH trips AS (
        SELECT arrayMap(c -> c.2, arraySort(c -> c.1, groupArray((stop_sequence, stop_id)))) AS calls
        FROM {static_archive.ARCHIVE}
        WHERE agency_id = {{agency:Int32}} AND content_hash = {{content:String}}
          AND trip_id IN (
              SELECT DISTINCT trip_id FROM {static_archive.ARCHIVE}
              WHERE agency_id = {{agency:Int32}} AND content_hash = {{content:String}}
                AND has({{stops:Array(String)}}, stop_id)
          )
        GROUP BY trip_id
    )
    SELECT DISTINCT 'call' AS kind, stop AS a, '' AS b
    FROM trips ARRAY JOIN calls AS stop
    WHERE has({{stops:Array(String)}}, stop)
    UNION ALL
    SELECT DISTINCT 'pair' AS kind, pair.1 AS a, pair.2 AS b
    FROM trips ARRAY JOIN arrayZip(arrayPopBack(calls), arrayPopFront(calls)) AS pair
    WHERE has({{stops:Array(String)}}, pair.1) AND has({{stops:Array(String)}}, pair.2)
"""


class VersionCalls(NamedTuple):
    """One archived timetable's trips at the corridor: the operator's stops
    they call at, and their consecutive calls between two of those stops."""

    called: frozenset[str]
    pairs: frozenset[tuple[str, str]]


async def _planned_calls(ch, agency_id: int, stops: Iterable[str], days: Iterable[date]) -> list[VersionCalls] | None:
    """Each of the operator's archived timetables in force on any of *days*,
    read at *stops*; None when none is in force or a read fails, so what is
    planned there is unknown. A failed read is cached briefly."""
    try:
        segments = await in_force(ch, agency_id)
        contents = {found[1] for day in days if (found := version_on(segments, day)) is not None}
        if not contents:
            return None
        parameters = {"agency": agency_id, "stops": sorted(stops)}
        results = await asyncio.gather(
            *(ch.query(_DIRECT_PAIRS_SQL, parameters={**parameters, "content": c}) for c in sorted(contents))
        )
    except Exception:
        logger.exception(f"agency {agency_id}'s archived timetable could not be read for its corridor stop pairs")
        cache_briefly()
        return None
    return [
        VersionCalls(
            frozenset(a for kind, a, _b in result.result_rows if kind == "call"),
            frozenset((a, b) for kind, a, b in result.result_rows if kind == "pair"),
        )
        for result in results
    ]


def direct_pair_planned(
    versions: Sequence[VersionCalls] | None, stretch: Iterable[StretchPair], ends: tuple[Iterable[str], Iterable[str]]
) -> bool | None:
    """Whether the timetables *versions* run one of *stretch*'s stop pairs
    directly, the operator's stops at the stretch's two places being *ends*.
    None when that is unknown: no timetable read, or one whose trips call at
    no stop of one of the places, as when stops are renumbered between versions."""
    if not versions:
        return None
    if any((p.from_stop_id, p.to_stop_id) in v.pairs for v in versions for p in stretch):
        return True
    first, second = frozenset(ends[0]), frozenset(ends[1])
    if any(not (v.called & first and v.called & second) for v in versions):
        return None
    return False


def stretch_figures(series: list[SegmentWeek | None], *, planned: bool | None) -> dict[str, Any]:
    """One operator's figures on one stretch in one direction from its
    *series* (one entry per window week), *planned* whether its timetables
    in force over the window run a direct pair of it, None when unknown. The
    figures are the newest week's, withheld below the run floor; the streak
    is slow zones' own."""
    latest = series[-1] if series else None
    status: StretchStatus
    if latest is not None:
        status = "read" if latest.enough_samples else "too_few_runs"
    elif any(week is not None for week in series):
        status = "no_runs_newest_week"
    else:
        status = "no_direct_pair" if planned is False else "no_observed_runs"
    shown = latest if status == "read" else None
    return {
        "status": status,
        "samples": None if latest is None else latest.samples,
        "run_p50_sec": None if shown is None else shown.run_p50_sec,
        "scheduled_run_sec": None if shown is None else shown.scheduled_run_sec,
        "excess_sec": None if shown is None else shown.excess_sec,
        "slow_weeks": slow_streak(series),
    }


@async_lru_cache(maxsize=64, ttl_seconds=300, agency_arg="agency_id")
async def _operator_stretches(
    agency_id: int,
    conn,
    ch,
    *,
    stops: tuple[tuple[str, int], ...],
    lows: frozenset[int],
    last_day: date,
    day_type: SlowZoneDayType,
    time_band: str,
) -> dict[tuple[int, Direction], dict[str, Any]]:
    window = week_window(last_day, day_type)
    pairs = stretch_pairs(dict(stops), lows)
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
    versions = await _planned_calls(ch, agency_id, (s for s, _ in stops), window.last_days)
    at: dict[int, list[str]] = {}
    for stop_id, ordinal in stops:
        at.setdefault(ordinal, []).append(stop_id)
    grouped: dict[tuple[int, Direction], list] = {}
    for r in rows:
        grouped.setdefault((r["low"], r["direction"]), []).append(r)
    out = {}
    for low in sorted(lows):
        for direction in _DIRECTIONS:
            found = grouped.get((low, direction), [])
            stretch = [p for p in pairs if (p.low, p.direction) == (low, direction)]
            planned = direct_pair_planned(versions, stretch, (at.get(low, []), at.get(low + 1, [])))
            newest = [r for r in found if r["week_start"] == window.weeks[-1] and r["samples"]]
            out[(low, direction)] = {
                **stretch_figures(week_series(found, window.weeks), planned=planned),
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
    conn, ch, corridor_id: int, *, last_day: date, day_type: SlowZoneDayType, time_band: str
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
    neighbours = _pairs(corridor.found)
    lows = [a.ordinal for a, _ in neighbours if a.ordinal is not None]
    at_ordinal = {a: set(by_stop.values()) for a, by_stop in corridor.stops.items()}
    # The stretches each operator has stops at both ends of: the ones it is listed on.
    lows_of = {a: frozenset(low for low in lows if {low, low + 1} <= at_ordinal[a]) for a in corridor.agencies}
    listed = [a for a in corridor.agencies if lows_of[a]]
    states = await rt_field_coverage_states(conn, listed)
    gaps: dict[int, dict[str, Any]] = {}
    figures: dict[int, dict[tuple[int, Direction], dict[str, Any]]] = {}
    for agency_id in listed:
        state = states.get(agency_id)
        gap = state.gap() if state is not None else coverage_gap(None, [], datetime.now().astimezone())
        if gap is not None:
            gaps[agency_id] = gap.payload()
            continue
        figures[agency_id] = await _operator_stretches(
            agency_id,
            conn,
            ch,
            stops=tuple(sorted(corridor.stops[agency_id].items())),
            lows=lows_of[agency_id],
            last_day=last_day,
            day_type=day_type,
            time_band=time_band,
        )

    def operators(low: int, direction: Direction) -> list[dict[str, Any]]:
        out = []
        for agency_id in listed:
            if low not in lows_of[agency_id]:
                continue
            name = corridor.agencies[agency_id][0]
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
        "weeks": week_window(last_day, day_type).weeks,
        "points": _point_rows(corridor.found, corridor.places),
        "stretches": [
            {
                "from_position": a.position,
                "to_position": b.position,
                "directions": {d: {"operators": operators(low, d)} for d in _DIRECTIONS},
            }
            for (a, b), low in zip(neighbours, lows, strict=True)
        ],
    }

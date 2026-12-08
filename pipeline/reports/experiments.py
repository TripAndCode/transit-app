"""実証運行 evaluation: each route of an experiment (an admin's named period,
its treated routes and its control routes) read before, during and after the
period, with the treated-minus-control change where it may be drawn.

Every figure is read from the aggregates under the timetable in force on each
service date, as every report reads them:

- on-time share and mean delay from ``agg_route_daily_dist``, under one of the
  on-time presets, which the exact columns answer;
- planned trips and the service-delivered share from the route's
  service-delivered reading
  (:func:`pipeline.reports.service_delivered.compute_service_delivered_by_route`),
  judged as the performance standard judges it
  (:func:`pipeline.reports.performance_standard.delivered_reading`);
- gap time at the hub place from the supply aggregates (pipeline.stop_supply),
  folded across operators as the places-to-monitor list folds them
  (:mod:`pipeline.reports.monitoring`).

Each route and period is judged by the comparability gate
(:func:`pipeline.reports.comparability.assess`) on its own trips and its
operator's clamp share over the period, and its on-time and delay figures are
withheld unless the gate's checks on its own data pass
(:func:`pipeline.reports.places.figures_shown`), or when its feed reports zero
delay only. A withheld figure is None with the first reason, never 0.

What is drawn across routes (``Pair``) follows from what each figure is made
of. On-time share, mean delay and the service-delivered share all rest on
what each operator's feed reports: its predicted delays, and the trips it
reports as not run, whose reporting differs feed by feed. A change in one
operator's figures minus another's would difference two feeds' biases, which
no check on the data can see, so those differences are drawn only between
routes of one operator. Planned trips are counted from each operator's own
published timetable, trip-days by trip_id, with no feed involved, so their
difference is drawn across operators too. Gap time is read at the hub with
every operator's departures together, so it has no treated and control side.

Intervals:

- a share's is the 95% Wilson interval with the route's trips as the sample
  size (:func:`pipeline.reports.comparability.trip_interval`);
- a mean delay's treats service days as the sampling units
  (:func:`pipeline.stats.ratio_mean_interval`), since the aggregates keep a
  day's count and sum and the delays within a day move together;
- a difference of differences combines its four figures' intervals by MOVER
  (:func:`pipeline.stats.combined_interval`);
- planned trips and gap time are counts of the timetable, not samples, and
  have none.

The definitions a reader sees are in docs/methodology.md (実証運行の評価).
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from itertools import pairwise
from typing import Any, Literal

from api.range import RangeCtx
from pipeline.cache import async_lru_cache
from pipeline.day_types import fallback_day_type, public_holidays_between
from pipeline.histogram import on_time_count_sql
from pipeline.reports import comparability
from pipeline.reports.comparability import ComparableReason, assess, ci_half_width_as_printed, trip_interval
from pipeline.reports.monitoring import MIN_GAP_THRESHOLD_MIN, Folded, fold
from pipeline.reports.performance_standard import delivered_reading
from pipeline.reports.places import feed_counts, figures_shown
from pipeline.reports.service_delivered import DeliveredMissing, RouteDelivered, compute_service_delivered_by_route
from pipeline.reports.stop_supply import in_force, version_on
from pipeline.route_catalog import route_code_sql, zero_delay_route_codes
from pipeline.stats import combined_interval, ratio_mean_interval
from pipeline.stop_supply import HourCell

PeriodKey = Literal["pre", "during", "post"]
Role = Literal["treated", "control"]
PeriodStatus = Literal["ok", "partial", "not_started"]

#: Fewer service days than this give a mean delay no interval: the normal
#: approximation over days needs about a week of them.
MIN_INTERVAL_DAYS = 7

#: A stretch without a departure counts as gap time when it is longer than
#: this: the places-to-monitor list's shortest gap threshold, the one the
#: hourly cells decide exactly.
GAP_THRESHOLD_SEC = MIN_GAP_THRESHOLD_MIN * 60

#: The band of service-day hours gap time is read over by default: the
#: places-to-monitor list's default band.
DEFAULT_FROM_HOUR = 10
DEFAULT_TO_HOUR = 16

#: Why a difference is not drawn: the two routes are different operators'
#: and the figure rests on their feeds; a period is not defined or has not
#: started; one of the four figures is withheld; or one of them has no
#: interval (a mean over too few service days), so the difference would have
#: none either and read more certain than it is.
DiffReason = Literal["cross_operator", "period_missing", "not_comparable", "no_interval"]

#: Why a gap-time figure is unknown on a day: an operator at the hub has no
#: timetable in force, its supply is not built, or its timetable cannot tell
#: the day type's typical day (the values of stop_supply.AgencyStatus); or an
#: operator's timetable departs from none of its kept stops on any day type,
#: which may only mean the timetable knows them by other ids.
GapUnknown = Literal["no_timetable", "not_built", "unknown_day", "not_served"]


@dataclass(frozen=True)
class Period:
    """One side of the comparison: its first and last service date as read
    (the last clipped to the last closed day), the last date it asks for, and
    whether it is read whole, in part, or not yet at all."""

    key: PeriodKey
    first: date
    last: date
    requested_last: date
    status: PeriodStatus

    @property
    def days(self) -> int:
        return 0 if self.status == "not_started" else (self.last - self.first).days + 1


def periods(start: date, end: date, pre_days: int, post_days: int | None, last_closed: date) -> list[Period]:
    """The pre-period (the *pre_days* days before *start*), the experiment's
    own period, and the post-period (the *post_days* days after *end*) when
    one is defined, each clipped to *last_closed*."""
    spans: list[tuple[PeriodKey, date, date]] = [
        ("pre", start - timedelta(days=pre_days), start - timedelta(days=1)),
        ("during", start, end),
    ]
    if post_days is not None:
        spans.append(("post", end + timedelta(days=1), end + timedelta(days=post_days)))
    out = []
    for key, first, last in spans:
        status: PeriodStatus = "not_started" if first > last_closed else "partial" if last > last_closed else "ok"
        out.append(Period(key, first, min(last, last_closed), last, status))
    return out


@dataclass(frozen=True)
class DayCounts:
    """One route's observations on one service date: how many, how many on
    time under the preset, and the sum of their delays in seconds."""

    samples: int
    on_time: int
    sum_delay_sec: int


def _quantize(value: Decimal | float, step: str) -> float:
    return float(Decimal(str(value)).quantize(Decimal(step), rounding=ROUND_HALF_UP))


def _outward(low: float, high: float, step: float = 0.1) -> tuple[float, float]:
    """An interval's bounds rounded outward to *step*, so the printed interval
    never reads narrower than the computed one. The inner round drops float
    noise, so an exact step stays put."""
    return (
        round(math.floor(round(low / step, 9)) * step, 10),
        round(math.ceil(round(high / step, 9)) * step, 10),
    )


def observed_cell(
    *,
    ingest_strategy: str | None,
    days: Mapping[date, DayCounts],
    observed_trips: int | None,
    planned_trips: int | None,
    clamp_pct: float | None,
    zero_delay: bool,
) -> dict[str, Any]:
    """One route's on-time and delay figures over one period's *days*, judged
    by the gate on the route's own trips (*observed_trips* of
    *planned_trips*, both None when its plan cannot be split by route) and its
    operator's *clamp_pct* over the period. Withheld unless the gate's checks
    on its own data pass and the feed reports more than zero delay, with the
    first reason; the counts behind the verdict always stand."""
    samples = sum(d.samples for d in days.values())
    on_time = sum(d.on_time for d in days.values())
    sum_delay = sum(d.sum_delay_sec for d in days.values())
    gate = assess(
        ingest_strategy=ingest_strategy,
        observed_trips=observed_trips,
        coverage_planned_trips=planned_trips,
        on_time_count=on_time,
        samples=samples,
        clamp_pct=clamp_pct,
    )
    reason: ComparableReason | Literal["zero_delay_feed"] | None = gate.comparable_reason
    shown = figures_shown(gate.comparable_reason)
    if shown and zero_delay:
        shown, reason = False, "zero_delay_feed"
    delay_interval = ratio_mean_interval(
        [(d.samples, d.sum_delay_sec / 60) for d in days.values()], min_clusters=MIN_INTERVAL_DAYS
    )
    delay_low, delay_high = (None, None) if delay_interval is None else _outward(*delay_interval)
    return {
        "samples": samples,
        "days_observed": sum(1 for d in days.values() if d.samples > 0),
        "shown": shown,
        "reason": reason,
        "on_time_pct": _quantize(Decimal(on_time) * 100 / samples, "0.1") if shown else None,
        "on_time_ci_low": gate.ci_low if shown else None,
        "on_time_ci_high": gate.ci_high if shown else None,
        # The interval's half-width as printed, shown with the figures
        # withheld too, so a ci_wide reason quotes it without the bounds.
        "on_time_ci_half_width": None
        if gate.ci_low is None or gate.ci_high is None
        else ci_half_width_as_printed(gate.ci_low, gate.ci_high),
        "avg_delay_min": _quantize(Decimal(sum_delay) / (60 * samples), "0.1") if shown else None,
        "avg_delay_ci_low": delay_low if shown else None,
        "avg_delay_ci_high": delay_high if shown else None,
        "observed_trips": gate.observed_trips,
        "coverage_planned_trips": gate.coverage_planned_trips,
        "coverage_pct": gate.coverage_pct,
        "clamp_pct": clamp_pct,
    }


def supply_cell(
    *,
    delivered_missing: DeliveredMissing | None,
    split_known: bool,
    plan_days: int,
    route: RouteDelivered | None,
    zero_delay: bool,
) -> dict[str, Any]:
    """One route's planned trips and service-delivered share over a period,
    from its service-delivered reading. Planned trips per day divide by the
    days the agency's plan counts; they are None when the plan is not split
    by route on every one of them, or when no day has a plan: unknown, not
    zero. The share is None with the performance standard's reason when it
    may not be judged."""
    planned = route.planned_trips if route is not None else 0
    per_day = _quantize(Decimal(planned) / plan_days, "0.1") if split_known and plan_days > 0 else None
    delivered, why = delivered_reading(delivered_missing, split_known, route, zero_delay=zero_delay)
    low, high = (None, None) if delivered is None else trip_interval(delivered, 100, planned)
    return {
        "planned_trips": planned if per_day is not None else None,
        "plan_days": plan_days,
        "planned_trips_per_day": per_day,
        "planned_reason": None if per_day is not None else ("no_plan" if plan_days == 0 else "route_plan_unknown"),
        "service_delivered_pct": delivered,
        "service_delivered_ci_low": low,
        "service_delivered_ci_high": high,
        "service_delivered_reason": None if why is None else why.get("reason"),
    }


def _observed_sql(early_tolerance_sec: int | None, late_tolerance_sec: int) -> str:
    return f"""
        SELECT route_code, date, SUM(samples)::bigint,
               SUM({on_time_count_sql(early_tolerance_sec, late_tolerance_sec)})::bigint,
               SUM(sum_delay_sec)::bigint
        FROM agg_route_daily_dist
        WHERE agency_id = $1 AND route_code = ANY($2::text[]) AND date BETWEEN $3 AND $4
        GROUP BY route_code, date
    """


async def _daily_counts(
    conn, agency_id: int, codes: list[str], first: date, last: date, window: tuple[int | None, int]
) -> dict[str, dict[date, DayCounts]]:
    rows = await conn.fetch(_observed_sql(*window), agency_id, codes, first, last)
    out: dict[str, dict[date, DayCounts]] = defaultdict(dict)
    for code, day, samples, on_time, sum_delay in rows:
        out[code][day] = DayCounts(int(samples), int(on_time), int(sum_delay))
    return out


@dataclass(frozen=True)
class Member:
    agency_id: int
    route_code: str
    role: Role


async def read_operator(
    conn,
    agency_id: int,
    ingest_strategy: str | None,
    members: Sequence[Member],
    spans: Sequence[Period],
    window: tuple[int | None, int],
) -> dict[tuple[str, PeriodKey], dict[str, Any]]:
    """Every cell of one operator's member routes: its figures per route and
    read period, keyed by (route_code, period key)."""
    codes = sorted({m.route_code for m in members})
    read = [p for p in spans if p.status != "not_started"]
    if not read:
        return {}
    daily = await _daily_counts(conn, agency_id, codes, min(p.first for p in read), max(p.last for p in read), window)
    cells: dict[tuple[str, PeriodKey], dict[str, Any]] = {}
    for period in read:
        delivered = await compute_service_delivered_by_route(conn, agency_id, period.first, period.last)
        zero = await zero_delay_route_codes(conn, agency_id, RangeCtx(from_date=period.first, to_date=period.last))
        feed = await feed_counts(conn, agency_id, period.first, period.last)
        clamp = comparability.clamp_pct(feed.clamped, feed.raw)
        for code in codes:
            route = delivered.routes.get(code)
            split = delivered.split_known
            days = {d: c for d, c in daily.get(code, {}).items() if period.first <= d <= period.last}
            cells[(code, period.key)] = {
                **observed_cell(
                    ingest_strategy=ingest_strategy,
                    days=days,
                    observed_trips=route.trips_observed if split and route is not None else (0 if split else None),
                    planned_trips=route.planned_trips if split and route is not None else (0 if split else None),
                    clamp_pct=clamp,
                    zero_delay=code in zero,
                ),
                **supply_cell(
                    delivered_missing=delivered.delivered_missing,
                    split_known=split,
                    plan_days=delivered.plan_days,
                    route=route,
                    zero_delay=code in zero,
                ),
            }
    return cells


#: Each difference drawn between a treated and a control route: the cell
#: figure it reads, the figure's interval bounds (None for a count of the
#: timetable), and whether it rests on the operators' feeds.
DIFFERENCES: tuple[tuple[str, str, str | None, str | None, bool], ...] = (
    ("on_time_pp", "on_time_pct", "on_time_ci_low", "on_time_ci_high", True),
    ("avg_delay_min", "avg_delay_min", "avg_delay_ci_low", "avg_delay_ci_high", True),
    (
        "service_delivered_pp",
        "service_delivered_pct",
        "service_delivered_ci_low",
        "service_delivered_ci_high",
        True,
    ),
    ("planned_trips_per_day", "planned_trips_per_day", None, None, False),
)


def difference(
    treated_pre: Mapping[str, Any] | None,
    treated_after: Mapping[str, Any] | None,
    control_pre: Mapping[str, Any] | None,
    control_after: Mapping[str, Any] | None,
    *,
    same_operator: bool,
) -> dict[str, dict[str, Any]]:
    """Each figure's change on the treated route minus the change on the
    control route, from the pre-period to a later one, with its interval. A
    figure resting on the feeds is not drawn across operators; any figure is
    not drawn without both periods, or with one of its four figures withheld;
    a sampled figure is not drawn when one of the four has no interval. Planned
    trips are counts of the timetable and are drawn without one."""
    out: dict[str, dict[str, Any]] = {}
    cells = (treated_after, treated_pre, control_after, control_pre)
    for name, field, low_field, high_field, feed_based in DIFFERENCES:
        reason: DiffReason | None = None
        if feed_based and not same_operator:
            reason = "cross_operator"
        elif any(c is None for c in cells):
            reason = "period_missing"
        elif any(c[field] is None for c in cells if c is not None):
            reason = "not_comparable"
        if reason is not None:
            out[name] = {"value": None, "ci_low": None, "ci_high": None, "reason": reason}
            continue
        a, b, c, d = (x for x in cells if x is not None)
        if low_field is None or high_field is None:
            value = (a[field] - b[field]) - (c[field] - d[field])
            out[name] = {"value": round(value, 1), "ci_low": None, "ci_high": None, "reason": None}
            continue
        if any(x[low_field] is None or x[high_field] is None for x in (a, b, c, d)):
            out[name] = {"value": None, "ci_low": None, "ci_high": None, "reason": "no_interval"}
            continue
        terms = [
            (sign, x[field], x[low_field], x[high_field]) for sign, x in zip((1, -1, -1, 1), (a, b, c, d), strict=True)
        ]
        value, low, high = combined_interval(terms)
        low, high = _outward(low, high)
        out[name] = {"value": round(value, 1), "ci_low": low, "ci_high": high, "reason": None}
    return out


def gap_seconds(folded: Folded, from_hour: int, to_hour: int) -> int:
    """The time in service-day hours [*from_hour*, *to_hour*) inside stretches
    without a departure longer than :data:`GAP_THRESHOLD_SEC`: from the band's
    start to its first departure, between two consecutive departures, from the
    last to its end, and the whole band with none. A stretch that long always
    runs between hourly cells or from a band edge, where the cells give it
    exactly; a wait inside one hour is shorter."""
    start, end = from_hour * 3600, to_hour * 3600
    hours = [h for h in folded if from_hour <= h.hour < to_hour]
    if not hours:
        stretches = [end - start]
    else:
        stretches = [hours[0].first_sec - start, end - hours[-1].last_sec]
        stretches += [later.first_sec - earlier.last_sec for earlier, later in pairwise(hours)]
    return sum(s for s in stretches if s > GAP_THRESHOLD_SEC)


def period_gap(gaps: Sequence[int | GapUnknown]) -> dict[str, Any]:
    """A period's gap time from its days' (:func:`day_gap`): the mean hours
    per day, None when any day is unknown, since that day's gap could be any
    length; with the days and the unknown ones counted by reason."""
    known = [g for g in gaps if isinstance(g, int)]
    unknown: dict[str, int] = defaultdict(int)
    for g in gaps:
        if not isinstance(g, int):
            unknown[g] += 1
    mean = None if unknown or not known else _quantize(Decimal(sum(known)) / (3600 * len(known)), "0.01")
    return {"gap_hours_per_day": mean, "days": len(gaps), "unknown_days": dict(sorted(unknown.items()))}


_SUPPLY_DAYS_SQL = """
    SELECT c.agency_id, c.stem, c.content, d.day_type, d.typical_day
    FROM unnest($1::int[], $2::text[], $3::text[]) AS c(agency_id, stem, content)
    JOIN agg_stop_supply_days d
      ON d.agency_id = c.agency_id AND d.static_version_id = c.stem AND d.content_hash = c.content
"""

_SUPPLY_CELLS_SQL = """
    SELECT h.agency_id, h.static_version_id, h.content_hash, h.day_type, h.stop_id,
           h.hour, h.departures, h.first_sec, h.last_sec, h.max_gap_sec
    FROM unnest($1::int[], $2::text[], $3::text[]) AS c(agency_id, stem, content)
    JOIN agg_stop_supply_hourly h
      ON h.agency_id = c.agency_id AND h.static_version_id = c.stem AND h.content_hash = c.content
    JOIN experiment_hub_stops s
      ON s.experiment_id = $4 AND s.agency_id = h.agency_id AND s.stop_id = h.stop_id
"""

Version = tuple[str, str]

# The versions (by content) holding any of the stops, from the archived stop
# times every version keeps.
_VERSIONS_HOLDING_SQL = """
    SELECT DISTINCT content_hash
    FROM static_stop_times_archive
    WHERE agency_id = {agency:Int32} AND content_hash IN {contents:Array(String)} AND stop_id IN {stops:Array(String)}
"""


async def _versions_holding(
    ch, experiment_id: int, conn, versions: Sequence[tuple[int, str, str]]
) -> set[tuple[int, str]]:
    """The (agency, content) pairs among *versions* whose timetable holds any
    of the hub's kept stops of that agency."""
    kept: dict[int, list[str]] = defaultdict(list)
    for r in await conn.fetch(
        "SELECT agency_id, stop_id FROM experiment_hub_stops WHERE experiment_id = $1", experiment_id
    ):
        kept[r["agency_id"]].append(r["stop_id"])
    contents: dict[int, set[str]] = defaultdict(set)
    for agency_id, _stem, content in versions:
        contents[agency_id].add(content)
    out: set[tuple[int, str]] = set()
    for agency_id, held in contents.items():
        if not kept.get(agency_id):
            continue
        result = await ch.query(
            _VERSIONS_HOLDING_SQL,
            parameters={"agency": agency_id, "contents": sorted(held), "stops": kept[agency_id]},
        )
        out |= {(agency_id, row[0]) for row in result.result_rows}
    return out


def day_gap(
    versions: Mapping[int, Version | None],
    day_type: str,
    built: Mapping[tuple[int, str, str], Mapping[str, date | None]],
    cells: Mapping[tuple[int, str, str], Mapping[str, Mapping[str, Mapping[int, HourCell]]]],
    present: Collection[tuple[int, str]],
    from_hour: int,
    to_hour: int,
) -> int | GapUnknown:
    """The gap time in seconds at the hub on a day whose operators run
    *versions* on *day_type*, or why it is unknown. *built* holds each
    version's typical day per day type as the supply aggregates built them,
    *cells* each version's hub stops' hourly cells per day type and stop. An
    operator that cannot be read makes the day unknown: its departures could
    only shorten the gaps. So does an operator none of whose kept stops is in
    its version at all (*present* holds the (agency, content) pairs with one),
    since that timetable may know them by other ids. An operator whose kept
    stops are in its version but depart nothing on any day type, every trip
    ending there, adds no departure, as the places-to-monitor list counts such
    a stop."""
    stops: list[Mapping[int, HourCell]] = []
    for agency_id, version in sorted(versions.items()):
        if version is None:
            return "no_timetable"
        key = (agency_id, *version)
        days = built.get(key)
        if days is None or day_type not in days:
            return "not_built"
        if days[day_type] is None:
            return "unknown_day"
        by_type = cells.get(key, {})
        if not by_type and (agency_id, version[1]) not in present:
            return "not_served"
        stops.extend(by_type.get(day_type, {}).values())
    return gap_seconds(fold(stops), from_hour, to_hour)


async def read_hub(
    conn, ch, experiment_id: int, hub_agencies: Iterable[int], spans: Sequence[Period], from_hour: int, to_hour: int
) -> dict[PeriodKey, dict[str, Any]]:
    """Gap time at the hub's kept stops per read period: each date's operators'
    versions in force and its day type, each (versions, day type) read once.
    A period's mean per day is None when any of its days is unknown, with the
    count of such days by reason."""
    agencies = sorted(set(hub_agencies))
    read = [p for p in spans if p.status != "not_started"]
    if not read or not agencies:
        return {}
    segments = {a: await in_force(ch, a) for a in agencies}
    first, last = min(p.first for p in read), max(p.last for p in read)
    holidays = frozenset(public_holidays_between(first, last))
    dates = sorted({p.first + timedelta(days=i) for p in read for i in range(p.days)})
    on_date = {d: ({a: version_on(segments[a], d) for a in agencies}, fallback_day_type(d, holidays)) for d in dates}
    versions = sorted({(a, *v) for found, _dt in on_date.values() for a, v in found.items() if v is not None})
    args = ([v[0] for v in versions], [v[1] for v in versions], [v[2] for v in versions])
    built: dict[tuple[int, str, str], dict[str, date | None]] = defaultdict(dict)
    for r in await conn.fetch(_SUPPLY_DAYS_SQL, *args):
        built[(r["agency_id"], r["stem"], r["content"])][r["day_type"]] = r["typical_day"]
    cells: dict[tuple[int, str, str], dict[str, dict[str, dict[int, HourCell]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(dict))
    )
    for r in await conn.fetch(_SUPPLY_CELLS_SQL, *args, experiment_id):
        version = (r["agency_id"], r["static_version_id"], r["content_hash"])
        cells[version][r["day_type"]][r["stop_id"]][r["hour"]] = HourCell(
            r["departures"], r["first_sec"], r["last_sec"], r["max_gap_sec"]
        )
    present = await _versions_holding(ch, experiment_id, conn, versions)
    memo: dict[tuple[tuple[tuple[int, Version | None], ...], str], int | GapUnknown] = {}
    out: dict[PeriodKey, dict[str, Any]] = {}
    for period in read:
        gaps = []
        for i in range(period.days):
            found, day_type = on_date[period.first + timedelta(days=i)]
            key = (tuple(sorted(found.items())), day_type)
            if key not in memo:
                memo[key] = day_gap(found, day_type, built, cells, present, from_hour, to_hour)
            gaps.append(memo[key])
        out[period.key] = period_gap(gaps)
    return out


_EXPERIMENT_SQL = """
    SELECT id, name, start_date, end_date, pre_days, post_days, hub_place_id, updated_at
    FROM experiments WHERE id = $1 AND active
"""

_MEMBERS_SQL = """
    SELECT r.agency_id, r.route_code, r.role, a.agency_name, a.ingest_strategy
    FROM experiment_routes r
    JOIN agencies a USING (agency_id)
    WHERE r.experiment_id = $1 AND a.deleted_at IS NULL
    ORDER BY r.agency_id, r.role DESC, r.route_code
"""

# For each experiment, the place holding most of its hub's kept stops now,
# ties to the lowest id.
HUBS_NOW_SQL = """
    SELECT DISTINCT ON (h.experiment_id) h.experiment_id, p.place_id, p.name_ja
    FROM experiment_hub_stops h
    JOIN stop_place_members m ON m.agency_id = h.agency_id AND m.stop_id = h.stop_id
    JOIN stop_places p ON p.place_id = m.place_id
    WHERE h.experiment_id = ANY($1::int[])
    GROUP BY h.experiment_id, p.place_id, p.name_ja
    ORDER BY h.experiment_id, count(*) DESC, p.place_id
"""


async def hubs_now(conn, experiment_ids: list[int]) -> dict[int, dict[str, str | None]]:
    """Each of *experiment_ids*' hub as read now, its place and name both None
    for an experiment none of whose kept stops is in a place (or with no hub)."""
    found = {r["experiment_id"]: r for r in await conn.fetch(HUBS_NOW_SQL, experiment_ids)}
    return {
        i: {"place_id": found[i]["place_id"], "name": found[i]["name_ja"]}
        if i in found
        else {"place_id": None, "name": None}
        for i in experiment_ids
    }


_HUB_STOPS_SQL = """
    SELECT h.agency_id, h.stop_id
    FROM experiment_hub_stops h
    JOIN agencies a ON a.agency_id = h.agency_id AND a.deleted_at IS NULL
    WHERE h.experiment_id = $1
    ORDER BY h.agency_id, h.stop_id
"""

_ROUTE_NAMES_SQL = f"""
    SELECT DISTINCT ON (agency_id, code) agency_id, code, route_short_name, route_long_name
    FROM (
        SELECT agency_id, {route_code_sql("route_id")} AS code, route_short_name, route_long_name, route_id
        FROM static_routes WHERE agency_id = ANY($1::int[])
    ) r
    WHERE code = ANY($2::text[])
    ORDER BY agency_id, code, route_id
"""


# What a cached comparison is keyed on besides the request: the definition's
# updated_at, which every admin write moves, and the live operators among its
# members and hub stops, which a soft delete or a restore changes.
_FRESHNESS_SQL = """
    SELECT e.updated_at,
           ARRAY(
               SELECT a.agency_id
               FROM agencies a
               WHERE a.deleted_at IS NULL
                 AND a.agency_id IN (
                     SELECT agency_id FROM experiment_routes WHERE experiment_id = e.id
                     UNION SELECT agency_id FROM experiment_hub_stops WHERE experiment_id = e.id
                 )
               ORDER BY a.agency_id
           ) AS live
    FROM experiments e
    WHERE e.id = $1 AND e.active
"""


async def freshness(conn, experiment_id: int) -> tuple[datetime, tuple[int, ...]] | None:
    """The active experiment's updated_at and its live operators, or None."""
    row = await conn.fetchrow(_FRESHNESS_SQL, experiment_id)
    return None if row is None else (row["updated_at"], tuple(row["live"]))


async def read_experiment(conn, experiment_id: int) -> dict[str, Any] | None:
    """An active experiment's definition with its members and hub, or None.
    A soft-deleted operator's routes and hub stops are left out, as every
    reader across operators leaves it out."""
    row = await conn.fetchrow(_EXPERIMENT_SQL, experiment_id)
    if row is None:
        return None
    members = await conn.fetch(_MEMBERS_SQL, experiment_id)
    hub_stops = await conn.fetch(_HUB_STOPS_SQL, experiment_id)
    hub = (await hubs_now(conn, [experiment_id]))[experiment_id] if hub_stops else None
    return {
        **dict(row),
        "members": [dict(m) for m in members],
        "hub": None
        if not hub_stops
        else {
            "place_id": hub["place_id"] if hub else None,
            "name": hub["name"] if hub else None,
            "stops": [dict(s) for s in hub_stops],
        },
    }


async def compare(
    conn,
    ch,
    experiment: Mapping[str, Any],
    last_closed: date,
    window: tuple[int | None, int],
    from_hour: int,
    to_hour: int,
) -> dict[str, Any]:
    """The experiment's comparison: its periods, each operator's member routes
    with their cells per period, every treated-control pair's differences
    from the pre-period, and the hub's gap time."""
    spans = periods(
        experiment["start_date"], experiment["end_date"], experiment["pre_days"], experiment["post_days"], last_closed
    )
    members = [Member(m["agency_id"], m["route_code"], m["role"]) for m in experiment["members"]]
    agencies: dict[int, Mapping[str, Any]] = {}
    for m in experiment["members"]:
        agencies.setdefault(m["agency_id"], m)
    names = {
        (r["agency_id"], r["code"]): (r["route_short_name"], r["route_long_name"])
        for r in await conn.fetch(_ROUTE_NAMES_SQL, list(agencies), [m.route_code for m in members])
    }
    operators = []
    cells_of: dict[tuple[int, str], dict[PeriodKey, dict[str, Any]]] = {}
    for agency_id, info in agencies.items():
        own = [m for m in members if m.agency_id == agency_id]
        cells = await read_operator(conn, agency_id, info["ingest_strategy"], own, spans, window)
        routes = []
        for m in own:
            by_period = {p.key: cells.get((m.route_code, p.key)) for p in spans}
            cells_of[(agency_id, m.route_code)] = {k: v for k, v in by_period.items() if v is not None}
            routes.append(
                {
                    "route_code": m.route_code,
                    "route_short_name": names.get((agency_id, m.route_code), (None, None))[0],
                    "route_long_name": names.get((agency_id, m.route_code), (None, None))[1],
                    "role": m.role,
                    "cells": by_period,
                }
            )
        operators.append({"agency_id": agency_id, "agency_name": info["agency_name"], "routes": routes})
    pairs = []
    for t in (m for m in members if m.role == "treated"):
        for c in (m for m in members if m.role == "control"):
            treated, control = cells_of[(t.agency_id, t.route_code)], cells_of[(c.agency_id, c.route_code)]
            same = t.agency_id == c.agency_id
            pairs.append(
                {
                    "treated": {"agency_id": t.agency_id, "route_code": t.route_code},
                    "control": {"agency_id": c.agency_id, "route_code": c.route_code},
                    "same_operator": same,
                    "differences": {
                        p.key: difference(
                            treated.get("pre"),
                            treated.get(p.key),
                            control.get("pre"),
                            control.get(p.key),
                            same_operator=same,
                        )
                        for p in spans
                        if p.key != "pre"
                    },
                }
            )
    hub = experiment["hub"]
    hub_cells = (
        await read_hub(conn, ch, experiment["id"], (s["agency_id"] for s in hub["stops"]), spans, from_hour, to_hour)
        if hub is not None
        else {}
    )
    return {
        "periods": [
            {
                "key": p.key,
                "from_": p.first,
                "to": p.last,
                "requested_to": p.requested_last,
                "status": p.status,
                "days": p.days,
            }
            for p in spans
        ],
        "operators": operators,
        "pairs": pairs,
        "hub": None if hub is None else {**hub, "cells": {p.key: hub_cells.get(p.key) for p in spans}},
    }


@async_lru_cache(maxsize=32, ttl_seconds=300)
async def compare_cached(
    conn,
    ch,
    experiment_id: int,
    updated_at: datetime,
    live_agency_ids: tuple[int, ...],
    places_built_at: datetime | None,
    last_closed: date,
    window: tuple[int | None, int],
    from_hour: int,
    to_hour: int,
) -> dict[str, Any] | None:
    """The active experiment *experiment_id*'s definition and :func:`compare`,
    None when there is none. The key names everything that moves the result
    besides the request, read by the caller first (:func:`freshness`,
    ``monitoring.places_built``): *updated_at*, which every admin write moves;
    *live_agency_ids*, which a soft delete or a restore of an operator
    changes; and *places_built_at*, which every rebuild of the places moves,
    analyze's refresh included, so a hub's place is never named from places
    since rewritten. Every analyze rebuild of the aggregates drops the cache
    whole. The result is shared and must not be modified."""
    experiment = await read_experiment(conn, experiment_id)
    if experiment is None:
        return None
    definition = {k: experiment[k] for k in ("id", "name", "start_date", "end_date", "pre_days", "post_days")}
    return {
        "experiment": definition,
        **await compare(conn, ch, experiment, last_closed, window, from_hour, to_hour),
    }

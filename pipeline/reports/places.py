"""One place (pipeline.stop_places) read across the operators serving it.

Planned departures come from each operator's timetable version in force on a
date, read on its typical day of a day type (agg_stop_supply_hourly, as the
supply map reads them), summed over the operator's stops at the place. They
are a count of the timetable, so the operators' counts may be added: the
combined count, and the average interval it gives in each hour, are every
operator's departures together. The longest wait in each hour is read from
those departures' times in the timetables themselves, merged across the
operators under the rule the count follows (pipeline.timetable_sampling),
since an average flatters departures leaving close together. Like the count,
it takes departures in any direction and on any route. An operator whose
timetable cannot be read for the date and day type is listed beside the
combined figures and never counted as zero; one whose departure times alone
cannot be read leaves every hour's longest wait unknown, since its departures
could fall inside any gap.

Observed figures are each operator's alone, over a period, from its stops'
departures (agg_stop_hour_daily), and are never pooled across operators.
Each operator's figures are the delays its own feed predicted, and the
amount by which a feed's predictions run ahead of or behind its buses
differs by operator (docs/features/prediction-validation.md), so a figure
pooled across operators would mix those amounts in proportion to each
operator's share of departures. The operators are listed side by side by
name and never ordered by a figure.

Each operator's figures pass the comparability gate's checks on its own
data (:func:`pipeline.reports.comparability.assess`), or are withheld with
the first check they fail. Its last check, ``predicted_basis``, says that
agencies may not be ranked on predicted delays; nothing here is ranked, so
it withholds nothing, and the definition stamp beside each operator states
the value basis and its prediction validation instead. Read at a place:

- observation coverage is the departures observed of those planned at the
  operator's stops, over the period's days through the newest day any
  operator at the place was observed, and only the days whose timetable
  version and day type can be read; a day's planned departures are its
  version's typical day of its day type;
- the on-time interval takes those departures as the trips: a trip calls at
  one stop of a place once;
- the clamp share is the operator's whole feed's over the period, as the
  board reads it, since a feed producing implausible readings makes the
  readings it kept at any stop suspect.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, NamedTuple

from pipeline import static_archive
from pipeline.day_types import fallback_day_type, public_holidays_between
from pipeline.histogram import on_time_from_columns
from pipeline.reports import comparability
from pipeline.reports.comparability import Assessment, ComparableReason, assess, ci_half_width_as_printed
from pipeline.reports.rankings import DEFAULT_EARLY_TOLERANCE_SEC, DEFAULT_LATE_TOLERANCE_SEC, _pct1
from pipeline.reports.stop_supply import (
    CALENDAR_MISSING,
    READ_FAILED,
    AgencyStatus,
    agency_statuses,
    in_force,
    version_on,
)
from pipeline.stop_supply import HourCell, SupplyDayType, hour_cells
from pipeline.timetable_sampling import DAY_TYPES, service_calendar, stop_departures

logger = logging.getLogger(__name__)

#: The most places a name search returns.
SEARCH_LIMIT = 20

_PLACE_SQL = """
    SELECT place_id, name_ja, name_en, ST_Y(geom) AS lat, ST_X(geom) AS lon
    FROM stop_places WHERE place_id = $1
"""

# A member whose stop a static load has since removed keeps its row until the
# next rebuild, out of the timetable and with no name or position.
_MEMBERS_SQL = """
    SELECT m.agency_id, a.agency_name, m.stop_id, s.stop_id IS NOT NULL AS in_timetable,
           s.stop_name, s.stop_lat, s.stop_lon, NULLIF(btrim(s.platform_code), '') AS platform_code
    FROM stop_place_members m
    JOIN agencies a ON a.agency_id = m.agency_id AND a.deleted_at IS NULL
    LEFT JOIN static_stops s ON s.agency_id = m.agency_id AND s.stop_id = m.stop_id
    WHERE m.place_id = $1
    ORDER BY a.agency_name, m.agency_id, m.stop_id
"""

# Places whose name, or any of whose stops' names, holds the text, those
# served by more operators first.
_SEARCH_SQL = """
    WITH hits AS (
        SELECT DISTINCT m.place_id
        FROM stop_place_members m
        JOIN agencies a ON a.agency_id = m.agency_id AND a.deleted_at IS NULL
        LEFT JOIN static_stops s ON s.agency_id = m.agency_id AND s.stop_id = m.stop_id
        JOIN stop_places p ON p.place_id = m.place_id
        WHERE strpos(p.name_ja, $1) > 0 OR strpos(s.stop_name, $1) > 0
    )
    SELECT p.place_id, p.name_ja, array_agg(DISTINCT a.agency_name ORDER BY a.agency_name) AS agencies,
           count(DISTINCT m.agency_id) AS operators, count(*) AS stops
    FROM hits h
    JOIN stop_places p USING (place_id)
    JOIN stop_place_members m USING (place_id)
    JOIN agencies a ON a.agency_id = m.agency_id AND a.deleted_at IS NULL
    GROUP BY p.place_id, p.name_ja
    ORDER BY count(DISTINCT m.agency_id) DESC, p.name_ja, p.place_id
    LIMIT $2
"""

_PLANNED_SQL = """
    SELECT hour, SUM(departures)::int
    FROM agg_stop_supply_hourly
    WHERE agency_id = $1 AND static_version_id = $2 AND content_hash = $3 AND day_type = $4
      AND stop_id = ANY($5::text[])
    GROUP BY hour
"""

# Each version in force over the period and day type built for the agency:
# its typical day, NULL when the version cannot tell it, and the departures it
# plans at the stops.
_DAILY_PLANS_SQL = """
    SELECT d.static_version_id, d.content_hash, d.day_type, d.typical_day,
           COALESCE(SUM(h.departures), 0)::int AS departures
    FROM agg_stop_supply_days d
    JOIN unnest($2::text[], $3::text[]) AS v(stem, content)
      ON v.stem = d.static_version_id AND v.content = d.content_hash
    LEFT JOIN agg_stop_supply_hourly h
      ON h.agency_id = d.agency_id AND h.static_version_id = d.static_version_id
     AND h.content_hash = d.content_hash AND h.day_type = d.day_type AND h.stop_id = ANY($4::text[])
    WHERE d.agency_id = $1
    GROUP BY d.static_version_id, d.content_hash, d.day_type, d.typical_day
"""

_DEPARTURES_AT_SQL = f"SELECT sec FROM ({stop_departures(at_stops=True)})"

_OBSERVED_SQL = """
    SELECT date, SUM(samples)::int, SUM(sum_delay_sec)::bigint, SUM(on_time_count)::int,
           SUM(late5_count)::int, SUM(early_count)::int
    FROM agg_stop_hour_daily
    WHERE agency_id = $1 AND stop_id = ANY($2::text[]) AND date BETWEEN $3 AND $4
    GROUP BY date
"""

_LAST_OBSERVED_SQL = """
    SELECT max(date) FROM agg_hour_daily WHERE agency_id = ANY($1::int[]) AND date BETWEEN $2 AND $3
"""

_LAST_OBSERVED_EACH_SQL = """
    SELECT agency_id, max(date) AS through FROM agg_hour_daily
    WHERE agency_id = ANY($1::int[]) AND date BETWEEN $2 AND $3
    GROUP BY agency_id
"""

_FEED_SQL = """
    SELECT COALESCE(SUM(raw_samples), 0)::bigint, COALESCE(SUM(clamp_count), 0)::bigint
    FROM agg_feed_health WHERE agency_id = $1 AND date BETWEEN $2 AND $3
"""


async def search_places(conn, text: str) -> dict[str, Any]:
    """The first SEARCH_LIMIT places whose name or whose stops' names hold
    *text*, each with the operators serving it and its stop count, and whether
    more matched than that."""
    rows = await conn.fetch(_SEARCH_SQL, text, SEARCH_LIMIT + 1)
    return {
        "places": [
            {
                "place_id": r["place_id"],
                "name": r["name_ja"],
                "agencies": list(r["agencies"]),
                "operators": r["operators"],
                "stops": r["stops"],
            }
            for r in rows[:SEARCH_LIMIT]
        ],
        "truncated": len(rows) > SEARCH_LIMIT,
    }


async def place_of_stop(conn, agency_id: int, stop_id: str) -> str | None:
    """The place an operator's stop belongs to, None when it has none or its
    operator is deleted."""
    return await conn.fetchval(
        "SELECT m.place_id FROM stop_place_members m JOIN agencies a USING (agency_id) "
        "WHERE m.agency_id = $1 AND m.stop_id = $2 AND a.deleted_at IS NULL",
        agency_id,
        stop_id,
    )


def _tenth(numerator: int, denominator: int) -> Decimal:
    return (Decimal(numerator) / denominator).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def combined_hours(
    planned: Mapping[int, Mapping[int, int]], merged: Mapping[int, HourCell] | None = None
) -> list[dict[str, Any]]:
    """Each hour any of the operators' *planned* {agency_id: {hour:
    departures}} plans a departure: the departures of every operator
    together, the average interval between them in minutes, sixty over
    their count, and the longest wait in minutes between two of the hour's
    departures in *merged*, the operators' departure times together by
    hour (:func:`pipeline.stop_supply.hour_cells`). The average assumes even
    spacing, so departures leaving close together make the real wait longer
    than it reads; the longest wait says by how much. It is None with one
    departure in the hour, and every hour's is None without *merged*."""
    total: dict[int, int] = {}
    for hours in planned.values():
        for hour, departures in hours.items():
            total[hour] = total.get(hour, 0) + departures
    cells = merged or {}
    return [
        {
            "hour": hour,
            "departures": n,
            "interval_min": _tenth(60, n),
            "longest_gap_min": _longest_gap_min(cells.get(hour)),
        }
        for hour, n in sorted(total.items())
        if n > 0
    ]


def _longest_gap_min(cell: HourCell | None) -> Decimal | None:
    return None if cell is None or cell.max_gap_sec is None else _tenth(cell.max_gap_sec, 60)


async def departure_secs(
    ch, agency_id: int, version: tuple[str, str], typical_day: date, day_type: SupplyDayType, stops: list[str]
) -> list[int] | str:
    """The service-day seconds of every departure *version* plans at the
    operator's *stops* on *typical_day*, its typical day of *day_type*, as
    agg_stop_supply_hourly counts them; or CALENDAR_MISSING when the version
    keeps no calendar to tell the services that day runs, or READ_FAILED."""
    try:
        kept = await static_archive.archived_calendar_async(ch, agency_id, *version)
        if kept is None:
            return CALENDAR_MISSING
        running = sorted(service_calendar(kept).running(typical_day))
        if not running or not stops:
            return []
        parameters = {
            "agency": agency_id,
            "content": version[1],
            "services": [running if dt == day_type else [] for dt in DAY_TYPES],
            "stops": sorted(stops),
        }
        return [int(row[0]) for row in (await ch.query(_DEPARTURES_AT_SQL, parameters=parameters)).result_rows]
    except Exception:
        logger.exception(f"agency {agency_id}'s departure times at a place could not be read")
        return READ_FAILED


def _hour_rows(hours: Mapping[int, int]) -> list[dict[str, int]]:
    return [{"hour": hour, "departures": n} for hour, n in sorted(hours.items())]


def figures_shown(reason: ComparableReason | None) -> bool:
    """Whether an operator's figures may be shown beside the others: every
    check on its own data passed. ``predicted_basis`` forbids ranking, and
    the place ranks nothing."""
    return reason is None or reason == "predicted_basis"


class DayPlan(NamedTuple):
    """A version and day type as built: its typical day (None when unknown)
    and the departures it plans at the operator's stops on it."""

    typical_day: date | None
    departures: int


def planned_by_day(
    days: Iterable[date],
    segments: list[tuple[date, date, str, str]],
    plans: Mapping[tuple[str, str, str], DayPlan],
) -> dict[date, int | None]:
    """The departures planned on each of *days* that has a version in force:
    its version's typical day of its day type, or None when the version is
    not built for that day type or cannot tell its typical day, which is
    unknown and never zero. A day with no version in force has no entry."""
    days = sorted(days)
    if not days:
        return {}
    holidays = set(public_holidays_between(days[0], days[-1]))
    out: dict[date, int | None] = {}
    for day in days:
        version = version_on(segments, day)
        if version is None:
            continue
        plan = plans.get((*version, fallback_day_type(day, holidays)))
        out[day] = plan.departures if plan is not None and plan.typical_day is not None else None
    return out


class ObservedDay(NamedTuple):
    samples: int
    sum_delay_sec: int
    on_time_count: int
    late5_count: int
    early_count: int


def observed_figures(
    *,
    ingest_strategy: str | None,
    observed: Mapping[date, ObservedDay],
    planned: Mapping[date, int | None],
    through: date | None,
    clamp_pct: float | None,
) -> dict[str, Any]:
    """An operator's observed figures at the place over the days of
    *observed*, judged by the gate, and withheld unless :func:`figures_shown`.

    Coverage counts the days of *planned* whose plan can be read, through
    *through*. ``planned_trips`` is the whole period's readable plan, as the
    board sends it beside the coverage plan, so a plan read only after
    *through* tells "no plan for the days observed" from "no plan". When
    days have a version in force but none of their plans can be read,
    ``delivered_missing`` is ``"unreadable"``: the plan is unknown, not zero."""
    readable = {day: n for day, n in planned.items() if n is not None}
    unreadable = not readable and any(n is None for n in planned.values())
    samples = sum(d.samples for d in observed.values())
    on_time = sum(
        on_time_from_columns(
            DEFAULT_EARLY_TOLERANCE_SEC,
            DEFAULT_LATE_TOLERANCE_SEC,
            samples=d.samples,
            on_time_count=d.on_time_count,
            late5_count=d.late5_count,
            early_count=d.early_count,
        )
        for d in observed.values()
    )
    sum_delay = sum(d.sum_delay_sec for d in observed.values())
    covered = [day for day in readable if through is not None and day <= through]
    gate: Assessment = assess(
        ingest_strategy=ingest_strategy,
        observed_trips=sum(observed[day].samples for day in covered if day in observed),
        coverage_planned_trips=None if unreadable else sum(readable[day] for day in covered),
        on_time_count=on_time,
        samples=samples,
        clamp_pct=clamp_pct,
    )
    shown = figures_shown(gate.comparable_reason)
    half = None if gate.ci_low is None or gate.ci_high is None else ci_half_width_as_printed(gate.ci_low, gate.ci_high)
    return {
        "samples": samples,
        "days": len(observed),
        "shown": shown,
        "reason": gate.comparable_reason,
        "on_time": on_time if shown else None,
        "on_time_pct": _pct1(on_time, samples) if shown else None,
        "ci_low": gate.ci_low if shown else None,
        "ci_high": gate.ci_high if shown else None,
        "ci_half_width": half,
        "avg_delay_min": _tenth(sum_delay, 60 * samples) if shown else None,
        "observed_trips": gate.observed_trips,
        "coverage_planned_trips": gate.coverage_planned_trips,
        "planned_trips": None if unreadable else sum(readable.values()),
        "delivered_missing": "unreadable" if unreadable else None,
        "coverage_pct": gate.coverage_pct,
        "clamp_pct": clamp_pct,
    }


async def observed_through(conn, agency_ids: list[int], first: date, last: date) -> date | None:
    """The newest day of [*first*, *last*] any of *agency_ids* was observed,
    through which a place's coverage is judged."""
    return await conn.fetchval(_LAST_OBSERVED_SQL, agency_ids, first, last)


async def observed_through_each(conn, agency_ids: list[int], first: date, last: date) -> dict[int, date]:
    """The newest day of [*first*, *last*] each of *agency_ids* was observed,
    for those observed at all: a place's :func:`observed_through` is the
    latest of its operators'."""
    rows = await conn.fetch(_LAST_OBSERVED_EACH_SQL, agency_ids, first, last)
    return {r["agency_id"]: r["through"] for r in rows}


class FeedCounts(NamedTuple):
    """An operator's whole feed's readings over a period, and how many of
    them were clamped as implausible."""

    raw: int
    clamped: int


async def feed_counts(conn, agency_id: int, first: date, last: date) -> FeedCounts:
    raw, clamped = await conn.fetchrow(_FEED_SQL, agency_id, first, last)
    return FeedCounts(int(raw), int(clamped))


async def observed_at(
    conn,
    ch,
    agency_id: int,
    ingest_strategy: str | None,
    stops: list[str],
    first: date,
    last: date,
    through: date | None,
    feed: FeedCounts | None = None,
) -> dict[str, Any]:
    """The operator's observed figures at its *stops* of one place over
    [*first*, *last*], judged through *through* (:func:`observed_through` of
    every operator at the place). *feed*, the operator's :func:`feed_counts`
    over the period, is read when not given."""
    rows = await conn.fetch(_OBSERVED_SQL, agency_id, stops, first, last)
    observed = {r[0]: ObservedDay(*r[1:]) for r in rows}
    segments = await in_force(ch, agency_id)
    versions = sorted({(stem, content) for start, end, stem, content in segments if start <= last and end >= first})
    stems, contents = [v[0] for v in versions], [v[1] for v in versions]
    plans = {
        (r["static_version_id"], r["content_hash"], r["day_type"]): DayPlan(r["typical_day"], r["departures"])
        for r in await conn.fetch(_DAILY_PLANS_SQL, agency_id, stems, contents, stops)
    }
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    if feed is None:
        feed = await feed_counts(conn, agency_id, first, last)
    return observed_figures(
        ingest_strategy=ingest_strategy,
        observed=observed,
        planned=planned_by_day(days, segments, plans),
        through=through,
        clamp_pct=comparability.clamp_pct(feed.clamped, feed.raw),
    )


async def read_place(
    conn, ch, place_id: str, day: date, day_type: SupplyDayType, first: date, last: date
) -> dict[str, Any] | None:
    """The place, its stops, and for each operator serving it (by name) its
    planned departures per hour on *day_type* from its version in force on
    *day*, and its observed figures over [*first*, *last*]; with every
    readable operator's planned departures combined. None for no such place,
    or one whose operators are all deleted."""
    # One snapshot, so a rebuild committing between the reads cannot pair a
    # place with another build's members.
    async with conn.transaction(isolation="repeatable_read", readonly=True):
        place = await conn.fetchrow(_PLACE_SQL, place_id)
        members = await conn.fetch(_MEMBERS_SQL, place_id)
    if place is None or not members:
        return None
    agency_ids = list(dict.fromkeys(m["agency_id"] for m in members))
    stops: dict[int, list[str]] = {a: [m["stop_id"] for m in members if m["agency_id"] == a] for a in agency_ids}
    statuses, readable = await agency_statuses(conn, ch, day, day_type, agency_ids)
    status_of = {s["agency_id"]: s for s in statuses}
    strategies = {
        r[0]: r[1]
        for r in await conn.fetch(
            "SELECT agency_id, ingest_strategy FROM agencies WHERE agency_id = ANY($1::int[])", agency_ids
        )
    }
    through = await observed_through(conn, agency_ids, first, last)
    # One connection runs one query at a time, so the operators are read in turn.
    observed = [await observed_at(conn, ch, a, strategies.get(a), stops[a], first, last, through) for a in agency_ids]
    timelines = dict(
        zip(
            readable,
            await asyncio.gather(
                *(
                    departure_secs(ch, a, version, date.fromisoformat(status_of[a]["typical_day"]), day_type, stops[a])
                    for a, version in readable.items()
                )
            ),
            strict=True,
        )
    )
    merged = [sec for found in timelines.values() if not isinstance(found, str) for sec in found]
    gaps_unread = [{"agency_id": a, "reason": found} for a in agency_ids if isinstance(found := timelines.get(a), str)]
    planned: dict[int, dict[int, int]] = {}
    operators = []
    for agency_id, seen in zip(agency_ids, observed, strict=True):
        status = status_of[agency_id]
        version = readable.get(agency_id)
        hours: dict[int, int] | None = None
        if version is not None:
            rows = await conn.fetch(_PLANNED_SQL, agency_id, *version, day_type, stops[agency_id])
            hours = {r[0]: r[1] for r in rows}
            planned[agency_id] = hours
        operators.append(
            {
                "agency_id": agency_id,
                "agency_name": status["agency_name"],
                "stop_ids": stops[agency_id],
                "planned": {
                    "status": status["status"],
                    "static_version_id": status["static_version_id"],
                    "typical_day": status["typical_day"],
                    "departures": None if hours is None else sum(hours.values()),
                    "hours": None if hours is None else _hour_rows(hours),
                },
                "observed": seen,
            }
        )
    return {
        "place_id": place["place_id"],
        "name": place["name_ja"],
        "name_en": place["name_en"],
        "lat": place["lat"],
        "lon": place["lon"],
        "date": day.isoformat(),
        "day_type": day_type,
        "from": first.isoformat(),
        "to": last.isoformat(),
        "observed_through": None if through is None else through.isoformat(),
        "members": [
            {
                "agency_id": m["agency_id"],
                "agency_name": m["agency_name"],
                "stop_id": m["stop_id"],
                "in_timetable": m["in_timetable"],
                "stop_name": m["stop_name"],
                "lat": m["stop_lat"],
                "lon": m["stop_lon"],
                "platform_code": m["platform_code"],
            }
            for m in members
        ],
        "operators": operators,
        "combined": {
            "hours": combined_hours(planned, None if gaps_unread else hour_cells(merged)),
            "excluded": [o["agency_id"] for o in operators if o["planned"]["status"] != AgencyStatus.OK.value],
            "gaps_unread": gaps_unread,
        },
    }

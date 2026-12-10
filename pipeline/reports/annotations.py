"""Annotations: dated, scoped context drawn on an agency's trend charts, so a
spike reads with what happened that day beside it.

Manual notes are the rows admins type into ``annotations``
(api/routers/admin_annotations.py). Every other kind is read when asked for,
from the table that already holds its facts, one reader per kind. None is
stored as a mark: a stored copy would have to be rebuilt each time its source
moved. Service Alerts are the one source this app stores itself, in
``service_alerts``, because the feed forgets an alert once it lifts; their
marks are still built from those rows at read time.

- ``holiday``: Japan's public holidays (``jpholiday``), named in Japanese.
- ``timetable_version``: the first day of a new timetable in force, from each
  day's version in ``agg_schedule_revision_daily``
  (:meth:`pipeline.reports.schedule_revision.ScheduleDays.boundary_versions`).
- ``weather_extreme``: a day whose observed rainfall at the agency's weather
  station reached :data:`HEAVY_RAIN_PRECIP_MM`. The observations hold no
  snowfall, so no snow day is marked.
- ``feed_outage``: an archive-sourced day observed far less than a usual day
  of its own day type, live-sampled days left out (:func:`feed_gap_days`).
- ``live_sampled_day``: a day most of whose observations came from the live
  path rather than the collector's archive
  (:func:`pipeline.clickhouse.majority_source`), so they are sparser.
- ``service_alert``: an operator's GTFS-RT Service Alert, as
  ``pipeline.service_alerts`` stored it (:func:`service_alerts`).

A note or a service alert covers the agency or a route, and a route's is read
only when that route is asked for; every other kind covers the whole agency.
A kind whose read fails is left out and named, rather than failing the others
(:func:`read_annotations`).
"""

from __future__ import annotations

import bisect
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable, Collection, Container, Iterable, Mapping
from datetime import date, datetime, time, timedelta
from typing import Literal, NamedTuple
from zoneinfo import ZoneInfo

import jpholiday

from pipeline.clickhouse import majority_source
from pipeline.day_types import load_day_types
from pipeline.reports.savepoint import savepoint
from pipeline.reports.schedule_revision import read_schedule_days

_log = logging.getLogger(__name__)

AnnotationKind = Literal[
    "note", "service_alert", "holiday", "timetable_version", "weather_extreme", "feed_outage", "live_sampled_day"
]
AnnotationScope = Literal["agency", "route"]

#: Display and tie-break order: a typed note says the most, then the
#: operator's own alert, and an automatic kind that only qualifies the data
#: the least.
KIND_ORDER: tuple[AnnotationKind, ...] = (
    "note",
    "service_alert",
    "timetable_version",
    "holiday",
    "weather_extreme",
    "feed_outage",
    "live_sampled_day",
)

#: A day with at least this much rain (mm) is marked: the station's daily total,
#: aggregated here from JMA AMeDAS 10-minute readings (pipeline.weather). The
#: rain-vs-delay comparison's heaviest bucket (pipeline.reports.weather) starts
#: just above it, so a day of exactly 20 mm is marked but filed there under 5-20mm.
HEAVY_RAIN_PRECIP_MM = 20.0

#: A day observed at less than this share of the median day of its own day
#: type was collected only in part: the feed or the collector was down for
#: some of it, so its figures cover some of its hours.
FEED_GAP_SHARE = 0.5
#: The other days of its day type a day needs before "a usual day" means anything.
FEED_GAP_MIN_PEERS = 3
#: How far before the range the usual day is also looked for, so a short
#: range still has peers of each day type.
FEED_GAP_PEER_DAYS = 28


class Annotation(NamedTuple):
    kind: AnnotationKind
    start_date: date
    end_date: date
    scope: AnnotationScope = "agency"
    scope_id: str | None = None
    title: str | None = None
    body: str | None = None
    #: The figure the kind was judged on: rainfall in mm for
    #: ``weather_extreme``, the day's observations as a percent of a usual
    #: day for ``feed_outage``.
    value: float | None = None
    #: The note's row id; None for an automatic kind.
    id: int | None = None
    #: A service alert's GTFS-RT Cause and Effect enum names.
    cause: str | None = None
    effect: str | None = None


def _days(from_date: date, to_date: date) -> Iterable[date]:
    for offset in range((to_date - from_date).days + 1):
        yield from_date + timedelta(days=offset)


def holidays(from_date: date, to_date: date) -> list[Annotation]:
    return [Annotation("holiday", d, d, title=name) for d, name in sorted(jpholiday.between(from_date, to_date))]


async def timetable_versions(conn, agency_id: int, from_date: date, to_date: date) -> list[Annotation]:
    schedule = await read_schedule_days(conn, agency_id, from_date, to_date)
    return [Annotation("timetable_version", d, d, title=version) for d, version in schedule.boundary_versions()]


_HEAVY_RAIN_SQL = """
    SELECT w.obs_date, w.precip_mm
    FROM agency_weather_stations s
    JOIN weather_daily_observations w ON w.station_id = s.station_id
    WHERE s.agency_id = $1 AND w.obs_date BETWEEN $2 AND $3 AND w.precip_mm >= $4
    ORDER BY w.obs_date
"""


async def heavy_rain(conn, agency_id: int, from_date: date, to_date: date) -> list[Annotation]:
    """Days at or over :data:`HEAVY_RAIN_PRECIP_MM`. A day the station did not
    observe has a NULL total, which is not a dry day and is not marked either."""
    rows = await conn.fetch(_HEAVY_RAIN_SQL, agency_id, from_date, to_date, HEAVY_RAIN_PRECIP_MM)
    return [
        Annotation("weather_extreme", r["obs_date"], r["obs_date"], value=round(float(r["precip_mm"]), 1)) for r in rows
    ]


def _median_without(sorted_counts: list[int], value: int) -> float:
    """The median of *sorted_counts* with one instance of *value* left out."""
    i = bisect.bisect_left(sorted_counts, value)
    m = len(sorted_counts) - 1

    def at(k: int) -> int:
        return sorted_counts[k] if k < i else sorted_counts[k + 1]

    return float(at(m // 2)) if m % 2 else (at(m // 2 - 1) + at(m // 2)) / 2


def feed_gap_days(
    counts: Mapping[date, int],
    day_type: Callable[[date], str],
    from_date: date,
    to_date: date,
    judged: Container[date] | None = None,
) -> list[tuple[date, float]]:
    """Each day of [from_date, to_date] observed (``counts``) at less than
    :data:`FEED_GAP_SHARE` of the median of the other observed days of its
    day type, with its count as a percent of that median. Only the days in
    *judged* (every day of ``counts`` when None) are marked; the rest are
    still peers. A day with no observation at all is not on the chart, so it
    is not marked; a day with fewer than :data:`FEED_GAP_MIN_PEERS` peers has
    no usual day to fall short of."""
    by_type: dict[str, list[int]] = defaultdict(list)
    for d, c in counts.items():
        if c > 0:
            by_type[day_type(d)].append(c)
    for values in by_type.values():
        values.sort()
    gaps: list[tuple[date, float]] = []
    for d in _days(from_date, to_date):
        count = counts.get(d, 0)
        if count <= 0 or (judged is not None and d not in judged):
            continue
        same_type = by_type[day_type(d)]
        if len(same_type) - 1 < FEED_GAP_MIN_PEERS:
            continue
        usual = _median_without(same_type, count)
        if count < usual * FEED_GAP_SHARE:
            gaps.append((d, round(100 * count / usual, 1)))
    return gaps


# Each day's observations as Pulse counts them (pipeline.reports.overview's
# daily totals: deduplicated stop events, every route and service pooled), and
# the source most of its rows came from.
_FEED_GAP_SQL = """
    SELECT t.date, SUM(t.samples)::bigint AS samples, h.archive_rows, h.live_rows
    FROM agg_daily_trend t
    LEFT JOIN agg_feed_health h ON h.agency_id = t.agency_id AND h.date = t.date
    WHERE t.agency_id = $1 AND t.date BETWEEN $2 AND $3 AND t.sum_delay_sec IS NOT NULL AND t.samples > 0
    GROUP BY t.date, h.archive_rows, h.live_rows
"""


async def feed_gaps(conn, agency_id: int, from_date: date, to_date: date) -> list[Annotation]:
    """``feed_outage`` days: only archive-sourced days are judged, each against
    a usual day of its day type, live-sampled days left out. A live-sampled
    day is sparse by how it was collected, not because collection failed, so
    it is neither judged nor counted as a usual day: it carries
    ``live_sampled_day`` instead. A day with no source recorded counts as a
    usual day but is not judged, since nothing says how it was collected."""
    peers_from = from_date - timedelta(days=FEED_GAP_PEER_DAYS)
    rows = await conn.fetch(_FEED_GAP_SQL, agency_id, peers_from, to_date)
    day_types = await load_day_types(conn, agency_id, peers_from, to_date)
    source = {r["date"]: majority_source(r["archive_rows"], r["live_rows"]) for r in rows}
    counts = {r["date"]: int(r["samples"]) for r in rows if source[r["date"]] != "live"}
    archive = {d for d, s in source.items() if s == "archive"}
    return [
        Annotation("feed_outage", d, d, value=share)
        for d, share in feed_gap_days(counts, day_types.of, from_date, to_date, archive)
    ]


_LIVE_DAYS_SQL = """
    SELECT date, archive_rows, live_rows
    FROM agg_feed_health
    WHERE agency_id = $1 AND date BETWEEN $2 AND $3
    ORDER BY date
"""


async def live_sampled_days(conn, agency_id: int, from_date: date, to_date: date) -> list[Annotation]:
    rows = await conn.fetch(_LIVE_DAYS_SQL, agency_id, from_date, to_date)
    return [
        Annotation("live_sampled_day", r["date"], r["date"])
        for r in rows
        if majority_source(r["archive_rows"], r["live_rows"]) == "live"
    ]


_NOTES_SQL = """
    SELECT id, scope, scope_id, start_date, end_date, title, body
    FROM annotations
    WHERE agency_id = $1 AND start_date <= $3 AND end_date >= $2
      AND (scope = 'agency' OR (scope = 'route' AND scope_id = $4))
    ORDER BY start_date, id
"""


def _note(r) -> Annotation:
    return Annotation(
        "note",
        r["start_date"],
        r["end_date"],
        scope=r["scope"],
        scope_id=r["scope_id"],
        title=r["title"],
        body=r["body"] or None,
        id=r["id"],
    )


async def notes(conn, agency_id: int, from_date: date, to_date: date, route: str | None) -> list[Annotation]:
    rows = await conn.fetch(_NOTES_SQL, agency_id, from_date, to_date, route)
    return [_note(r) for r in rows]


_ROUTE_NOTES_SQL = """
    SELECT id, scope, scope_id, start_date, end_date, title, body
    FROM annotations
    WHERE agency_id = $1 AND start_date <= $3 AND end_date >= $2
      AND scope = 'route' AND scope_id = ANY($4::text[])
    ORDER BY start_date, id
"""


async def route_notes(
    conn, agency_id: int, from_date: date, to_date: date, routes: Collection[str]
) -> list[Annotation]:
    """The notes scoped to any of *routes* alone; the agency's own are
    :func:`notes`'."""
    rows = await conn.fetch(_ROUTE_NOTES_SQL, agency_id, from_date, to_date, sorted(routes))
    return [_note(r) for r in rows]


_JST = ZoneInfo("Asia/Tokyo")

# An alert can reach the range when it starts before the range ends (a stated
# start, an open one anywhere; with no period, its first sighting) and
# reach_to, indexed, does not end before the range starts.
_ALERT_REACH_SQL = """
      AND reach_to >= $2
      AND CASE WHEN cardinality(period_starts) = 0
               THEN first_seen < $3
               ELSE COALESCE(active_from, '-infinity') < $3
          END
"""

_SERVICE_ALERTS_SQL = f"""
    SELECT seen_days, gone_at, period_starts, period_ends, cause, effect, header, description, scope, route_codes
    FROM service_alerts
    WHERE agency_id = $1
      AND (scope = 'agency' OR $4::text = ANY(route_codes))
      {_ALERT_REACH_SQL}
"""

_ROUTE_ALERTS_SQL = f"""
    SELECT seen_days, gone_at, period_starts, period_ends, cause, effect, header, description, scope, route_codes
    FROM service_alerts
    WHERE agency_id = $1
      AND scope = 'route' AND route_codes && $4::text[]
      {_ALERT_REACH_SQL}
"""


def _seen_runs(days: list[date]) -> list[tuple[date, date]]:
    runs: list[tuple[date, date]] = []
    for d in days:
        if runs and d == runs[-1][1] + timedelta(days=1):
            runs[-1] = (runs[-1][0], d)
        elif not runs or d > runs[-1][1]:
            runs.append((d, d))
    return runs


def alert_spans(
    periods: list[tuple[datetime | None, datetime | None]], seen_days: list[date], gone_at: datetime | None
) -> list[tuple[date, date]]:
    """The inclusive dates in Japan an alert is drawn on, one span per mark.

    - With no period: each run of consecutive days a poll carried it, so an
      alert posted again after a gap is two marks, not one span over the gap.
      The runs follow the days a poll ran: a day no poll ran splits one.
    - With periods: each period as stated, the end exclusive, so a period
      from one midnight to the next is one day. An open start runs from the
      first day seen and an open end to the last. Once the alert is gone
      (*gone_at*, the first poll that found it missing), no stated period
      runs past the day of that poll, so an alert withdrawn or edited early
      is not drawn to its stated end; a period that would then end before it
      starts is not drawn. The day the alert was found missing, not the last
      day it was seen, because polls can be a day apart: the alert may have
      stood for most of the day it went missing, and is over-drawn by at most
      the gap between polls, never beyond its stated period.

    Civil dates, not service days: operators publish alert periods on the
    civil clock, usually whole days from midnight, which the 04:00 service-day
    cutover would file under the day before."""
    days = sorted(seen_days)
    if not days:
        return []
    if not periods:
        return _seen_runs(days)
    gone_day = (gone_at - timedelta(microseconds=1)).astimezone(_JST).date() if gone_at else None
    spans: list[tuple[date, date]] = []
    for start, end in periods:
        first = start.astimezone(_JST).date() if start else days[0]
        last = (end - timedelta(microseconds=1)).astimezone(_JST).date() if end else days[-1]
        if end and gone_day is not None:
            last = min(last, gone_day)
        if first <= last:
            spans.append((first, last))
    return spans


def _alert_marks(rows, from_date: date, to_date: date) -> dict[tuple, tuple[Annotation, set[str]]]:
    """Each distinct mark of *rows* as :func:`alert_spans` draws it, clamped to
    the range, with the routes the alerts behind it name. Marks saying the
    same thing (dates, scope, header, description, cause, effect) over the
    same days collapse into one, since a feed often repeats one notice per
    trip."""
    found: dict[tuple, tuple[Annotation, set[str]]] = {}
    for r in rows:
        periods = list(zip(r["period_starts"], r["period_ends"], strict=True))
        for first, last in alert_spans(periods, r["seen_days"], r["gone_at"]):
            first, last = max(first, from_date), min(last, to_date)
            if first > last:
                continue
            a = Annotation(
                "service_alert",
                first,
                last,
                scope=r["scope"],
                title=r["header"] or None,
                body=r["description"] or None,
                cause=r["cause"],
                effect=r["effect"],
            )
            mark = found.setdefault((a.start_date, a.end_date, a.scope, a.title, a.body, a.cause, a.effect), (a, set()))
            mark[1].update(r["route_codes"])
    return found


def _alert_window(from_date: date, to_date: date) -> tuple[datetime, datetime]:
    return datetime.combine(from_date, time(), _JST), datetime.combine(to_date + timedelta(days=1), time(), _JST)


async def service_alerts(conn, agency_id: int, from_date: date, to_date: date, route: str | None) -> list[Annotation]:
    """``service_alert`` marks, as :func:`alert_spans` draws them, clamped to
    the range. An alert naming no route covers the agency; one naming routes
    is read only for one of them. Alerts saying the same thing over the same
    days collapse into one mark, since a feed often repeats one notice per
    trip."""
    rows = await conn.fetch(_SERVICE_ALERTS_SQL, agency_id, *_alert_window(from_date, to_date), route)
    return [
        a._replace(scope_id=route if a.scope == "route" else None)
        for a, _routes in _alert_marks(rows, from_date, to_date).values()
    ]


async def route_service_alerts(
    conn, agency_id: int, from_date: date, to_date: date, routes: Collection[str]
) -> list[tuple[Annotation, list[str]]]:
    """The route-scoped alerts naming any of *routes*, each mark with the
    sorted routes of *routes* its alerts name. The agency-wide alerts are
    :func:`service_alerts`'."""
    wanted = sorted(routes)
    rows = await conn.fetch(_ROUTE_ALERTS_SQL, agency_id, *_alert_window(from_date, to_date), wanted)
    out = []
    for a, named in _alert_marks(rows, from_date, to_date).values():
        hit = sorted(named.intersection(wanted))
        out.append((a._replace(scope_id=hit[0] if len(hit) == 1 else None), hit))
    return out


def order_key(a: Annotation) -> tuple:
    return (a.start_date, KIND_ORDER.index(a.kind), a.end_date, a.id or 0, a.title or "", a.body or "")


async def _holidays(_conn, _agency_id: int, from_date: date, to_date: date) -> list[Annotation]:
    return holidays(from_date, to_date)


class ReadAnnotations(NamedTuple):
    annotations: list[Annotation]
    #: The kinds whose read failed, left out of ``annotations``.
    failed: list[AnnotationKind]


async def read_annotations(
    conn, agency_id: int, from_date: date, to_date: date, route: str | None = None
) -> ReadAnnotations:
    """Every annotation overlapping [from_date, to_date] for *agency_id*, with
    the notes of *route* when one is given, by start date then kind.

    Each kind is read in its own savepoint: a kind whose read fails is logged
    and named in ``failed``, and the others are still returned, since context
    missing one kind is still context."""

    async def read_notes(c, a: int, f: date, t: date) -> list[Annotation]:
        return await notes(c, a, f, t, route)

    async def read_service_alerts(c, a: int, f: date, t: date) -> list[Annotation]:
        return await service_alerts(c, a, f, t, route)

    readers: tuple[tuple[AnnotationKind, Callable[..., Awaitable[list[Annotation]]]], ...] = (
        ("holiday", _holidays),
        ("timetable_version", timetable_versions),
        ("weather_extreme", heavy_rain),
        ("feed_outage", feed_gaps),
        ("live_sampled_day", live_sampled_days),
        ("note", read_notes),
        ("service_alert", read_service_alerts),
    )
    found: list[Annotation] = []
    failed: list[AnnotationKind] = []
    for kind, reader in readers:
        try:
            async with savepoint(conn):
                found += await reader(conn, agency_id, from_date, to_date)
        except Exception:
            _log.exception("annotations: reading %s for agency %s failed", kind, agency_id)
            failed.append(kind)
    return ReadAnnotations(sorted(found, key=order_key), sorted(failed, key=KIND_ORDER.index))

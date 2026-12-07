"""Each (route, service date)'s scheduled headways, read from the archived
timetable that judges the date: their median, sum and sum of squares.

A date's timetable is the content most of its route's events were filed under
(headways.dominant_contents), with the calendar kept under the version name
most of those events carry (:func:`day_timetables`). Its scheduled gaps are
those of every trip of every service that calendar runs on the date (the GTFS
running rule, pipeline.day_types.ServiceCalendar), at every stop but each
trip's last one, where no one boards: the actual side reads departures, and a
trip's terminus reports none. They are taken per (route, stop) on the
service-day axis, as the actual gaps are (headways.pool_daily_gaps). Their
median sets the date's long-gap and bunching thresholds, and their sum and sum
of squares give its scheduled wait. Each stop's departures are read as well:
what the date's high-frequency test reads (headways.frequency_inputs) is
computed from them in Python, where the test's thresholds are.

A date whose timetable, calendar or schedule the archive does not keep, or
whose calendar does not cover it, is not judged (None): no other timetable
stands in. A date the calendar covers that runs nothing, or none of the route's
trips, is a known day with no gap.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Container, Iterable, Mapping
from datetime import date
from typing import NamedTuple, cast

from pipeline import static_archive
from pipeline.day_types import ServiceCalendar
from pipeline.headways import ScheduledHeadways, dominant_contents, frequency_inputs
from pipeline.route_catalog import route_code_sql
from pipeline.service_day import service_day_offset_ch
from pipeline.timetable_sampling import service_calendar

_NO_GAP = ScheduledHeadways(None, None, None)

# Per (service set, route): the median, sum and sum of squares of each stop's
# departure gaps over the trips run under any of the set's services, and each
# stop's distinct departures. Each trip's last stop is left out by
# stop_sequence, so a loop's terminus still counts where other visits depart
# from it. Two trips leaving at the same second are one departure: a zero gap
# is no headway. arrayDifference's leading 0 is dropped with it. The median
# matches statistics.median on the actual side. A route with no gap under a
# set is absent, as it was before the departures were read: no gap is never
# high-frequency.
SCHEDULED_HEADWAYS_SQL = f"""
    SELECT set_id, route_code,
           quantileExactInclusiveArray(0.5)(gaps) AS median_sec,
           sumArray(arrayMap(g -> toFloat64(g), gaps)) AS sum_sec,
           sumArray(arrayMap(g -> toFloat64(g) * toFloat64(g), gaps)) AS sumsq_sec2,
           groupArray(departures) AS stop_departures
    FROM (
        SELECT set_id, route_code,
               arraySort(groupUniqArray(sec)) AS departures,
               arrayFilter(g -> g > 0, arrayDifference(departures)) AS gaps
        FROM (
            SELECT sets.set_id AS set_id, {route_code_sql("s.route_id")} AS route_code, st.stop_id AS stop_id,
                   toInt64(assumeNotNull({service_day_offset_ch("s.scheduled_sec")})) AS sec
            FROM {static_archive.SCHEDULE} AS s
            INNER JOIN (
                SELECT tupleElement(pair, 1) AS set_id, tupleElement(pair, 2) AS service
                FROM (SELECT arrayJoin(arrayZip({{set_ids:Array(UInt32)}}, {{set_services:Array(String)}})) AS pair)
            ) AS sets ON sets.service = assumeNotNull(s.service_type)
            INNER JOIN (
                SELECT trip_id, stop_sequence, stop_id,
                       max(stop_sequence) OVER (PARTITION BY trip_id) AS last_sequence
                FROM {static_archive.ARCHIVE}
                WHERE agency_id = {{agency:Int32}} AND content_hash = {{content:String}}
            ) AS st ON st.trip_id = s.trip_id AND st.stop_sequence = s.stop_sequence
            WHERE s.agency_id = {{agency:Int32}} AND s.content_hash = {{content:String}}
              AND s.service_type IS NOT NULL AND s.route_id IS NOT NULL AND s.scheduled_sec IS NOT NULL
              AND st.stop_sequence < st.last_sequence
        )
        GROUP BY set_id, route_code, stop_id
    )
    GROUP BY set_id, route_code
    HAVING sum(length(gaps)) > 0
"""


class DayTimetable(NamedTuple):
    """The archived timetable a route-day is judged by: the version name its
    calendar is kept under (None for a loaded timetable kept without one) and
    its content."""

    stem: str | None
    content: str


class DayServices(NamedTuple):
    """A route-day's timetable content and the services its calendar runs that date."""

    content: str
    services: frozenset[str]


def day_timetables(
    ch_rows: Iterable[tuple], mapped: Mapping[str, str], loaded: DayTimetable
) -> dict[tuple[object, object], DayTimetable]:
    """Each (route, service date)'s timetable.

    *ch_rows* are ``(route_code, stop_id, svc_date, times, (stems, events))``,
    as headways.dominant_contents reads them. A version name the archive maps
    (*mapped*, name to content) stands for itself; any other, or none (''),
    for the loaded timetable, *loaded*. The content is the dominant one; the
    name, of those standing for it, the one most of the route-day's events
    carry, a tie to the lowest name, so a rebuild of the same rows picks the
    same calendar.
    """
    rows = list(ch_rows)
    timetable_of = {stem: DayTimetable(stem, content) for stem, content in mapped.items()}
    tallies: dict[tuple[object, object], Counter[DayTimetable]] = defaultdict(Counter)
    for route_code, _stop_id, svc_date, _times, (stems, events) in rows:
        tally = tallies[(route_code, svc_date)]
        for stem, n in zip(stems, events, strict=True):
            tally[timetable_of.get(stem, loaded)] += n
    dominant = dominant_contents(rows, lambda stem: timetable_of.get(stem, loaded).content)
    return {
        key: min(
            (timetable for timetable in tally if timetable.content == dominant[key]),
            key=lambda timetable: (-tally[timetable], timetable.stem or ""),
        )
        for key, tally in tallies.items()
    }


def day_services(
    timetables: Mapping[tuple[object, object], DayTimetable],
    calendars: Mapping[DayTimetable, ServiceCalendar | None],
    scheduled: Container[str],
) -> dict[tuple[object, object], DayServices | None]:
    """Each route-day's content and the services its calendar runs on the date.

    None, not judged, where the timetable's calendar is not kept (*calendars*
    maps it to None, or lacks it), its schedule is not (*scheduled* holds the
    contents whose schedule the archive keeps), or its calendar does not cover
    the date.
    """
    services: dict[tuple[object, object], DayServices | None] = {}
    for key, timetable in timetables.items():
        calendar = calendars.get(timetable)
        svc_date = cast(date, key[1])
        if calendar is None or timetable.content not in scheduled or not calendar.covers(svc_date):
            services[key] = None
        else:
            services[key] = DayServices(timetable.content, calendar.running(svc_date))
    return services


def day_schedules(
    services: Mapping[tuple[object, object], DayServices | None],
    headways: Mapping[tuple[str, frozenset[str], str], ScheduledHeadways],
) -> dict[tuple[object, object], ScheduledHeadways | None]:
    """Each route-day's scheduled headways: those *headways*, keyed (content,
    services, route), give its route under its date's services; none where
    they give the route no gap; None where the date is not judged."""
    return {
        key: None if day is None else headways.get((day.content, day.services, cast(str, key[0])), _NO_GAP)
        for key, day in services.items()
    }


def read_headways(
    ch, agency_id: int, content: str, service_sets: Iterable[frozenset[str]]
) -> dict[tuple[frozenset[str], str], ScheduledHeadways]:
    """The scheduled headways of the agency's archived *content* under each of
    *service_sets*, keyed (set, route), with what their high-frequency test
    reads; a route with no gap under a set is absent."""
    sets = sorted({services for services in service_sets if services}, key=sorted)
    if not sets:
        return {}
    pairs = [(set_id, service) for set_id, services in enumerate(sets) for service in sorted(services)]
    rows = ch.query(
        SCHEDULED_HEADWAYS_SQL,
        parameters={
            "agency": agency_id,
            "content": content,
            "set_ids": [set_id for set_id, _service in pairs],
            "set_services": [service for _set_id, service in pairs],
        },
    ).result_rows
    return {
        (sets[set_id], route_code): ScheduledHeadways(
            float(median), float(total), float(squares), frequency_inputs(stop_departures)
        )
        for set_id, route_code, median, total, squares, stop_departures in rows
    }


def _calendar(ch, agency_id: int, timetable: DayTimetable) -> ServiceCalendar | None:
    if timetable.stem is None or not timetable.content:
        return None
    archived = static_archive.archived_calendar(ch, agency_id, timetable.stem, timetable.content)
    return None if archived is None else service_calendar(archived)


def scheduled_headways(
    ch, agency_id: int, ch_rows: Iterable[tuple], join: static_archive.ScheduleJoin, loaded_stem: str | None
) -> dict[tuple[object, object], ScheduledHeadways | None]:
    """Each (route, service date) of *ch_rows*' scheduled headways, None for a
    date not judged. *join* maps the version names; the loaded timetable, which
    an unmapped name joins, is its current content under *loaded_stem*.

    One read of the archive per content, over every set of services its dates
    run, so the cost follows the timetables and their distinct days, not the
    dates rebuilt.
    """
    rows = list(ch_rows)
    mapped = dict(zip(join.stems, join.hashes, strict=True))
    timetables = day_timetables(rows, mapped, DayTimetable(loaded_stem, join.current))
    calendars = {timetable: _calendar(ch, agency_id, timetable) for timetable in set(timetables.values())}
    services = day_services(timetables, calendars, static_archive.scheduled_contents(ch, agency_id))
    wanted: dict[str, set[frozenset[str]]] = defaultdict(set)
    for day in services.values():
        if day is not None:
            wanted[day.content].add(day.services)
    headways = {
        (content, services_run, route): figures
        for content, sets in sorted(wanted.items())
        for (services_run, route), figures in read_headways(ch, agency_id, content, sets).items()
    }
    return day_schedules(services, headways)


def readers() -> list[str]:
    """The tables built from each date's kept calendar and schedule
    (agg_registry.ArchivedInput.TIMETABLE): a calendar kept later reaches
    their built days only once these rebuild."""
    from pipeline import agg_registry

    return [
        name
        for name, table in agg_registry.TABLES.items()
        if table.archived_input is agg_registry.ArchivedInput.TIMETABLE
    ]

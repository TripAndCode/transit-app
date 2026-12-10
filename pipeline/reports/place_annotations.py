"""The annotations that qualify the figures at a place or along a corridor:
every operator serving its stops, read once each.

An operator's marks (feed outages, timetable changes, live-sampled and heavy-rain
days, its agency-wide notes and alerts) are tagged with that operator. So are the
route-scoped notes and alerts of the routes serving the stops, which come from
``agg_stop_routes``: the routes observed at a stop over all time, so a route that
served it only outside the period still counts and the date filter alone decides
what is listed. Holidays belong to no operator.

Marks identical in every field but the operator are one item carrying every
operator it holds for.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Collection, Mapping
from datetime import date
from typing import NamedTuple

from pipeline.reports.annotations import (
    KIND_ORDER,
    Annotation,
    AnnotationKind,
    holidays,
    order_key,
    read_annotations,
    route_notes,
    route_service_alerts,
)
from pipeline.reports.corridors import resolve
from pipeline.reports.savepoint import savepoint

_log = logging.getLogger(__name__)

_SERVING_ROUTES_SQL = "SELECT route_codes FROM agg_stop_routes WHERE agency_id = $1 AND stop_id = ANY($2::text[])"
_AGENCY_NAMES_SQL = (
    "SELECT agency_id, agency_name FROM agencies WHERE agency_id = ANY($1::int[]) ORDER BY agency_name, agency_id"
)

_PLACE_STOPS_SQL = """
    SELECT m.agency_id, m.stop_id
    FROM stop_place_members m
    JOIN agencies a ON a.agency_id = m.agency_id AND a.deleted_at IS NULL
    WHERE m.place_id = ANY($1::text[])
"""

#: A mark and the serving routes it names.
Mark = tuple[Annotation, tuple[str, ...]]


class ScopedAnnotation(NamedTuple):
    annotation: Annotation
    #: The operators the mark belongs to; empty for a holiday.
    agency_ids: tuple[int, ...]
    #: The serving routes a route-scoped note or alert names, sorted.
    routes: tuple[str, ...]


class ScopedFailure(NamedTuple):
    agency_id: int
    kind: AnnotationKind


class ScopedAnnotations(NamedTuple):
    annotations: list[ScopedAnnotation]
    #: Each operator read, by name.
    agencies: list[tuple[int, str]]
    failed: list[ScopedFailure]


def merge_across_agencies(
    per_agency: Mapping[int, Collection[Mark]], shared: Collection[Annotation] = ()
) -> list[ScopedAnnotation]:
    """Marks equal in every field but the operator become one item with the
    sorted operators; *shared* marks belong to none. By start date, then kind."""
    merged: dict[Mark, set[int]] = {}
    for agency_id, marks in per_agency.items():
        for mark in marks:
            merged.setdefault(mark, set()).add(agency_id)
    items = [ScopedAnnotation(a, tuple(sorted(ids)), routes) for (a, routes), ids in merged.items()]
    items += [ScopedAnnotation(a, (), ()) for a in shared]
    return sorted(items, key=lambda i: (*order_key(i.annotation), i.routes, i.agency_ids))


def _by_agency(rows) -> dict[int, set[str]]:
    stops: dict[int, set[str]] = {}
    for r in rows:
        stops.setdefault(r["agency_id"], set()).add(r["stop_id"])
    return stops


async def place_stops(conn, place_id: str) -> dict[int, set[str]] | None:
    """The live operators' stops of the place, None when it has none."""
    return _by_agency(await conn.fetch(_PLACE_STOPS_SQL, [place_id])) or None


async def corridor_stops(conn, corridor_id: int) -> dict[int, set[str]] | None:
    """The stops of the active corridor's places as they resolve now, by
    operator; None when the corridor is unknown or inactive."""
    async with conn.transaction(isolation="repeatable_read", readonly=True):
        row = await conn.fetchrow(
            "SELECT id, cardinality(place_ids) AS n FROM corridors WHERE id = $1 AND active", corridor_id
        )
        if row is None:
            return None
        places = (await resolve(conn, {corridor_id: row["n"]}))[corridor_id]
        return _by_agency(await conn.fetch(_PLACE_STOPS_SQL, sorted({p for p in places if p is not None})))


async def _serving_routes(conn, agency_id: int, stop_ids: Collection[str]) -> set[str]:
    rows = await conn.fetch(_SERVING_ROUTES_SQL, agency_id, sorted(stop_ids))
    return {code for r in rows for code in r["route_codes"].split(",") if code}


async def _serving_notes(conn, agency_id: int, from_date: date, to_date: date, routes: set[str]) -> list[Mark]:
    return [(n, (n.scope_id,)) for n in await route_notes(conn, agency_id, from_date, to_date, routes) if n.scope_id]


async def _serving_alerts(conn, agency_id: int, from_date: date, to_date: date, routes: set[str]) -> list[Mark]:
    return [(a, tuple(hit)) for a, hit in await route_service_alerts(conn, agency_id, from_date, to_date, routes)]


async def read_scoped_annotations(
    conn, stops: Mapping[int, Collection[str]], from_date: date, to_date: date
) -> ScopedAnnotations:
    """Every annotation overlapping [from_date, to_date] for the operators in
    *stops* {agency_id: its stop_ids}: each operator's own, plus the notes and
    alerts scoped to the routes serving its stops. A read that fails is logged
    and named in ``failed``; the rest are still returned."""
    per_agency: dict[int, list[Mark]] = {}
    failed: set[ScopedFailure] = set()
    for agency_id in sorted(stops):
        found, failed_kinds = await read_annotations(conn, agency_id, from_date, to_date)
        marks: list[Mark] = [(a, ()) for a in found if a.kind != "holiday"]
        failed.update(ScopedFailure(agency_id, k) for k in failed_kinds if k != "holiday")
        serving: set[str] = set()
        try:
            async with savepoint(conn):
                serving = await _serving_routes(conn, agency_id, stops[agency_id])
        except Exception:
            _log.exception("annotations: reading the routes serving agency %s's stops failed", agency_id)
            unread: tuple[AnnotationKind, ...] = ("note", "service_alert")
            failed.update(ScopedFailure(agency_id, k) for k in unread)
        if serving:
            readers: tuple[tuple[AnnotationKind, Callable[..., Awaitable[list[Mark]]]], ...] = (
                ("note", _serving_notes),
                ("service_alert", _serving_alerts),
            )
            for kind, reader in readers:
                try:
                    async with savepoint(conn):
                        marks += await reader(conn, agency_id, from_date, to_date, serving)
                except Exception:
                    _log.exception("annotations: reading %s of the routes at agency %s's stops failed", kind, agency_id)
                    failed.add(ScopedFailure(agency_id, kind))
        per_agency[agency_id] = marks
    names = [(r["agency_id"], r["agency_name"]) for r in await conn.fetch(_AGENCY_NAMES_SQL, sorted(stops))]
    return ScopedAnnotations(
        merge_across_agencies(per_agency, holidays(from_date, to_date)),
        names,
        sorted(failed, key=lambda f: (f.agency_id, KIND_ORDER.index(f.kind))),
    )

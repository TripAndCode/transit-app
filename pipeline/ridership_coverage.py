"""How much of each route one ridership import covers.

A route's stops are the stops its trips call at in the agency's loaded
timetable (``static_trips`` and ``static_stop_times`` hold only the current
version). A cell stands for one pole or a 停留所 group's poles. It covers each
of its poles for every route that calls there, or, when it names a route, for
that route alone: a stop-level count is the stop's whatever route serves it.

Each stop of a route is in one of three states, and a reader is told which:

- *counted*: some cell covering it has a count;
- *withheld*: cells cover it, but every count was below k and is unknown;
- *without data*: no cell covers it.

A withheld stop is never read as 0 riders, nor as missing.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from pipeline.route_catalog import route_code_sql

_ROUTES_SQL = f"""
    SELECT {route_code_sql("route_id")} AS route_code,
           min(route_short_name) AS short_name,
           min(route_long_name)  AS long_name
    FROM static_routes
    WHERE agency_id = $1
    GROUP BY 1
"""

# The route code is derived once per distinct (route_id, stop_id) pair rather
# than once per stop time. A trip with no route still serves its stops.
_SERVED_SQL = f"""
    SELECT DISTINCT {route_code_sql("d.route_id")} AS route_code, d.stop_id
    FROM (
        SELECT DISTINCT t.route_id, st.stop_id
        FROM static_stop_times st
        LEFT JOIN static_trips t ON t.agency_id = st.agency_id AND t.trip_id = st.trip_id
        WHERE st.agency_id = $1
    ) d
"""

_CELLS_SQL = """
    SELECT stop_ids, route_code, band_start_min, band_end_min,
           (boardings IS NOT NULL OR alightings IS NOT NULL) AS counted
    FROM ridership_observations
    WHERE import_id = $1
"""


async def served_stops(conn, agency_id: int) -> list[tuple[str | None, str]]:
    """The ``(route_code, stop_id)`` pairs the loaded timetable's trips call
    at; ``route_code`` is ``None`` for a trip with no route."""
    return [(r["route_code"], r["stop_id"]) for r in await conn.fetch(_SERVED_SQL, agency_id)]


def _route_order(code: str) -> tuple[bool, int, str]:
    return (not code.isdecimal(), int(code) if code.isdecimal() else 0, code)


async def route_coverage(conn, agency_id: int, import_id: int) -> list[dict[str, Any]]:
    """One entry per route of the agency's loaded timetable, in route order."""
    names = {r["route_code"]: r["short_name"] or r["long_name"] for r in await conn.fetch(_ROUTES_SQL, agency_id)}
    stops: dict[str, set[str]] = defaultdict(set)
    routes_at: dict[str, set[str]] = defaultdict(set)
    for code, stop_id in await served_stops(conn, agency_id):
        if code is not None:
            stops[code].add(stop_id)
            routes_at[stop_id].add(code)

    counted: dict[str, set[str]] = defaultdict(set)
    seen: dict[str, set[str]] = defaultdict(set)
    band_counted: dict[str, dict[tuple[int, int], set[str]]] = defaultdict(lambda: defaultdict(set))
    band_seen: dict[str, dict[tuple[int, int], set[str]]] = defaultdict(lambda: defaultdict(set))
    for cell in await conn.fetch(_CELLS_SQL, import_id):
        poles = set(cell["stop_ids"])
        band = (cell["band_start_min"], cell["band_end_min"])
        if cell["route_code"] is not None:
            routes = {cell["route_code"]}
        else:
            routes = set().union(*(routes_at.get(p, set()) for p in poles))
        for code in routes:
            # .get: a route the cell names may be gone from the reloaded timetable.
            at = poles & stops.get(code, set())
            seen[code] |= at
            band_seen[code][band] |= at
            if cell["counted"]:
                counted[code] |= at
                band_counted[code][band] |= at

    out = []
    for code in sorted(names.keys() | stops.keys(), key=_route_order):
        total = len(stops[code])
        withheld = seen[code] - counted[code]
        out.append(
            {
                "route_code": code,
                "route_name": names.get(code),
                "stops": total,
                "stops_counted": len(counted[code]),
                "stops_withheld": len(withheld),
                "stops_without_data": total - len(seen[code]),
                "share": len(counted[code]) / total if total else None,
                "bands": [
                    {
                        "start_min": start,
                        "end_min": end,
                        "stops_counted": len(band_counted[code][(start, end)]),
                        "stops_withheld": len(band_seen[code][(start, end)] - band_counted[code][(start, end)]),
                    }
                    for start, end in sorted(band_seen[code])
                    if band_seen[code][(start, end)]
                ],
            }
        )
    return out

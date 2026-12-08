"""How much of each route one ridership import covers.

A route's stops are the stops its trips call at in the agency's loaded
timetable (``static_trips`` and ``static_stop_times`` hold only the current
version). A cell covers a stop for a route when it names that route or no
route at all: a stop-level count is the stop's whatever route serves it.

Each stop is in one of three states, and a reader is told which:

- *counted*: some cell at it has a count;
- *withheld*: it has cells, but every count was below k and is unknown;
- *without data*: no cell at it.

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

_ROUTE_STOPS_SQL = f"""
    SELECT DISTINCT {route_code_sql("t.route_id")} AS route_code, st.stop_id
    FROM static_trips t
    JOIN static_stop_times st ON st.agency_id = t.agency_id AND st.trip_id = t.trip_id
    WHERE t.agency_id = $1 AND t.route_id IS NOT NULL
"""

_CELLS_SQL = f"""
    WITH route_stops AS ({_ROUTE_STOPS_SQL})
    SELECT rs.route_code, rs.stop_id, o.band_start_min, o.band_end_min,
           bool_or(o.boardings IS NOT NULL OR o.alightings IS NOT NULL) AS counted
    FROM route_stops rs
    JOIN ridership_observations o
      ON o.import_id = $2
     AND o.stop_id = rs.stop_id
     AND (o.route_code IS NULL OR o.route_code = rs.route_code)
    GROUP BY 1, 2, 3, 4
"""


def _route_order(code: str) -> tuple[bool, int, str]:
    return (not code.isdigit(), int(code) if code.isdigit() else 0, code)


async def route_coverage(conn, agency_id: int, import_id: int) -> list[dict[str, Any]]:
    """One entry per route of the agency's loaded timetable, in route order."""
    names = {r["route_code"]: r["short_name"] or r["long_name"] for r in await conn.fetch(_ROUTES_SQL, agency_id)}
    stops: dict[str, set[str]] = defaultdict(set)
    for r in await conn.fetch(_ROUTE_STOPS_SQL, agency_id):
        stops[r["route_code"]].add(r["stop_id"])
    counted: dict[str, set[str]] = defaultdict(set)
    seen: dict[str, set[str]] = defaultdict(set)
    band_counted: dict[str, dict[tuple[int, int], set[str]]] = defaultdict(lambda: defaultdict(set))
    band_seen: dict[str, dict[tuple[int, int], set[str]]] = defaultdict(lambda: defaultdict(set))
    for r in await conn.fetch(_CELLS_SQL, agency_id, import_id):
        code, stop, band = r["route_code"], r["stop_id"], (r["band_start_min"], r["band_end_min"])
        seen[code].add(stop)
        band_seen[code][band].add(stop)
        if r["counted"]:
            counted[code].add(stop)
            band_counted[code][band].add(stop)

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
                ],
            }
        )
    return out

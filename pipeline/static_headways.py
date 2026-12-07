"""Each archived timetable's per-route scheduled headways (route_headway_by_content):
their median, sum and sum of squares, and the route's high-frequency class, by
agg_route_headway's own SQL and classifier at its registry version (each
route's dominant service, each trip's last stop left out).

The headway report reads the classes to tell an answer with no high-frequency
route from one still waiting on data (pipeline.reports.headway_quality):
whether any timetable in force over a range classes a route high-frequency.
A route the timetable gives no gap is kept as not high-frequency, so a NULL
class marks only a row kept at a version before classes were. A day's own
figures come from the archive instead (pipeline.scheduled_headways). A
timetable can be read from Postgres only while it is loaded, so its headways are
taken wherever the archive is filled and never deleted. load_static records
every agency's outgoing timetable, its last chance before the wipe, whatever the
agency ingests today; analyze's backstop only an agency whose daily headways it
builds. A timetable kept at a version before the sums were kept has its median
only.
"""

import logging
from collections.abc import Iterable

from pipeline.headways import ScheduledHeadways, with_frequency_class
from pipeline.static_content import static_parts

logger = logging.getLogger(__name__)

TABLE = "route_headway_by_content"


def logic_version() -> int:
    """The version a timetable's headways and class are kept at: agg_route_headway's."""
    # agg_registry imports ch_aggregates, which imports static_archive: imported
    # here, at call time, so the archive modules stay importable on their own.
    from pipeline import agg_registry

    return agg_registry.TABLES["agg_route_headway"].version


def current_contents(conn, agency_id: int) -> set[str]:
    """The agency's contents whose headways are kept at the current version, which record_route_headways
    records no more."""
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT DISTINCT content_hash FROM {TABLE} WHERE agency_id = %s AND logic_version = %s",
            (agency_id, logic_version()),
        )
        return {row[0] for row in cur.fetchall()}


def record_route_headways(conn, agency_id: int, key: str, parts: list[str]) -> int:
    """Record the loaded timetable's headways under *key* unless they are kept at
    the current version; the rows inserted. Nothing is recorded when the
    timetable changed since *parts* were read (a concurrent load_static)."""
    from pipeline import agg_sql

    version = logic_version()
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT 1 FROM {TABLE} WHERE agency_id = %s AND content_hash = %s AND logic_version = %s LIMIT 1",
            (agency_id, key, version),
        )
        if cur.fetchone():
            return 0
        cur.execute(agg_sql.route_headway_sql(all_routes=True), {"agency_id": agency_id})
        headways = cur.fetchall()
    if not headways:
        return 0
    # A load replaces the timetable in one commit, so parts read again after
    # the headways still matching means the headways are *key*'s.
    if static_parts(agency_id, conn, True) != parts:
        logger.warning(f"  route headways: agency {agency_id}'s timetable changed before its headways were kept")
        return 0
    with conn.cursor() as cur:
        cur.executemany(
            f"INSERT INTO {TABLE} (agency_id, content_hash, route_code, logic_version, scheduled_headway_median_sec, "
            "scheduled_headway_sum_sec, scheduled_headway_sumsq_sec2, is_high_frequency) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            # In route order, so two recorders of the same content lock its rows alike.
            [
                (agency_id, key, route, version, *kept)
                for route, *kept in sorted(with_frequency_class(headways), key=lambda row: row[0])
            ],
        )
    logger.info(f"  route headways: agency {agency_id} content {key}: {len(headways)} route(s) kept")
    return len(headways)


def route_headways(conn, agency_id: int, contents: Iterable[str]) -> dict[tuple[str, str], ScheduledHeadways]:
    """Each of *contents*' kept headways, keyed (content, route), at that content's
    highest version: a route the newest version no longer has is absent, not
    served at an older version's figures."""
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT r.content_hash, r.route_code, r.scheduled_headway_median_sec, r.scheduled_headway_sum_sec, "
            f"r.scheduled_headway_sumsq_sec2 FROM {TABLE} r "
            f"JOIN (SELECT content_hash, max(logic_version) AS logic_version FROM {TABLE} "
            "WHERE agency_id = %s AND content_hash = ANY(%s) GROUP BY content_hash) latest "
            "USING (content_hash, logic_version) WHERE r.agency_id = %s",
            (agency_id, sorted(set(contents)), agency_id),
        )
        return {(content, route): ScheduledHeadways(*figures) for content, route, *figures in cur.fetchall()}

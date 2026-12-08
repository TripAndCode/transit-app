"""The SQL analyze runs for the builders written inline in `_analyze_locked`.

Every function returns exactly the statement analyze executes, with module
constants interpolated and only the run-varying date filter passed in, so the
text can be rendered and compared without a database.

ClickHouse statements keep their `{name:Type}` parameters for the server; they
are concatenated rather than f-strings so those braces never need escaping.

A change to what any of these statements produces is a builder change: bump
the table's version in `pipeline/agg_registry.py` in the same commit.
"""

from datetime import datetime, timezone

from api.range import time_band_case_sql
from pipeline.clickhouse import LIVE_SOURCED, STOP_SKIPPED, TRIP_CANCELED, TRIP_LEVEL_STOP_SEQUENCE
from pipeline.db import (
    departure_ch,
    hms_to_sec_sql,
    latest_trip_report_ch,
    stop_event_filter_ch,
    trip_report_filter_ch,
)
from pipeline.dwell_run import DWELL_HI, DWELL_LO, DWELL_WIDTH, RUN_HI, RUN_LO, RUN_WIDTH
from pipeline.headways import dominant_service_ctes
from pipeline.histogram import bucket_case_sql, hist_array_sql
from pipeline.service_day import service_date_ch, service_day_offset_ch, service_day_seconds_sql
from pipeline.static_archive import FILED_DATE_SQL, Stamp, filed_date_sql, observation_rows

_SERVICE_DATE = service_date_ch()


def feed_health_ch_sql(date_where: str) -> str:
    """Per service date: rows carrying a dep_delay, how many of those exceed the
    plausibility clamp, every row of the date, which is the ledger the next
    run's rebuild decision reads, and those rows split by the source they were
    ingested from: the collector's archive, or the live path."""
    return (
        """
            SELECT """
        + _SERVICE_DATE
        + """ AS date,
                   countIf(dep_delay IS NOT NULL) AS raw_samples,
                   countIf(abs(dep_delay) > {max_delay:Int32}) AS clamp_count,
                   count() AS total_rows,
                   countIf(NOT """
        + LIVE_SOURCED
        + """) AS archive_rows,
                   countIf("""
        + LIVE_SOURCED
        + """) AS live_rows
            FROM updates
            WHERE agency_id = {agency_id:UInt16}
            """
        + date_where
        + """
            GROUP BY date
            """
    )


#: Per service date of capture, agg_feed_health's ledger counts (raw_samples,
#: total_rows, live_rows; feed_health_ch_sql's own) as `updates` holds them
#: now, over the rows captured from ``after`` up to ``before``. analyze's
#: rebuild decision and the `updates` prune compare them with the stored
#: ledger. A range on the stored instant, so the sort key prunes the scan;
#: EARLIEST_CAPTURE and LATEST_CAPTURE leave an end open.
LEDGER_COUNTS_CH_SQL = (
    f"SELECT {_SERVICE_DATE} AS date, countIf(dep_delay IS NOT NULL) AS raw_samples, count() AS total_rows, "
    f"countIf({LIVE_SOURCED}) AS live_rows "
    "FROM updates WHERE agency_id = {agency_id:UInt16} "
    "AND captured_at >= {after:DateTime64} AND captured_at < {before:DateTime64} GROUP BY date"
)
EARLIEST_CAPTURE = datetime(1970, 1, 1, tzinfo=timezone.utc)
LATEST_CAPTURE = datetime(2200, 1, 1, tzinfo=timezone.utc)


# ClickHouse's argMax(arg, val) silently SKIPS a row whose `arg`
# is NULL when picking the max -- it does not return NULL just
# because the true latest (captured_at, file_name) row happens to
# have a NULL field. A raw `argMax(schedule_relationship_stop,
# ...)` would therefore still return a stale SKIPPED=1 from an
# earlier poll even after a later poll corrects that stop back to
# normal (NULL) -- the later NULL row is invisible to argMax, not
# merely filtered by an explicit `IS NOT NULL` (removing such a
# filter alone does not fix this; the column itself must never be
# NULL going into argMax). `coalesce(..., -1)` maps NULL to a
# sentinel outside the real value range (GTFS-RT's
# ScheduleRelationship enums are non-negative) so argMax always sees a real value
# for every row and genuinely reflects the latest observation,
# including a correction back to "not skipped/canceled". Applied
# to both subqueries for the same reason, even though today's
# confirmed-populating feeds always send schedule_relationship_
# trip on every observation (never NULL) -- this is defensive
# symmetry, not dead code, since nothing prevents a future feed
# from sending it more sparingly. Date-scoped like every
# incremental table: both subqueries carry date_where, so a changed
# day is recomputed from all of that day's rows and no other day is
# touched. A day with zero non-executed trips has no trip passing
# the outer WHERE, so it emits no row here at all -- the read
# path sums with a zero default rather than assuming row-per-day
# density.
#
# SKIPPED means the vehicle passes the stop without stopping, so a run
# that skipped some stops ran; a feed that reports every stop of a trip
# SKIPPED is reporting the trip not run. A cancellation that listed no
# stop is a CANCELED row per stop of its timetable still to come, or, when
# none is or the timetable lacks the trip, one trip-level row, which counts
# in the trip's status and is no stop.
#
# Both subqueries pick from the rows the departure dedup reads
# (pipeline.db.stop_event_report_ch): a plausible departure, or a row
# withdrawing one. A report carrying neither a delay nor a CANCELED or
# SKIPPED status says nothing about whether the trip ran: a later one
# leaves the withdrawal before it standing here exactly as it leaves that
# stop without a departure there, and a stop the feed reported only so
# counts neither way, so the trip's other stops decide.
#
# The route is picked once per trip-day, from the outer subquery's group:
# the route its latest report naming one names, '' where none does. That
# subquery groups every row the stop-level one reads, so every trip not run
# is one of its trip-days and lands under exactly one route, and an agency's
# day is the sum of its routes. The pick is aliased `route`, not
# `route_code`, because ClickHouse substitutes a SELECT alias for a
# same-named column elsewhere in the query.
def service_delivered_ch_sql(date_where: str) -> str:
    """Per service date and route, the trips the feed reported as not run: a
    trip whose latest status is CANCELED, or every stop of which it reports
    with a plausible delay or a CANCELED or SKIPPED status has SKIPPED as its
    latest such status. A stop reported only without either counts neither
    way. A cancellation listing no stop that arrives after the trip has run,
    past its last scheduled departure plus the clamp and listing margin, is
    passed over (`pipeline.db.latest_trip_report_ch`)."""
    return (
        """
                SELECT svc_date, route, count() FROM (
                    SELECT """
        + FILED_DATE_SQL
        + """ AS svc_date, trip_id,
                           """
        + latest_trip_report_ch("coalesce(u.schedule_relationship_trip, -1)", "svc_date")
        + """ AS trip_rel,
                           ifNull("""
        + latest_trip_report_ch("u.route_code", "svc_date", "u.route_code IS NOT NULL")
        + """, '') AS route
                    FROM updates AS u WHERE """
        + trip_report_filter_ch()
        + date_where
        + """
                    GROUP BY svc_date, trip_id
                ) WHERE trip_rel = """
        + str(TRIP_CANCELED)
        + """ OR (svc_date, trip_id) IN (
                    SELECT svc_date, trip_id FROM (
                        SELECT """
        + FILED_DATE_SQL
        + """ AS svc_date, trip_id,
                               argMax(coalesce(schedule_relationship_stop, -1), (captured_at, file_name)) AS stop_rel
                        FROM updates AS u WHERE """
        + stop_event_filter_ch(f"u.stop_sequence != {TRIP_LEVEL_STOP_SEQUENCE}")
        + date_where
        + """
                        GROUP BY svc_date, trip_id, stop_sequence
                    ) GROUP BY svc_date, trip_id HAVING countIf(stop_rel != """
        + str(STOP_SKIPPED)
        + """) = 0
                )
                GROUP BY svc_date, route
                """
    )


# `argMax(version, cnt)` picks the version filed on the MOST rows that
# day (mode), not the version of the latest single observation. Read
# under Stamp.IN_FORCE every row of a date with a version in force is
# filed under it; a date with none falls back to the versions its rows
# were ingested against, where the mode attributes a reload mid-day to
# the version that served most of the day.
def schedule_revision_ch_sql(date_where: str, stamp: Stamp = Stamp.IN_FORCE) -> str:
    """Per service date, the timetable version filed on the most rows."""
    return (
        """
            SELECT svc_date, argMax(version, cnt) AS static_version_id
            FROM (
                SELECT """
        + filed_date_sql(stamp)
        + """ AS svc_date,
                       static_version_id AS version,
                       count() AS cnt
                """
        + observation_rows("u.agency_id = {agency_id:UInt16}" + date_where, stamp)
        + """
                GROUP BY svc_date, version
            )
            GROUP BY svc_date
            HAVING static_version_id IS NOT NULL
            """
    )


# One row per (route_code, stop_id, service day) with an ARRAY of
# that group's actual event times (seconds into the service day:
# the schedule plus dep_delay). The pre-aggregation GROUP BY
# underneath it scans every `updates` row of the dates being rebuilt
# (the agency's whole history on a full rebuild).
#
# The per-event dedup is build_dedup_ch_sql's, over the rows
# pipeline.db.stop_event_filter_ch admits: implausible and NULL delays, and
# untimely readings, are dropped BEFORE the latest-observation-wins argMax, so a
# frozen-feed spike in an event's latest poll leaves its last
# plausible estimate rather than removing the event and merging its
# two neighbouring gaps, while an event whose latest poll reports its
# trip CANCELED or its stop SKIPPED is no departure and leaves no
# event (pipeline.db.latest_departure_ch). stop_sequence stays in the per-event key
# (as in build_dedup_ch_sql and agg_service_delivered_daily's own
# stop-level subquery) so a route that revisits the same physical
# stop_id within one trip keeps both visits as distinct events; only
# the outer SELECT pools across stop_sequence and trips.
#
# scheduled_sec, not scheduled_time, is the departure: static_join
# writes both, but leaves scheduled_time NULL for an extended-hour
# GTFS departure (24:30:00 is 88200 here), which the scheduled side
# counts through hms_to_sec_sql. It comes from the same latest poll
# as dep_delay: a static reload can move an event's schedule between
# polls, and nothing in this key separates the two. Ingest stores
# the clock as the feed wrote it, so the outer SELECT places it on
# the service day (service_day_offset_ch) before adding the delay:
# a plain "00:10:00" (600) then follows 23:50 as GTFS's
# "24:10:00" (87000) does, instead of sorting before the morning.
# The filters are on `u.` columns
# because an unqualified name matching a SELECT alias in WHERE is
# replaced by that alias's aggregate (see build_dedup_ch_sql).
def route_headway_daily_ch_sql(date_where: str, stamp: Stamp = Stamp.REFIT) -> str:
    """Per (route, stop, service date), the array of actual event times, and the
    version names its events are filed under ('' for none, as *stamp* files
    them) with how many events carry each (a sumMap tally, so the result grows
    with the names, not the events). Each event's delay, schedule and name come
    from its latest poll."""
    return (
        """
                WITH per_event AS (
                    SELECT route_code, stop_id, """
        + filed_date_sql(stamp)
        + """ AS svc_date, trip_id,
                           stop_sequence,
                           argMax(
                               tuple("""
        + departure_ch()
        + """, u.scheduled_sec, ifNull(u.static_version_id, '')),
                               (u.captured_at, u.file_name)
                           ) AS latest
                    """
        + observation_rows(
            stop_event_filter_ch("u.stop_id IS NOT NULL" + date_where),
            stamp,
            filed_where="u.route_code IS NOT NULL AND u.scheduled_sec IS NOT NULL",
        )
        + """
                    GROUP BY route_code, stop_id, svc_date, trip_id, stop_sequence
                    HAVING tupleElement(latest, 1) IS NOT NULL
                )
                SELECT route_code, stop_id, svc_date,
                       groupArray(toInt64("""
        + service_day_offset_ch("tupleElement(latest, 2)")
        + """) + toInt64(tupleElement(latest, 1))) AS times,
                       sumMap([tupleElement(latest, 3)], [toUInt64(1)]) AS stems
                FROM per_event
                GROUP BY route_code, stop_id, svc_date
                """
    )


# route_code (RT's `updates.route_code`) is matched to the static
# schedule's route_id via the SAME digit-suffix regex used
# everywhere else this codebase bridges the two id spaces
# (api/routers/static.py, pipeline/reports/overview.py's
# `_route_short_names`) -- route_id itself IS the route_code for
# a feed whose route_id carries no trailing "(NNNN)"
# (regexp_replace no-ops on a non-matching input).
#
# A route can run under more than one GTFS service_id (weekday
# vs. weekend calendars, etc.) with genuinely different
# headways; mixing both into one sorted sequence of departure
# times would interleave two independent schedules and produce a
# spuriously DENSER (smaller-gap) blend than either calendar
# alone. With no date to run the calendar on, for each route this
# picks the single service_id with the most distinct trips (its
# dominant, most-typical calendar) and derives the median from that
# calendar's departures only. A dated row (agg_route_headway_daily)
# is judged instead by every service its date runs
# (pipeline.scheduled_headways).
#
# A trip's last stop is left out: no one boards there, and the
# actual side, reading departures, sees none at a terminus. It is
# found by stop_sequence, not stop_id, so a loop's terminus is still
# a stop its other visits depart from.
#
# Headway gaps are pooled across every stop_id the route calls
# at (not just one "representative" stop) before taking the
# median -- avoids having to justify picking one stop as
# representative, and a consistently-spaced route has a similar
# gap distribution at every stop it serves. A zero-second gap
# (two trips scheduled for the exact same departure_time at the
# same stop -- typically a multi-berth stop or a data artifact,
# not real zero-headway service) is excluded rather than let it
# drag the median down.
#
# The median is PERCENTILE_CONT(0.5): for an even count of gaps, the
# mean of the two middle ones, as statistics.median takes the actual
# side's (pipeline.headways), so a route's scheduled and actual
# headways are medians of one definition. PERCENTILE_DISC would take
# the lower middle, so a timetable whose gaps split evenly between
# long and short would read as its short gap.
#
# departure_time is raw GTFS text ("H:MM:SS" or similar) --
# unlike `updates.scheduled_time` (normalized at ingest time by
# pipeline.strategies._time.normalize_departure_time and capped
# to same-day hours), static_stop_times stores it completely
# unvalidated, so it is parsed with the shared hms_to_sec_sql
# (deliberately NOT capped at 24h -- GTFS's
# post-midnight-continuation hours like "25:30:00" are valid
# schedule data and must not raise or misparse; a malformed shape
# parses to NULL and is excluded, exactly as in every other reader
# of static times). The parsed value is then placed on the service
# day (service_day_seconds_sql): a feed that writes an
# after-midnight departure as a plain clock ("00:10:00") would
# otherwise sort it before the morning's first departure, where
# GTFS's "24:10:00" sorts after 23:50.
def route_headway_sql(all_routes: bool = False) -> str:
    """Per route, the scheduled headway median and sample count of the loaded
    timetable's trips of the route's dominant service, at every stop but each
    trip's last, then each stop's distinct departures: what
    headways.with_frequency_class turns into the route's high-frequency class,
    so the test's thresholds stay in Python.

    *all_routes* selects instead every route of a dominant service with its
    median, sum and sum of squares, NULL where the timetable gives none, and
    its stops' departures: what pipeline.static_headways keeps per timetable.
    """
    if all_routes:
        selected = """
                SELECT ds.route_code, m.scheduled_headway_median_sec,
                       m.scheduled_headway_sum_sec, m.scheduled_headway_sumsq_sec2, d.stop_departures
                FROM dominant_service ds
                LEFT JOIN medians m USING (route_code)
                LEFT JOIN route_departures d USING (route_code)
            """
    else:
        selected = """
                SELECT %(agency_id)s AS agency_id, route_code,
                       m.scheduled_headway_median_sec, m.scheduled_samples, d.stop_departures
                FROM medians m JOIN route_departures d USING (route_code)
            """
    return f"""
                WITH {dominant_service_ctes("%(agency_id)s")},
                scheduled_departures AS (
                    SELECT route_code, stop_id, dep_sec
                    FROM (
                        SELECT twr.route_code, sst.stop_id, sst.stop_sequence,
                            MAX(sst.stop_sequence) OVER (PARTITION BY sst.trip_id) AS last_sequence,
                            {service_day_seconds_sql(hms_to_sec_sql("sst.departure_time"))} AS dep_sec
                        FROM trips_with_route twr
                        JOIN dominant_service ds
                          ON ds.route_code = twr.route_code AND ds.service_id = twr.service_id
                        JOIN static_stop_times sst
                          ON sst.agency_id = %(agency_id)s AND sst.trip_id = twr.trip_id
                    ) visits
                    WHERE stop_sequence < last_sequence
                ),
                gaps AS (
                    SELECT route_code,
                           dep_sec - LAG(dep_sec) OVER (PARTITION BY route_code, stop_id ORDER BY dep_sec)
                               AS headway_sec
                    FROM scheduled_departures
                    WHERE dep_sec IS NOT NULL
                ),
                medians AS (
                    SELECT route_code,
                           PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY headway_sec) AS scheduled_headway_median_sec,
                           COUNT(*) AS scheduled_samples,
                           -- The distribution's sum and sum of squares: the
                           -- scheduled mean wait is their E[H^2] / (2*E[H])
                           -- (pipeline.headways.mean_wait_from_sums).
                           SUM(headway_sec::float8) AS scheduled_headway_sum_sec,
                           SUM(headway_sec::float8 * headway_sec::float8) AS scheduled_headway_sumsq_sec2
                    FROM gaps
                    WHERE headway_sec IS NOT NULL AND headway_sec > 0
                    GROUP BY route_code
                ),
                -- Each stop's departures, two trips leaving at the same second
                -- one departure; a route's stops as one JSON array of arrays,
                -- as Postgres keeps no array of arrays of unequal length.
                stop_departures AS (
                    SELECT route_code, stop_id, array_agg(DISTINCT dep_sec ORDER BY dep_sec) AS departures
                    FROM scheduled_departures
                    WHERE dep_sec IS NOT NULL
                    GROUP BY route_code, stop_id
                ),
                route_departures AS (
                    SELECT route_code, jsonb_agg(departures ORDER BY stop_id) AS stop_departures
                    FROM stop_departures
                    GROUP BY route_code
                ){selected}"""


# Decomposes arr_delay + dep_delay into per-stop-visit dwell time (this
# visit's departure minus its own arrival) and running time (this
# visit's arrival minus the PREVIOUS visit's departure) -- see
# pipeline/dwell_run.py's docstring for the decomposition. Reads
# the stop visits _analyze_locked materialises once into _analyze_visits
# before this runs: one row per trip, service day and stop, pairing the arrival and the
# departure the feed reports in separate polls, with the scheduled times of
# the archived timetable the visit's version name maps to (the loaded one
# when it maps to none). A visit reported only as an arrival (every trip's
# terminus) has a NULL dep_delay; one reported only as a departure, a NULL
# arr_delay.
def dwell_run_sql(*, scoped: bool) -> str:
    """Per (date, route, service), dwell and running-time sample counts, sums and histograms."""
    dwell_bucket_expr = bucket_case_sql("dwell_sec", lo=DWELL_LO, hi=DWELL_HI, width=DWELL_WIDTH)
    run_bucket_expr = bucket_case_sql("running_sec", lo=RUN_LO, hi=RUN_HI, width=RUN_WIDTH)
    dwell_hist_expr = hist_array_sql("bd", lo=DWELL_LO, hi=DWELL_HI, width=DWELL_WIDTH)
    run_hist_expr = hist_array_sql("br", lo=RUN_LO, hi=RUN_HI, width=RUN_WIDTH)
    # On the service day's axis, so a run from 23:58 to a stop the
    # timetable writes as "00:03:00" is five minutes forward, as it is
    # to GTFS's "24:03:00".
    sched_arr_expr = service_day_seconds_sql(hms_to_sec_sql("d.sched_arrival_time"))
    sched_dep_expr = service_day_seconds_sql(hms_to_sec_sql("d.sched_departure_time"))
    return f"""
                WITH visits AS (
                    SELECT
                        d.route_code, COALESCE(d.service_type, '') AS service_type,
                        d.trip_id, d.date, d.stop_sequence, d.dep_delay, d.arr_delay, d.dep_observed,
                        {sched_arr_expr} AS sched_arr_sec,
                        {sched_dep_expr} AS sched_dep_sec
                    {_visits_in_scope(scoped)}
                ),
                actuals AS (
                    -- A stop with no archived stop time (the visits scan's
                    -- archive join found none) or lacking arrival_time/departure_time within one
                    -- yields NULL sched_dep_sec/sched_arr_sec here -- every
                    -- such visit is still KEPT (not filtered out) so the
                    -- LAG() window below sees every stop_sequence in order;
                    -- dropping the row would let LAG() silently skip past it
                    -- and pair the FOLLOWING stop with the wrong previous
                    -- departure. Each actual time needs its own delay and its
                    -- own scheduled time, so an arrival-only visit (no
                    -- dep_delay) runs into this stop but leaves the next
                    -- stop's running time unknown -- the split
                    -- pipeline.dwell_run's module docstring describes.
                    SELECT route_code, service_type, trip_id, date, stop_sequence, dep_observed,
                        CASE WHEN dep_delay IS NOT NULL AND sched_dep_sec IS NOT NULL
                             THEN sched_dep_sec + dep_delay END AS actual_dep_sec,
                        CASE WHEN arr_delay IS NOT NULL AND sched_arr_sec IS NOT NULL
                             THEN sched_arr_sec + arr_delay END AS actual_arr_sec
                    FROM visits
                ),
                with_prev AS (
                    SELECT *,
                        LAG(actual_dep_sec) OVER (
                            PARTITION BY trip_id, date ORDER BY stop_sequence
                        ) AS prev_actual_dep_sec
                    FROM actuals
                ),
                computed AS (
                    SELECT
                        route_code, service_type, date,
                        -- Dwell takes only a departure the feed reported
                        -- after the arrival (dep_observed): one still
                        -- standing from before it is a prediction, not a
                        -- departure anyone saw. Running time takes the
                        -- previous departure either way.
                        CASE WHEN actual_arr_sec IS NOT NULL AND dep_observed
                             THEN actual_dep_sec - actual_arr_sec END AS dwell_sec,
                        CASE WHEN actual_arr_sec IS NOT NULL AND prev_actual_dep_sec IS NOT NULL
                             THEN actual_arr_sec - prev_actual_dep_sec END AS running_sec
                    FROM with_prev
                    -- Filtered here, after LAG(), not in `visits`: a no-route
                    -- visit still anchors the next stop's running time, but
                    -- cannot enter the NOT NULL route_code key.
                    WHERE route_code IS NOT NULL
                ),
                bucketed AS (
                    SELECT route_code, service_type, date, dwell_sec, running_sec,
                        {dwell_bucket_expr} AS bd,
                        {run_bucket_expr} AS br
                    FROM computed
                )
                SELECT
                    %(agency_id)s AS agency_id,
                    date, route_code, service_type,
                    COUNT(*) FILTER (WHERE dwell_sec IS NOT NULL) AS dwell_samples,
                    COALESCE(SUM(dwell_sec) FILTER (WHERE dwell_sec IS NOT NULL), 0) AS dwell_sum_sec,
                    {dwell_hist_expr} AS hist_dwell,
                    COUNT(*) FILTER (WHERE running_sec IS NOT NULL) AS run_samples,
                    COALESCE(SUM(running_sec) FILTER (WHERE running_sec IS NOT NULL), 0) AS run_sum_sec,
                    {run_hist_expr} AS hist_run
                FROM bucketed
                GROUP BY date, route_code, service_type
                ORDER BY date, route_code
            """


# A terminus arrival this far or more ahead of its scheduled time is early.
SEGMENT_EARLY_ARRIVAL_SEC = 60
# A stop reached on time or early whose dwell exceeds its scheduled dwell by
# more than this counts as a hold to keep to the timetable (時間調整).
SEGMENT_HOLD_ALLOWANCE_SEC = 60


def _visits_in_scope(scoped: bool) -> str:
    """The `_analyze_visits` rows a builder reads: those of the dates it
    rebuilds when *scoped* (``%(rebuild_dates)s``), else every one. A trip-day's
    visits share their date, so the filter never splits a trip."""
    return "FROM _analyze_visits d" + (" WHERE d.date = ANY(%(rebuild_dates)s)" if scoped else "")


def _forward_sec(later: str, earlier: str) -> str:
    """Seconds from timetable clock *earlier* forward to *later*, whichever
    way either writes a time past midnight or the service-day cutover: a
    segment runs forward, for less than a day."""
    return f"mod(mod(({later}) - ({earlier}), 86400) + 86400, 86400)"


# Definitions: docs/methodology.md, "Running time per timetable segment". A
# run counts only when the visit LAG() finds is the segment's own first stop
# (sched_prev_stop_sequence): a stop the feed did not report would otherwise
# file a two-segment time under the second segment.
def segment_runtime_sql(*, scoped: bool) -> str:
    """Per (date, route, from stop, to stop, time band): running-time samples,
    the scheduled running time of the same trip-days, holds at the from stop
    and early arrivals at a terminus."""
    arr = hms_to_sec_sql("d.sched_arrival_time")
    dep = hms_to_sec_sql("d.sched_departure_time")
    prev_dep = hms_to_sec_sql("d.sched_prev_departure_time")
    band = time_band_case_sql("(TIME '00:00' + make_interval(secs => mod(sched_prev_dep_sec, 86400)))")
    return f"""
                WITH visits AS (
                    SELECT
                        d.route_code, d.trip_id, d.date, d.stop_sequence, d.dep_delay, d.arr_delay, d.dep_observed,
                        d.sched_stop_id, d.sched_prev_stop_sequence, d.sched_prev_stop_id, d.sched_is_last,
                        {arr} AS sched_arr_sec,
                        {dep} AS sched_dep_sec,
                        {prev_dep} AS sched_prev_dep_sec
                    {_visits_in_scope(scoped)}
                ),
                with_prev AS (
                    -- Over every visit of the trip-day, a no-route one too, so
                    -- LAG() reaches the visit the feed reported just before.
                    SELECT *,
                        LAG(stop_sequence) OVER w AS prev_stop_sequence,
                        LAG(dep_delay) OVER w AS prev_dep_delay,
                        LAG(arr_delay) OVER w AS prev_arr_delay,
                        LAG(dep_observed) OVER w AS prev_dep_observed,
                        LAG(sched_arr_sec) OVER w AS prev_sched_arr_sec,
                        LAG(sched_dep_sec) OVER w AS prev_sched_dep_sec
                    FROM visits
                    WINDOW w AS (PARTITION BY trip_id, date ORDER BY stop_sequence)
                ),
                segments AS (
                    SELECT
                        route_code, date, sched_prev_stop_id AS from_stop_id, sched_stop_id AS to_stop_id,
                        stop_sequence, sched_prev_dep_sec,
                        CASE WHEN prev_stop_sequence = sched_prev_stop_sequence
                             THEN {_forward_sec("sched_arr_sec", "prev_sched_dep_sec")} + arr_delay - prev_dep_delay
                        END AS running_sec,
                        {_forward_sec("sched_arr_sec", "sched_prev_dep_sec")} AS scheduled_run_sec,
                        -- The dwell beyond the scheduled one, at the first stop.
                        CASE WHEN prev_stop_sequence = sched_prev_stop_sequence AND prev_dep_observed
                                  AND prev_arr_delay <= 0
                                  AND prev_sched_arr_sec IS NOT NULL AND prev_sched_dep_sec IS NOT NULL
                             THEN prev_dep_delay - prev_arr_delay END AS excess_dwell_sec,
                        CASE WHEN sched_is_last THEN arr_delay END AS terminal_arr_delay
                    FROM with_prev
                    WHERE route_code IS NOT NULL
                      AND sched_prev_stop_id IS NOT NULL AND sched_stop_id IS NOT NULL
                ),
                banded AS (
                    SELECT *, {band} AS time_band
                    FROM segments
                )
                SELECT
                    %(agency_id)s AS agency_id,
                    date, route_code, from_stop_id, to_stop_id, time_band,
                    MIN(stop_sequence) AS to_stop_sequence,
                    COALESCE(
                        array_agg(running_sec ORDER BY running_sec) FILTER (WHERE running_sec IS NOT NULL),
                        '{{}}'::int[]
                    ) AS run_sec,
                    COUNT(scheduled_run_sec) FILTER (WHERE running_sec IS NOT NULL) AS scheduled_samples,
                    COALESCE(SUM(scheduled_run_sec) FILTER (WHERE running_sec IS NOT NULL), 0)
                        AS scheduled_sum_sec,
                    COUNT(excess_dwell_sec) AS hold_eligible,
                    COUNT(*) FILTER (WHERE excess_dwell_sec > {SEGMENT_HOLD_ALLOWANCE_SEC}) AS holds,
                    COUNT(terminal_arr_delay) AS terminal_arrivals,
                    COUNT(*) FILTER (WHERE terminal_arr_delay <= -{SEGMENT_EARLY_ARRIVAL_SEC}) AS terminal_early
                FROM banded
                GROUP BY date, route_code, from_stop_id, to_stop_id, time_band
                ORDER BY date, route_code, from_stop_id, to_stop_id, time_band
            """


STATIC_VERSION_SUMMARY_SQL = """
                    WITH shape_m AS MATERIALIZED (
                        SELECT shape_id, ST_Length(geom::geography) AS m
                        FROM static_shapes
                        WHERE agency_id = %(agency_id)s AND geom IS NOT NULL
                    )
                    SELECT
                        MAX(t.static_version_id) AS static_version_id,
                        COUNT(*) AS trip_count,
                        COUNT(s.m) AS trips_with_shape,
                        SUM(s.m) / 1000.0 AS vehicle_km
                    FROM static_trips t
                    LEFT JOIN shape_m s ON s.shape_id = t.shape_id
                    WHERE t.agency_id = %(agency_id)s
                    """

STATIC_VERSION_SUMMARY_UPSERT_SQL = (
    "INSERT INTO agg_static_version_summary "
    "(agency_id, static_version_id, trip_count, vehicle_km, computed_at) "
    "VALUES (%s, %s, %s, %s, now()) "
    "ON CONFLICT (agency_id, static_version_id) DO UPDATE SET "
    "trip_count = EXCLUDED.trip_count, vehicle_km = EXCLUDED.vehicle_km, "
    "computed_at = EXCLUDED.computed_at"
)


# ClickHouse sorts each stop's routes by bytes. The Postgres copy keeps the
# order string_agg(... ORDER BY route_code) gave: the database collation's.
# A list with no comma has nothing to order, and string_to_array splits ''
# into no element at all, which would write NULL. Splitting on commas is
# sound because a route code holds none: the API's `routes` filter splits on them too.
STOP_ROUTES_ORDER_SQL = (
    "UPDATE agg_stop_routes SET route_codes = "
    "(SELECT string_agg(r, ',' ORDER BY r) FROM unnest(string_to_array(route_codes, ',')) AS r) "
    "WHERE agency_id = %s AND strpos(route_codes, ',') > 0"
)

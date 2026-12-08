"""agg_route_stop_daily counts each route's departures at a stop on time, more
than five minutes late and early on the edges agg_stop_hour_daily uses, so a
read takes the default on-time window exactly through
pipeline.histogram.on_time_from_columns. The counts cover the same departures
as the row's delay sum: a departure with no scheduled time counts, under the
'none' band, and one no route resolves does not.
"""

from datetime import date, datetime

from pipeline.analyze import analyze
from pipeline.clickhouse import insert_updates
from pipeline.histogram import on_time_from_columns
from pipeline.reports.rankings import DEFAULT_EARLY_TOLERANCE_SEC, DEFAULT_LATE_TOLERANCE_SEC
from tests.pipeline.ch_agg_helpers import seed_schedule, update_row

DAY = date(2026, 9, 14)  # a Monday
_CAPTURED = datetime(2026, 9, 14, 8, 15)
_EDGE_DELAYS = (-61, -60, 60, 61, 300, 301)


def test_counts_read_the_default_window_on_the_delay_sums_departures(pg_conn, agency_id, ch_client):
    rows = [update_row(_CAPTURED, f"edge{i}", delay) for i, delay in enumerate(_EDGE_DELAYS)]
    rows.append(update_row(_CAPTURED, "untimed", 400, scheduled_time=None))
    rows.append(update_row(_CAPTURED, "unrouted", 30, route_code=None))
    seed_schedule(pg_conn, agency_id, [row[2] for row in rows])
    insert_updates(ch_client, agency_id, rows)
    analyze(agency_id, pg_conn, ch_client)
    pg_conn.commit()

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT route_code, stop_id, date, time_band, samples, delay_sum, on_time_count, late5_count, "
            "early_count FROM agg_route_stop_daily WHERE agency_id = %s",
            (agency_id,),
        )
        stored = {(route, stop, d, band): tuple(counts) for route, stop, d, band, *counts in cur.fetchall()}

    assert stored == {
        # At most a minute late, early ones included: -61, -60 and 60. Over
        # five minutes late: 301. Over the early edge: -61.
        ("R1", "S1", DAY, "morning"): (6, sum(_EDGE_DELAYS), 3, 1, 1),
        ("R1", "S1", DAY, "none"): (1, 400, 0, 1, 0),
    }
    samples, _, on_time_count, late5_count, early_count = stored["R1", "S1", DAY, "morning"]
    on_time = on_time_from_columns(
        DEFAULT_EARLY_TOLERANCE_SEC,
        DEFAULT_LATE_TOLERANCE_SEC,
        samples=samples,
        on_time_count=on_time_count,
        late5_count=late5_count,
        early_count=early_count,
    )
    assert on_time == sum(
        1 for delay in _EDGE_DELAYS if -DEFAULT_EARLY_TOLERANCE_SEC <= delay <= DEFAULT_LATE_TOLERANCE_SEC
    )

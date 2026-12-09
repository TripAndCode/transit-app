"""trip_departures keeps agg_stop_departures_daily's departures one row each,
with the trip and the call each belongs to: the latest poll of each stop event,
filed on its service day with its scheduled time on that day's clock. A
departure with no scheduled time, no delay or no stop in the timetable is left
out, as agg_stop_departures_daily leaves it out.
"""

from collections import Counter
from datetime import date, datetime

from pipeline.analyze import analyze
from pipeline.clickhouse import insert_updates
from tests.pipeline.ch_agg_helpers import update_row

DAY = date(2026, 9, 14)  # a Monday
# (trip, stop_sequence, stop) the timetable lists.
_CALLS = [
    ("along", 1, "S1"),
    ("along", 2, "S2"),
    ("face", 1, "S1"),
    ("unscheduled", 1, "S1"),
    ("silent", 1, "S1"),
]


def _seed_timetable(pg_conn, agency_id: int) -> None:
    with pg_conn.cursor() as cur:
        for stop in ("S1", "S2"):
            cur.execute(
                "INSERT INTO static_stops (agency_id, stop_id, stop_name) VALUES (%s, %s, %s)",
                (agency_id, stop, stop),
            )
        for trip, sequence, stop in _CALLS:
            cur.execute(
                "INSERT INTO static_stop_times (agency_id, trip_id, stop_sequence, stop_id) VALUES (%s, %s, %s, %s)",
                (agency_id, trip, sequence, stop),
            )
    pg_conn.commit()


def test_each_departure_is_kept_with_its_trip_and_call(pg_conn, agency_id, ch_client):
    _seed_timetable(pg_conn, agency_id)
    insert_updates(
        ch_client,
        agency_id,
        [
            # Two polls of one stop event: the later one is the departure.
            update_row(datetime(2026, 9, 14, 7, 2), "along", 30, scheduled_time="07:00:00", stop_sequence=1),
            update_row(datetime(2026, 9, 14, 7, 6), "along", 90, scheduled_time="07:00:00", stop_sequence=1),
            update_row(datetime(2026, 9, 14, 7, 22), "along", 120, scheduled_time="07:20:00", stop_sequence=2),
            # A call the timetable does not list has no stop to file under.
            update_row(datetime(2026, 9, 14, 7, 32), "along", 60, scheduled_time="07:30:00", stop_sequence=3),
            # Written at face value after midnight: the night before's service day.
            update_row(datetime(2026, 9, 15, 0, 45), "face", -30, scheduled_time="00:40:00"),
            update_row(datetime(2026, 9, 14, 9, 0), "unscheduled", 45, scheduled_time=None),
            update_row(datetime(2026, 9, 14, 9, 5), "silent", None, scheduled_time="09:00:00"),
        ],
    )
    analyze(agency_id, pg_conn, ch_client)
    pg_conn.commit()

    rows = ch_client.query(
        "SELECT trip_id, stop_sequence, stop_id, date, scheduled_sec, dep_delay FROM trip_departures "
        "WHERE agency_id = {a:Int32} ORDER BY trip_id, date, stop_sequence",
        parameters={"a": agency_id},
    ).result_rows
    assert rows == [
        ("along", 1, "S1", DAY, 7 * 3600, 90),
        ("along", 2, "S2", DAY, 7 * 3600 + 20 * 60, 120),
        ("face", 1, "S1", DAY, 24 * 3600 + 40 * 60, -30),
    ]

    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT stop_id, date, scheduled_secs, dep_delays FROM agg_stop_departures_daily WHERE agency_id = %s",
            (agency_id,),
        )
        departures = Counter(
            (stop, d, sec, delay)
            for stop, d, secs, delays in cur.fetchall()
            for sec, delay in zip(secs, delays, strict=True)
        )
    assert Counter((stop, d, sec, delay) for _, _, stop, d, sec, delay in rows) == departures

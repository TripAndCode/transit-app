"""agg_route_stop_daily counts each row's departures on time, late and early.
A row the migration finds, or one analyze cannot rebuild, reads NULL for all
three: not counted, never zero departures."""

import os

import psycopg2

from db import migrate

_VERSION = "0126"
_NAME = "route_stop_on_time"
_COLUMNS = {
    ("agg_route_stop_daily", "on_time_count"),
    ("agg_route_stop_daily", "late5_count"),
    ("agg_route_stop_daily", "early_count"),
}


def _columns(conn) -> set[tuple[str, str]]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_name = 'agg_route_stop_daily'"
        )
        return set(cur.fetchall()) & _COLUMNS


def test_a_day_built_before_the_columns_existed_is_not_counted(pg_conn, agency_id):
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO agg_route_stop_daily (agency_id, route_code, stop_id, date, service_type, time_band, "
            "delay_sum, samples) VALUES (%s, 'R1', 'S1', '2026-10-01', '', 'morning', 60, 2) "
            "RETURNING on_time_count, late5_count, early_count",
            (agency_id,),
        )
        assert cur.fetchone() == (None, None, None)


def test_the_down_drops_only_derived_columns_so_it_is_not_marked_destructive():
    down = migrate._MIGRATIONS_DIR / f"{_VERSION}_{_NAME}.down.sql"
    assert not migrate.is_destructive_down(down.read_text())
    assert migrate.data_losing_tables(down.read_text()) == []


def test_under_a_retention_floor_the_up_is_flagged_as_losing_data():
    """analyze never rebuilds a date before the floor, so the days there keep
    NULL counts for good: the operator names the migration to apply it."""
    up = migrate._MIGRATIONS_DIR / f"{_VERSION}_{_NAME}.up.sql"
    assert set(migrate.data_losing_tables(up.read_text(), retention_floor=True)) == {"agg_route_stop_daily"}
    assert migrate.data_losing_tables(up.read_text()) == []


def test_rolling_back_drops_the_columns_and_migrating_up_restores_them(apply_schema):
    below = max(version for version in migrate._versions_on_disk() if version < _VERSION)
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        assert _columns(conn) == _COLUMNS
        # Every later migration's down runs first, and one of those may lose data.
        migrate.migrate_down(below, conn, force_destructive=True)
        assert _columns(conn) == set()

        migrate.migrate_up(conn)
        assert _columns(conn) == _COLUMNS
    finally:
        conn.rollback()
        conn.close()

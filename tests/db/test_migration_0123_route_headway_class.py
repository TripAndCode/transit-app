"""route_headway_by_content keeps each timetable's high-frequency class per
route. A replaced timetable's class cannot be computed again from Postgres, so
the down is destructive."""

import os

import psycopg2

from db import migrate

_VERSION = "0123"
_UP = migrate._MIGRATIONS_DIR / f"{_VERSION}_route_headway_class.up.sql"
_DOWN = migrate._MIGRATIONS_DIR / f"{_VERSION}_route_headway_class.down.sql"


def test_rolling_back_loses_the_kept_classes_so_the_down_is_marked():
    assert migrate.is_destructive_down(_DOWN.read_text())
    assert set(migrate.data_losing_tables(_DOWN.read_text())) == {"route_headway_by_content"}
    assert migrate.data_losing_tables(_UP.read_text()) == []


def _has_class(conn) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name = 'route_headway_by_content' AND column_name = 'is_high_frequency'"
        )
        return cur.fetchone()[0] == 1


def test_a_row_kept_before_the_class_reads_null(pg_conn, agency_id):
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO route_headway_by_content (agency_id, content_hash, route_code, logic_version, "
            "scheduled_headway_median_sec) VALUES (%s, 'old', 'R1', 4, 600) RETURNING is_high_frequency",
            (agency_id,),
        )
        assert cur.fetchone()[0] is None


def test_rolling_back_drops_the_column_and_migrating_up_restores_it(apply_schema):
    below = max(version for version in migrate._versions_on_disk() if version < _VERSION)
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        assert _has_class(conn)
        migrate.migrate_down(below, conn, force_destructive=True)
        assert not _has_class(conn)
        migrate.migrate_up(conn)
        assert _has_class(conn)
    finally:
        conn.rollback()
        conn.close()

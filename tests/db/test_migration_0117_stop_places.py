"""The places are derived from the stops and rebuilt by analyze, but no
release reading them can serve a place screen without them, so their down
migration is marked destructive and the up migration loses nothing."""

import os

import psycopg2

from db import migrate

_VERSION = "0117"
_UP = migrate._MIGRATIONS_DIR / f"{_VERSION}_stop_places.up.sql"
_DOWN = migrate._MIGRATIONS_DIR / f"{_VERSION}_stop_places.down.sql"
_TABLES = ["stop_place_builds", "stop_place_members", "stop_places"]


def _present(conn) -> list[str]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT relname FROM pg_class WHERE relname = ANY(%s) AND relkind = 'r' ORDER BY relname", (_TABLES,)
        )
        return [r[0] for r in cur.fetchall()]


def test_the_down_is_marked_destructive_and_the_up_loses_nothing():
    # pipeline_runs: its `places` rows go with the wider kind CHECK.
    assert sorted(migrate.data_losing_tables(_DOWN.read_text())) == sorted([*_TABLES, "pipeline_runs"])
    assert migrate.is_destructive_down(_DOWN.read_text())
    assert migrate.data_losing_tables(_UP.read_text()) == []


def test_rolling_back_drops_the_tables_and_migrating_up_restores_them(apply_schema):
    below = max(version for version in migrate._versions_on_disk() if version < _VERSION)
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        assert _present(conn) == sorted(_TABLES)
        migrate.migrate_down(below, conn, force_destructive=True)
        assert _present(conn) == []

        migrate.migrate_up(conn)
        assert _present(conn) == sorted(_TABLES)
    finally:
        conn.rollback()
        conn.close()

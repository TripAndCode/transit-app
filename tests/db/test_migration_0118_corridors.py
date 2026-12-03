"""corridors holds what admins typed, which nothing can rebuild, so its down
is destructive; its checks refuse a corridor the reader could not use."""

import os

import psycopg2
import pytest

from db import migrate

_VERSION = "0118"
_UP = migrate._MIGRATIONS_DIR / f"{_VERSION}_corridors.up.sql"
_DOWN = migrate._MIGRATIONS_DIR / f"{_VERSION}_corridors.down.sql"
_TABLES = ["corridor_points", "corridors"]


def test_rolling_back_loses_the_definitions_so_the_down_is_marked():
    assert sorted(migrate.data_losing_tables(_DOWN.read_text())) == _TABLES
    assert migrate.is_destructive_down(_DOWN.read_text())
    assert migrate.data_losing_tables(_UP.read_text()) == []


def _present(conn) -> list[str]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT relname FROM pg_class WHERE relname = ANY(%s) AND relkind = 'r' ORDER BY relname", (_TABLES,)
        )
        return [r[0] for r in cur.fetchall()]


def test_rolling_back_drops_the_tables_and_migrating_up_restores_them(apply_schema):
    below = max(version for version in migrate._versions_on_disk() if version < _VERSION)
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        assert _present(conn) == _TABLES
        migrate.migrate_down(below, conn, force_destructive=True)
        assert _present(conn) == []
        migrate.migrate_up(conn)
        assert _present(conn) == _TABLES
    finally:
        conn.rollback()
        conn.close()


@pytest.mark.parametrize(
    ("name", "place_ids"), [("  ", ["a", "b"]), ("ok", ["a"]), ("ok", [f"p{i}" for i in range(31)])]
)
def test_the_checks_refuse_an_unusable_corridor(pg_conn, name, place_ids):
    with pg_conn.cursor() as cur, pytest.raises(psycopg2.errors.CheckViolation):
        cur.execute("INSERT INTO corridors (name, place_ids) VALUES (%s, %s)", (name, place_ids))


def test_deleting_a_corridor_deletes_its_points(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO corridors (name, place_ids) VALUES ('c', ARRAY['a', 'b']) RETURNING id")
        corridor_id = cur.fetchone()[0]
        cur.execute("INSERT INTO corridor_points VALUES (%s, 0, 1, 's1'), (%s, 1, 1, 's2')", (corridor_id, corridor_id))
        cur.execute("DELETE FROM corridors WHERE id = %s", (corridor_id,))
        cur.execute("SELECT count(*) FROM corridor_points")
        assert cur.fetchone()[0] == 0

"""annotations holds what admins typed, which nothing can rebuild, so its down
is destructive; its checks refuse a note no reader could place. It stores
manual notes only: the automatic kinds are read from their sources."""

import os

import psycopg2
import pytest

from db import migrate

_VERSION = "0119"
_UP = migrate._MIGRATIONS_DIR / f"{_VERSION}_annotations.up.sql"
_DOWN = migrate._MIGRATIONS_DIR / f"{_VERSION}_annotations.down.sql"


def test_rolling_back_loses_the_notes_so_the_down_is_marked():
    assert migrate.data_losing_tables(_DOWN.read_text()) == ["annotations"]
    assert migrate.is_destructive_down(_DOWN.read_text())
    assert migrate.data_losing_tables(_UP.read_text()) == []


def _present(conn) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('annotations') IS NOT NULL")
        return cur.fetchone()[0]


def test_rolling_back_drops_the_table_and_migrating_up_restores_it(apply_schema):
    below = max(version for version in migrate._versions_on_disk() if version < _VERSION)
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        assert _present(conn)
        migrate.migrate_down(below, conn, force_destructive=True)
        assert not _present(conn)
        migrate.migrate_up(conn)
        assert _present(conn)
    finally:
        conn.rollback()
        conn.close()


def test_the_table_has_no_kind_or_source_column_to_store_an_automatic_kind_in(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'annotations' ORDER BY ordinal_position"
        )
        assert [r[0] for r in cur.fetchall()] == [
            "id",
            "agency_id",
            "scope",
            "scope_id",
            "start_date",
            "end_date",
            "title",
            "body",
            "created_by",
            "created_at",
            "updated_at",
        ]


@pytest.mark.parametrize(
    ("scope", "scope_id", "start", "end", "title"),
    [
        ("agency", "R1", "2026-08-06", "2026-08-06", "t"),
        ("route", None, "2026-08-06", "2026-08-06", "t"),
        ("corridor", "c", "2026-08-06", "2026-08-06", "t"),
        ("agency", None, "2026-08-07", "2026-08-06", "t"),
        ("agency", None, "2026-08-06", "2026-08-06", "  "),
        ("agency", None, "2026-08-06", "2026-08-06", "x" * 121),
    ],
)
def test_the_checks_refuse_a_note_no_reader_could_place(pg_conn, scope, scope_id, start, end, title):
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO agencies (agency_name, feed_url) VALUES ('a', 'http://a') RETURNING agency_id")
        agency_id = cur.fetchone()[0]
        with pytest.raises(psycopg2.errors.CheckViolation):
            cur.execute(
                "INSERT INTO annotations (agency_id, scope, scope_id, start_date, end_date, title) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (agency_id, scope, scope_id, start, end, title),
            )

"""experiments holds what admins typed, which nothing can rebuild, so its down
is destructive; its checks refuse an experiment the reader could not use."""

import os

import psycopg2
import pytest

from db import migrate

_VERSION = "0122"
_UP = migrate._MIGRATIONS_DIR / f"{_VERSION}_experiments.up.sql"
_DOWN = migrate._MIGRATIONS_DIR / f"{_VERSION}_experiments.down.sql"
_TABLES = ["experiment_hub_stops", "experiment_routes", "experiments"]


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
    ("name", "start", "end", "pre_days", "post_days"),
    [
        ("  ", "2026-03-01", "2026-03-31", 28, None),
        ("ok", "2026-03-31", "2026-03-01", 28, None),
        ("ok", "2026-03-01", "2027-03-01", 28, None),
        ("ok", "2026-03-01", "2026-03-31", 6, None),
        ("ok", "2026-03-01", "2026-03-31", 28, 400),
    ],
)
def test_the_checks_refuse_an_unusable_experiment(pg_conn, name, start, end, pre_days, post_days):
    with pg_conn.cursor() as cur, pytest.raises(psycopg2.errors.CheckViolation):
        cur.execute(
            "INSERT INTO experiments (name, start_date, end_date, pre_days, post_days) VALUES (%s, %s, %s, %s, %s)",
            (name, start, end, pre_days, post_days),
        )


def test_a_period_of_365_days_is_the_longest(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO experiments (name, start_date, end_date, pre_days) "
            "VALUES ('e', '2026-01-01', '2026-12-31', 28)"
        )
        with pytest.raises(psycopg2.errors.CheckViolation):
            cur.execute(
                "INSERT INTO experiments (name, start_date, end_date, pre_days) "
                "VALUES ('e', '2026-01-01', '2027-01-01', 28)"
            )


def test_a_route_role_is_treated_or_control(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO experiments (name, start_date, end_date, pre_days) "
            "VALUES ('e', '2026-03-01', '2026-03-31', 28) RETURNING id"
        )
        experiment_id = cur.fetchone()[0]
        with pytest.raises(psycopg2.errors.CheckViolation):
            cur.execute("INSERT INTO experiment_routes VALUES (%s, 1, '29', 'other')", (experiment_id,))


def test_deleting_an_experiment_deletes_its_routes_and_hub_stops(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO experiments (name, start_date, end_date, pre_days) "
            "VALUES ('e', '2026-03-01', '2026-03-31', 28) RETURNING id"
        )
        experiment_id = cur.fetchone()[0]
        cur.execute("INSERT INTO experiment_routes VALUES (%s, 1, '29', 'treated')", (experiment_id,))
        cur.execute("INSERT INTO experiment_hub_stops VALUES (%s, 1, 's1')", (experiment_id,))
        cur.execute("DELETE FROM experiments WHERE id = %s", (experiment_id,))
        cur.execute("SELECT (SELECT count(*) FROM experiment_routes) + (SELECT count(*) FROM experiment_hub_stops)")
        assert cur.fetchone()[0] == 0

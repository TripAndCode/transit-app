"""service_alerts keeps alerts the feeds no longer carry, so its down is
destructive; its checks bound what untrusted feed text can put in a row."""

import os
from datetime import date

import psycopg2
import pytest

from db import migrate

_VERSION = "0120"
_UP = migrate._MIGRATIONS_DIR / f"{_VERSION}_service_alerts.up.sql"
_DOWN = migrate._MIGRATIONS_DIR / f"{_VERSION}_service_alerts.down.sql"


def test_rolling_back_loses_the_alerts_so_the_down_is_marked():
    assert migrate.is_destructive_down(_DOWN.read_text())
    assert "service_alerts" in migrate.data_losing_tables(_DOWN.read_text())
    assert migrate.data_losing_tables(_UP.read_text()) == []


def _present(conn) -> tuple[bool, bool]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT to_regclass('service_alerts') IS NOT NULL, EXISTS (SELECT 1 FROM information_schema.columns "
            "WHERE table_name = 'agencies' AND column_name = 'alerts_url')"
        )
        return cur.fetchone()


def test_rolling_back_drops_the_table_and_column_and_migrating_up_restores_them(apply_schema):
    below = max(version for version in migrate._versions_on_disk() if version < _VERSION)
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        assert _present(conn) == (True, True)
        migrate.migrate_down(below, conn, force_destructive=True)
        assert _present(conn) == (False, False)
        migrate.migrate_up(conn)
        assert _present(conn) == (True, True)
    finally:
        conn.rollback()
        conn.close()


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("alert_key", "not-a-digest"),
        ("entity_id", "x" * 257),
        ("header", "h" * 201),
        ("description", "d" * 2001),
        ("cause", "<b>"),
        ("route_codes", ["R"] * 65),
        ("scope", "corridor"),
        ("seen_days", [date(2026, 8, 6)] * 367),
    ],
)
def test_the_checks_bound_what_a_feed_can_store(pg_conn, column, value):
    row = {
        "alert_key": "0" * 64,
        "entity_id": "",
        "cause": "UNKNOWN_CAUSE",
        "effect": "UNKNOWN_EFFECT",
        "header": "",
        "description": "",
        "scope": "route",
        "route_codes": [],
        "seen_days": [],
    }
    row[column] = value
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO agencies (agency_name, feed_url) VALUES ('a', 'http://a') RETURNING agency_id")
        agency_id = cur.fetchone()[0]
        with pytest.raises(psycopg2.errors.CheckViolation):
            cur.execute(
                "INSERT INTO service_alerts (agency_id, alert_key, entity_id, first_seen, last_seen, reach_to, cause, "
                "effect, header, description, scope, route_codes, seen_days) "
                "VALUES (%s, %s, %s, now(), now(), now(), %s, %s, %s, %s, %s, %s, %s::date[])",
                (agency_id, *row.values()),
            )


def test_a_row_that_satisfies_every_check_is_stored(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO agencies (agency_name, feed_url) VALUES ('a', 'http://a') RETURNING agency_id")
        agency_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO service_alerts (agency_id, alert_key, first_seen, last_seen, reach_to, cause, effect, scope) "
            "VALUES (%s, repeat('0', 64), now(), now(), 'infinity', 'UNKNOWN_CAUSE', 'UNKNOWN_EFFECT', 'agency')",
            (agency_id,),
        )
        assert cur.rowcount == 1


def test_an_agency_wide_alert_names_no_route(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO agencies (agency_name, feed_url) VALUES ('a', 'http://a') RETURNING agency_id")
        agency_id = cur.fetchone()[0]
        with pytest.raises(psycopg2.errors.CheckViolation):
            cur.execute(
                "INSERT INTO service_alerts (agency_id, alert_key, first_seen, last_seen, reach_to, cause, effect, "
                "scope, route_codes) VALUES (%s, repeat('0', 64), now(), now(), now(), 'UNKNOWN_CAUSE', "
                "'UNKNOWN_EFFECT', 'agency', '{R1}')",
                (agency_id,),
            )

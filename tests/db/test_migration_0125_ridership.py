"""ridership_imports and ridership_observations hold what admins uploaded, which
nothing can rebuild, so the down is destructive; the checks keep a count below
k = 10 out of the table even when a writer skips the parser."""

import os

import psycopg2
import pytest

from db import migrate

_VERSION = "0125"
_UP = migrate._MIGRATIONS_DIR / f"{_VERSION}_ridership.up.sql"
_DOWN = migrate._MIGRATIONS_DIR / f"{_VERSION}_ridership.down.sql"
_TABLES = ["ridership_imports", "ridership_observations"]


def test_rolling_back_loses_the_imports_so_the_down_is_marked():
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


@pytest.fixture
def import_id(pg_conn) -> tuple[int, int]:
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO agencies (agency_name, feed_url) VALUES ('a', 'http://a/rt') RETURNING agency_id")
        agency_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO ridership_imports (agency_id, source_kind, label, period_start, period_end, "
            "accepted_rows, suppressed_rows, rejected_rows) "
            "VALUES (%s, 'survey', '2026 survey', '2026-06-01', '2026-06-30', 1, 0, 0) RETURNING id",
            (agency_id,),
        )
        return cur.fetchone()[0], agency_id


_OBS = (
    "INSERT INTO ridership_observations (import_id, agency_id, stop_ids, stop_label, route_code, day_type, "
    "band_start_min, band_end_min, boardings, alightings, boardings_suppressed, alightings_suppressed) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
)


def _obs(import_id, agency_id, **overrides) -> tuple:
    row = {
        "stop_ids": ["S1"],
        "stop_label": "S1",
        "route_code": "29",
        "day_type": "weekday",
        "start": 420,
        "end": 480,
        "boardings": 50,
        "alightings": None,
        "b_sup": False,
        "a_sup": False,
        **overrides,
    }
    return (import_id, agency_id, *row.values())


@pytest.mark.parametrize(
    "overrides",
    [
        {"boardings": 9},
        {"boardings": 0},
        {"alightings": 9},
        {"boardings": None},
        {"boardings": 50, "b_sup": True},
        {"alightings": 20, "a_sup": True},
        {"start": 480, "end": 480},
        {"start": -1},
        {"end": 2881},
        {"day_type": "holiday"},
        {"stop_ids": []},
        {"stop_ids": [""]},
        {"stop_ids": ["S2", "S1"]},
        {"stop_ids": ["S1", "S1"]},
        {"stop_ids": ["S" * 256]},
        {"stop_label": "  "},
    ],
)
def test_the_checks_refuse_an_observation_that_breaks_an_invariant(pg_conn, import_id, overrides):
    with pg_conn.cursor() as cur, pytest.raises(psycopg2.errors.CheckViolation):
        cur.execute(_OBS, _obs(*import_id, **overrides))


def test_a_stop_groups_poles_in_code_point_order_are_one_cell(pg_conn, import_id):
    # Code-point order puts "B" before "a"; a locale collation might not.
    with pg_conn.cursor() as cur:
        cur.execute(_OBS, _obs(*import_id, stop_ids=["B", "a"]))
        with pytest.raises(psycopg2.errors.UniqueViolation):
            cur.execute(_OBS, _obs(*import_id, stop_ids=["B", "a"]))


def test_a_suppressed_count_is_stored_as_null_with_its_flag(pg_conn, import_id):
    with pg_conn.cursor() as cur:
        cur.execute(_OBS, _obs(*import_id, boardings=None, b_sup=True, alightings=None, a_sup=True))
        cur.execute("SELECT boardings, boardings_suppressed FROM ridership_observations")
        assert cur.fetchone() == (None, True)


def test_a_cell_is_stored_once_per_import_even_without_a_route_or_day_type(pg_conn, import_id):
    with pg_conn.cursor() as cur:
        cur.execute(_OBS, _obs(*import_id, route_code=None, day_type=None))
        with pytest.raises(psycopg2.errors.UniqueViolation):
            cur.execute(_OBS, _obs(*import_id, route_code=None, day_type=None))


def test_an_observation_carries_its_imports_agency(pg_conn, import_id):
    with pg_conn.cursor() as cur, pytest.raises(psycopg2.errors.ForeignKeyViolation):
        cur.execute(_OBS, _obs(import_id[0], import_id[1] + 1))


@pytest.mark.parametrize(
    ("source_kind", "label", "start", "end", "accepted", "suppressed"),
    [
        ("api", "x", "2026-06-01", "2026-06-30", 1, 0),
        ("ic", "  ", "2026-06-01", "2026-06-30", 1, 0),
        ("ic", "x", "2026-06-30", "2026-06-01", 1, 0),
        ("ic", "x", "2026-01-01", "2027-01-02", 1, 0),
        ("ic", "x", "2026-06-01", "2026-06-30", 0, 0),
    ],
)
def test_the_checks_refuse_an_unusable_import(pg_conn, source_kind, label, start, end, accepted, suppressed):
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO agencies (agency_name, feed_url) VALUES ('a', 'http://a/rt') RETURNING agency_id")
        agency_id = cur.fetchone()[0]
        with pytest.raises(psycopg2.errors.CheckViolation):
            cur.execute(
                "INSERT INTO ridership_imports (agency_id, source_kind, label, period_start, period_end, "
                "accepted_rows, suppressed_rows, rejected_rows) VALUES (%s, %s, %s, %s, %s, %s, %s, 0)",
                (agency_id, source_kind, label, start, end, accepted, suppressed),
            )


def test_a_leap_year_of_366_days_is_the_longest_period(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO agencies (agency_name, feed_url) VALUES ('a', 'http://a/rt') RETURNING agency_id")
        agency_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO ridership_imports (agency_id, source_kind, label, period_start, period_end, "
            "accepted_rows, suppressed_rows, rejected_rows) "
            "VALUES (%s, 'ic', 'FY2027', '2027-04-01', '2028-03-31', 1, 0, 0)",
            (agency_id,),
        )


def test_deleting_an_import_deletes_its_observations(pg_conn, import_id):
    with pg_conn.cursor() as cur:
        cur.execute(_OBS, _obs(*import_id))
        cur.execute("DELETE FROM ridership_imports WHERE id = %s", (import_id[0],))
        cur.execute("SELECT count(*) FROM ridership_observations")
        assert cur.fetchone()[0] == 0

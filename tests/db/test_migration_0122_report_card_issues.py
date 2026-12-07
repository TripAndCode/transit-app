"""report_card_issues keeps a month's cards as issued, so its down is
destructive; its checks keep a withdrawal explained and one issue current."""

import os

import psycopg2
import pytest

from db import migrate

_VERSION = "0122"
_UP = migrate._MIGRATIONS_DIR / f"{_VERSION}_report_card_issues.up.sql"
_DOWN = migrate._MIGRATIONS_DIR / f"{_VERSION}_report_card_issues.down.sql"


def test_rolling_back_loses_the_issued_cards_so_the_down_is_marked():
    assert migrate.is_destructive_down(_DOWN.read_text())
    assert set(migrate.data_losing_tables(_DOWN.read_text())) == {"report_card_issues", "route_report_cards"}
    assert migrate.data_losing_tables(_UP.read_text()) == []


def _present(conn) -> tuple[bool, bool]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT to_regclass('report_card_issues') IS NOT NULL, to_regclass('route_report_cards') IS NOT NULL"
        )
        return cur.fetchone()


def test_rolling_back_drops_the_tables_and_migrating_up_restores_them(apply_schema):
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


_ISSUE = (
    "INSERT INTO report_card_issues (agency_id, month, issued_by, method_version, definition, rules, "
    "live_sourced_days, note, withdrawn_at, withdrawn_by, withdrawn_reason) "
    "VALUES (%(agency_id)s, %(month)s, %(issued_by)s, 'v1', '{}', '{}', %(live)s, %(note)s, %(withdrawn_at)s, "
    "%(withdrawn_by)s, %(reason)s) RETURNING issue_id"
)


def _issue(cur, **overrides) -> int:
    row = {
        "agency_id": 1,
        "month": "2026-06-01",
        "issued_by": None,
        "live": 0,
        "note": None,
        "withdrawn_at": None,
        "withdrawn_by": None,
        "reason": None,
    }
    row.update(overrides)
    cur.execute(_ISSUE, row)
    return cur.fetchone()[0]


@pytest.mark.parametrize(
    "overrides",
    [
        {"month": "2026-06-02"},
        {"live": -1},
        {"note": "n" * 2001},
        {"withdrawn_at": "2026-07-02T00:00:00+09:00"},
        {"reason": "no withdrawal"},
        {"withdrawn_at": "2026-07-02T00:00:00+09:00", "reason": "   "},
        {"withdrawn_at": "2026-07-02T00:00:00+09:00", "reason": "r" * 2001},
    ],
)
def test_the_checks_refuse_an_issue_out_of_shape(pg_conn, overrides):
    with pg_conn.cursor() as cur, pytest.raises(psycopg2.errors.CheckViolation):
        _issue(cur, **overrides)


def test_a_withdrawer_needs_a_withdrawal(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO users (email) VALUES ('w@x') RETURNING user_id")
        user_id = cur.fetchone()[0]
        with pytest.raises(psycopg2.errors.CheckViolation):
            _issue(cur, withdrawn_by=user_id)


def test_one_issue_of_a_month_is_current_and_withdrawn_ones_stay_beside_it(pg_conn):
    with pg_conn.cursor() as cur:
        _issue(cur, withdrawn_at="2026-07-02T00:00:00+09:00", reason="figures rebuilt")
        _issue(cur)
        _issue(cur, month="2026-05-01")
        _issue(cur, agency_id=2)
        with pytest.raises(psycopg2.errors.UniqueViolation):
            _issue(cur)


def test_deleting_the_admins_keeps_the_issue_and_its_withdrawal(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO users (email) VALUES ('a@x') RETURNING user_id")
        user_id = cur.fetchone()[0]
        issue_id = _issue(
            cur, issued_by=user_id, withdrawn_at="2026-07-02T00:00:00+09:00", withdrawn_by=user_id, reason="r"
        )
        cur.execute("DELETE FROM users WHERE user_id = %s", (user_id,))
        cur.execute(
            "SELECT issued_by, withdrawn_by, withdrawn_reason FROM report_card_issues WHERE issue_id = %s", (issue_id,)
        )
        assert cur.fetchone() == (None, None, "r")


@pytest.mark.parametrize(
    ("grade", "not_graded"),
    [("E", None), (None, None), ("A", "coverage_low")],
)
def test_a_card_has_a_grade_or_says_why_not(pg_conn, grade, not_graded):
    with pg_conn.cursor() as cur:
        issue_id = _issue(cur)
        with pytest.raises(psycopg2.errors.CheckViolation):
            cur.execute(
                "INSERT INTO route_report_cards (issue_id, route_code, grade, not_graded, card) "
                "VALUES (%s, 'R1', %s, %s, '{}')",
                (issue_id, grade, not_graded),
            )


def test_an_issues_cards_go_with_it(pg_conn):
    with pg_conn.cursor() as cur:
        issue_id = _issue(cur)
        cur.execute(
            "INSERT INTO route_report_cards (issue_id, route_code, grade, not_graded, card) "
            "VALUES (%s, 'R1', 'B', NULL, '{}'), (%s, 'R2', NULL, 'no_data', '{}')",
            (issue_id, issue_id),
        )
        cur.execute("DELETE FROM report_card_issues WHERE issue_id = %s", (issue_id,))
        cur.execute("SELECT count(*) FROM route_report_cards")
        assert cur.fetchone() == (0,)

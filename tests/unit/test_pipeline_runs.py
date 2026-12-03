"""`pipeline.runs` — the bookkeeping every pipeline job writes its own row through.

Two properties dominate these tests, because both are the difference between
a timeline that can be trusted and one that quietly lies:

- **Recording never breaks the job.** An environment whose schema predates
  `pipeline_runs`, or a connection that has already gone away, must cost the
  run its bookkeeping row and nothing else.
- **The row survives the work's own rollback.** `analyze()` rolls its
  transaction back before re-raising, so an error row written inside that
  transaction would be erased exactly when it matters. Each write therefore
  commits on its own.

DB-free: the connection is a stub that records the statements it was given.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from pipeline.locks import INGEST_ANALYZE_LOCK_KEY
from pipeline.runs import (
    MAX_ERROR_CHARS,
    RUN_KINDS,
    RUN_STATUSES,
    finish_run,
    reap_abandoned_runs,
    record_rebuild_headline,
    record_run,
    start_run,
)


class _Cursor:
    def __init__(self, conn, result):
        self.conn = conn
        self._result = result
        self.rowcount = conn.rowcount

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        if self.conn.fail_on is not None and self.conn.fail_on in sql:
            self.conn.broken = True
            raise RuntimeError("relation does not exist")
        self.conn.statements.append((" ".join(sql.split()), params))

    def fetchone(self):
        return self._result


class _Conn:
    """Stub psycopg2 connection recording normalized SQL and commit order."""

    def __init__(self, *, run_id=7, fail_on=None, rowcount=0):
        self.statements: list[tuple[str, object]] = []
        self.events: list[str] = []
        self.run_id = run_id
        self.fail_on = fail_on
        self.rowcount = rowcount
        self.broken = False

    def cursor(self):
        return _Cursor(self, (self.run_id,))

    def commit(self):
        self.events.append("commit")

    def rollback(self):
        self.events.append("rollback")
        self.broken = False


def test_kind_and_status_vocabularies_match_the_table_constraints():
    assert RUN_KINDS == ("ingest", "promote", "analyze", "weather", "static", "update", "probe", "retention", "places")
    assert RUN_STATUSES == ("running", "ok", "skipped", "error", "unchanged")


def test_start_run_inserts_a_running_row_and_returns_its_id():
    conn = _Conn(run_id=42)
    assert start_run(conn, "analyze", agency_id=3, requested_by=9) == 42
    sql, params = conn.statements[0]
    assert sql.startswith("INSERT INTO pipeline_runs")
    assert "RETURNING run_id" in sql
    assert params == ("analyze", 3, "running", None, 9, None)
    assert conn.events == ["commit"]


def test_a_skipped_run_is_recorded_whole_with_its_lock_wait():
    conn = _Conn()
    assert start_run(conn, "ingest", agency_id=None, lock_wait_ms=12, status="skipped") == 7
    _, params = conn.statements[0]
    assert params == ("ingest", None, "skipped", 12, None, None)


def test_start_run_rejects_a_kind_the_table_would_reject():
    with pytest.raises(ValueError):
        start_run(_Conn(), "vacuum")


def test_finish_run_closes_the_row_with_its_outcome_and_row_count():
    conn = _Conn()
    finish_run(conn, 42, "ok", rows=1234)
    sql, params = conn.statements[0]
    assert sql.startswith("UPDATE pipeline_runs SET")
    assert "finished_at = now()" in sql
    assert params == ("ok", 1234, None, 42)
    assert conn.events == ["commit"]


def test_finish_run_truncates_an_unbounded_error_so_one_traceback_cannot_bloat_the_row():
    conn = _Conn()
    finish_run(conn, 1, "error", error="x" * (MAX_ERROR_CHARS + 500))
    _, params = conn.statements[0]
    assert len(params[2]) == MAX_ERROR_CHARS


def test_finish_run_on_a_run_that_was_never_recorded_is_a_no_op():
    conn = _Conn()
    finish_run(conn, None, "ok")
    assert conn.statements == []


def test_a_schema_without_the_table_costs_the_bookkeeping_row_and_nothing_else():
    conn = _Conn(fail_on="INSERT INTO pipeline_runs")
    assert start_run(conn, "ingest") is None
    # Rolled back, so the caller's connection is usable again rather than
    # stuck in a failed transaction for the rest of the job.
    assert conn.events == ["rollback"]
    assert conn.broken is False


def test_record_run_marks_a_completed_job_ok_with_the_rows_it_reported():
    conn = _Conn(run_id=5)
    with record_run(conn, "ingest", agency_id=1) as run:
        run.rows = 99
    assert [params for _, params in conn.statements] == [
        ("ingest", 1, "running", None, None, None),
        ("ok", 99, None, 5),
    ]


def test_record_run_files_a_step_under_the_umbrella_it_belongs_to():
    """The admin pages read an operator's run through this link: without it a
    step is indistinguishable from the cron sweep's row of the same kind."""
    conn = _Conn(run_id=5)
    with record_run(conn, "static", agency_id=1, requested_by=9, parent_run_id=77):
        pass
    assert conn.statements[0][1] == ("static", 1, "running", None, 9, 77)


def test_record_run_closes_a_job_that_found_nothing_newer_as_unchanged():
    conn = _Conn(run_id=5)
    with record_run(conn, "static", agency_id=1) as run:
        run.status = "unchanged"
    assert conn.statements[1][1] == ("unchanged", None, None, 5)


def test_record_run_marks_a_failed_job_error_and_re_raises():
    conn = _Conn(run_id=5)
    with pytest.raises(ZeroDivisionError):
        with record_run(conn, "analyze", agency_id=2):
            raise ZeroDivisionError("boom")
    status, _rows, error, run_id = conn.statements[1][1]
    assert (status, run_id) == ("error", 5)
    assert "ZeroDivisionError" in error and "boom" in error
    # The work's own failure may have left the transaction aborted; the error
    # row is only writable once that is cleared.
    assert conn.events == ["commit", "rollback", "commit"]


def test_record_run_still_runs_the_work_when_the_row_could_not_be_opened():
    conn = _Conn(fail_on="INSERT INTO pipeline_runs")
    ran = False
    with record_run(conn, "weather"):
        ran = True
    assert ran is True
    assert conn.statements == []


# ── A rebuild's headline before and after ──────────────────────────────────

_HEADLINE = {"before": {"avg_delay_min": 1.5}, "after": {"avg_delay_min": 1.25}}


def test_a_rebuild_headline_is_stored_on_its_run_and_committed():
    conn = _Conn()
    record_rebuild_headline(conn, 5, _HEADLINE)
    assert conn.statements == [
        (
            "UPDATE pipeline_runs SET rebuild_headline = %s::jsonb WHERE run_id = %s",
            ('{"before": {"avg_delay_min": 1.5}, "after": {"avg_delay_min": 1.25}}', 5),
        )
    ]
    assert conn.events == ["commit"]


def test_a_rebuild_headline_with_no_run_row_to_land_on_is_dropped():
    conn = _Conn()
    record_rebuild_headline(conn, None, _HEADLINE)
    assert conn.statements == [] and conn.events == []


def test_a_rebuild_headline_that_cannot_be_stored_costs_only_itself(caplog):
    conn = _Conn(fail_on="rebuild_headline")
    with caplog.at_level("WARNING", logger="pipeline.runs"):
        record_rebuild_headline(conn, 5, _HEADLINE)
    assert conn.events == ["rollback"]
    assert any("run 5" in r.getMessage() for r in caplog.records)


def test_record_run_stores_the_headline_a_rebuild_reported_once_its_row_is_closed():
    conn = _Conn(run_id=5)
    with record_run(conn, "analyze", agency_id=1) as run:
        run.rebuild_headline = _HEADLINE
    assert [params for _, params in conn.statements][1:] == [
        ("ok", None, None, 5),
        ('{"before": {"avg_delay_min": 1.5}, "after": {"avg_delay_min": 1.25}}', 5),
    ]


def test_a_rebuild_whose_result_failed_its_check_closes_error_with_why_and_its_headline():
    conn = _Conn(run_id=5)
    with record_run(conn, "analyze", agency_id=1) as run:
        run.rebuild_headline = _HEADLINE
        run.status, run.error = "error", "aggregates still stale"
    assert [params for _, params in conn.statements][1:] == [
        ("error", None, "aggregates still stale", 5),
        ('{"before": {"avg_delay_min": 1.5}, "after": {"avg_delay_min": 1.25}}', 5),
    ]


def test_a_rebuild_whose_headline_cannot_be_stored_still_closes_ok():
    conn = _Conn(run_id=5, fail_on="rebuild_headline")
    with record_run(conn, "analyze", agency_id=1) as run:
        run.rebuild_headline = _HEADLINE
    assert conn.statements[1][1] == ("ok", None, None, 5)


# ── Reaping runs nothing will ever close ──────────────────────────────────

_NOW = datetime(2026, 9, 21, 12, 0, tzinfo=timezone.utc)


def test_the_reaper_closes_only_rows_still_open_past_the_cutoff():
    conn = _Conn(rowcount=3)
    assert reap_abandoned_runs(conn, older_than=timedelta(hours=2), now=_NOW) == 3
    sql, params = conn.statements[0]
    assert sql.startswith(
        "UPDATE pipeline_runs SET status = 'error', error = 'abandoned', finished_at = %s "
        "WHERE status = 'running' AND finished_at IS NULL AND started_at < %s"
    )
    # finished_at is the reap moment, not the cutoff: the row says when it
    # was given up on, and the cutoff only decides which rows qualify.
    assert params[:2] == (_NOW, _NOW - timedelta(hours=2))
    assert conn.events == ["commit"]


def test_the_reaper_spares_the_locked_kinds_while_the_lock_is_held():
    """The lock key goes to pg_locks as its high and low 32-bit halves."""
    conn = _Conn()
    reap_abandoned_runs(conn, now=_NOW)
    sql, params = conn.statements[0]
    assert "FROM pg_locks" in sql
    assert params[2:] == (
        ["ingest", "promote", "analyze", "update", "retention"],
        INGEST_ANALYZE_LOCK_KEY >> 32,
        INGEST_ANALYZE_LOCK_KEY & 0xFFFFFFFF,
    )


def test_the_reaper_passes_the_default_two_hour_cutoff():
    """The two-hour default itself; sparing a still-running locked kind past
    it is a separate mechanism, covered by the lock-presence tests below and
    in tests/pipeline/test_locks.py."""
    conn = _Conn()
    reap_abandoned_runs(conn, now=_NOW)
    _, params = conn.statements[0]
    assert params[:2] == (_NOW, _NOW - timedelta(hours=2))


def test_the_reaper_dates_itself_when_no_clock_is_supplied():
    conn = _Conn()
    before = datetime.now(timezone.utc)
    reap_abandoned_runs(conn)
    _, params = conn.statements[0]
    assert before <= params[0] <= datetime.now(timezone.utc)


def test_a_schema_without_the_table_costs_the_reap_and_nothing_else():
    conn = _Conn(fail_on="UPDATE pipeline_runs")
    assert reap_abandoned_runs(conn, now=_NOW) == 0
    assert conn.events == ["rollback"]
    assert conn.broken is False


def test_a_stored_error_never_carries_the_feed_credential_that_caused_it():
    conn = _Conn(run_id=5)
    with pytest.raises(RuntimeError):
        with record_run(conn, "ingest", agency_id=1):
            raise RuntimeError("fetch failed: https://user:pass@feeds.test/rt.pb?apikey=SECRET")
    error = conn.statements[1][1][2]
    assert "SECRET" not in error
    assert "user:pass" not in error
    assert "https://feeds.test/rt.pb" in error

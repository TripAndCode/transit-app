"""The cron sweep's bookkeeping: one row per action, and no stray fetches.

`_ingest_and_analyze_sweep` serves three callers with different contracts —
the cron poke, the board's manual trigger, and the agency drawer's scoped
re-analyze — and the differences between them are invisible in the function
body. Pinned here:

- a caller that already owns a run row is never given a second one, so an
  operator's timeline shows one bar per button press;
- the fleet-wide weather fetch belongs to the scheduled sweep only;
- the error an operator reads off a bar never carries a feed credential.

DB-free and network-free: every boundary the sweep reaches for (psycopg2,
ClickHouse, the advisory lock, ingest/analyze, the weather pass) is replaced
with a recorder.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date

import psycopg2
import pytest

import pipeline.analyze
import pipeline.clickhouse
import pipeline.freshness
import pipeline.ingest
import pipeline.promote
from api.routers import internal
from pipeline import runs as pipeline_runs

_DB_URL = "postgresql://stub/stub"
_RECORD_RUN = pipeline_runs.record_run


class _Cursor:
    def __init__(self, conn):
        self.conn = conn
        self._rows: list[tuple] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.conn.statements.append((" ".join(sql.split()), params))
        self._rows = [(aid,) for aid in self.conn.agency_ids] if "FROM agencies" in sql else []

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _Conn:
    def __init__(self, agency_ids):
        self.agency_ids = list(agency_ids)
        self.statements: list[tuple[str, object]] = []
        self.autocommit = False
        self.closed = False

    def cursor(self):
        return _Cursor(self)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        self.closed = True


class _ChClient:
    def __init__(self, **_kwargs):
        self.closed = False

    def close(self):
        self.closed = True


class _Env:
    """What the sweep did, seen from every boundary it was cut at."""

    def __init__(self):
        self.got_lock = True
        self.started: list[tuple] = []
        self.recorded: list[tuple] = []
        self.weather: list[str] = []
        self.reprobes: list[str] = []
        self.alerts: list[str] = []
        self.conn = _Conn([1])


@pytest.fixture
def sweep(monkeypatch) -> _Env:
    env = _Env()

    monkeypatch.setattr(psycopg2, "connect", lambda _url: env.conn)
    monkeypatch.setattr(pipeline.clickhouse, "get_client", _ChClient)
    monkeypatch.setattr(internal, "try_lock_ingest_analyze_timed", lambda _conn: (env.got_lock, 4))
    monkeypatch.setattr(pipeline.ingest, "ingest_live", lambda *_a, **_k: 0)
    monkeypatch.setattr(pipeline.promote, "promote_closed_days", lambda *_a, **_k: 0)
    monkeypatch.setattr(pipeline.analyze, "analyze", lambda *_a, **_k: None)
    monkeypatch.setattr(pipeline.freshness, "check_agg_freshness", lambda *_a, **_k: [])
    monkeypatch.setattr(internal, "_run_weather_ingest", lambda db_url: env.weather.append(db_url))
    monkeypatch.setattr(internal, "_run_rt_coverage_reprobe", lambda db_url: env.reprobes.append(db_url))
    monkeypatch.setattr(internal, "_run_alerts_ingest", lambda db_url: env.alerts.append(db_url))

    def _start_run(_conn, kind, **kwargs):
        env.started.append((kind, kwargs.get("status", "running")))
        return 1

    @contextmanager
    def _record_run(_conn, kind, **kwargs):
        env.recorded.append((kind, kwargs.get("agency_id")))
        yield pipeline_runs.RunHandle(run_id=1)

    monkeypatch.setattr(pipeline_runs, "start_run", _start_run)
    monkeypatch.setattr(pipeline_runs, "record_run", _record_run)
    return env


def test_a_displaced_cron_sweep_records_the_run_it_lost(sweep):
    """A skipped poke's row is the only evidence a scheduled job was
    displaced; nothing else in the system keeps it."""
    sweep.got_lock = False
    assert internal._ingest_and_analyze_sweep(_DB_URL).status == "skipped"
    assert sweep.started == [("ingest", "skipped")]


def test_a_displaced_sweep_with_a_caller_row_does_not_open_a_second_one(sweep):
    """The operator's umbrella row is closed as `skipped` by the caller, so
    opening another here would draw two bars for one button press."""
    sweep.got_lock = False
    assert internal._ingest_and_analyze_sweep(_DB_URL, run_id=77).status == "skipped"
    assert sweep.started == []


def test_an_ingest_sweep_promotes_closed_days_between_ingest_and_analyze(sweep, monkeypatch):
    monkeypatch.setattr(pipeline.promote, "promote_closed_days", lambda *_a, **_k: 3)
    assert internal._ingest_and_analyze_sweep(_DB_URL).status == "ok"
    assert sweep.recorded == [("ingest", 1), ("promote", 1), ("analyze", 1)]


def test_an_analyze_only_sweep_does_not_promote(sweep):
    internal._ingest_and_analyze_sweep(_DB_URL, kind="analyze")
    assert sweep.recorded == [("analyze", 1)]


def test_a_failed_promotion_still_analyzes(sweep, monkeypatch):
    def _boom(*_a, **_k):
        raise RuntimeError("clickhouse down")

    monkeypatch.setattr(pipeline.promote, "promote_closed_days", _boom)
    outcome = internal._ingest_and_analyze_sweep(_DB_URL)
    assert ("analyze", 1) in sweep.recorded
    # The operator's bar still says what failed.
    assert outcome == internal.SweepOutcome("error", "failed: promote agency 1")


def test_a_sweep_whose_every_stage_failed_is_an_error_naming_each(sweep, monkeypatch):
    def _boom(*_a, **_k):
        raise RuntimeError("down")

    for module, name in ((pipeline.ingest, "ingest_live"), (pipeline.promote, "promote_closed_days")):
        monkeypatch.setattr(module, name, _boom)
    monkeypatch.setattr(pipeline.analyze, "analyze", _boom)
    sweep.conn = _Conn([1, 2])
    outcome = internal._ingest_and_analyze_sweep(_DB_URL, agency_ids=[1, 2])
    assert outcome.status == "error"
    assert outcome.error == (
        "failed: ingest agency 1, promote agency 1, analyze agency 1, "
        "ingest agency 2, promote agency 2, analyze agency 2"
    )


def _stale(*agency_ids):
    return lambda _conn, _ch, checked: [
        pipeline.freshness.StaleAgency(a, date(2026, 4, 1), date(2026, 4, 2)) for a in agency_ids if a in checked
    ]


def _closing_rows(monkeypatch) -> dict:
    """The real run-row bracket over recorders: the rows as they closed, by
    (stage, agency) to (status, error)."""
    closed: dict = {}

    def _finish_run(_conn, run_id, status, rows=None, error=None):
        closed[run_id] = (status, error)

    monkeypatch.setattr(pipeline_runs, "record_run", _RECORD_RUN)
    monkeypatch.setattr(pipeline_runs, "start_run", lambda _conn, kind, agency_id=None, **_k: (kind, agency_id))
    monkeypatch.setattr(pipeline_runs, "finish_run", _finish_run)
    return closed


def test_aggregates_still_stale_after_a_clean_sweep_fail_that_agencys_analyze(sweep, monkeypatch):
    closed = _closing_rows(monkeypatch)
    monkeypatch.setattr(pipeline.freshness, "check_agg_freshness", _stale(2))
    sweep.conn = _Conn([1, 2])
    outcome = internal._ingest_and_analyze_sweep(_DB_URL, agency_ids=[1, 2])
    assert outcome == internal.SweepOutcome("error", "failed: analyze agency 2 (aggregates still stale)")
    # The board reads each step from its own row, so the analyze row says so too.
    assert closed[("analyze", 2)] == (
        "error",
        "aggregates still stale: they end at 2026-04-01, the newest completed day is 2026-04-02",
    )
    assert closed[("analyze", 1)] == ("ok", None)


def test_a_stale_agency_already_reporting_a_stage_is_named_once(sweep, monkeypatch):
    def _boom(*_a, **_k):
        raise RuntimeError("clickhouse down")

    closed = _closing_rows(monkeypatch)
    monkeypatch.setattr(pipeline.promote, "promote_closed_days", _boom)
    monkeypatch.setattr(pipeline.freshness, "check_agg_freshness", _stale(1))
    outcome = internal._ingest_and_analyze_sweep(_DB_URL)
    assert outcome == internal.SweepOutcome("error", "failed: promote agency 1")
    assert closed[("analyze", 1)] == ("ok", None)


def test_a_freshness_check_that_raises_fails_no_stage(sweep, monkeypatch):
    def _boom(*_a, **_k):
        raise OSError("clickhouse went away")

    closed = _closing_rows(monkeypatch)
    monkeypatch.setattr(pipeline.freshness, "check_agg_freshness", _boom)
    assert internal._ingest_and_analyze_sweep(_DB_URL) == internal.SweepOutcome("ok")
    assert closed[("analyze", 1)] == ("ok", None)


def test_a_scope_with_no_active_agency_is_skipped_work(sweep):
    """The agency was disabled between the request and the run: nothing ran."""
    sweep.conn = _Conn([])
    outcome = internal._ingest_and_analyze_sweep(_DB_URL, agency_ids=[9])
    assert outcome == internal.SweepOutcome("skipped", "no active agency in scope")
    assert sweep.recorded == []


def test_the_scheduled_sweep_still_drives_the_fleet_weather_pass(sweep):
    assert internal._ingest_and_analyze_sweep(_DB_URL).status == "ok"
    assert sweep.weather == [_DB_URL]


def test_a_sweep_told_not_to_fetch_weather_leaves_the_third_party_alone(sweep):
    assert internal._ingest_and_analyze_sweep(_DB_URL, run_weather=False).status == "ok"
    assert sweep.weather == []


def test_the_scheduled_sweep_renews_lapsing_coverage_verdicts(sweep):
    assert internal._ingest_and_analyze_sweep(_DB_URL).status == "ok"
    assert sweep.reprobes == [_DB_URL]


def test_a_sweep_without_the_weather_pass_still_renews_coverage_verdicts(sweep):
    """The operator's fleet run skips a third party's weather, not the
    agencies' own feeds."""
    internal._ingest_and_analyze_sweep(_DB_URL, run_weather=False)
    assert sweep.reprobes == [_DB_URL]
    assert sweep.alerts == [_DB_URL]


def test_the_scheduled_sweep_reads_the_service_alerts_once(sweep):
    assert internal._ingest_and_analyze_sweep(_DB_URL).status == "ok"
    assert sweep.alerts == [_DB_URL]


@pytest.mark.parametrize(
    "kwargs",
    [{"agency_ids": [1]}, {"kind": "analyze"}],
    ids=["one agency's run", "analyze only"],
)
def test_a_scoped_or_analyze_only_sweep_leaves_the_feeds_alone(sweep, kwargs):
    internal._ingest_and_analyze_sweep(_DB_URL, **kwargs)
    assert sweep.reprobes == []
    assert sweep.alerts == []


def test_a_displaced_sweep_does_not_probe(sweep):
    sweep.got_lock = False
    internal._ingest_and_analyze_sweep(_DB_URL)
    assert sweep.reprobes == []


def test_a_failed_reprobe_pass_never_fails_the_sweep(monkeypatch):
    """The pass's own guard: a connection that cannot be opened, or a job
    that raises, is logged and the sweep's outcome stands."""
    import pipeline.rt_coverage_reprobe as reprobe

    def _boom(*_a, **_k):
        raise RuntimeError("registry unreadable")

    closed: list[bool] = []

    class _Closing:
        def close(self):
            closed.append(True)

    monkeypatch.setattr(psycopg2, "connect", lambda _url: _Closing())
    monkeypatch.setattr(reprobe, "reprobe_due_agencies", _boom)
    internal._run_rt_coverage_reprobe(_DB_URL)
    assert closed == [True]

    def _refused(_url):
        raise psycopg2.OperationalError("connection refused")

    monkeypatch.setattr(psycopg2, "connect", _refused)
    internal._run_rt_coverage_reprobe(_DB_URL)


def test_a_failed_alerts_pass_never_fails_the_sweep(monkeypatch, caplog):
    import pipeline.service_alerts as service_alerts

    def _refused(_db_url=None):
        raise psycopg2.OperationalError("connection refused")

    monkeypatch.setattr(service_alerts, "run_alerts_ingest", _refused)
    internal._run_alerts_ingest(_DB_URL)
    assert "Service Alerts ingest failed" in caplog.text


def test_the_runner_passes_its_weather_decision_through_to_the_sweep(monkeypatch):
    seen: list[dict] = []
    monkeypatch.setenv("DATABASE_URL", _DB_URL)
    monkeypatch.setattr(
        internal, "_ingest_and_analyze_sweep", lambda _url, **kwargs: seen.append(kwargs) or internal.SweepOutcome("ok")
    )
    monkeypatch.setattr(internal, "_finish_manual_run", lambda *_a, **_k: None)

    internal._run_ingest_and_analyze(run_weather=False, run_id=5)
    assert seen[0]["run_weather"] is False
    assert seen[0]["run_id"] == 5


def test_a_failed_sweep_stores_an_error_without_the_feed_credential(monkeypatch):
    closed: list[tuple] = []
    monkeypatch.setenv("DATABASE_URL", _DB_URL)

    def _boom(*_a, **_k):
        raise RuntimeError("fetch failed: https://u:p@feeds.test/rt.pb?apikey=SECRET")

    monkeypatch.setattr(internal, "_ingest_and_analyze_sweep", _boom)
    monkeypatch.setattr(
        internal,
        "_finish_manual_run",
        lambda db_url, run_id, status, error=None: closed.append((run_id, status, error)),
    )

    internal._run_ingest_and_analyze(run_id=5)
    run_id, status, error = closed[0]
    assert (run_id, status) == (5, "error")
    assert "SECRET" not in error
    assert "u:p" not in error
    assert "https://feeds.test/rt.pb" in error


def test_the_runner_closes_the_operators_row_with_what_the_sweep_reported(monkeypatch):
    closed: list[tuple] = []
    monkeypatch.setenv("DATABASE_URL", _DB_URL)
    outcome = internal.SweepOutcome("error", "failed: analyze agency 3")
    monkeypatch.setattr(internal, "_ingest_and_analyze_sweep", lambda _url, **_kwargs: outcome)
    monkeypatch.setattr(
        internal,
        "_finish_manual_run",
        lambda db_url, run_id, status, error=None: closed.append((run_id, status, error)),
    )

    internal._run_ingest_and_analyze(run_id=5)
    assert closed == [(5, "error", "failed: analyze agency 3")]


def test_a_missing_timetable_fails_the_ingest_stage_without_a_traceback(sweep, monkeypatch, caplog):
    """An agency with no timetable is refused on every poke until an operator
    loads one: an expected refusal, logged as one line, still named in the
    outcome so the update chain stops there."""

    def _refuse(*_a, **_k):
        raise pipeline.ingest.StaticTimetableMissing(1, "static_join")

    monkeypatch.setattr(pipeline.ingest, "ingest_live", _refuse)
    with caplog.at_level("WARNING"):
        outcome = internal._ingest_and_analyze_sweep(_DB_URL, stop_on_failure=True)
    assert outcome == internal.SweepOutcome("error", "failed: ingest agency 1 (no timetable loaded)")
    assert sweep.recorded == [("ingest", 1)]
    assert not [r for r in caplog.records if r.exc_info], "an expected refusal logs no traceback"

"""What a run with nothing to rebuild is allowed to cost.

Drives :func:`pipeline.analyze.analyze` against a recording fake connection and
fake ClickHouse client, so the expensive scans a no-op run must not issue can be
asserted without a database. The aggregate *values* those scans would produce
are covered against real engines in tests/pipeline/test_analyze.py; nothing here
restates them.
"""

from datetime import date

import pytest
from psycopg2.extensions import TRANSACTION_STATUS_IDLE

from pipeline import analyze as analyze_mod
from pipeline import ch_aggregates, feed_quality, static_archive
from pipeline.analyze import analyze
from pipeline.service_day import filed_capture_span

AGENCY_ID = 7
LEDGER_DATE = date(2026, 1, 2)
LEDGER_SAMPLES = 41
# Every ClickHouse table analyze needs to find before it runs.
_STORE_TABLES = ch_aggregates.STORE_TABLES


class _FakeResult:
    def __init__(self, rows):
        self.result_rows = rows


class _EmptyStream:
    """A `query_row_block_stream` result that yields no blocks."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(())


class FakeClickHouse:
    def __init__(self, ledger, *, totals=(0, 0, 0), tables=_STORE_TABLES):
        self._ledger = ledger
        self._totals = totals
        self._tables = tables
        self.queries: list[tuple[str, dict]] = []
        self.streams: list[str] = []
        self.commands: list[tuple[str, dict]] = []

    def query(self, sql, parameters=None):
        self.queries.append((sql, parameters or {}))
        # The per-date ledger, not agg_feed_health's own build — the two read
        # the same rows and differ only in what they project.
        if "raw_samples" in sql and "clamp_count" not in sql:
            return _FakeResult([(*row, 0) for row in self._ledger])
        if "FROM system.tables" in sql:
            return _FakeResult([(name,) for name in self._tables])
        if sql.startswith("SELECT count(), sum("):
            return _FakeResult([self._totals])
        # An internal table's reference figure: the counts' is their totals' samples.
        if any(sql.startswith(f"SELECT {e} FROM {t} ") for t, (_, e, _) in ch_aggregates.REFERENCES.items()):
            return _FakeResult([(self._totals[1],)])
        # A work table holds the month of the ledger's date once built, so a
        # swap replaces that month rather than dropping it.
        if "toYYYYMM(date)" in sql and "__work_a" in sql:
            return _FakeResult([(LEDGER_DATE.year * 100 + LEDGER_DATE.month,)])
        if "toYYYYMM(" in sql and "FROM updates WHERE" in sql:
            return _FakeResult([(LEDGER_DATE.year * 100 + LEDGER_DATE.month,)])
        if sql.startswith("SELECT count() FROM") and "__work_a" in sql:
            return _FakeResult([(1,)])
        return _FakeResult([])

    def query_row_block_stream(self, sql, parameters=None):
        self.streams.append(sql)
        return _EmptyStream()

    def command(self, sql, parameters=None, settings=None):
        self.commands.append((sql, parameters or {}))

    def insert(self, table, rows, column_names=None):
        self.commands.append((f"INSERT {table}", {}))

    @property
    def ch_agg_builds(self) -> list[tuple[str, dict]]:
        """Each INSERT into an aggregate or dedup work table."""
        return [c for c in self.commands if c[0].startswith("INSERT INTO") and "__work_a" in c[0]]

    def stop_route_days_builds(self) -> list[str]:
        return [
            sql for sql, _ in self.ch_agg_builds if sql.startswith(f"INSERT INTO {ch_aggregates.ROUTE_STOP_DAYS}__")
        ]

    @property
    def service_delivered_builds(self) -> list[tuple[str, dict]]:
        return [q for q in self.queries if "AS trip_rel" in q[0]]

    @property
    def schedule_revision_builds(self) -> list[tuple[str, dict]]:
        return [q for q in self.queries if "static_version_id AS version" in q[0]]


class FakeCursor:
    def __init__(self, recorder):
        self._recorder = recorder
        self._one = None
        self._all: list = []
        self.rowcount = -1
        self.itersize = 0

    def __iter__(self):
        return iter(self._all)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self._recorder.executed.append(sql)
        self._one, self._all = self._recorder.respond(sql)

    def fetchone(self):
        return self._one

    def fetchall(self):
        return self._all

    def copy_expert(self, sql, stream):  # pragma: no cover - no rows are streamed
        self._recorder.executed.append(sql)


class FakeConn:
    """Answers only the probes `analyze` makes; every builder returns no rows."""

    def __init__(self, *, ledger_rows, ingest_strategy=None, has_static=False, pg_totals=(0, 0, 0)):
        self.executed: list[str] = []
        self._fingerprint: str | None = None
        self._states: dict[str, str] = {}
        self._ledger_rows = ledger_rows
        self._ingest_strategy = ingest_strategy
        self._has_static = has_static
        self._pg_totals = pg_totals
        self._purged: set[str] = set()

    def cursor(self, name=None):
        return FakeCursor(self)

    def commit(self):
        self.commits = getattr(self, "commits", 0) + 1

    def rollback(self):
        pass

    def get_transaction_status(self):
        return TRANSACTION_STATUS_IDLE

    def respond(self, sql):
        if sql.startswith("DELETE FROM"):
            self._purged.add(sql.split()[2])
        # A Postgres copy's totals: what it held, until its own purge emptied it.
        if sql.startswith("SELECT count(*), coalesce(") and "::bigint FROM " in sql:
            # A figure can read its array through a subquery with its own FROM.
            table = sql.split("::bigint FROM ")[1].split()[0]
            return ((0, 0, 0) if table in self._purged else self._pg_totals), []
        # A reference table's figure, as an internal table's store check reads it.
        for reference, _, expression in ch_aggregates.REFERENCES.values():
            if sql.startswith(f"SELECT coalesce({expression}, 0)::bigint FROM {reference} "):
                return ((0 if reference in self._purged else self._pg_totals[1]),), []
        if "FROM static_stops" in sql:
            return ((1,) if self._has_static else None), []
        if sql.startswith("SELECT EXISTS (SELECT 1 FROM static_stop_times"):
            return (False,), []
        if "SELECT count(*), coalesce(sum(" in sql:
            return (0, 0), []
        if "static_fingerprint FROM agg_meta" in sql:
            return (self._fingerprint,), []
        if "FROM agg_table_state" in sql:
            return None, list(self._states.items())
        if "SELECT date, raw_samples, total_rows, live_rows FROM agg_feed_health" in sql:
            return None, [(*row, 0) for row in self._ledger_rows]
        if "SUM(clamp_count)" in sql:
            return (0,), []
        # The scorecard finds no observed day, so it builds no month here;
        # tests/pipeline/test_feed_quality.py runs it against real stores.
        if sql.startswith("SELECT MIN(date) FROM agg_feed_health") or sql == feed_quality.NEWEST_DAY_SQL:
            return (None,), []
        if "ingest_strategy FROM agencies" in sql:
            return ((self._ingest_strategy,) if self._ingest_strategy else None), []
        if sql.startswith("SELECT to_regclass("):
            return (analyze_mod.IN_FORCE_TABLE,), []
        return None, []


LEDGER_TOTAL = 50  # 41 rows with a dep_delay + 9 without


@pytest.fixture(autouse=True)
def refreshes(monkeypatch):
    """The places refresh analyze runs after its commit, stood in for: it reads
    every agency's stops, which FakeConn does not answer. Each call records
    how many commits the connection had seen."""
    calls: list[int] = []
    monkeypatch.setattr(analyze_mod.stop_places, "refresh", lambda conn: calls.append(conn.commits) or False)
    return calls


def test_analyze_refreshes_the_places_once_after_its_own_commit(refreshes):
    _noop_run()
    assert len(refreshes) == 1 and refreshes[0] >= 1


def _run(
    ledger,
    *,
    stored=None,
    ingest_strategy=None,
    has_static=False,
    pg_totals=(0, 0, 0),
    ch_tables=_STORE_TABLES,
    seeded=False,
):
    """Run `analyze`, returning the fakes.

    *ledger* is what ClickHouse answers (date, raw_samples, total_rows);
    *stored* is what agg_feed_health holds, defaulting to the same rows. Both
    hold no live-sourced row.
    *has_static* gives the agency a (row-less) static schedule, which the
    builders joining it — agg_stop_routes among them — need in order to run.
    The agency's tables stand as the last run recorded them under the current
    builders; *seeded* leaves it instead on the agency-wide fingerprint, whose
    tables seed at their versions of the switch (`_SEED_VERSIONS`).
    """
    conn = FakeConn(
        ledger_rows=stored if stored is not None else ledger,
        ingest_strategy=ingest_strategy,
        has_static=has_static,
        pg_totals=pg_totals,
    )
    static_parts = analyze_mod._static_parts(AGENCY_ID, conn, has_static)
    if seeded:
        conn._fingerprint = analyze_mod._legacy_fingerprint(ingest_strategy, static_parts)
    else:
        conn._states = analyze_mod.table_fingerprints(ingest_strategy, has_static, static_parts)
    ch = FakeClickHouse(ledger, tables=ch_tables)
    analyze(AGENCY_ID, conn, ch)
    return conn, ch


def _noop_run(**kw):
    """A run where the ledger already matches ClickHouse: no date needs rebuilding."""
    return _run([(LEDGER_DATE, LEDGER_SAMPLES, LEDGER_TOTAL)], **kw)


def _changed_run(**kw):
    """A run where one date gained rows since the last build."""
    return _run(
        [(LEDGER_DATE, LEDGER_SAMPLES + 1, LEDGER_TOTAL + 1)],
        stored=[(LEDGER_DATE, LEDGER_SAMPLES, LEDGER_TOTAL)],
        **kw,
    )


# ── The whole-history aggregates, finalized from ClickHouse's internal tables ──


def test_a_changed_run_finalizes_the_whole_history_tables_from_their_internal_tables_not_from_updates():
    """Reading `updates` for them would reread the agency's whole history."""
    _, ch = _changed_run()
    for table in ch_aggregates.WHOLE_HISTORY_TABLES:
        builds = [sql for sql, _ in ch.commands if sql.startswith(f"INSERT INTO {table}__work_a")]
        assert len(builds) == 1, (table, builds)
        source = ch_aggregates.whole_history_source(table)
        assert f"FROM {source}" in builds[0] and "FROM updates" not in builds[0], table


def test_a_noop_run_neither_purges_nor_rebuilds_a_whole_history_aggregate():
    """Skipping the build without skipping the purge would empty the table."""
    conn, ch = _noop_run()
    for table in ch_aggregates.WHOLE_HISTORY_TABLES:
        assert not [s for s in conn.executed if f"DELETE FROM {table}" in s], table
        assert not [s for s in conn.executed if f"INSERT INTO {table}" in s], table
        assert not [c for c in ch.commands if f"{table}__work_a" in c[0]], table
        # Read only by store checks' probes: its own totals, and once more when it
        # is an internal table's reference, the table covering its population.
        reads = [s for s in conn.executed if f"FROM {table} " in s and s.lstrip().startswith("SELECT")]
        (_, first), (_, second) = ch_aggregates.store_figures(table)
        probes = [f"SELECT count(*), coalesce({first}, 0)::bigint, coalesce({second}, 0)::bigint FROM {table} "]
        probes += [
            f"SELECT coalesce({e}, 0)::bigint FROM {r} " for r, _, e in ch_aggregates.REFERENCES.values() if r == table
        ]
        assert len(reads) == len(probes), (table, reads)
        assert all(s.startswith(tuple(probes)) for s in reads), reads


@pytest.mark.parametrize("table", ch_aggregates.WHOLE_HISTORY_TABLES)
def test_a_run_with_a_changed_date_replaces_a_whole_history_aggregate_whole(table):
    conn, _ = _changed_run()

    assert [s for s in conn.executed if f"DELETE FROM {table} WHERE agency_id = %s" in s and "date" not in s]


# ── The scans the ledger now speaks for ───────────────────────────────────


def test_a_noop_run_builds_no_stop_route_days():
    """They read every row the agency has, with no dep_delay filter. A run may
    skip them only because total_rows counts those same rows."""
    _, ch = _noop_run(has_static=True)
    assert ch.stop_route_days_builds() == []


def test_a_changed_date_rebuilds_its_stop_route_days_from_every_row_of_it():
    _, ch = _changed_run(has_static=True)
    fresh = [sql for sql in ch.stop_route_days_builds() if "FROM updates" in sql]
    assert len(fresh) == 1, ch.stop_route_days_builds()
    assert "dep_delay" not in fresh[0] and "day_start_0" in fresh[0]


# The scheduled headway's median reads the static schedule and nothing else.
_HEADWAY_MEDIAN = "PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY headway_sec) AS scheduled_headway_median_sec"


def test_a_noop_run_neither_purges_nor_rebuilds_the_scheduled_headway():
    """Every column it reads is in the fingerprint, which a run with no
    changed date has just matched."""
    conn, _ = _noop_run(has_static=True)
    assert not [s for s in conn.executed if "DELETE FROM agg_route_headway WHERE" in s]
    assert not [s for s in conn.executed if _HEADWAY_MEDIAN in s]


def test_a_run_with_a_changed_date_leaves_the_scheduled_headway_standing():
    """It reads the timetable alone, so a date gaining rows changes nothing in it."""
    conn, _ = _changed_run(has_static=True)
    assert not [s for s in conn.executed if "DELETE FROM agg_route_headway WHERE" in s]
    assert not [s for s in conn.executed if _HEADWAY_MEDIAN in s]


def test_a_changed_timetable_rebuilds_the_scheduled_headway_whole():
    ledger = [(LEDGER_DATE, LEDGER_SAMPLES, LEDGER_TOTAL)]
    conn = FakeConn(ledger_rows=ledger, has_static=True)
    current = analyze_mod.table_fingerprints(None, True, analyze_mod._static_parts(AGENCY_ID, conn, True))
    conn._states = current | {"agg_route_headway": "built under another timetable"}
    analyze(AGENCY_ID, conn, FakeClickHouse(ledger))
    assert [s for s in conn.executed if "DELETE FROM agg_route_headway WHERE agency_id = %s" in s]
    assert [s for s in conn.executed if _HEADWAY_MEDIAN in s]


def test_the_scheduled_headway_reads_only_fingerprinted_columns():
    """Pins the columns the skip relies on as a known-good snapshot of
    STATIC_DEPENDENCY_COLUMNS, not a check derived from the headway SQL
    itself -- a column the query reads that this snapshot omits would not
    fail this test."""
    from pipeline.static_content import STATIC_DEPENDENCY_COLUMNS as covered

    assert {"trip_id", "route_id", "service_id"} <= set(covered["static_trips"])
    assert {"trip_id", "stop_id", "departure_time"} <= set(covered["static_stop_times"])
    assert "route_id" in covered["static_routes"]
    assert "agg_route_headway" in analyze_mod._NOOP_SKIPPABLE_AGG_TABLES


@pytest.mark.parametrize("table", ["agg_service_delivered_daily", "agg_schedule_revision_daily"])
def test_the_delayless_readers_are_incremental_now(table):
    assert table in analyze_mod._INCREMENTAL_AGG_TABLES


def test_a_noop_run_issues_no_service_delivered_or_schedule_revision_scan():
    _, ch = _noop_run(ingest_strategy="static_join")
    assert ch.service_delivered_builds == []
    assert ch.schedule_revision_builds == []


def test_a_changed_run_scopes_service_delivered_and_schedule_revision_to_the_changed_dates():
    _, ch = _changed_run(ingest_strategy="static_join")
    assert ch.service_delivered_builds and ch.schedule_revision_builds
    filed_on = f"{static_archive.FILED_DATE_SQL} BETWEEN {{run_first:Date}} AND {{run_last:Date}}"
    for sql, params in ch.service_delivered_builds + ch.schedule_revision_builds:
        assert sql.count(filed_on) >= 1
        assert (params["run_first"], params["run_last"]) == (LEDGER_DATE, LEDGER_DATE)
    # Every FROM updates in the cancellation builder is bounded, not just the first.
    ((sd_sql, _),) = ch.service_delivered_builds
    assert sd_sql.count("FROM updates") == sd_sql.count(filed_on)


def test_a_date_that_lost_only_delayless_rows_is_rebuilt():
    """raw_samples stands still; only total_rows moved."""
    conn, ch = _run(
        [(LEDGER_DATE, LEDGER_SAMPLES, LEDGER_TOTAL - 9)],
        stored=[(LEDGER_DATE, LEDGER_SAMPLES, LEDGER_TOTAL)],
        has_static=True,
    )
    assert len([sql for sql in ch.stop_route_days_builds() if "FROM updates" in sql]) == 1
    assert [s for s in conn.executed if "DELETE FROM agg_feed_health WHERE agency_id = %s AND date = ANY(%s)" in s]


def test_a_ledger_without_total_rows_rebuilds_every_date():
    """A row written before the column existed cannot vouch for delay-less rows."""
    conn, _ = _run(
        [(LEDGER_DATE, LEDGER_SAMPLES, LEDGER_TOTAL)],
        stored=[(LEDGER_DATE, LEDGER_SAMPLES, None)],
    )
    for table in ch_aggregates.WHOLE_HISTORY_TABLES:
        assert f"DELETE FROM {table} WHERE agency_id = %s" in conn.executed, table
    assert [
        s for s in conn.executed if "DELETE FROM agg_daily_trend WHERE agency_id = %s" in s and "date = ANY" not in s
    ]


def _ledger_scans(ch) -> list[str]:
    return [sql for sql, _ in ch.queries if "raw_samples" in sql and "clamp_count" not in sql]


def test_a_run_that_rebuilds_every_table_skips_the_ledger_scan():
    """With no table's fingerprint matching, every table goes in full whatever
    the ledger says, so the full-history count would be thrown away."""
    ledger = [(LEDGER_DATE, LEDGER_SAMPLES, LEDGER_TOTAL)]
    conn = FakeConn(ledger_rows=ledger)
    ch = FakeClickHouse(ledger)
    analyze(AGENCY_ID, conn, ch)
    assert _ledger_scans(ch) == []


def test_seeding_vouches_only_for_the_versions_at_the_switch(monkeypatch):
    """An agency still on the agency-wide fingerprint was built by the
    builders of the switch. A table bumped since must rebuild on its first
    run, not be seeded as current."""
    import dataclasses

    from pipeline import agg_registry

    bumped = dataclasses.replace(
        agg_registry.TABLES["agg_hour_daily"], version=agg_registry.TABLES["agg_hour_daily"].version + 1
    )
    monkeypatch.setitem(agg_registry.TABLES, "agg_hour_daily", bumped)
    # A table still at its version of the switch, whatever it has been bumped to since.
    at_the_switch = dataclasses.replace(
        agg_registry.TABLES["agg_service_delivered_daily"],
        version=analyze_mod._SEED_VERSIONS["agg_service_delivered_daily"],
    )
    monkeypatch.setitem(agg_registry.TABLES, "agg_service_delivered_daily", at_the_switch)
    conn, ch = _noop_run(seeded=True)
    assert [s for s in conn.executed if "DELETE FROM agg_hour_daily WHERE agency_id = %s" in s] or [
        sql for sql, _ in ch.commands if sql.startswith("INSERT INTO agg_hour_daily__work_a")
    ]
    assert not [s for s in conn.executed if "DELETE FROM agg_service_delivered_daily" in s]


def test_the_ledger_query_counts_every_row_and_the_delay_rows_separately():
    _, ch = _noop_run()
    ledger_sql = next(sql for sql, _ in ch.queries if "raw_samples" in sql and "clamp_count" not in sql)
    assert "count() AS total_rows" in ledger_sql
    assert "countIf(dep_delay IS NOT NULL) AS raw_samples" in ledger_sql
    where = ledger_sql.split("GROUP BY")[0].split("WHERE")[1]
    assert "dep_delay" not in where, "a WHERE on dep_delay would hide delay-less rows from total_rows"


def test_feed_health_build_records_total_rows():
    _, ch = _changed_run()
    build_sql = next(sql for sql, _ in ch.queries if "clamp_count" in sql)
    assert "count() AS total_rows" in build_sql
    assert "dep_delay IS NOT NULL" not in build_sql.split("GROUP BY")[0].split("WHERE")[1]


def test_a_noop_run_still_records_this_build_in_agg_meta():
    """The record has to keep pace even when nothing was rebuilt: the
    fingerprint it carries is what the next run compares against."""
    conn, _ = _noop_run()

    assert [s for s in conn.executed if "INSERT INTO agg_meta" in s]


# ── The fingerprints that decide whether a table's dates may be trusted ──


def _fingerprints(**kw) -> dict[str, str]:
    return analyze_mod.table_fingerprints(kw.get("ingest_strategy"), False, [])


def test_every_tables_fingerprint_changes_when_the_plausibility_clamp_changes(monkeypatch):
    """The clamp decides which rows reach every aggregate, so moving it makes
    every already-built date wrong while no row anywhere changed."""
    before = _fingerprints()
    monkeypatch.setattr(analyze_mod, "MAX_PLAUSIBLE_DELAY_SEC", analyze_mod.MAX_PLAUSIBLE_DELAY_SEC + 1)
    after = _fingerprints()

    assert all(after[name] != before[name] for name in before)


def test_a_version_bump_changes_that_tables_fingerprint_alone(monkeypatch):
    import dataclasses

    from pipeline import agg_registry

    before = _fingerprints()
    bumped = dataclasses.replace(
        agg_registry.TABLES["agg_hour_daily"], version=agg_registry.TABLES["agg_hour_daily"].version + 1
    )
    monkeypatch.setitem(agg_registry.TABLES, "agg_hour_daily", bumped)
    after = _fingerprints()

    assert {name for name in before if after[name] != before[name]} == {"agg_hour_daily"}


def test_every_tables_fingerprint_changes_when_the_ingest_strategy_changes():
    """The strategy decides whether the RT-field aggregates are built at all,
    so an agency moving off static_join must not keep its old dates' rows."""
    before = _fingerprints(ingest_strategy="static_join")
    after = _fingerprints(ingest_strategy="gtfs_rt")

    assert all(after[name] != before[name] for name in before)


def test_a_strategy_change_alone_rebuilds_every_date():
    """No date gained a row, but the aggregates were built for another
    strategy: the old dates' service-delivered rows must not survive."""
    ledger = [(LEDGER_DATE, LEDGER_SAMPLES, LEDGER_TOTAL)]
    conn = FakeConn(ledger_rows=ledger, ingest_strategy="gtfs_rt")
    conn._fingerprint = analyze_mod._legacy_fingerprint("static_join", [])
    ch = FakeClickHouse(ledger)
    analyze(AGENCY_ID, conn, ch)

    for table in ch_aggregates.WHOLE_HISTORY_TABLES:
        assert f"DELETE FROM {table} WHERE agency_id = %s" in conn.executed, table
    assert [
        s
        for s in conn.executed
        if "DELETE FROM agg_service_delivered_daily WHERE agency_id = %s" in s and "ANY" not in s
    ]


def test_no_fingerprint_is_empty_without_a_static_schedule():
    """An agency with no schedule still has a clamp and a builder version to
    invalidate against; an empty value would leave it with neither."""
    assert all(_fingerprints().values())


# ── The ClickHouse-computed aggregates ───────────────────────────────────


def test_a_noop_run_writes_nothing_to_clickhouse():
    _, ch = _noop_run()
    assert ch.commands == []


def test_a_changed_run_recomputes_only_the_changed_date_and_carries_its_month_over():
    _, ch = _changed_run()
    tables = len(ch_aggregates.MONTHLY_TABLES)
    dedup = ch_aggregates.dedup_table(AGENCY_ID)
    start, end = filed_capture_span(LEDGER_DATE, LEDGER_DATE)
    day = {"run_first": LEDGER_DATE, "run_last": LEDGER_DATE, "day_start_0": start, "day_end_0": end}
    filled = [params for sql, params in ch.ch_agg_builds if sql.startswith(f"INSERT INTO {dedup} ")]
    carried = [params for sql, params in ch.ch_agg_builds if "NOT has({days:" in sql]
    recomputed = [params for sql, params in ch.ch_agg_builds if f"FROM {dedup}" in sql]
    assert filled == [{"agency_id": AGENCY_ID, **day}]
    assert carried == [{"agency_id": AGENCY_ID, "month": 202601, "days": [LEDGER_DATE]}] * tables
    # The stop tables also bind the schedule join: with no timetable loaded, one with nothing to join.
    # stop_route_days reads every `updates` row of the date itself, not the dedup.
    monthly = set(ch_aggregates.MONTHLY_TABLES) - {ch_aggregates.ROUTE_STOP_DAYS}
    stop_tables = ch_aggregates.STATIC_JOINED_TABLES & monthly
    no_join = static_archive.ScheduleJoin([], [], "").params()
    joined = [params for params in recomputed if no_join.keys() <= params.keys()]
    assert joined == [{"agency_id": AGENCY_ID, "days": [LEDGER_DATE], **no_join}] * len(stop_tables)
    unjoined = [params for params in recomputed if params not in joined]
    assert unjoined == [{"agency_id": AGENCY_ID, "days": [LEDGER_DATE]}] * (tables - len(stop_tables) - 1)
    raw = f"INSERT INTO {ch_aggregates.ROUTE_STOP_DAYS}__"
    fresh = [params for sql, params in ch.ch_agg_builds if sql.startswith(raw) and "FROM updates" in sql]
    assert fresh == [{"agency_id": AGENCY_ID, **day, **no_join}]
    assert len([sql for sql, _ in ch.commands if "REPLACE PARTITION (7, 202601)" in sql]) == tables


def test_a_store_disagreement_rebuilds_the_clickhouse_aggregates_whole_but_not_the_agency():
    conn, ch = _noop_run(pg_totals=(1, 1, 60))
    dedup = ch_aggregates.dedup_table(AGENCY_ID)
    assert len([sql for sql, _ in ch.ch_agg_builds if f"FROM {dedup}" in sql]) == len(ch_aggregates.MONTHLY_TABLES) - 1
    assert len(ch.stop_route_days_builds()) == 1
    for table in ch_aggregates.COPIED_TABLES:
        assert f"DELETE FROM {table} WHERE agency_id = %s" in conn.executed, table


def test_analyze_names_the_bootstrap_when_a_clickhouse_aggregate_table_is_missing():
    with pytest.raises(RuntimeError, match="make ch-bootstrap"):
        _noop_run(ch_tables=())


def _visit_scans(ch) -> list[str]:
    return [s for s in ch.streams if "visit_arr" in s]


def test_the_dated_slice_loads_no_capture_time():
    """No builder reading _analyze_visits needs a capture time, so its load leaves it out."""
    _, ch = _changed_run(ingest_strategy="static_join", has_static=True)
    dated = _visit_scans(ch)
    assert dated, "the changed run loaded no dated slice"
    assert not [s for s in dated if "last_captured_at" in s]


@pytest.mark.parametrize(
    ("ingest_strategy", "has_static"),
    [("aomori_regex", True), (None, True), ("static_join", False)],
)
def test_the_visit_slice_is_scanned_only_where_dwell_and_running_time_is_built(ingest_strategy, has_static):
    """The slice's readers, agg_route_daily_dwell_run and
    agg_route_segment_runtime, are built only for an agency with both an
    arrival-carrying feed and a schedule; any other never pays for the scan."""
    _, ch = _changed_run(ingest_strategy=ingest_strategy, has_static=has_static)
    assert _visit_scans(ch) == []


def test_the_seed_versions_stay_frozen_at_the_switch():
    """Every table stood at version 1 when per-table state replaced the
    agency-wide fingerprint. Raising an entry here alongside a registry bump
    would seed the bumped table as current instead of rebuilding it."""
    assert set(analyze_mod._SEED_VERSIONS.values()) == {1}

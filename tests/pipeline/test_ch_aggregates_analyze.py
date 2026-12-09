"""analyze builds the ClickHouse-computed aggregates and keeps the Postgres copy in step."""

from datetime import date, datetime

import pytest

from pipeline import analyze as analyze_mod
from pipeline import ch_aggregates
from pipeline.analyze import analyze
from pipeline.clickhouse import insert_updates
from tests.fixtures.synthetic_gtfs import ALL_PATTERNS, run_pattern
from tests.pipeline.ch_agg_helpers import (
    ch_rows,
    pg_rows,
    record_builds,
    seed_schedule,
    update_row,
    whole_history_rows,
    work_tables,
)
from tests.pipeline.ch_parity import legacy_rows, stored_rows

SEPT = 202609
OCT = 202610


def _dates(ch_client, pg_conn, agency_id: int, table: str) -> tuple[list[date], list[date]]:
    """The distinct dates *table* holds for the agency: (ClickHouse's, Postgres's)."""
    ch = ch_client.query(
        f"SELECT DISTINCT date FROM {table} WHERE agency_id = {{agency_id:Int32}} ORDER BY date",
        parameters={"agency_id": agency_id},
    ).result_rows
    with pg_conn.cursor() as cur:
        cur.execute(f"SELECT DISTINCT date FROM {table} WHERE agency_id = %s ORDER BY date", (agency_id,))
        pg = cur.fetchall()
    return [row[0] for row in ch], [row[0] for row in pg]


@pytest.mark.parametrize("pattern_fn", ALL_PATTERNS, ids=lambda fn: fn.__name__)
def test_clickhouse_holds_the_rows_postgres_serves(pattern_fn, tmp_path, pg_conn, agency_id, ch_client):
    run_pattern(pattern_fn(), tmp_path, pg_conn, agency_id, ch_client)
    for table in ch_aggregates.COPIED_TABLES:
        served = pg_rows(pg_conn, agency_id, table)
        assert served, f"{table}: nothing stored, so this would pass vacuously"
        assert ch_rows(ch_client, agency_id, table) == served, table


def test_a_changed_date_rebuilds_only_the_month_holding_it(pg_conn, agency_id, ch_client, monkeypatch):
    seed_schedule(pg_conn, agency_id, ["a", "b", "c"])
    insert_updates(
        ch_client,
        agency_id,
        [update_row(datetime(2026, 9, 14, 8, 0), "a", 60), update_row(datetime(2026, 10, 2, 8, 0), "b", 120)],
    )
    analyze(agency_id, pg_conn, ch_client)
    built = record_builds(monkeypatch)
    insert_updates(ch_client, agency_id, [update_row(datetime(2026, 10, 3, 8, 0), "c", 180)])
    analyze(agency_id, pg_conn, ch_client)

    assert built == [(table, [OCT]) for table in ch_aggregates.MONTHLY_TABLES]
    every_date = [date(2026, 9, 14), date(2026, 10, 2), date(2026, 10, 3)]
    for table in ch_aggregates.TABLES:
        assert _dates(ch_client, pg_conn, agency_id, table) == (every_date, every_date), table
        assert ch_rows(ch_client, agency_id, table) == pg_rows(pg_conn, agency_id, table), table
    assert work_tables(ch_client) == []


def test_a_month_whose_rows_are_gone_is_emptied_in_both_stores(pg_conn, agency_id, ch_client):
    seed_schedule(pg_conn, agency_id, ["a", "b"])
    september = update_row(datetime(2026, 9, 14, 8, 0), "a", 60)
    insert_updates(ch_client, agency_id, [september, update_row(datetime(2026, 10, 2, 8, 0), "b", 120)])
    analyze(agency_id, pg_conn, ch_client)
    ch_client.command("TRUNCATE TABLE updates")
    insert_updates(ch_client, agency_id, [september])
    analyze(agency_id, pg_conn, ch_client)
    for table in ch_aggregates.TABLES:
        assert _dates(ch_client, pg_conn, agency_id, table) == ([date(2026, 9, 14)], [date(2026, 9, 14)]), table


def test_a_table_clickhouse_lost_is_rebuilt_whole_without_rebuilding_the_agency(
    pg_conn, agency_id, ch_client, monkeypatch
):
    """A table that has just moved starts empty in ClickHouse while its Postgres
    copy holds the legacy rows. Only that table is rebuilt whole."""
    seed_schedule(pg_conn, agency_id, ["a", "b"])
    insert_updates(
        ch_client,
        agency_id,
        [update_row(datetime(2026, 9, 14, 8, 0), "a", 60), update_row(datetime(2026, 10, 2, 8, 0), "b", 120)],
    )
    analyze(agency_id, pg_conn, ch_client)
    served = {table: pg_rows(pg_conn, agency_id, table) for table in ch_aggregates.TABLES}
    for table in ch_aggregates.TABLES:
        ch_client.command(f"TRUNCATE TABLE {table}")
    built = record_builds(monkeypatch)

    analyze(agency_id, pg_conn, ch_client)  # the ledger says nothing changed

    assert built == [(table, [SEPT, OCT]) for table in ch_aggregates.TABLES]
    for table in ch_aggregates.TABLES:
        assert ch_rows(ch_client, agency_id, table) == pg_rows(pg_conn, agency_id, table) == served[table], table


def test_a_stop_seen_only_on_an_empty_route_code_is_copied_and_stays_settled(
    pg_conn, agency_id, ch_client, monkeypatch
):
    """Postgres splits '' into no element at all: the copy's re-sort and the reference
    check must still read that stop's one route, as the Postgres builder stored it."""
    seed_schedule(pg_conn, agency_id, ["a"])
    insert_updates(ch_client, agency_id, [update_row(datetime(2026, 9, 14, 8, 0), "a", 60, route_code="")])
    analyze(agency_id, pg_conn, ch_client)
    table = "agg_stop_routes"
    assert stored_rows(pg_conn, agency_id, table) == legacy_rows(pg_conn, ch_client, agency_id, table) != []
    built = record_builds(monkeypatch)
    analyze(agency_id, pg_conn, ch_client)  # nothing changed
    assert built == []


def test_a_table_the_agency_has_no_rows_for_is_not_rebuilt_on_every_run(pg_conn, agency_id, ch_client, monkeypatch):
    insert_updates(ch_client, agency_id, [update_row(datetime(2026, 9, 14, 8, 0), "a", 60, scheduled_time=None)])
    analyze(agency_id, pg_conn, ch_client)
    assert pg_rows(pg_conn, agency_id, "agg_hour_daily") == []
    assert pg_rows(pg_conn, agency_id, "agg_route_hour") == []
    assert pg_rows(pg_conn, agency_id, "agg_route_stats")
    built = record_builds(monkeypatch)
    finalized = _record_finalizes(monkeypatch)
    analyze(agency_id, pg_conn, ch_client)
    assert built == []
    assert finalized == []


def test_a_failed_build_leaves_both_stores_as_they_stood_and_no_work_table(pg_conn, agency_id, ch_client, monkeypatch):
    """The last table's build fails, after every earlier table's has finished:
    nothing was swapped, so every table stands in both stores."""
    insert_updates(ch_client, agency_id, [update_row(datetime(2026, 9, 14, 8, 0), "a", 60)])
    analyze(agency_id, pg_conn, ch_client)
    before = {t: (ch_rows(ch_client, agency_id, t), pg_rows(pg_conn, agency_id, t)) for t in ch_aggregates.TABLES}
    insert_updates(ch_client, agency_id, [update_row(datetime(2026, 9, 15, 8, 0), "c", 180)])
    real = ch_aggregates.select_sql

    def select_sql(table, month, days=None, source=None, **kwargs):
        if table == ch_aggregates.TABLES[-1]:
            raise RuntimeError("injected build failure")
        return real(table, month, days, source, **kwargs)

    monkeypatch.setattr(ch_aggregates, "select_sql", select_sql)
    with pytest.raises(RuntimeError, match="injected build failure"):
        analyze(agency_id, pg_conn, ch_client)

    after = {t: (ch_rows(ch_client, agency_id, t), pg_rows(pg_conn, agency_id, t)) for t in ch_aggregates.TABLES}
    assert after == before
    assert work_tables(ch_client) == []


def test_a_postgres_copy_that_disagrees_with_clickhouse_rolls_the_run_back(pg_conn, agency_id, ch_client, monkeypatch):
    seed_schedule(pg_conn, agency_id, ["a", "c"])
    insert_updates(ch_client, agency_id, [update_row(datetime(2026, 9, 14, 8, 0), "a", 60)])
    analyze(agency_id, pg_conn, ch_client)
    before = {table: pg_rows(pg_conn, agency_id, table) for table in ch_aggregates.COPIED_TABLES}
    # A new route, so every table changes: agg_stop_routes lists routes, not observations.
    insert_updates(ch_client, agency_id, [update_row(datetime(2026, 9, 15, 8, 0), "c", 180, route_code="R2")])
    real = ch_aggregates.rows_sql

    def rows_sql(table, agency, months):
        sql, params = real(table, agency, months)
        return sql + " LIMIT 0", params

    monkeypatch.setattr(ch_aggregates, "rows_sql", rows_sql)
    with pytest.raises(RuntimeError, match="does not match ClickHouse"):
        analyze(agency_id, pg_conn, ch_client)
    assert {table: pg_rows(pg_conn, agency_id, table) for table in ch_aggregates.COPIED_TABLES} == before

    monkeypatch.undo()
    analyze(agency_id, pg_conn, ch_client)  # the next run brings the two stores back together
    for table in ch_aggregates.COPIED_TABLES:
        assert ch_rows(ch_client, agency_id, table) == pg_rows(pg_conn, agency_id, table) != before[table], table


def test_an_incremental_run_recomputes_only_the_changed_dates(pg_conn, agency_id, ch_client, monkeypatch):
    insert_updates(
        ch_client,
        agency_id,
        [update_row(datetime(2026, 9, 14, 8, 0), "a", 60), update_row(datetime(2026, 10, 2, 8, 0), "b", 120)],
    )
    analyze(agency_id, pg_conn, ch_client)
    calls = []
    real = ch_aggregates.select_sql

    def select_sql(table, month, days=None, source=None, **kwargs):
        calls.append((table, month, days))
        return real(table, month, days, source, **kwargs)

    monkeypatch.setattr(ch_aggregates, "select_sql", select_sql)
    insert_updates(ch_client, agency_id, [update_row(datetime(2026, 10, 3, 8, 0), "c", 180)])
    analyze(agency_id, pg_conn, ch_client)

    assert sorted(calls) == sorted((table, OCT, [date(2026, 10, 3)]) for table in ch_aggregates.MONTHLY_TABLES)
    for table in ch_aggregates.TABLES:
        assert stored_rows(pg_conn, agency_id, table) == legacy_rows(pg_conn, ch_client, agency_id, table), table
        assert ch_rows(ch_client, agency_id, table) == pg_rows(pg_conn, agency_id, table), table


def test_a_rebuild_times_the_shared_dedup_apart_from_each_tables_build(pg_conn, agency_id, ch_client):
    insert_updates(ch_client, agency_id, [update_row(datetime(2026, 9, 14, 8, 0), "a", 60)])
    analyze(agency_id, pg_conn, ch_client)
    assert "ClickHouse dedup" in analyze_mod._step_ms
    for table in ch_aggregates.TABLES:
        assert f"{table}: ClickHouse build" in analyze_mod._step_ms, table


def test_a_counts_table_that_lost_its_rows_is_rebuilt_whole_before_finalizing(pg_conn, agency_id, ch_client):
    insert_updates(ch_client, agency_id, whole_history_rows())
    analyze(agency_id, pg_conn, ch_client)
    served = pg_rows(pg_conn, agency_id, "agg_route_hour_dow")
    assert served
    for month in (SEPT, OCT):
        ch_client.command(f"ALTER TABLE {ch_aggregates.COUNTS} DROP PARTITION ({int(agency_id)}, {month})")

    analyze(agency_id, pg_conn, ch_client)

    assert pg_rows(pg_conn, agency_id, "agg_route_hour_dow") == served
    assert ch_rows(ch_client, agency_id, "agg_route_hour_dow") == served


def test_an_incremental_run_recounts_one_month_and_finalizes_over_all(pg_conn, agency_id, ch_client, monkeypatch):
    insert_updates(ch_client, agency_id, whole_history_rows())
    analyze(agency_id, pg_conn, ch_client)
    later = update_row(datetime(2026, 10, 2, 9, 0), "w11", 3, scheduled_time="07:05:00", route_code="WH")
    insert_updates(ch_client, agency_id, [later])
    built = record_builds(monkeypatch)

    analyze(agency_id, pg_conn, ch_client)

    assert (ch_aggregates.COUNTS, [OCT]) in built
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT dow, samples, sum_delay_sec FROM agg_route_hour_dow WHERE agency_id = %s ORDER BY dow, hour",
            (agency_id,),
        )
        assert cur.fetchall() == [(1, 2, 121), (5, 3, 6), (7, 2, 150), (7, 1, -30)]


def test_a_run_with_nothing_changed_leaves_the_whole_history_tables_unbuilt(pg_conn, agency_id, ch_client, monkeypatch):
    insert_updates(ch_client, agency_id, whole_history_rows())
    analyze(agency_id, pg_conn, ch_client)
    calls: list = []
    monkeypatch.setattr(ch_aggregates, "build_whole_history", lambda *a, **k: calls.append(a))

    analyze(agency_id, pg_conn, ch_client)

    assert calls == []


def _record_finalizes(monkeypatch) -> list[list[str]]:
    """Record the tables of every ch_aggregates.build_whole_history call, while still building."""
    calls: list[list[str]] = []
    real = ch_aggregates.build_whole_history

    def build_whole_history(ch, agency_id, tables, *args, **kwargs):
        calls.append(list(tables))
        real(ch, agency_id, tables, *args, **kwargs)

    monkeypatch.setattr(ch_aggregates, "build_whole_history", build_whole_history)
    return calls


def test_whole_history_tables_clickhouse_lost_are_finalized_again_without_recounting(
    pg_conn, agency_id, ch_client, monkeypatch
):
    """The first run after they move: ClickHouse holds no rows while their Postgres
    copies hold the legacy ones, and the counts agree. Only those tables are rebuilt,
    from the counts as they stand."""
    insert_updates(ch_client, agency_id, whole_history_rows())
    analyze(agency_id, pg_conn, ch_client)
    lost = ("agg_route_stats", "agg_route_hour")
    served = {table: pg_rows(pg_conn, agency_id, table) for table in lost}
    for table in lost:
        ch_client.command(f"TRUNCATE TABLE {table}")
    built = record_builds(monkeypatch)
    finalized = _record_finalizes(monkeypatch)

    analyze(agency_id, pg_conn, ch_client)  # the ledger says nothing changed

    assert built == []
    assert finalized == [list(lost)]
    for table in lost:
        assert served[table]
        assert ch_rows(ch_client, agency_id, table) == pg_rows(pg_conn, agency_id, table) == served[table], table


def _route_daily(pg_conn, agency_id: int) -> list[tuple]:
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT date, samples, sum_delay_sec FROM agg_route_daily WHERE agency_id = %s ORDER BY date", (agency_id,)
        )
        return cur.fetchall()


def test_a_departure_predicted_before_the_cutover_is_rebuilt_on_its_own_day_when_only_the_day_before_changes(
    pg_conn, agency_id, ch_client
):
    """A stop scheduled at 04:05 on 1 October is filed under that day, in
    October, however much of it was predicted from 30 September's service
    day, in September. A run whose only changed date is 30 September, by the
    readings its rows count under, still rebuilds 1 October, the day those
    readings are filed under, and leaves September without a row."""
    first = update_row(datetime(2026, 10, 1, 4, 6), "a", 60, scheduled_time="04:05:00", scheduled_sec=4 * 3600 + 5 * 60)
    insert_updates(ch_client, agency_id, [first])
    analyze(agency_id, pg_conn, ch_client)
    october = date(2026, 10, 1)
    assert _route_daily(pg_conn, agency_id) == [(october, 1, 60)]

    predicted = [
        update_row(datetime(2026, 10, 1, 3, 58), "a", 0, scheduled_time="04:05:00", scheduled_sec=4 * 3600 + 5 * 60),
        update_row(
            datetime(2026, 10, 1, 3, 58),
            "a",
            30,
            scheduled_time="04:07:00",
            scheduled_sec=4 * 3600 + 7 * 60,
            stop_sequence=2,
        ),
    ]
    insert_updates(ch_client, agency_id, predicted)
    analyze(agency_id, pg_conn, ch_client)
    assert _route_daily(pg_conn, agency_id) == [(october, 2, 90)]
    for table in ch_aggregates.TABLES:
        assert date(2026, 9, 30) not in _dates(ch_client, pg_conn, agency_id, table)[1], table
        assert ch_rows(ch_client, agency_id, table) == pg_rows(pg_conn, agency_id, table), table

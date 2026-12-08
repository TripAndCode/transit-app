import os
from datetime import date

import clickhouse_connect
import pytest

from db.clickhouse.bootstrap import apply_schema


def _ch_test_client():
    return clickhouse_connect.get_client(
        host="localhost",
        port=int(os.environ.get("CLICKHOUSE_TEST_PORT", "8124")),
        username="transit",
        password="transit",
        database="transit_test",
    )


@pytest.mark.skipif(os.environ.get("RUN_CH_INTEGRATION") != "1", reason="requires `make ch-test`")
def test_apply_schema_creates_updates_table():
    client = _ch_test_client()
    client.command("DROP TABLE IF EXISTS updates")
    apply_schema(client)
    result = client.query("DESCRIBE TABLE updates")
    columns = [row[0] for row in result.result_rows]
    assert columns == [
        "agency_id",
        "captured_at",
        "file_name",
        "trip_id",
        "service_type",
        "scheduled_time",
        "route_code",
        "stop_sequence",
        "dep_delay",
        "scheduled_sec",
        "stop_id",
        "arr_delay",
        "schedule_relationship_trip",
        "schedule_relationship_stop",
        "feed_timestamp",
        "static_version_id",
    ]
    # idempotent re-apply must not raise
    apply_schema(client)
    client.close()


@pytest.mark.skipif(os.environ.get("RUN_CH_INTEGRATION") != "1", reason="requires `make ch-test`")
def test_apply_schema_creates_updates_live_beside_updates():
    """`updates_live` carries exactly `updates`' columns, so promotion copies by
    name, and a TTL, so a day nobody promoted cannot grow it without bound."""
    client = _ch_test_client()
    client.command("DROP TABLE IF EXISTS updates_live")
    client.command("DROP TABLE IF EXISTS updates")
    apply_schema(client)

    def describe(table):
        return [(r[0], r[1]) for r in client.query(f"DESCRIBE TABLE {table}").result_rows]

    assert describe("updates_live") == describe("updates")
    partition_key, sorting_key, engine_full = client.query(
        "SELECT partition_key, sorting_key, engine_full FROM system.tables "
        "WHERE database = currentDatabase() AND name = 'updates_live'"
    ).result_rows[0]
    assert partition_key == "toYYYYMMDD(captured_at)"
    assert sorting_key == "agency_id, captured_at, route_code, trip_id, stop_sequence"
    assert "TTL toDateTime(captured_at) + toIntervalDay(3)" in engine_full
    apply_schema(client)  # idempotent
    client.close()


@pytest.mark.skipif(os.environ.get("RUN_CH_INTEGRATION") != "1", reason="requires `make ch-test`")
def test_apply_schema_backfills_new_columns_on_pre_existing_table():
    """apply_schema must reach a table that already existed before its newest
    nullable columns (scheduled_sec, stop_id, arr_delay,
    schedule_relationship_trip, schedule_relationship_stop, feed_timestamp,
    static_version_id) were added to schema.sql -- CREATE TABLE IF NOT EXISTS
    is a no-op against such a table, so without a dedicated ADD COLUMN step,
    insert_updates' column_names=UPDATE_COLUMNS (which now names all of them)
    would have ClickHouse reject its entire batch -- not just the new
    fields -- the moment it ran against a table nobody had manually migrated.
    """
    client = _ch_test_client()
    client.command("DROP TABLE IF EXISTS updates")
    # Recreate the OLD (pre-these-columns) 9-column shape directly, bypassing
    # apply_schema/schema.sql entirely, so this test proves the ADD COLUMN
    # step -- not CREATE TABLE IF NOT EXISTS -- is what reaches this table.
    client.command(
        """
        CREATE TABLE updates (
            agency_id      UInt16,
            captured_at    DateTime64(0, 'UTC'),
            file_name      LowCardinality(String),
            trip_id        LowCardinality(String),
            service_type   LowCardinality(Nullable(String)),
            scheduled_time LowCardinality(Nullable(String)),
            route_code     LowCardinality(Nullable(String)),
            stop_sequence  UInt16,
            dep_delay      Nullable(Int32)
        ) ENGINE = MergeTree
        PARTITION BY toYYYYMM(captured_at)
        ORDER BY (agency_id, captured_at, route_code, trip_id, stop_sequence)
        SETTINGS allow_nullable_key = 1
        """
    )
    old_columns = [
        "agency_id",
        "captured_at",
        "file_name",
        "trip_id",
        "service_type",
        "scheduled_time",
        "route_code",
        "stop_sequence",
        "dep_delay",
    ]
    client.insert(
        "updates",
        [(1, "2026-01-01T10:00:00Z", "f1.pb", "T1", "weekday", "10:00", "R1", 1, 30)],
        column_names=old_columns,
    )

    apply_schema(client)

    result = client.query("DESCRIBE TABLE updates")
    columns = [row[0] for row in result.result_rows]
    assert columns == [
        "agency_id",
        "captured_at",
        "file_name",
        "trip_id",
        "service_type",
        "scheduled_time",
        "route_code",
        "stop_sequence",
        "dep_delay",
        "scheduled_sec",
        "stop_id",
        "arr_delay",
        "schedule_relationship_trip",
        "schedule_relationship_stop",
        "feed_timestamp",
        "static_version_id",
    ]

    # The pre-existing row's old columns survive untouched; the new columns
    # backfill as NULL for it (ADD COLUMN is metadata-only, it does not
    # rewrite existing parts with a real value).
    rows = client.query(
        "SELECT agency_id, trip_id, dep_delay, scheduled_sec, stop_id, arr_delay, "
        "schedule_relationship_trip, schedule_relationship_stop, feed_timestamp, static_version_id "
        "FROM updates"
    ).result_rows
    assert rows == [(1, "T1", 30, None, None, None, None, None, None, None)]

    # Idempotent: a table that already has the new columns must not raise.
    apply_schema(client)
    client.close()


@pytest.mark.skipif(os.environ.get("RUN_CH_INTEGRATION") != "1", reason="requires `make ch-test`")
def test_apply_schema_adds_new_aggregate_columns_to_a_pre_existing_table():
    """A build creates its work table `AS` the live aggregate and inserts by
    its spec's columns, so apply_schema must reach an aggregate created
    before its newest columns. A row built before them reads NULL: not
    counted, never zero."""
    client = _ch_test_client()
    try:
        _assert_new_aggregate_columns_reach_an_old_table(client)
    finally:
        # Later tests build into this table, so it leaves in the current shape.
        client.command("DROP TABLE IF EXISTS agg_route_stop_daily")
        apply_schema(client)
        client.close()


def _assert_new_aggregate_columns_reach_an_old_table(client) -> None:
    client.command("DROP TABLE IF EXISTS agg_route_stop_daily")
    # The shape before the on-time counts, created directly so this test
    # proves the ADD COLUMN step, not CREATE TABLE IF NOT EXISTS, reaches it.
    client.command(
        """
        CREATE TABLE agg_route_stop_daily (
            agency_id    Int32,
            route_code   String,
            stop_id      String,
            date         Date,
            service_type String,
            time_band    String,
            delay_sum    Int64,
            samples      Int64
        ) ENGINE = MergeTree
        PARTITION BY (agency_id, toYYYYMM(date))
        ORDER BY (agency_id, route_code, stop_id, date, service_type, time_band)
        """
    )
    old_columns = ["agency_id", "route_code", "stop_id", "date", "service_type", "time_band", "delay_sum", "samples"]
    client.insert(
        "agg_route_stop_daily",
        [(1, "R1", "S1", date(2026, 1, 1), "", "morning", 60, 2)],
        column_names=old_columns,
    )

    apply_schema(client)

    new_columns = ["on_time_count", "late5_count", "early_count"]
    columns = [row[0] for row in client.query("DESCRIBE TABLE agg_route_stop_daily").result_rows]
    assert columns == old_columns + new_columns
    assert client.query(f"SELECT {', '.join(new_columns)} FROM agg_route_stop_daily").result_rows == [
        (None, None, None)
    ]

    apply_schema(client)  # idempotent

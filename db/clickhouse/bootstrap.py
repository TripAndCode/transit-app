"""Applies db/clickhouse/schema.sql, which creates the app's persistent
ClickHouse tables: the observation tables (`updates`, `updates_live`), the
aggregate and internal tables pipeline.ch_aggregates computes (its
ALL_TABLES), and the timetable archive pipeline.static_archive keeps
(`static_stop_times_archive`, `static_schedule_archive`, `static_version_map`,
`static_version_spans`, `static_calendar_archive`), and the rows analyze
wrote refiled pipeline.refiled keeps (`updates_filed`,
`updates_filed_dates`). The work tables built
and dropped during a run are not here. analyze refuses to run while any
table in ALL_TABLES or the archive is missing, and load_static while the
archive is, so this is also how a store gets them.

Every statement is CREATE TABLE IF NOT EXISTS, so re-applying is idempotent
and there is no migration chain. It creates a missing table and leaves an
existing one as it is. The changes it makes to existing tables are the
nullable-column self-heals below: one reaches the tables with `updates`'
columns (_UPDATES_SHAPED_TABLES), the other the aggregates that gained a
column after they were first created (_NEW_AGGREGATE_COLUMNS). Any other
change to an existing table's shape is a deliberate manual step, like the
type migration described next.

NOTE: the live dev ClickHouse instance (a large, real-data `updates` table)
predates the trip_id/scheduled_time LowCardinality change in schema.sql and
still has the old String/Nullable(String) types — CREATE TABLE IF NOT EXISTS
only affects newly created tables (fresh dev setups, CI, future prod), it
does NOT alter the existing live table's column *types*. Migrating those
would need a separate, deliberate one-time run of:
    ALTER TABLE updates MODIFY SETTING allow_nullable_key = 1;
    ALTER TABLE updates
        MODIFY COLUMN trip_id LowCardinality(String),
        MODIFY COLUMN scheduled_time LowCardinality(Nullable(String)),
        MODIFY COLUMN route_code LowCardinality(Nullable(String))
(this rewrites all existing parts) — intentionally not automated here. The
`MODIFY SETTING` must run first: route_code sits in the table's ORDER BY, and
ClickHouse rejects a Nullable sort-key column while `allow_nullable_key` is
off.

route_code is Nullable because Postgres's `updates.route_code` was nullable
(migration 0006 dropped its NOT NULL) — both the static_join and aomori_regex
ingest strategies can produce a row with no resolvable route. A non-nullable
column here would reject those rows outright (DataError on insert), silently
losing whole files instead of the row-level gap Postgres tolerated.

Adding a brand-new nullable column (e.g. scheduled_sec, stop_id, arr_delay,
schedule_relationship_trip, schedule_relationship_stop, feed_timestamp,
static_version_id) is different from the type-migration case above:
apply_schema runs an `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` for each
entry in _NEW_NULLABLE_COLUMNS on every call, unconditionally, alongside the
CREATE TABLE IF NOT EXISTS. That statement is idempotent (a no-op once the
column exists) and metadata-only against ClickHouse's MergeTree engine (it
does not rewrite existing parts, unlike the MODIFY COLUMN migration above),
so it's safe to run against a table that already has the column, a table
that doesn't yet, or a table this call is creating from scratch in the same
breath. This is what keeps insert_updates' `column_names=UPDATE_COLUMNS`
working against an already-bootstrapped `updates` table: ClickHouse rejects
an INSERT's entire batch (not just the unrecognized field) if any named
column doesn't exist on the target table, so a schema.sql column added after
`updates` was first created must reach every existing table, not just
brand-new ones.

An aggregate column added the same way follows the same rule for the same
reason: pipeline.ch_aggregates builds its work table `AS` the live one and
inserts by its spec's column names, so the live table must already carry
every column the spec names. Such a column is Nullable. A row built before
the column existed reads NULL, which a reader takes as "not counted", never
as zero.
"""

import pathlib

SCHEMA_PATH = pathlib.Path(__file__).parent / "schema.sql"

# Columns added to `updates` after it was first widely created, each as a
# (name, type) pair. Kept in sync with schema.sql's own CREATE TABLE column
# list by hand (see that file for the authoritative declaration) — this list
# only exists to reach a table that already existed before the column was
# added; a table created fresh from CREATE TABLE IF NOT EXISTS already has
# every column schema.sql declares.
_NEW_NULLABLE_COLUMNS = [
    ("scheduled_sec", "Nullable(Int32)"),
    ("stop_id", "LowCardinality(Nullable(String))"),
    ("arr_delay", "Nullable(Int32)"),
    ("schedule_relationship_trip", "Nullable(UInt8)"),
    ("schedule_relationship_stop", "Nullable(UInt8)"),
    ("feed_timestamp", "Nullable(UInt64)"),
    ("static_version_id", "LowCardinality(Nullable(String))"),
]


# Columns added to an aggregate table after it was first created, per table.
# schema.sql's CREATE declares them too. A row built before the column reads
# NULL until analyze rebuilds its date; a date below the retention floor is
# never rebuilt and stays NULL.
_NEW_AGGREGATE_COLUMNS = {
    "agg_route_stop_daily": [
        ("on_time_count", "Nullable(Int64)"),
        ("late5_count", "Nullable(Int64)"),
        ("early_count", "Nullable(Int64)"),
    ],
}


# The tables with every `updates` column: the observation tables, and
# `updates_filed`, which keeps each beside its filed ones. A column added to
# `updates` reaches each.
_UPDATES_SHAPED_TABLES = ("updates", "updates_live", "updates_filed")


def apply_schema(client) -> None:
    """Run every `;`-separated statement in schema.sql against *client*, then
    ensure every column in _NEW_NULLABLE_COLUMNS exists on each of
    _UPDATES_SHAPED_TABLES, and every column in _NEW_AGGREGATE_COLUMNS on its
    table. `updates_live` is created `AS updates`, so it inherits whatever
    shape `updates` has at that moment, and `updates_filed` declares the
    columns `updates` had when it was added; both need the same self-healing
    step (see module docstring for why that step runs even when CREATE TABLE
    IF NOT EXISTS is a no-op).
    """
    sql = SCHEMA_PATH.read_text()
    for statement in filter(None, (s.strip() for s in sql.split(";"))):
        client.command(statement)
    for table in _UPDATES_SHAPED_TABLES:
        for column, col_type in _NEW_NULLABLE_COLUMNS:
            client.command(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {col_type}")
    for table, columns in _NEW_AGGREGATE_COLUMNS.items():
        for column, col_type in columns:
            client.command(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {col_type}")

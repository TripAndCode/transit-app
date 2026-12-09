-- NOTE: the live dev ClickHouse instance (a large, real-data `updates` table)
-- predates the trip_id/scheduled_time LowCardinality change below and still
-- has the old String/Nullable(String) types — see db/clickhouse/bootstrap.py
-- for the one-time ALTER TABLE needed to migrate it (a separate, deliberate
-- action, not something apply_schema does automatically). Every nullable
-- column added below since (scheduled_sec onward) does NOT need that manual
-- step: apply_schema's _NEW_NULLABLE_COLUMNS self-heals a pre-existing table
-- via idempotent ADD COLUMN IF NOT EXISTS (see bootstrap.py).
CREATE TABLE IF NOT EXISTS updates (
    agency_id      UInt16,
    captured_at    DateTime64(0, 'UTC'),
    file_name      LowCardinality(String),
    trip_id        LowCardinality(String),
    service_type   LowCardinality(Nullable(String)),
    scheduled_time LowCardinality(Nullable(String)),
    route_code     LowCardinality(Nullable(String)),
    stop_sequence  UInt16,
    dep_delay      Nullable(Int32),
    -- Raw seconds-since-service-day-start, e.g. 91800 for a GTFS
    -- "25:30:00" post-midnight-continuation departure_time. Unlike
    -- scheduled_time (a same-day "HH:MM[:SS]" string that has no way to
    -- represent an hour >= 24), scheduled_sec holds a value for those rows
    -- too instead of the ingest strategy having to drop them. NULL when
    -- departure_time itself didn't parse as a time at all (empty/malformed).
    scheduled_sec  Nullable(Int32),
    -- RT-sourced optional fields, written only by ingest strategies that can
    -- carry them (pipeline.strategies.static_join.RT_INGEST_STRATEGIES) and
    -- NULL for any feed that doesn't send the underlying protobuf field.
    -- Service delivered, dwell/running time, headway quality and schedule
    -- realism read them, each trusting an agency's rows only once that
    -- agency's own feed holds a live verdict in Postgres
    -- rt_field_coverage_probes (static_join.rt_field_coverage_confirmed). An
    -- agency whose feed can't carry them is shown at the basic capability
    -- tier (pipeline.reports.capability.capability_tier).
    stop_id                    LowCardinality(Nullable(String)),
    arr_delay                  Nullable(Int32),
    schedule_relationship_trip Nullable(UInt8),
    schedule_relationship_stop Nullable(UInt8),
    feed_timestamp             Nullable(UInt64),
    -- static_trips.static_version_id (the loaded GTFS static zip's filename
    -- stem, e.g. "gtfs_static_20260101") for the static feed version this RT
    -- row's static_join matched against. NULL when the JOIN missed (no
    -- matching static_trips row) or for ingest strategies that don't join
    -- static data at all (e.g. aomori_regex.py).
    static_version_id LowCardinality(Nullable(String))
) ENGINE = MergeTree
PARTITION BY toYYYYMM(captured_at)
ORDER BY (agency_id, captured_at, route_code, trip_id, stop_sequence)
-- route_code sits in the sort key AND is Nullable (Postgres's updates.route_code
-- was nullable — migration 0006 — because static_join/aomori_regex can both
-- produce a row with no resolvable route). ClickHouse rejects a nullable
-- sort-key column unless this setting is on, and the null-map overhead here
-- is small next to a NOT NULL column that silently drops rows on insert.
SETTINGS allow_nullable_key = 1;

-- Realtime observations only: the collector push and ingest_live write here,
-- and nothing else does. `updates` receives each closed JST day from this
-- table by daily promotion (pipeline/promote.py), so it and every aggregate
-- hold closed days only. Same columns as `updates`, because promotion copies
-- by column name. Daily partitions, and a TTL that holds today, yesterday and
-- one day of slack for a late promotion. A day still here when its TTL
-- passes is gone.
CREATE TABLE IF NOT EXISTS updates_live AS updates
ENGINE = MergeTree
PARTITION BY toYYYYMMDD(captured_at)
ORDER BY (agency_id, captured_at, route_code, trip_id, stop_sequence)
TTL toDateTime(captured_at) + INTERVAL 3 DAY DELETE
SETTINGS allow_nullable_key = 1;

-- Aggregates computed in ClickHouse by pipeline/ch_aggregates.py. Each has the
-- columns and types of the Postgres table of the same name, which holds the copy
-- the API reads. One partition per agency and month of service date, the unit a
-- run replaces.
CREATE TABLE IF NOT EXISTS agg_hour_daily (
    agency_id     Int32,
    date          Date,
    hour          Int16,
    avg_min       Decimal(18, 2),
    samples       Int32,
    sum_delay_sec Int64
) ENGINE = MergeTree
PARTITION BY (agency_id, toYYYYMM(date))
ORDER BY (agency_id, date, hour);

CREATE TABLE IF NOT EXISTS agg_route_band_daily (
    agency_id     Int32,
    date          Date,
    route_code    String,
    time_band     String,
    samples       Int32,
    sum_delay_sec Int64,
    sum_late_sec  Int64
) ENGINE = MergeTree
PARTITION BY (agency_id, toYYYYMM(date))
ORDER BY (agency_id, date, route_code, time_band);

CREATE TABLE IF NOT EXISTS agg_stop_hour_daily (
    agency_id     Int32,
    stop_id       String,
    date          Date,
    hour          Int16,
    samples       Int32,
    sum_delay_sec Int64,
    on_time_count Int32,
    late5_count   Int32,
    early_count   Int32
) ENGINE = MergeTree
PARTITION BY (agency_id, toYYYYMM(date))
ORDER BY (agency_id, stop_id, date, hour);

CREATE TABLE IF NOT EXISTS agg_stop_departures_daily (
    agency_id      Int32,
    stop_id        String,
    date           Date,
    scheduled_secs Array(Int32),
    dep_delays     Array(Int32)
) ENGINE = MergeTree
PARTITION BY (agency_id, toYYYYMM(date))
ORDER BY (agency_id, stop_id, date);

-- agg_stop_departures_daily's departures one row each, kept with the trip and
-- the call they belong to, so a trip's calls on a service date can be read
-- together. ClickHouse only and read directly, never copied. Sorted by trip
-- because a reader asks for a set of trips.
CREATE TABLE IF NOT EXISTS trip_departures (
    agency_id     Int32,
    date          Date,
    trip_id       String,
    stop_sequence Int32,
    stop_id       String,
    scheduled_sec Int32,
    dep_delay     Int32
) ENGINE = MergeTree
PARTITION BY (agency_id, toYYYYMM(date))
ORDER BY (agency_id, trip_id, date, stop_sequence);

CREATE TABLE IF NOT EXISTS agg_stop_daily (
    agency_id    Int32,
    stop_id      String,
    date         Date,
    service_type String,
    time_band    String,
    delay_sum    Int64,
    samples      Int32
) ENGINE = MergeTree
PARTITION BY (agency_id, toYYYYMM(date))
ORDER BY (agency_id, stop_id, date, service_type, time_band);

CREATE TABLE IF NOT EXISTS agg_route_stop_daily (
    agency_id     Int32,
    route_code    String,
    stop_id       String,
    date          Date,
    service_type  String,
    time_band     String,
    delay_sum     Int64,
    samples       Int64,
    on_time_count Nullable(Int64),
    late5_count   Nullable(Int64),
    early_count   Nullable(Int64)
) ENGINE = MergeTree
PARTITION BY (agency_id, toYYYYMM(date))
ORDER BY (agency_id, route_code, stop_id, date, service_type, time_band);

CREATE TABLE IF NOT EXISTS agg_daily_trend (
    agency_id     Int32,
    date          Date,
    route_code    String,
    service_type  String,
    avg_min       Float32,
    samples       Int32,
    sum_delay_sec Int64,
    sum_late_sec  Int64
) ENGINE = MergeTree
PARTITION BY (agency_id, toYYYYMM(date))
ORDER BY (agency_id, date, route_code, service_type);

CREATE TABLE IF NOT EXISTS agg_route_daily (
    agency_id       Int32,
    date            Date,
    route_code      String,
    service_type    String,
    avg_delay_sec   Int32,
    worst_delay_sec Int32,
    trips_observed  Int32,
    samples         Int32,
    last_seen_at    DateTime64(0, 'UTC'),
    sum_delay_sec   Int64
) ENGINE = MergeTree
PARTITION BY (agency_id, toYYYYMM(date))
ORDER BY (agency_id, date, route_code, service_type);

CREATE TABLE IF NOT EXISTS agg_route_daily_dist (
    agency_id     Int32,
    date          Date,
    route_code    String,
    service_type  String,
    samples       Int32,
    sum_delay_sec Int64,
    on_time_count Int32,
    late5_count   Int32,
    hist          Array(Int32)
) ENGINE = MergeTree
PARTITION BY (agency_id, toYYYYMM(date))
ORDER BY (agency_id, date, route_code, service_type);

-- The exact delay distribution behind the whole-history aggregates: per agency,
-- service date, route, typed service and scheduled time, one row per dep_delay
-- value with the number of stop events that took it. ClickHouse only, never
-- copied. Month partitions like the date-keyed tables, so a run recounts only
-- the dates it touches and the whole-history tables are finalized from these
-- counts instead of from all of `updates`.
CREATE TABLE IF NOT EXISTS route_delay_counts (
    agency_id     Int32,
    date          Date,
    route_code    String,
    service_type  String,
    scheduled_sec Nullable(Int32),
    dep_delay     Int32,
    samples       Int32,
    sum_delay_sec Int64
) ENGINE = MergeTree
PARTITION BY (agency_id, toYYYYMM(date))
ORDER BY (agency_id, date, route_code, service_type, scheduled_sec, dep_delay)
SETTINGS allow_nullable_key = 1;

-- Whole-history aggregates, finalized from route_delay_counts. One partition per
-- agency, replaced whole by a run that changed anything.
CREATE TABLE IF NOT EXISTS agg_route_stats (
    agency_id      Int32,
    route_code     String,
    service_type   String,
    avg_min        Float32,
    p50_min        Float32,
    p90_min        Float32,
    late_5min_plus Int32,
    on_time_pct    Float32,
    late5_pct      Float32,
    samples        Int32,
    sum_delay_sec  Int64
) ENGINE = MergeTree
PARTITION BY agency_id
ORDER BY (agency_id, route_code, service_type);

-- scheduled_time is written HH:MM:SS, the text form of the Postgres `time` it is copied into.
CREATE TABLE IF NOT EXISTS agg_route_hour (
    agency_id      Int32,
    route_code     String,
    service_type   String,
    scheduled_time String,
    avg_min        Float32,
    p50_min        Float32,
    p90_min        Float32,
    samples        Int32,
    sum_delay_sec  Int64
) ENGINE = MergeTree
PARTITION BY agency_id
ORDER BY (agency_id, route_code, service_type, scheduled_time);

CREATE TABLE IF NOT EXISTS agg_route_hour_dow (
    agency_id     Int32,
    route_code    String,
    service_type  String,
    dow           Int16,
    hour          Int16,
    avg_min       Float32,
    samples       Int32,
    sum_delay_sec Int64
) ENGINE = MergeTree
PARTITION BY agency_id
ORDER BY (agency_id, route_code, service_type, dow, hour);

-- The distinct (stop, route) pairs each service date observed, from every
-- `updates` row with a route, delay or not, joined to the mirrored schedule.
-- ClickHouse only. agg_stop_routes is finalized from it.
CREATE TABLE IF NOT EXISTS stop_route_days (
    agency_id  Int32,
    date       Date,
    stop_id    String,
    route_code String
) ENGINE = MergeTree
PARTITION BY (agency_id, toYYYYMM(date))
ORDER BY (agency_id, date, stop_id, route_code);

-- route_codes is byte-sorted here. The Postgres copy re-sorts it in Postgres's collation.
CREATE TABLE IF NOT EXISTS agg_stop_routes (
    agency_id   Int32,
    stop_id     String,
    route_codes String
) ENGINE = MergeTree
PARTITION BY agency_id
ORDER BY (agency_id, stop_id);

-- Every timetable an agency has loaded, for the aggregates that join a day to
-- the timetable its rows were ingested against. Keyed by content, not by
-- version name, so a reload of the same content under a new name adds nothing
-- here. One partition per agency and content, written whole by a swap.
CREATE TABLE IF NOT EXISTS static_stop_times_archive (
    agency_id      Int32,
    content_hash   LowCardinality(String),
    trip_id        String,
    stop_sequence  Int32,
    stop_id        String,
    arrival_time   Nullable(String),
    departure_time Nullable(String)
) ENGINE = MergeTree
PARTITION BY (agency_id, content_hash)
ORDER BY (agency_id, content_hash, trip_id, stop_sequence);

-- The content each loaded version name carried. A name loaded again with
-- different content gains a row, and the latest archived_at is the one in force.
CREATE TABLE IF NOT EXISTS static_version_map (
    agency_id         Int32,
    static_version_id String,
    content_hash      String,
    archived_at       DateTime64(3, 'UTC')
) ENGINE = MergeTree
ORDER BY (agency_id, static_version_id, archived_at);

-- Each kept content's schedule as ingest stamps a poll matching each stop
-- time: the trip's service and route, and the departure parsed as ingest
-- parses it (pipeline.timetable_in_force.schedule_row). A row ingested against
-- other content than the version in force on its service date is read with
-- this instead. One partition per agency and content, written whole by a swap.
CREATE TABLE IF NOT EXISTS static_schedule_archive (
    agency_id      Int32,
    content_hash   LowCardinality(String),
    trip_id        String,
    stop_sequence  Int32,
    service_type   Nullable(String),
    route_id       Nullable(String),
    scheduled_time Nullable(String),
    scheduled_sec  Nullable(Int32)
) ENGINE = MergeTree
PARTITION BY (agency_id, content_hash)
ORDER BY (agency_id, content_hash, trip_id, stop_sequence);

-- The service dates each loaded version name covers, both ends inclusive
-- (pipeline.timetable_in_force.version_span). A name loaded again with another
-- span gains a row, and the latest recorded_at is the one in force.
CREATE TABLE IF NOT EXISTS static_version_spans (
    agency_id         Int32,
    static_version_id String,
    first_day         Date32,
    last_day          Date32,
    recorded_at       DateTime64(3, 'UTC')
) ENGINE = MergeTree
ORDER BY (agency_id, static_version_id, recorded_at);

-- The `updates` rows of each service date that analyze read refiled
-- (pipeline.static_archive.Stamp.REFIT), written once by pipeline.refiled so
-- a read of the date takes them in place of joining the schedule archive
-- again. Each row carries `updates`' columns as stored, which a read's
-- predicates test, and the filed_ columns REFIT gives it: the service date
-- it is filed under, the version name in force there, and that version's
-- schedule and route. A date is written whole under one build, and a read
-- takes only the build updates_filed_dates names for it.
CREATE TABLE IF NOT EXISTS updates_filed (
    agency_id                  UInt16,
    captured_at                DateTime64(0, 'UTC'),
    file_name                  LowCardinality(String),
    trip_id                    LowCardinality(String),
    service_type               LowCardinality(Nullable(String)),
    scheduled_time             LowCardinality(Nullable(String)),
    route_code                 LowCardinality(Nullable(String)),
    stop_sequence              UInt16,
    dep_delay                  Nullable(Int32),
    scheduled_sec              Nullable(Int32),
    stop_id                    LowCardinality(Nullable(String)),
    arr_delay                  Nullable(Int32),
    schedule_relationship_trip Nullable(UInt8),
    schedule_relationship_stop Nullable(UInt8),
    feed_timestamp             Nullable(UInt64),
    static_version_id          LowCardinality(Nullable(String)),
    filed_date                 Date,
    filed_static_version_id    LowCardinality(Nullable(String)),
    filed_service_type         LowCardinality(Nullable(String)),
    filed_scheduled_time       LowCardinality(Nullable(String)),
    filed_scheduled_sec        Nullable(Int32),
    filed_route_code           LowCardinality(Nullable(String)),
    build                      LowCardinality(String)
) ENGINE = MergeTree
PARTITION BY (agency_id, toYYYYMM(filed_date))
ORDER BY (agency_id, filed_date, captured_at, trip_id, stop_sequence);

-- What each date's rows in updates_filed were filed against, one row per
-- write. The latest built_at is the one in force, and an empty build writes
-- the date off. A read checks it against the filing it would make now
-- (pipeline.refiled.valid_builds): the filing rules it was written under
-- (pipeline.refiled.RULES), the version and content in force on the
-- date, the content each version name on the date's rows mapped to, and how
-- many rows `updates` files under the date.
CREATE TABLE IF NOT EXISTS updates_filed_dates (
    agency_id         UInt16,
    filed_date        Date,
    build             String,
    static_version_id String,
    content_hash      String,
    stamped           Map(String, String),
    source_rows       UInt64,
    rules             String,
    -- The server's clock, so writers on several hosts order by one.
    built_at          DateTime64(3, 'UTC') DEFAULT now64(3)
) ENGINE = MergeTree
ORDER BY (agency_id, filed_date, built_at);

-- Each kept timetable's calendar as the loader stored it: its static_calendar
-- rows (kind 'calendar') and static_calendar_dates rows (kind
-- 'calendar_dates'), under the version name it was loaded as and its content
-- (pipeline.static_archive.archive_calendar), with a digest of the rows to
-- tell a changed calendar from the kept one. The content key does not cover
-- the calendar, so the name tells apart two calendars of one content. A
-- calendar row's start and end dates are ISO text, since a feed's open end is
-- past Date32. A calendar_dates row's date is the feed's raw text, as loaded.
CREATE TABLE IF NOT EXISTS static_calendar_archive (
    agency_id         Int32,
    static_version_id String,
    content_hash      String,
    calendar_digest   String,
    kind              Enum8('calendar' = 1, 'calendar_dates' = 2),
    service_id        String,
    monday            Bool,
    tuesday           Bool,
    wednesday         Bool,
    thursday          Bool,
    friday            Bool,
    saturday          Bool,
    sunday            Bool,
    start_date        Nullable(String),
    end_date          Nullable(String),
    date              Nullable(String),
    exception_type    Nullable(Int32)
) ENGINE = MergeTree
PARTITION BY agency_id
ORDER BY (agency_id, static_version_id, content_hash, kind, service_id);

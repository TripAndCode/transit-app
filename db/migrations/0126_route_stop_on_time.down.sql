-- The on-time counts are derived. Applying the migration again re-creates the
-- columns empty while agg_table_state keeps the table's fingerprint, so refill
-- every date from the retention floor on with `make analyze-all FULL=1` (or a
-- registry version bump for the table).
ALTER TABLE agg_route_stop_daily DROP COLUMN IF EXISTS early_count;
ALTER TABLE agg_route_stop_daily DROP COLUMN IF EXISTS late5_count;
ALTER TABLE agg_route_stop_daily DROP COLUMN IF EXISTS on_time_count;

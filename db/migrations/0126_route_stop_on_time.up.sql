-- agg_route_stop_daily counts each (route, stop, date, service type, time band)'s
-- departures on time within 1 minute late, more than 5 minutes late and more
-- than 1 minute early, the edges agg_stop_hour_daily uses, so a read takes the
-- default window's on-time share from them (pipeline.histogram.on_time_from_columns).
-- They are NULL where the row was built before these columns or its date lies
-- before the retention floor, which analyze never rebuilds. NULL is not
-- counted, never zero departures.
ALTER TABLE agg_route_stop_daily ADD COLUMN IF NOT EXISTS on_time_count BIGINT;
ALTER TABLE agg_route_stop_daily ADD COLUMN IF NOT EXISTS late5_count BIGINT;
ALTER TABLE agg_route_stop_daily ADD COLUMN IF NOT EXISTS early_count BIGINT;

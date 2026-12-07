-- route_headway_by_content keeps, beside each timetable's figures, the
-- route's high-frequency class as pipeline.headways.is_high_frequency gave it
-- when the timetable was recorded: the test reads each stop's departures,
-- which Postgres can no longer give once the timetable is replaced. A row
-- kept before this reads NULL, and the headway report takes its timetable as
-- unknown (pipeline.reports.headway_quality), until the timetable is recorded
-- again at the version the class came with.
ALTER TABLE route_headway_by_content ADD COLUMN IF NOT EXISTS is_high_frequency BOOLEAN;

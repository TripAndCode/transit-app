-- DESTRUCTIVE: drops the high-frequency class kept per timetable in
-- route_headway_by_content. Those of timetables no longer loaded are lost for
-- good, and the loaded one's is not recorded again while its row at the
-- current agg_route_headway version stands.
ALTER TABLE route_headway_by_content DROP COLUMN IF EXISTS is_high_frequency;

-- DESTRUCTIVE: drops the places. Their rows are derived from static_stops and
-- come back on the next analyze run once this migration is applied again, but
-- a release at this version reads them for every place screen.
-- It also deletes every `places` run row: the narrower CHECK cannot be
-- restored while one exists.
DELETE FROM pipeline_runs WHERE kind = 'places';
ALTER TABLE pipeline_runs DROP CONSTRAINT IF EXISTS pipeline_runs_kind_check;
ALTER TABLE pipeline_runs ADD CONSTRAINT pipeline_runs_kind_check
    CHECK (kind IN ('ingest', 'promote', 'analyze', 'weather', 'static', 'update', 'probe', 'retention'));
DROP TABLE IF EXISTS stop_place_builds;
DROP TABLE IF EXISTS stop_place_members;
DROP TABLE IF EXISTS stop_places;

-- DESTRUCTIVE: drops the places. Their rows are derived from static_stops and
-- come back on the next analyze run once this migration is applied again, but
-- a release at this version reads them for every place screen.
DROP TABLE IF EXISTS stop_place_builds;
DROP TABLE IF EXISTS stop_place_members;
DROP TABLE IF EXISTS stop_places;

-- DESTRUCTIVE: drops every ridership import admins uploaded and its observations.
DROP TABLE IF EXISTS ridership_observations;
DROP TABLE IF EXISTS ridership_imports;
DROP FUNCTION IF EXISTS ridership_stop_ids_ok(TEXT[]);

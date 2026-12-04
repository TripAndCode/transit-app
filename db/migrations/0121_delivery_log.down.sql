-- DESTRUCTIVE: drops delivery_log, so a timer run after the rollback resends every period it covers.
DROP TABLE IF EXISTS delivery_log;

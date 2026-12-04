-- DESTRUCTIVE: drops delivery_log, so a timer run after the rollback resends every period it covers, and
-- snapshots.provisional_days, so a resend reusing a monthly snapshot no longer names its provisional days.
DROP TABLE IF EXISTS delivery_log;
ALTER TABLE snapshots DROP COLUMN IF EXISTS provisional_days;

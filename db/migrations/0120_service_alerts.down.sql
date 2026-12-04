-- DESTRUCTIVE: drops service_alerts and every alert read so far, which the feeds no longer carry, and each agency's alerts_url.
DROP TABLE IF EXISTS service_alerts;
ALTER TABLE agencies DROP COLUMN IF EXISTS alerts_url;

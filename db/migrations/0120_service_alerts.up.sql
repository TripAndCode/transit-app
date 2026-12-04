-- GTFS-RT Service Alerts: an agency's optional alerts feed, and every alert
-- read from it (pipeline.service_alerts), shown as `service_alert`
-- annotations on the trend charts (pipeline.reports.annotations).
--
-- alerts_url is admin-set like feed_url and is fetched by the server, so the
-- admin API validates it through pipeline.url_guard and the ingest fetches it
-- through safe_urlopen. NULL means the agency publishes no alerts feed.
--
-- service_alerts keeps an alert after it leaves the feed: last_seen is the
-- last poll that carried it, and no row is ever deleted by the ingest. An
-- alert is keyed by what it says (alert_key, pipeline.service_alerts.
-- ParsedAlert.key), not by its feed entity id: some feeds carry the same
-- alert under a new id from one fetch to the next. entity_id is the id it
-- last carried. The text is the operator's, untrusted and public: header and
-- description are stored as plain text, cut to the lengths below, and
-- rendered escaped.
--
-- seen_days are the civil dates in Japan on which a successful poll carried
-- the alert, the newest 366 kept. gone_at is set when a complete poll (not a
-- failed fetch, not one cut short) no longer carried it, and cleared when a
-- later poll does again. An alert with no period is drawn on its runs of seen days; a
-- stated period is drawn as stated, but ends on the day of gone_at once the
-- alert is gone, so an alert withdrawn or edited early is not drawn to its
-- old end.
--
-- period_starts/period_ends are the alert's active_periods, element by
-- element; a NULL element is an open side. active_from/active_to bound them
-- all (NULL when some side is open, or when the alert gives no period).
-- reach_to is the latest instant the alert can be drawn on: its latest
-- period end, or, for an alert with no period or an open end, the later of
-- that and last_seen. A range read skips by it, through its index, the old
-- alerts that end before the range.
--
-- scope 'agency' covers the whole agency; scope 'route' covers route_codes,
-- the route codes (pipeline.route_catalog.route_code_sql) its informed routes
-- and trips resolved to, which can be empty when none of them is in the
-- loaded timetable.
ALTER TABLE agencies ADD COLUMN IF NOT EXISTS alerts_url TEXT
    CHECK (alerts_url IS NULL OR length(alerts_url) BETWEEN 1 AND 2048);

CREATE TABLE IF NOT EXISTS service_alerts (
    agency_id      INTEGER       NOT NULL REFERENCES agencies(agency_id) ON DELETE CASCADE,
    alert_key      TEXT          NOT NULL CHECK (alert_key ~ '^[0-9a-f]{64}$'),
    entity_id      TEXT          NOT NULL DEFAULT '' CHECK (length(entity_id) <= 256),
    first_seen     TIMESTAMPTZ   NOT NULL,
    last_seen      TIMESTAMPTZ   NOT NULL,
    seen_days      DATE[]        NOT NULL DEFAULT '{}' CHECK (cardinality(seen_days) <= 366),
    gone_at        TIMESTAMPTZ,
    period_starts  TIMESTAMPTZ[] NOT NULL DEFAULT '{}',
    period_ends    TIMESTAMPTZ[] NOT NULL DEFAULT '{}',
    active_from    TIMESTAMPTZ,
    active_to      TIMESTAMPTZ,
    reach_to       TIMESTAMPTZ   NOT NULL,
    cause          TEXT          NOT NULL CHECK (cause ~ '^[A-Z_]{1,32}$'),
    effect         TEXT          NOT NULL CHECK (effect ~ '^[A-Z_]{1,32}$'),
    header         TEXT          NOT NULL DEFAULT '' CHECK (length(header) <= 200),
    description    TEXT          NOT NULL DEFAULT '' CHECK (length(description) <= 2000),
    scope          TEXT          NOT NULL CHECK (scope IN ('agency', 'route')),
    route_codes    TEXT[]        NOT NULL DEFAULT '{}' CHECK (cardinality(route_codes) <= 64),
    PRIMARY KEY (agency_id, alert_key),
    CHECK (cardinality(period_starts) = cardinality(period_ends) AND cardinality(period_starts) <= 16),
    CHECK (last_seen >= first_seen),
    CHECK (scope = 'route' OR cardinality(route_codes) = 0)
);

CREATE INDEX IF NOT EXISTS service_alerts_agency_reach ON service_alerts (agency_id, reach_to);

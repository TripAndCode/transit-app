-- Manual notes on an agency's charts: a dated event an admin types in (a
-- festival's traffic regulation, roadworks, a trial service period), shown on
-- the trend charts and named when it overlaps the day a figure points at
-- (pipeline.reports.annotations). The automatic kinds (holidays, timetable
-- versions, heavy rain, feed gaps, live-sampled days) are read from their own
-- sources when asked for and are never stored here, so no second copy of them
-- can fall out of step.
--
-- Readers are anonymous, so every note is public with the agency's charts:
-- title and body are prose for anyone reading the report, never internal-only
-- content. Admins write the table through api/routers/admin_annotations.py,
-- which checks the agency, the route and the dates.
--
-- scope 'agency' covers the whole agency and has no scope_id; scope 'route'
-- names the route by its route code (pipeline.route_catalog.route_code_sql).
-- start_date and end_date are service dates, both inclusive.
CREATE TABLE IF NOT EXISTS annotations (
    id          SERIAL      PRIMARY KEY,
    agency_id   INTEGER     NOT NULL REFERENCES agencies(agency_id) ON DELETE CASCADE,
    scope       TEXT        NOT NULL CHECK (scope IN ('agency', 'route')),
    scope_id    TEXT        CHECK (length(scope_id) BETWEEN 1 AND 128),
    start_date  DATE        NOT NULL,
    end_date    DATE        NOT NULL,
    title       TEXT        NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 120),
    body        TEXT        NOT NULL DEFAULT '' CHECK (length(body) <= 2000),
    created_by  INTEGER     REFERENCES users(user_id) ON DELETE SET NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((scope = 'agency') = (scope_id IS NULL)),
    CHECK (end_date >= start_date)
);

CREATE INDEX IF NOT EXISTS annotations_agency_dates ON annotations (agency_id, start_date, end_date);

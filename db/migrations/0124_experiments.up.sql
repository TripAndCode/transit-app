-- Experiments (実証運行): a period an admin names, with the routes it treats
-- and the routes it compares them with, read by pipeline.reports.experiments
-- before, during and after the period. Admins write them through
-- api/routers/admin_experiments.py.
--
-- A member route is an operator's route_code, the key every route aggregate
-- is filed under; it carries no foreign key, since a route the loaded
-- timetable has since retired still has its history in the aggregates.
-- hub_place_id is the hub place as the admin last wrote it. A place's id moves
-- when a rebuild of the places gives it another lowest member, so
-- experiment_hub_stops keeps every stop the place held when the hub was named
-- (or refreshed), unchanged by an edit that names it again, and the hub is read
-- at those stops. The experiment's own period is
-- at most api.range.MAX_RANGE_DAYS (365) days, the longest range a report reads.
CREATE TABLE IF NOT EXISTS experiments (
    id           SERIAL      PRIMARY KEY,
    name         TEXT        NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
    start_date   DATE        NOT NULL,
    end_date     DATE        NOT NULL,
    pre_days     SMALLINT    NOT NULL CHECK (pre_days BETWEEN 7 AND 366),
    post_days    SMALLINT    CHECK (post_days BETWEEN 7 AND 366),
    hub_place_id TEXT,
    active       BOOLEAN     NOT NULL DEFAULT TRUE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (end_date >= start_date AND end_date - start_date < 365)
);

CREATE TABLE IF NOT EXISTS experiment_routes (
    experiment_id INTEGER NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
    agency_id     INTEGER NOT NULL,
    route_code    TEXT    NOT NULL CHECK (length(route_code) BETWEEN 1 AND 64),
    role          TEXT    NOT NULL CHECK (role IN ('treated', 'control')),
    PRIMARY KEY (experiment_id, agency_id, route_code)
);

CREATE TABLE IF NOT EXISTS experiment_hub_stops (
    experiment_id INTEGER NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
    agency_id     INTEGER NOT NULL,
    stop_id       TEXT    NOT NULL,
    PRIMARY KEY (experiment_id, agency_id, stop_id)
);

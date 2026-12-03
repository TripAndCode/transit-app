-- Corridors: an ordered run of places (pipeline.stop_places) that an admin
-- names, read across every operator by pipeline.reports.corridors. Admins
-- write them through api/routers/admin_corridors.py, which caps their number
-- and checks that every place exists when it is written.
--
-- place_ids is the corridor's places in order as the admin last wrote them.
-- A place's id is a hash of its lowest member, so it moves when a rebuild of
-- the places gives it another lowest member; place_ids is then out of date
-- and no reader takes a place from it. corridor_points keeps instead, for
-- each position (0-based, in place_ids' order), every stop the place held when
-- the corridor was written, and a read takes each position's place to be the
-- one holding most of those stops now. Like stop_place_members, it carries no
-- foreign key to the stops or the places: a rebuild rewrites the places in
-- full, and a static load replaces an operator's stops.
CREATE TABLE IF NOT EXISTS corridors (
    id         SERIAL      PRIMARY KEY,
    name       TEXT        NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
    place_ids  TEXT[]      NOT NULL CHECK (cardinality(place_ids) BETWEEN 2 AND 30),
    active     BOOLEAN     NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS corridor_points (
    corridor_id INTEGER  NOT NULL REFERENCES corridors(id) ON DELETE CASCADE,
    position    SMALLINT NOT NULL CHECK (position >= 0),
    agency_id   INTEGER  NOT NULL,
    stop_id     TEXT     NOT NULL,
    PRIMARY KEY (corridor_id, position, agency_id, stop_id)
);

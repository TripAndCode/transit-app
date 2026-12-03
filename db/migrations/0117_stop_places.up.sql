-- Places: the stops of every operator a rider takes for one stop, so a screen
-- outside any one agency can set their timetables and figures side by side
-- (pipeline.stop_places). Derived from static_stops and the agencies'
-- deletion flags alone and rebuilt in full when either changes, so the
-- tables carry no foreign key to them: a static load replaces an agency's
-- stops before the next rebuild, and a reader joins static_stops with a LEFT
-- JOIN. Filled by the first analyze run after this migration.
--
-- Every stop with a position belongs to exactly one place, a place of its own
-- when it links to no other. place_id is a hash of the place's lowest member
-- (agency_id, then stop_id), so it is the same on every rebuild that leaves
-- the members as they were. name_ja is the name most of its stops carry, NULL
-- when none has one; name_en is NULL, as no feed's English stop names are
-- loaded. geom is the mean position of the members.
CREATE TABLE IF NOT EXISTS stop_places (
    place_id TEXT PRIMARY KEY,
    name_ja  TEXT,
    name_en  TEXT,
    geom     GEOMETRY(Point, 4326) NOT NULL
);

CREATE TABLE IF NOT EXISTS stop_place_members (
    place_id  TEXT    NOT NULL REFERENCES stop_places(place_id),
    agency_id INTEGER NOT NULL,
    stop_id   TEXT    NOT NULL,
    -- A stop belongs to one place; an opened stop looks its place up.
    PRIMARY KEY (agency_id, stop_id)
);

-- A place's screen reads its members.
CREATE INDEX IF NOT EXISTS idx_stop_place_members_place ON stop_place_members (place_id);

-- The digest of the stops and the rule the places were last built from: a
-- rebuild that reads the same one writes nothing.
CREATE TABLE IF NOT EXISTS stop_place_builds (
    only_row BOOLEAN     PRIMARY KEY DEFAULT TRUE CHECK (only_row),
    digest   TEXT        NOT NULL,
    built_at TIMESTAMPTZ NOT NULL
);

-- `places` records a rebuild of the places (pipeline.stop_places.refresh),
-- which analyze runs after its own commit and which fails without failing
-- analyze, so the board is where a failing one shows.
ALTER TABLE pipeline_runs DROP CONSTRAINT IF EXISTS pipeline_runs_kind_check;
ALTER TABLE pipeline_runs ADD CONSTRAINT pipeline_runs_kind_check
    CHECK (kind IN ('ingest', 'promote', 'analyze', 'weather', 'static', 'update', 'probe', 'retention', 'places'));

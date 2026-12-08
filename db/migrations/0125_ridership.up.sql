-- Ridership imports (乗降データ): aggregate boardings and alightings per stop and
-- time band that admins upload through api/routers/admin_ridership.py, parsed
-- by pipeline/ridership_import.py. The uploaded file is never kept; only its
-- parsed aggregate rows are.
--
-- A count below k = 10 (pipeline.ridership_import.MIN_CELL_COUNT) never enters
-- the table: its row is kept with the count NULL and its *_suppressed flag set,
-- so coverage can say the cell exists while its count is unknown, never 0. The
-- checks below hold that line for any writer.
--
-- stop_id and route_code carry no foreign key: static_stops and static_routes
-- are replaced wholesale on every timetable load, and an import outlives the
-- timetable it was matched against.
CREATE TABLE IF NOT EXISTS ridership_imports (
    id              SERIAL      PRIMARY KEY,
    agency_id       INTEGER     NOT NULL REFERENCES agencies(agency_id) ON DELETE CASCADE,
    source_kind     TEXT        NOT NULL CHECK (source_kind IN ('ic', 'survey', 'estimate')),
    label           TEXT        NOT NULL CHECK (length(btrim(label)) BETWEEN 1 AND 120),
    period_start    DATE        NOT NULL,
    period_end      DATE        NOT NULL,
    uploaded_by     INTEGER     REFERENCES users(user_id) ON DELETE SET NULL,
    uploaded_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    accepted_rows   INTEGER     NOT NULL CHECK (accepted_rows >= 0),
    suppressed_rows INTEGER     NOT NULL CHECK (suppressed_rows >= 0),
    rejected_rows   INTEGER     NOT NULL CHECK (rejected_rows >= 0),
    CHECK (period_end >= period_start AND period_end - period_start < 366),
    CHECK (accepted_rows + suppressed_rows > 0),
    UNIQUE (id, agency_id)
);

CREATE INDEX IF NOT EXISTS idx_ridership_imports_agency ON ridership_imports (agency_id);

-- One cell: a stop, optionally one route, a day type or (NULL) the import's
-- whole period, and a band in minutes on the timetable's clock (since 00:00 of
-- the service date, past 1440 after midnight, as GTFS departure_time runs).
CREATE TABLE IF NOT EXISTS ridership_observations (
    import_id             INTEGER  NOT NULL,
    agency_id             INTEGER  NOT NULL,
    stop_id               TEXT     NOT NULL CHECK (length(stop_id) BETWEEN 1 AND 255),
    route_code            TEXT     CHECK (length(route_code) BETWEEN 1 AND 255),
    day_type              TEXT     CHECK (day_type IN ('weekday', 'saturday', 'sunday_holiday', 'weekend_holiday')),
    band_start_min        SMALLINT NOT NULL,
    band_end_min          SMALLINT NOT NULL,
    boardings             INTEGER  CHECK (boardings >= 10),
    alightings            INTEGER  CHECK (alightings >= 10),
    boardings_suppressed  BOOLEAN  NOT NULL DEFAULT FALSE,
    alightings_suppressed BOOLEAN  NOT NULL DEFAULT FALSE,
    FOREIGN KEY (import_id, agency_id) REFERENCES ridership_imports (id, agency_id) ON DELETE CASCADE,
    CHECK (band_start_min >= 0 AND band_start_min < band_end_min AND band_end_min <= 2880),
    CHECK (NOT boardings_suppressed OR boardings IS NULL),
    CHECK (NOT alightings_suppressed OR alightings IS NULL),
    CHECK (boardings IS NOT NULL OR boardings_suppressed)
);

-- A repeated cell is refused rather than summed: two counts below k must not
-- add up past it.
CREATE UNIQUE INDEX IF NOT EXISTS uq_ridership_observations_cell ON ridership_observations (
    import_id, stop_id, COALESCE(route_code, ''), COALESCE(day_type, ''), band_start_min, band_end_min
);

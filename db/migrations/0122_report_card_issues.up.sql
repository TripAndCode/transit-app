-- Issued route report cards (pipeline/reports/report_card_issue.py): a month's
-- cards as an admin issued them, so a grade once issued reads the same after
-- any later re-analyze. A month not issued is still computed when it is read.
--
-- An issue is never updated in place. Withdrawing one sets `withdrawn_at`,
-- `withdrawn_by` and a required `withdrawn_reason`, and keeps the row and its
-- cards; the month can then be issued again. At most one issue of an
-- (agency, month) is current, the one not withdrawn.
--
-- `definition` is the cards' DefinitionMeta and `rules` the grading edges, both
-- as they stood when the month was issued. `live_sourced_days` counts the
-- month's days whose observations came mostly from the live poller rather than
-- the archive, recorded for the reader, never a gate. `agency_id` carries no
-- foreign key: an issued card outlives the agency it describes.
CREATE TABLE IF NOT EXISTS report_card_issues (
    issue_id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    agency_id         INTEGER NOT NULL,
    month             DATE NOT NULL CHECK (EXTRACT(DAY FROM month) = 1),
    issued_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    issued_by         INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    method_version    TEXT NOT NULL,
    definition        JSONB NOT NULL,
    rules             JSONB NOT NULL,
    live_sourced_days INTEGER NOT NULL CHECK (live_sourced_days >= 0),
    note              TEXT CHECK (char_length(note) <= 2000),
    withdrawn_at      TIMESTAMPTZ,
    withdrawn_by      INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    withdrawn_reason  TEXT CHECK (char_length(withdrawn_reason) <= 2000 AND btrim(withdrawn_reason) <> ''),
    -- A withdrawal always states its reason. `withdrawn_by` may be emptied
    -- later by deleting that user, so it is only required to follow a withdrawal.
    CHECK ((withdrawn_at IS NULL) = (withdrawn_reason IS NULL)),
    CHECK (withdrawn_by IS NULL OR withdrawn_at IS NOT NULL)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_report_card_issues_current
    ON report_card_issues (agency_id, month) WHERE withdrawn_at IS NULL;

-- One route's card in an issue: `card` is the card as served (RouteCardOut),
-- `grade` and `not_graded` copied out of it for queries across issues.
CREATE TABLE IF NOT EXISTS route_report_cards (
    issue_id   INTEGER NOT NULL REFERENCES report_card_issues(issue_id) ON DELETE CASCADE,
    route_code TEXT NOT NULL,
    grade      TEXT CHECK (grade IN ('A', 'B', 'C', 'D', 'F')),
    not_graded TEXT,
    card       JSONB NOT NULL,
    PRIMARY KEY (issue_id, route_code),
    CHECK ((grade IS NULL) = (not_graded IS NOT NULL))
);

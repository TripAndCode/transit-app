-- Scheduled delivery's sent log (pipeline.delivery.ledger): one row per
-- message a channel accepted, keyed by what was sent (kind), the period it
-- covers, its scope (the language, and for the council report the agency)
-- and the channel. A run inserts its row before sending and commits it only
-- once the channel accepted the message, so a timer that fires twice for the
-- same period sends once, and a failed send leaves no row and is retried.
-- It holds no address and no URL: those stay in the deployment's settings.
CREATE TABLE IF NOT EXISTS delivery_log (
    kind        TEXT NOT NULL CHECK (kind IN ('digest', 'council_report')),
    period      TEXT NOT NULL,
    scope       TEXT NOT NULL,
    channel     TEXT NOT NULL CHECK (channel IN ('slack', 'email')),
    sent_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    snapshot_id TEXT,
    PRIMARY KEY (kind, period, scope, channel)
);

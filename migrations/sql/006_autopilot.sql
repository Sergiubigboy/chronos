-- What he does by hand in the house, and when he comes and goes: the material Kairo learns automations from.
-- Kept for six weeks. (spools and work_sessions from 005 are no longer used: nobody should keep records by hand.)
CREATE TABLE home_log (
    id        INTEGER PRIMARY KEY,
    ts        TEXT NOT NULL,
    key       TEXT NOT NULL,              -- 'arrive', 'leave', or a step written one way: 'scene:seara'
    step_json TEXT                        -- the house rule step that does the same thing
);
CREATE INDEX idx_home_log_ts ON home_log (ts);

-- Payments the phone reported by itself. Only what was understood is kept, never the text of a notification.
CREATE TABLE phone_payments (
    id           INTEGER PRIMARY KEY,
    ts           TEXT NOT NULL,
    direction    TEXT NOT NULL,
    amount_minor INTEGER NOT NULL,
    currency     TEXT NOT NULL,
    merchant     TEXT NOT NULL DEFAULT '',
    tx_id        INTEGER,                 -- the movement it became, or the one he had already told
    named        INTEGER NOT NULL DEFAULT 0
);

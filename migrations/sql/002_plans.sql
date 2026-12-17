-- Kairo v2: one concept for everything that happens at a time.
--
--   habits  = series (what usually happens: learned by Kairo from your days, or said once with "în fiecare zi")
--   plans   = one day each: a promise you said ("mâine vreau să…") or today's occurrence of a habit
--   moments = what you actually did (said, written in the journal, gym, a plan done) – the material Kairo learns from
--
-- Commitments and routines from v1 are folded in: commitments → plans (+ a habit when recurring),
-- time routines (lights, music, briefing) → habits whose `actions_json` Kairo runs by itself.

CREATE TABLE habits (
    id           INTEGER PRIMARY KEY,
    title        TEXT NOT NULL,
    key          TEXT NOT NULL DEFAULT '',          -- normalised stems, for matching what you say/do
    repeat       TEXT NOT NULL DEFAULT 'daily',     -- daily | weekdays | weekend | weekly:MO,WE | every:Nd
    at           TEXT,                              -- HH:MM, NULL = any time that day
    until        TEXT,                              -- HH:MM end of the window, optional
    mine         INTEGER NOT NULL DEFAULT 1,        -- 1 = something you do; 0 = only Kairo acts (lights, music)
    strict       INTEGER NOT NULL DEFAULT 0,        -- 1 = Kairo holds you to it (negotiation); 0 = gentle check-in
    importance   INTEGER NOT NULL DEFAULT 2,
    actions_json TEXT,                              -- what Kairo does at the time (lights, music, briefing…)
    lead_min     INTEGER NOT NULL DEFAULT 0,        -- actions start this many minutes before `at`
    origin       TEXT NOT NULL DEFAULT 'spus',      -- spus | învățat
    status       TEXT NOT NULL DEFAULT 'activ',     -- activ | pauză | oprit
    why          TEXT NOT NULL DEFAULT '',          -- for learned habits: what Kairo saw
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE plans (
    id              INTEGER PRIMARY KEY,
    title           TEXT NOT NULL,
    key             TEXT NOT NULL DEFAULT '',
    notes           TEXT NOT NULL DEFAULT '',
    day             TEXT NOT NULL,                  -- YYYY-MM-DD
    at              TEXT,                           -- ISO local datetime, NULL = any time that day
    until           TEXT,                           -- ISO end of window / deadline
    mine            INTEGER NOT NULL DEFAULT 1,
    strict          INTEGER NOT NULL DEFAULT 1,
    importance      INTEGER NOT NULL DEFAULT 2,     -- 1 low, 2 normal, 3 high
    proof           TEXT NOT NULL DEFAULT 'none',   -- none | reply | photo | nfc
    actions_json    TEXT,
    lead_min        INTEGER NOT NULL DEFAULT 0,
    actions_at      TEXT,                           -- when Kairo runs the actions (NULL = none / already ran)
    habit_id        INTEGER REFERENCES habits(id),
    state           TEXT NOT NULL DEFAULT 'planned',-- planned active postponed done missed skipped cancelled excused
    escalation_step INTEGER NOT NULL DEFAULT 0,
    next_action_at  TEXT,
    postponed_count INTEGER NOT NULL DEFAULT 0,
    confirm_token   TEXT UNIQUE,
    origin          TEXT NOT NULL DEFAULT 'spus',   -- spus | jurnal | obicei
    source          TEXT NOT NULL DEFAULT 'web',
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    closed_at       TEXT
);
CREATE INDEX ix_plans_day ON plans(day);
CREATE INDEX ix_plans_next ON plans(state, next_action_at);
CREATE UNIQUE INDEX ux_plans_habit_day ON plans(habit_id, day) WHERE habit_id IS NOT NULL;

CREATE TABLE plan_events (
    id      INTEGER PRIMARY KEY,
    plan_id INTEGER NOT NULL REFERENCES plans(id),
    ts      TEXT NOT NULL,
    event   TEXT NOT NULL,   -- created activated nudged postponed done missed skipped cancelled excused emergency evidence actions
    detail  TEXT NOT NULL DEFAULT ''
);
CREATE INDEX ix_pev ON plan_events(plan_id);
CREATE INDEX ix_pev_ts ON plan_events(ts);

CREATE TABLE moments (
    id      INTEGER PRIMARY KEY,
    day     TEXT NOT NULL,
    ts      TEXT NOT NULL,
    time_known INTEGER NOT NULL DEFAULT 1,           -- 0 when only the day is known ("ieri am fost la sală")
    title   TEXT NOT NULL,
    key     TEXT NOT NULL DEFAULT '',
    source  TEXT NOT NULL DEFAULT 'spus',            -- spus | jurnal | plan | sală
    plan_id INTEGER REFERENCES plans(id)
);
CREATE INDEX ix_moments_day ON moments(day);

-- ── carry v1 over ────────────────────────────────────────────────────

-- recurring commitments that are still open become habits you said (strict)
INSERT INTO habits (title, repeat, at, until, strict, importance, origin, status)
SELECT title, recurrence, substr(due_at, 12, 5),
       CASE WHEN window_end IS NOT NULL THEN substr(window_end, 12, 5) END,
       1, importance, 'spus', 'activ'
FROM commitments
WHERE recurrence IS NOT NULL AND state IN ('planned', 'active', 'postponed')
GROUP BY title, recurrence;

INSERT INTO plans (id, title, notes, day, at, until, mine, strict, importance, proof, habit_id, state, escalation_step,
                   next_action_at, postponed_count, confirm_token, origin, source, created_at, closed_at)
SELECT c.id, c.title, c.notes, substr(c.due_at, 1, 10), c.due_at, c.window_end, 1, 1, c.importance, c.proof,
       (SELECT h.id FROM habits h WHERE h.title = c.title AND h.repeat = c.recurrence),
       c.state, c.escalation_step, c.next_action_at, c.postponed_count, c.confirm_token,
       CASE WHEN c.recurrence IS NOT NULL THEN 'obicei' ELSE 'spus' END, c.source, c.created_at, c.closed_at
FROM commitments c;

-- one plan per habit and day
UPDATE plans SET habit_id = NULL
WHERE habit_id IS NOT NULL AND id NOT IN (SELECT MAX(id) FROM plans WHERE habit_id IS NOT NULL GROUP BY habit_id, day);

INSERT INTO plan_events (plan_id, ts, event, detail)
SELECT commitment_id, ts, CASE event WHEN 'activated' THEN 'activated' ELSE event END, detail FROM commitment_events;

INSERT INTO moments (day, ts, title, source, plan_id)
SELECT substr(closed_at, 1, 10), closed_at, title, 'plan', id FROM plans WHERE state = 'done' AND closed_at IS NOT NULL;

-- time routines (wake-up, evening lights…) become habits where only Kairo acts
INSERT INTO habits (title, repeat, at, mine, strict, actions_json, lead_min, origin, status)
SELECT CASE WHEN template = 'trezire' THEN 'Trezire' ELSE name END,
       COALESCE(json_extract(trigger_json, '$.days'), 'daily'),
       COALESCE(json_extract(trigger_json, '$.wake_at'), json_extract(trigger_json, '$.at')),
       0, 0, steps_json,
       CASE WHEN json_extract(trigger_json, '$.wake_at') IS NOT NULL THEN
         (CAST(substr(json_extract(trigger_json, '$.wake_at'), 1, 2) AS INTEGER) * 60 + CAST(substr(json_extract(trigger_json, '$.wake_at'), 4, 2) AS INTEGER))
         - (CAST(substr(json_extract(trigger_json, '$.at'), 1, 2) AS INTEGER) * 60 + CAST(substr(json_extract(trigger_json, '$.at'), 4, 2) AS INTEGER))
       ELSE 0 END,
       'spus', 'activ'
FROM routines
WHERE enabled = 1 AND json_extract(trigger_json, '$.type') = 'time'
  AND COALESCE(json_extract(trigger_json, '$.days'), 'daily') NOT LIKE 'once:%';

-- one-shot routines still ahead (e.g. tomorrow's wake-up) become plans
INSERT INTO plans (title, day, at, mine, strict, actions_json, lead_min, actions_at, state, origin, next_action_at)
SELECT CASE WHEN template = 'trezire' THEN 'Trezire' ELSE name END,
       substr(json_extract(trigger_json, '$.days'), 6),
       substr(json_extract(trigger_json, '$.days'), 6) || 'T' || COALESCE(json_extract(trigger_json, '$.wake_at'), json_extract(trigger_json, '$.at')) || ':00',
       0, 0, steps_json, 0, next_at, 'planned', 'spus', NULL
FROM routines
WHERE enabled = 1 AND json_extract(trigger_json, '$.days') LIKE 'once:%' AND next_at IS NOT NULL;

DROP TABLE commitment_events;
DROP TABLE commitments;
DROP TABLE routine_runs;
DROP TABLE routines;

-- ── money: every leu belongs to a project ────────────────────────────
ALTER TABLE projects ADD COLUMN kind TEXT NOT NULL DEFAULT 'business';   -- business | personal
ALTER TABLE projects ADD COLUMN note TEXT NOT NULL DEFAULT '';
UPDATE projects SET kind = 'personal' WHERE slug = 'personal';
UPDATE transactions SET project_id = (SELECT id FROM projects WHERE slug = 'personal')
WHERE project_id IS NULL AND kind NOT IN ('transfer', 'adjust');
INSERT OR IGNORE INTO projects (slug, name) VALUES ('diverse', 'Diverse');
UPDATE items SET project_id = (SELECT id FROM projects WHERE slug = 'diverse')
WHERE project_id IS NULL OR project_id = (SELECT id FROM projects WHERE slug = 'personal');
UPDATE transactions SET project_id = (SELECT id FROM projects WHERE slug = 'diverse')
WHERE item_id IN (SELECT id FROM items WHERE project_id = (SELECT id FROM projects WHERE slug = 'diverse'));

-- Kairo schema v1. Money is always integer minor units (bani / cents).

CREATE TABLE IF NOT EXISTS kv (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- ── money ───────────────────────────────────────────────────────────
CREATE TABLE accounts (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    kind        TEXT NOT NULL DEFAULT 'cash',       -- cash | card | bank | revolut | other
    currency    TEXT NOT NULL DEFAULT 'RON',
    color       TEXT,
    archived    INTEGER NOT NULL DEFAULT 0,
    sort        INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    legacy_id   TEXT UNIQUE,
    legacy_json TEXT
);

CREATE TABLE projects (
    id        INTEGER PRIMARY KEY,
    slug      TEXT NOT NULL UNIQUE,
    name      TEXT NOT NULL,
    color     TEXT,
    archived  INTEGER NOT NULL DEFAULT 0
);
INSERT INTO projects (slug, name) VALUES
    ('personal', 'Personal'), ('pokemon', 'Pokémon'), ('haine', 'Haine'),
    ('print3d', 'Print 3D'), ('moviris', 'Moviris'), ('cycling', 'Cycling');

CREATE TABLE transactions (
    id            INTEGER PRIMARY KEY,
    account_id    INTEGER NOT NULL REFERENCES accounts(id),
    direction     TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    amount_minor  INTEGER NOT NULL CHECK (amount_minor >= 0),
    currency      TEXT NOT NULL DEFAULT 'RON',
    fx_rate_milli INTEGER,                         -- RON per 1 EUR × 1000 on that date
    kind          TEXT NOT NULL DEFAULT 'normal',  -- normal | transfer | invest | recover | project | sale | adjust
    category      TEXT,
    project_id    INTEGER REFERENCES projects(id),
    note          TEXT NOT NULL DEFAULT '',
    date          TEXT NOT NULL,                   -- YYYY-MM-DD
    transfer_ref  TEXT,
    sale_id       INTEGER,
    item_id       INTEGER,
    source        TEXT NOT NULL DEFAULT 'web',     -- web | telegram | voice | agent | migration
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    deleted_at    TEXT,
    legacy_id     TEXT UNIQUE,
    legacy_json   TEXT
);
CREATE INDEX ix_tx_date ON transactions(date);
CREATE INDEX ix_tx_account ON transactions(account_id);

CREATE TABLE debts (
    id           INTEGER PRIMARY KEY,
    person       TEXT NOT NULL,
    direction    TEXT NOT NULL CHECK (direction IN ('owed_to_me', 'i_owe')),
    amount_minor INTEGER NOT NULL,
    currency     TEXT NOT NULL DEFAULT 'RON',
    reason       TEXT NOT NULL DEFAULT '',
    date         TEXT NOT NULL,
    settled_at   TEXT,
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    legacy_id    TEXT UNIQUE,
    legacy_json  TEXT
);

CREATE TABLE items (                               -- reselling stock
    id                    INTEGER PRIMARY KEY,
    name                  TEXT NOT NULL,
    project_id            INTEGER REFERENCES projects(id),
    quantity              INTEGER NOT NULL DEFAULT 1,
    qty_remaining         INTEGER NOT NULL DEFAULT 1,
    unit_cost_minor       INTEGER NOT NULL DEFAULT 0,
    estimated_value_minor INTEGER NOT NULL DEFAULT 0,
    date_bought           TEXT,
    note                  TEXT NOT NULL DEFAULT '',
    created_at            TEXT NOT NULL DEFAULT (datetime('now')),
    legacy_id             TEXT UNIQUE,
    legacy_json           TEXT
);

CREATE TABLE sales (
    id               INTEGER PRIMARY KEY,
    item_id          INTEGER REFERENCES items(id),
    name             TEXT NOT NULL,
    qty              INTEGER NOT NULL DEFAULT 1,
    unit_price_minor INTEGER NOT NULL,
    total_minor      INTEGER NOT NULL,
    fees_minor       INTEGER NOT NULL DEFAULT 0,
    cost_total_minor INTEGER NOT NULL DEFAULT 0,
    profit_minor     INTEGER NOT NULL DEFAULT 0,
    status           TEXT NOT NULL DEFAULT 'settled', -- pending | settled
    platform         TEXT NOT NULL DEFAULT '',        -- vinted | olx | fb | direct ...
    buyer            TEXT NOT NULL DEFAULT '',
    date_sold        TEXT,
    account_id       INTEGER REFERENCES accounts(id),
    settled_at       TEXT,
    note             TEXT NOT NULL DEFAULT '',
    created_at       TEXT NOT NULL DEFAULT (datetime('now')),
    legacy_id        TEXT UNIQUE,
    legacy_json      TEXT
);

-- anything from the old app that has no new home yet, kept verbatim
CREATE TABLE legacy_records (
    id        INTEGER PRIMARY KEY,
    source    TEXT NOT NULL,
    legacy_id TEXT NOT NULL,
    json      TEXT NOT NULL,
    UNIQUE (source, legacy_id)
);

-- ── journal ─────────────────────────────────────────────────────────
CREATE TABLE journal_entries (
    id            INTEGER PRIMARY KEY,
    day           TEXT NOT NULL,                  -- logical day YYYY-MM-DD
    ts            TEXT NOT NULL,                  -- ISO timestamp
    kind          TEXT NOT NULL DEFAULT 'entry',  -- entry | summary | period | period_summary
    text          TEXT NOT NULL DEFAULT '',
    source        TEXT NOT NULL DEFAULT 'web',
    period_from   TEXT,
    period_to     TEXT,
    analysis_json TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    legacy_id     TEXT UNIQUE,
    legacy_json   TEXT
);
CREATE INDEX ix_journal_day ON journal_entries(day);
CREATE VIRTUAL TABLE journal_fts USING fts5(text, content='journal_entries', content_rowid='id');
CREATE TRIGGER journal_ai AFTER INSERT ON journal_entries BEGIN
    INSERT INTO journal_fts(rowid, text) VALUES (new.id, new.text);
END;
CREATE TRIGGER journal_ad AFTER DELETE ON journal_entries BEGIN
    INSERT INTO journal_fts(journal_fts, rowid, text) VALUES ('delete', old.id, old.text);
END;
CREATE TRIGGER journal_au AFTER UPDATE ON journal_entries BEGIN
    INSERT INTO journal_fts(journal_fts, rowid, text) VALUES ('delete', old.id, old.text);
    INSERT INTO journal_fts(rowid, text) VALUES (new.id, new.text);
END;

CREATE TABLE journal_photos (
    id        INTEGER PRIMARY KEY,
    day       TEXT NOT NULL,
    filename  TEXT NOT NULL UNIQUE,              -- relative to data/photos/journal
    caption   TEXT NOT NULL DEFAULT '',
    entry_id  INTEGER REFERENCES journal_entries(id),
    sha256    TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ── health ──────────────────────────────────────────────────────────
CREATE TABLE weights (
    id        INTEGER PRIMARY KEY,
    date      TEXT NOT NULL UNIQUE,
    grams     INTEGER NOT NULL,
    note      TEXT NOT NULL DEFAULT '',
    legacy_json TEXT
);
CREATE TABLE measurements (
    id        INTEGER PRIMARY KEY,
    date      TEXT NOT NULL UNIQUE,
    data_json TEXT NOT NULL                       -- {"piept": 101, "talie": 80, ...} in cm
);
CREATE TABLE gym_sessions (
    id    INTEGER PRIMARY KEY,
    date  TEXT NOT NULL,
    kind  TEXT NOT NULL DEFAULT 'sala',
    note  TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE meals (
    id          INTEGER PRIMARY KEY,
    ts          TEXT NOT NULL,
    day         TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    kcal_low    INTEGER NOT NULL,
    kcal_high   INTEGER NOT NULL,
    protein_g   INTEGER,
    photo       TEXT,
    source      TEXT NOT NULL DEFAULT 'web'
);
CREATE INDEX ix_meals_day ON meals(day);

-- ── commitments ─────────────────────────────────────────────────────
CREATE TABLE commitments (
    id              INTEGER PRIMARY KEY,
    title           TEXT NOT NULL,
    notes           TEXT NOT NULL DEFAULT '',
    importance      INTEGER NOT NULL DEFAULT 2,   -- 1 low, 2 normal, 3 high
    proof           TEXT NOT NULL DEFAULT 'none', -- none | reply | photo | nfc
    schedule_kind   TEXT NOT NULL DEFAULT 'at',   -- at | window | deadline
    due_at          TEXT NOT NULL,                -- ISO local datetime: start / fixed time / deadline
    window_end      TEXT,
    recurrence      TEXT,                         -- NULL | daily | weekdays | weekly:MO,WE | every:Nd
    state           TEXT NOT NULL DEFAULT 'planned',
    escalation_step INTEGER NOT NULL DEFAULT 0,
    next_action_at  TEXT,
    postponed_count INTEGER NOT NULL DEFAULT 0,
    confirm_token   TEXT UNIQUE,
    parent_id       INTEGER REFERENCES commitments(id),
    source          TEXT NOT NULL DEFAULT 'web',
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    closed_at       TEXT
);
CREATE INDEX ix_commit_state ON commitments(state, next_action_at);

CREATE TABLE commitment_events (
    id            INTEGER PRIMARY KEY,
    commitment_id INTEGER NOT NULL REFERENCES commitments(id),
    ts            TEXT NOT NULL,
    event         TEXT NOT NULL,   -- created | activated | nudged | postponed | done | missed | cancelled | excused
    detail        TEXT NOT NULL DEFAULT ''
);
CREATE INDEX ix_cev ON commitment_events(commitment_id);
CREATE INDEX ix_cev_ts ON commitment_events(ts);

CREATE TABLE away_periods (
    id        INTEGER PRIMARY KEY,
    start_day TEXT NOT NULL,
    end_day   TEXT NOT NULL,
    reason    TEXT NOT NULL DEFAULT '',
    kind      TEXT NOT NULL DEFAULT 'vacation'    -- vacation | emergency
);

-- ── routines ────────────────────────────────────────────────────────
CREATE TABLE routines (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    trigger_json TEXT NOT NULL,                   -- {"type":"time","at":"07:00","days":"daily"} ...
    steps_json  TEXT NOT NULL,
    enabled     INTEGER NOT NULL DEFAULT 1,
    one_shot    INTEGER NOT NULL DEFAULT 0,
    next_at     TEXT,
    last_run_at TEXT,
    template    TEXT,                             -- e.g. 'trezire' for "trezirea obișnuită"
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE routine_runs (
    id         INTEGER PRIMARY KEY,
    routine_id INTEGER NOT NULL REFERENCES routines(id),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status     TEXT NOT NULL DEFAULT 'running',
    log        TEXT NOT NULL DEFAULT ''
);

-- ── conversation, memory, usage ─────────────────────────────────────
CREATE TABLE messages (
    id        INTEGER PRIMARY KEY,
    ts        TEXT NOT NULL,
    role      TEXT NOT NULL,                      -- user | assistant | system
    channel   TEXT NOT NULL,                      -- telegram | web | voice | scheduler
    text      TEXT NOT NULL,
    meta_json TEXT
);
CREATE INDEX ix_messages_ts ON messages(ts);

CREATE TABLE facts (
    id         INTEGER PRIMARY KEY,
    topic      TEXT NOT NULL,
    text       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE usage (
    id     INTEGER PRIMARY KEY,
    day    TEXT NOT NULL,
    kind   TEXT NOT NULL,                         -- llm_call | voice_seconds_in | voice_seconds_out | tts_chars | cost_usd_micro:<svc> | assistant_stopped
    amount INTEGER NOT NULL DEFAULT 0,
    UNIQUE (day, kind)
);

CREATE TABLE undo_log (
    id        INTEGER PRIMARY KEY,
    ts        TEXT NOT NULL,
    label     TEXT NOT NULL,
    inverse   TEXT NOT NULL,                       -- JSON: {"table": ..., "op": "soft_delete", "id": ...}
    undone    INTEGER NOT NULL DEFAULT 0
);

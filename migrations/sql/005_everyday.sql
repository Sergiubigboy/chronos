-- Lists, dates that come back every year, bills, orders, filament, prints, hours worked, house rules, calendar.

CREATE TABLE list_items (
    id         INTEGER PRIMARY KEY,
    list       TEXT NOT NULL DEFAULT 'cumpărături',
    text       TEXT NOT NULL,
    done_at    TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX ix_list_items ON list_items(list, done_at);

CREATE TABLE special_dates (                       -- birthdays and other days worth knowing ahead
    id          INTEGER PRIMARY KEY,
    title       TEXT NOT NULL,
    month       INTEGER NOT NULL,
    day         INTEGER NOT NULL,
    year        INTEGER,                           -- the year it began (birthday) or the only year (yearly = 0)
    yearly      INTEGER NOT NULL DEFAULT 1,
    ahead_days  INTEGER NOT NULL DEFAULT 7,
    note        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);

CREATE TABLE bills (                               -- money that leaves or comes on a schedule
    id           INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    key          TEXT NOT NULL,
    direction    TEXT NOT NULL DEFAULT 'out' CHECK (direction IN ('in', 'out')),
    amount_minor INTEGER NOT NULL,
    currency     TEXT NOT NULL DEFAULT 'RON',
    every        TEXT NOT NULL DEFAULT 'month' CHECK (every IN ('week', 'month', 'year')),
    anchor_day   INTEGER,                          -- day of the month it belongs to (31 stays 31 after February)
    next_date    TEXT NOT NULL,
    account_id   INTEGER REFERENCES accounts(id),
    project_id   INTEGER REFERENCES projects(id),
    auto         INTEGER NOT NULL DEFAULT 0,       -- 1 = taken from the card by itself: Kairo notes it alone
    active       INTEGER NOT NULL DEFAULT 1,
    last_tx_id   INTEGER REFERENCES transactions(id),
    prev_date    TEXT,
    created_at   TEXT NOT NULL
);

CREATE TABLE orders (
    id           INTEGER PRIMARY KEY,
    project_id   INTEGER REFERENCES projects(id),
    customer     TEXT NOT NULL DEFAULT '',
    what         TEXT NOT NULL,
    qty          INTEGER NOT NULL DEFAULT 1,
    price_minor  INTEGER NOT NULL DEFAULT 0,
    due          TEXT,
    status       TEXT NOT NULL DEFAULT 'de făcut' CHECK (status IN ('de făcut', 'gata', 'livrat', 'anulat')),
    platform     TEXT NOT NULL DEFAULT '',
    note         TEXT NOT NULL DEFAULT '',
    sale_id      INTEGER,
    ready_at     TEXT,
    closed_at    TEXT,
    created_at   TEXT NOT NULL
);

CREATE TABLE spools (                              -- filament on the shelf; what is in the AMS is read from the printer
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    grams       INTEGER NOT NULL DEFAULT 1000,
    grams_left  INTEGER NOT NULL DEFAULT 1000,
    cost_minor  INTEGER,
    archived    INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);

CREATE TABLE prints (
    id         INTEGER PRIMARY KEY,
    job        TEXT NOT NULL DEFAULT '',
    result     TEXT NOT NULL,
    ended      TEXT NOT NULL,
    minutes    INTEGER,
    grams      INTEGER,
    order_id   INTEGER REFERENCES orders(id)
);

CREATE TABLE work_sessions (
    id         INTEGER PRIMARY KEY,
    project_id INTEGER REFERENCES projects(id),
    what       TEXT NOT NULL DEFAULT '',
    start      TEXT NOT NULL,
    end        TEXT
);
CREATE INDEX ix_work_start ON work_sessions(start);

CREATE TABLE house_rules (
    id          INTEGER PRIMARY KEY,
    title       TEXT NOT NULL,
    event       TEXT NOT NULL,
    at          TEXT,
    after       TEXT,
    before      TEXT,
    days        TEXT,
    steps_json  TEXT NOT NULL,
    active      INTEGER NOT NULL DEFAULT 1,
    last_run    TEXT,
    runs        INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);

CREATE TABLE calendar_events (                     -- a copy of the calendars he subscribed to, replaced at each fetch
    id       INTEGER PRIMARY KEY,
    feed     TEXT NOT NULL,
    title    TEXT NOT NULL,
    day      TEXT NOT NULL,
    start    TEXT,                                 -- NULL = the whole day
    end      TEXT,
    place    TEXT NOT NULL DEFAULT ''
);
CREATE INDEX ix_calendar_day ON calendar_events(day);

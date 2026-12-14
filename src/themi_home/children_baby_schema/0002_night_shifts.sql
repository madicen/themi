-- KB3: who's on at night with the baby. A night is named by the evening it starts.
CREATE TABLE baby_shifts (
    night TEXT PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    set_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    set_at TEXT NOT NULL
);
-- A standing pattern ("alternate nights"): `first_id` on the night `starts`, then turns.
CREATE TABLE baby_shift_patterns (
    id INTEGER PRIMARY KEY,
    pattern TEXT NOT NULL CHECK (pattern IN ('alternate')),
    starts TEXT NOT NULL,
    first_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    second_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    set_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    set_at TEXT NOT NULL,
    ended_at TEXT
);
-- Each night's energy push, once (child.night and child.shift).
CREATE TABLE baby_nights_pushed (
    night TEXT PRIMARY KEY,
    pushed_at TEXT NOT NULL
);

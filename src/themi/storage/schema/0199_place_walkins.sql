-- PW2: parking and the walk in at each place events go to, shared by the family. Keyed by
-- the place's position rounded to 4 decimals (about 10 m), so a name and its street address
-- share one. `source`: 'said' (someone told Themi; it wins) or 'estimate' (PW3: the map's
-- guess). `minutes` NULL: nothing known (the person's own default is used).
CREATE TABLE place_walkins (
    spot TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    minutes INTEGER CHECK (minutes IS NULL OR minutes BETWEEN 0 AND 60),
    source TEXT NOT NULL DEFAULT '' CHECK (source IN ('', 'said', 'estimate')),
    note TEXT NOT NULL DEFAULT '',
    estimated_at TEXT,
    updated_at TEXT NOT NULL
);

-- PW2 and PW4: each question Themi asked about parking, one a day per person at most.
-- kind 'early': was a saved place's "arrive early" for parking? 'new': a place it hasn't
-- been told about (PW4).
CREATE TABLE walk_in_asks (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('early', 'new')),
    spot TEXT NOT NULL DEFAULT '',
    place_id INTEGER REFERENCES places(id) ON DELETE CASCADE,
    asked_at TEXT NOT NULL
);
CREATE INDEX walk_in_asks_member ON walk_in_asks (member_id, asked_at);
CREATE INDEX walk_in_asks_spot ON walk_in_asks (spot);

-- PW2: the one-time check of a saved place's "arrive early" (set before parking was counted
-- on its own): '' not asked yet, 'asked', 'done' (answered, or set since, knowing).
ALTER TABLE places ADD COLUMN early_check TEXT NOT NULL DEFAULT ''
    CHECK (early_check IN ('', 'asked', 'done'));

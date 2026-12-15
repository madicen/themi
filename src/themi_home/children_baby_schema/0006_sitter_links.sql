-- KB9: a read-only card by link with an end date, for grandparents or a sitter (never a
-- member). Only the token's hash is kept. `card` names what the link shows, so the Trips
-- pet-sitter checklist can be one later.
CREATE TABLE sitter_links (
    id INTEGER PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    card TEXT NOT NULL CHECK (card IN ('baby')),
    child_id INTEGER REFERENCES members(id) ON DELETE CASCADE,
    sitter TEXT NOT NULL,
    allow_logs INTEGER NOT NULL DEFAULT 0,
    made_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    made_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    stopped_at TEXT
);

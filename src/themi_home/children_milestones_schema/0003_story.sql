-- KG4: Allie's story. The photos the parents chose, encrypted like the entries they belong
-- to; and grandparent links, read-only, the story and nothing else, revocable. A link is
-- KB9's kind (themi_home/card_links.py): only the token's hash is kept. It has no end date
-- of its own: it lasts until a parent revokes it.
CREATE TABLE milestone_photos (
    entry_id INTEGER PRIMARY KEY REFERENCES milestones(id) ON DELETE CASCADE,
    mime TEXT NOT NULL CHECK (mime IN ('image/jpeg', 'image/png')),
    data BLOB NOT NULL,
    added_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    added_at TEXT NOT NULL
);
CREATE TABLE story_links (
    id INTEGER PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    for_whom TEXT NOT NULL,
    made_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    made_at TEXT NOT NULL,
    revoked_at TEXT
);

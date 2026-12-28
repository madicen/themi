-- HH18: whose days. A pattern, a swap (HH21: a holiday), suggested by one home and agreed by the
-- other; with no link they're this home's own. `uid` is the same in both homes.
CREATE TABLE two_homes_days (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    link_id INTEGER REFERENCES two_homes_links(id) ON DELETE SET NULL,
    uid TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('pattern', 'swap', 'holiday')),
    body BLOB NOT NULL,          -- encrypted
    by_us INTEGER NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('suggested', 'agreed', 'declined', 'ended')),
    made_at TEXT NOT NULL,
    settled_at TEXT              -- when it was agreed: the latest counts
);
CREATE INDEX two_homes_days_by_child ON two_homes_days (child_id, state);

-- The child's own events, each changed only by the home that made it.
CREATE TABLE two_homes_entries (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    link_id INTEGER NOT NULL REFERENCES two_homes_links(id) ON DELETE CASCADE,
    uid TEXT NOT NULL UNIQUE,
    ours INTEGER NOT NULL,
    source TEXT NOT NULL DEFAULT '',  -- what here it comes from; '' when typed
    body BLOB NOT NULL,          -- encrypted: title and place
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    all_day INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX two_homes_entries_by_child ON two_homes_entries (child_id, starts_at);

-- HH20: what goes along at a handover, the home's own list, and the card once it's sent.
CREATE TABLE two_homes_along (
    child_id INTEGER PRIMARY KEY REFERENCES members(id) ON DELETE CASCADE,
    items BLOB NOT NULL          -- encrypted
);
CREATE TABLE two_homes_handovers (
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    at TEXT NOT NULL,
    PRIMARY KEY (child_id, at)
);

-- HH22: a private page for a parent with no Themi. Only the hash of its link is kept.
CREATE TABLE two_homes_cards (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    made_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    made_at TEXT NOT NULL,
    stopped_at TEXT
);

-- HH15 (Themi Two Homes Plan): a child linked with their other home's Themi. One row per link
-- made or tried; `link_key` is the id the two homes share for the child. What the other home
-- said about the child (`their_child`) is encrypted.
CREATE TABLE two_homes_links (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    state TEXT NOT NULL CHECK (state IN ('code', 'asked', 'linked', 'ended')),
    code_hash TEXT,              -- while a code is showing here
    code_ends TEXT,
    link_key TEXT UNIQUE,
    their_url TEXT NOT NULL DEFAULT '',
    their_sign TEXT NOT NULL DEFAULT '',   -- the other Themi's signing key
    their_child BLOB,
    ours_yes INTEGER NOT NULL DEFAULT 0,   -- "Is this the same child?"
    theirs_yes INTEGER NOT NULL DEFAULT 0,
    shares TEXT NOT NULL DEFAULT '[]',     -- what a guardian here added, JSON
    their_more BLOB,                       -- what the other home added, as last heard
    house_sees INTEGER NOT NULL DEFAULT 0, -- the other adults here see the link's part
    tell TEXT NOT NULL DEFAULT '',         -- a yes or an end the other home hasn't heard yet
    made_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    made_at TEXT NOT NULL,
    linked_at TEXT,
    ended_at TEXT,
    heard_at TEXT                          -- when the other home last answered or wrote
);
CREATE INDEX two_homes_links_by_child ON two_homes_links (child_id);

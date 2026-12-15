-- KT1: her choice of who sees each kind of thing she makes (the defaults are in code), and
-- the log of every safety note sent about her, which she sees on her privacy page.
CREATE TABLE child_privacy (
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    scope TEXT NOT NULL CHECK (scope IN ('just_me', 'me_and_parents', 'family')),
    set_at TEXT NOT NULL,
    PRIMARY KEY (child_id, kind)
);

CREATE TABLE child_safety_notes (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    what TEXT NOT NULL,
    sent_to TEXT NOT NULL,
    at TEXT NOT NULL
);

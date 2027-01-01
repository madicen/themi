-- SY1: the stories a grown-up kept. A story nobody kept is never stored. child_id is whose hard
-- moment it's about; a gentle one is about nobody.
CREATE TABLE stories (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('gentle', 'hard')),
    child_id INTEGER REFERENCES members (id) ON DELETE CASCADE,
    words TEXT NOT NULL,
    on_wall INTEGER NOT NULL DEFAULT 0,
    kept_by INTEGER REFERENCES members (id) ON DELETE SET NULL,
    kept_at TEXT NOT NULL
);

-- The built-in ones a grown-up took off the wall, by their key.
CREATE TABLE stories_taken_off (
    story TEXT NOT NULL PRIMARY KEY
);

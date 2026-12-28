-- KB17: a long gap between dirty diapers that her guardians were told about, once. `since` is
-- when the last one was. Settled when either of them answers.
CREATE TABLE child_dirty_gaps (
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    since TEXT NOT NULL,
    told_at TEXT NOT NULL,
    settled_at TEXT,
    PRIMARY KEY (child_id, since)
);

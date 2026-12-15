-- KL2: bring-her-in cues. One a chore a day, two a child a day at most; an answer of
-- "not_this" three times in a row for one chore stops cues for it until a parent turns it
-- back on (`little_cue_restarts`). Nothing here is about her: only which chore and when.
CREATE TABLE little_cues (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL,
    task_title TEXT NOT NULL,
    help_id INTEGER,
    day TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    answer TEXT CHECK (answer IN ('thanks', 'not_this')),
    answered_at TEXT
);
CREATE INDEX little_cues_by_day ON little_cues (child_id, day);
CREATE TABLE little_cue_restarts (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL,
    restarted_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    restarted_at TEXT NOT NULL
);

-- KG1: her milestones and firsts, one record for the parents and the pediatrician. The
-- checklist item and the parents' words are encrypted (health data); the kind, the mark
-- and the day stay plain, for the story's months and the checklist's marks.
CREATE TABLE milestones (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('milestone', 'first')),
    details BLOB NOT NULL,
    mark TEXT NOT NULL DEFAULT 'seen' CHECK (mark IN ('seen', 'not_yet', 'not_sure')),
    seen_on TEXT NOT NULL,
    seen_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    by_name TEXT NOT NULL DEFAULT '',
    photo TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX milestones_by_child ON milestones (child_id, seen_on);

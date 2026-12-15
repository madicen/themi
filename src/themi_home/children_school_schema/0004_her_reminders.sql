-- KS5: a reminder she asked for herself at the wall, in her words. It fires on the wall (she
-- has no chat yet): in her column and as a wall alert, until "Got it" or half an hour.
CREATE TABLE child_reminders (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    words TEXT NOT NULL,
    due_at TEXT NOT NULL,
    made_at TEXT NOT NULL,
    done_at TEXT
);

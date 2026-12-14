-- KB5: a child's medicines, as the parents saved them from the doctor. The name, dose and
-- instructions are encrypted; Themi never works out a dose.
CREATE TABLE child_medicines (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    details BLOB NOT NULL,
    every_hours REAL,            -- the least time between doses, as the doctor said
    times TEXT NOT NULL DEFAULT '[]',  -- reminder times of day ("08:00"), JSON
    starts TEXT NOT NULL,        -- a date
    ends TEXT,                   -- the last day, or NULL until stopped
    saved_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    saved_at TEXT NOT NULL,
    stopped_at TEXT
);
CREATE INDEX child_medicines_by_child ON child_medicines (child_id);
-- Each reminder, once.
CREATE TABLE child_dose_reminders (
    medicine_id INTEGER NOT NULL REFERENCES child_medicines(id) ON DELETE CASCADE,
    due_at TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    PRIMARY KEY (medicine_id, due_at)
);

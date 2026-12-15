-- KB1: the baby's logs: feeds, sleep, diapers, doses, growth and notes. The details (what,
-- how much, which side, the medicine) are encrypted; the kind and time are plain, for the
-- last-of-each-kind reads and the buttons.
CREATE TABLE child_logs (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('feed', 'sleep', 'wake', 'diaper', 'dose', 'growth', 'note')),
    details BLOB NOT NULL,
    at TEXT NOT NULL,
    logged_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    by_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX child_logs_by_kind ON child_logs (child_id, kind, at);
CREATE INDEX child_logs_by_time ON child_logs (child_id, at);

-- KB6: questions to ask at her next checkup, added in chat ("ask about her rash"). Each
-- belongs to the visit that was next when it was asked (`visit_at`, its start; NULL with
-- none on the calendar yet: the next one found takes it). Encrypted: it's about her health.
CREATE TABLE child_visit_questions (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    question BLOB NOT NULL,
    visit_at TEXT,
    asked_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    asked_at TEXT NOT NULL,
    cleared_at TEXT
);
CREATE INDEX child_visit_questions_by_child ON child_visit_questions (child_id, cleared_at);

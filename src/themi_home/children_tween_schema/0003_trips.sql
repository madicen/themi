-- KT5: a walk or ride on her own: where, when she leaves, when she'll be there by, and her
-- "I'm here" tap. No location, ever: only what she taps or says.
CREATE TABLE child_trips (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    how TEXT NOT NULL DEFAULT 'walk',
    place TEXT NOT NULL,
    leave_at TEXT NOT NULL,
    arrive_by TEXT NOT NULL,
    made_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    made_at TEXT NOT NULL,
    here_at TEXT,
    late_sent_at TEXT
);

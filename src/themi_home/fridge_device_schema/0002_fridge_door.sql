-- FX3: each time the fridge door was seen open: when, when it shut, how it was first seen
-- (a push, or a poll: then the times are "at least"), who was messaged and when, and Got it.
-- Kept 30 days.
CREATE TABLE fridge_door_openings (
    id INTEGER PRIMARY KEY,
    device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    opened_at TEXT NOT NULL,
    closed_at TEXT,
    how TEXT NOT NULL CHECK (how IN ('push', 'poll')),
    told_at TEXT,
    again_at TEXT,
    got_it_at TEXT,
    told TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX fridge_door_open ON fridge_door_openings (device_id, closed_at);

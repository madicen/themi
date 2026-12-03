-- F73b (idea #316): the upper oven's own kitchen timer as the oven shows it, however it was
-- set (on the range or by Themi), so the wall can count down one set by hand. Its end is
-- worked out from the readings (whole minutes, rounded up, so `ends_at` is never early).
-- `fired_at`: it ran out; `ended_at` without `fired_at`: cleared on the range.
CREATE TABLE oven_kitchen_timers (
    id INTEGER PRIMARY KEY,
    oven_id INTEGER NOT NULL REFERENCES ovens(id) ON DELETE CASCADE,
    minutes INTEGER NOT NULL,
    started_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    fired_at TEXT,
    ended_at TEXT
);
CREATE INDEX oven_kitchen_timers_open ON oven_kitchen_timers (oven_id, ended_at);

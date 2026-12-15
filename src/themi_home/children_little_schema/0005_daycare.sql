-- KL6: daycare. Her week (who drops her off and picks her up, and when, by weekday), and
-- each day as it happened: who did which after a swap, whether she was home sick, and
-- whether the calendar events and the bag list have gone out.
CREATE TABLE little_daycare_week (
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    weekday INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    drop_at TEXT NOT NULL,
    drop_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    pick_at TEXT NOT NULL,
    pick_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    PRIMARY KEY (child_id, weekday)
);
CREATE TABLE little_daycare_days (
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    drop_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    pick_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    sick INTEGER NOT NULL DEFAULT 0,
    staged_at TEXT,
    PRIMARY KEY (child_id, day)
);
INSERT INTO action_categories (name, label, scope, tier, max_tier, updated_at) VALUES
    ('daycare', 'Put daycare drop-off and pick-up on the family calendar', 'member', 1, 2,
     '1970-01-01T00:00:00+00:00');

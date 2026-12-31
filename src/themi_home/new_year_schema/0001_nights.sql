-- NY4: what the grown-ups said about the children's ball drop, one row a year. `held_at`: when it
-- lands after a hold, and `held_from` the setting's time it was held from (another time set since
-- ends the hold). `lands_at`: when it lands for good: sent down, or on its way by the clock.
-- `told_at` and `asked_for`: the ten minutes' message, and the landing time they were asked to send
-- it down for. `before`: the row and the settings as they were before the last change (JSON), for
-- Undo. `closed_at`: when the morning view was closed (NY6).
CREATE TABLE new_year_nights (
    year INTEGER PRIMARY KEY,
    held_at TEXT,
    held_from TEXT,
    sent_at TEXT,
    lands_at TEXT,
    off_at TEXT,
    said_by INTEGER REFERENCES members (id) ON DELETE SET NULL,
    told_at TEXT,
    asked_for TEXT,
    before TEXT,
    closed_at TEXT
);

-- NY4: lines of a grown-up's own chat that the wall's talk sheet leaves out (`OffTheWall`).
CREATE TABLE new_year_private (
    member_id INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    way TEXT NOT NULL CHECK (way IN ('in', 'out')),
    message_id INTEGER NOT NULL,
    PRIMARY KEY (member_id, way, message_id)
);

INSERT INTO action_categories (name, label, scope, tier, max_tier, updated_at) VALUES
    ('new_year_side', 'Set the children''s ball drop, hold it, and send it down', 'member', 1, 2,
     '1970-01-01T00:00:00+00:00');

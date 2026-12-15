-- KS6: mail from the school's senders, read once for its school things. `report` marks one
-- about grades or a report card: nothing else is kept from it.
CREATE TABLE school_emails (
    email_id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    report INTEGER NOT NULL DEFAULT 0,
    read_at TEXT NOT NULL
);

-- Something she brings to school that day, from a school email: her parents hear it the
-- evening before, and it's in her wall column on the day.
CREATE TABLE child_bag_items (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    item TEXT NOT NULL,
    email_id INTEGER,
    made_at TEXT NOT NULL,
    UNIQUE (child_id, day, item)
);

INSERT INTO action_categories (name, label, scope, tier, max_tier, updated_at) VALUES
    ('school_event', 'Put days and events from the school''s email on your calendar', 'member',
     1, 2, '1970-01-01T00:00:00+00:00');

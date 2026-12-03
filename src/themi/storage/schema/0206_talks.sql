-- CV5: think-it-through talks (Erin's #30). One open talk per member at a time; a talk with
-- nothing said for a day is paused. `options`, `details` and `actions` are JSON lists.
-- CV7: `summary` is written when it ends, and shown on the Talks page.
CREATE TABLE talks (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    topic TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT 'understand'
        CHECK (stage IN ('understand', 'options', 'details', 'actions', 'done')),
    options TEXT NOT NULL DEFAULT '[]',
    chosen TEXT NOT NULL DEFAULT '',
    details TEXT NOT NULL DEFAULT '[]',
    actions TEXT NOT NULL DEFAULT '[]',
    summary TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'paused', 'done')),
    actions_message_id INTEGER,
    started_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX talks_member ON talks (member_id, status, id);

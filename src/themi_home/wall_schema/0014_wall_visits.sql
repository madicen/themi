-- AP5: someone's name was pressed under My Themi on a frame, and their phone was asked. `opens`
-- is '' for their website or 'cooking' for the cook screen alone (AP6). A row is only good for
-- two minutes; it's kept a little longer, to count how often someone was asked.
CREATE TABLE wall_visit_asks (
    id INTEGER PRIMARY KEY,
    device_id INTEGER NOT NULL REFERENCES wall_devices(id) ON DELETE CASCADE,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    number INTEGER NOT NULL,
    opens TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'asked'
        CHECK (state IN ('asked', 'yes', 'opened', 'no', 'dropped')),
    asked_at TEXT NOT NULL,
    message_id INTEGER
);
CREATE INDEX wall_visit_asks_member ON wall_visit_asks (member_id, asked_at);

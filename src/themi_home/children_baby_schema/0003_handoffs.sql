-- KB4: the morning handoff sent as a message of its own, once a day per parent.
CREATE TABLE baby_handoffs (
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    PRIMARY KEY (member_id, day)
);

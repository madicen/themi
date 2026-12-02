-- EM8b: the one-time offer to send a mostly-left kind of message together once a day.
CREATE TABLE energy_bundles (
    member_id INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    offered_at TEXT NOT NULL,
    answer TEXT CHECK (answer IN ('yes', 'no')),
    answered_at TEXT,
    PRIMARY KEY (member_id, kind)
);

-- KG3: gentle asks before a well-child visit, at most one a week, about an unmarked item on
-- her checklist. visit_at ties an ask to its visit: one Skip ends them until the next one.
CREATE TABLE milestone_asks (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    item TEXT NOT NULL,
    member_id INTEGER REFERENCES members(id) ON DELETE SET NULL,
    visit_at TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    answer TEXT CHECK (answer IN ('yes', 'not_yet', 'skip')),
    answered_at TEXT
);
CREATE INDEX milestone_asks_by_child ON milestone_asks (child_id, visit_at);

-- BO1 (the burnout mode audit): each medicine asked about in burnout mode, a row a round: the
-- nudge, the second one, the partner's message, and when it was answered.
CREATE TABLE burnout_doses (
    burnout_id INTEGER NOT NULL REFERENCES burnout (id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    due_on TEXT NOT NULL DEFAULT '',  -- the round it's about ('': undated)
    first_outbox INTEGER,
    again_outbox INTEGER,
    told_at TEXT,
    answered_at TEXT,
    PRIMARY KEY (burnout_id, task_id, due_on)
);

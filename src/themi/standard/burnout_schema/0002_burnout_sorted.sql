-- BO2: the group each task was put in while someone rests, when the plain rules can't tell from
-- the task itself: by the model, or by the rule for what nobody was sure of ('' for the group).
CREATE TABLE burnout_sorted (
    burnout_id INTEGER NOT NULL REFERENCES burnout (id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    task_group TEXT NOT NULL DEFAULT '',
    decided_by TEXT NOT NULL,  -- 'model' or 'rule'
    decided_at TEXT NOT NULL,
    PRIMARY KEY (burnout_id, task_id)
);

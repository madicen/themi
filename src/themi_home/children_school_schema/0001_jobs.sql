-- KS1 (School Age Plan, "Choosing jobs"): the family chores she chose to own until a date,
-- each season's choosing (kept even when she picked none, so the next one is offered when it
-- ends), and the chores a parent let her pick before the help library's age.
CREATE TABLE child_jobs (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    from_day TEXT NOT NULL,
    until_day TEXT NOT NULL,
    agreed_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    ended_at TEXT,
    ended_how TEXT CHECK (ended_how IN ('swapped', 'dropped', 'season'))
);
CREATE INDEX child_jobs_open ON child_jobs (task_id) WHERE ended_at IS NULL;
CREATE TABLE child_job_choosings (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    until_day TEXT NOT NULL,
    chosen_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    chosen_at TEXT NOT NULL,
    offered_at TEXT
);
CREATE TABLE child_job_overrides (
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    allowed_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    allowed_at TEXT NOT NULL,
    PRIMARY KEY (child_id, task_id)
);

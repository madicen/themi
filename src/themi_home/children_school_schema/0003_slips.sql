-- KS4: a chosen job that slipped a day: one quiet note to one parent, once for that job (a job
-- that keeps slipping waits for the next choosing), and how the parent closed it.
CREATE TABLE child_job_slips (
    job_id INTEGER PRIMARY KEY REFERENCES child_jobs(id) ON DELETE CASCADE,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    parent_id INTEGER REFERENCES members(id) ON DELETE SET NULL,
    sent_at TEXT NOT NULL,
    closed_how TEXT CHECK (closed_how IN ('talk', 'did_it', 'leave')),
    closed_at TEXT
);

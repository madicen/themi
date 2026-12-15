-- KS3: a family chore she picked from "what needs doing?": hers for that day only (it never
-- becomes a chosen job), off the list of whoever had it until the day's done.
CREATE TABLE child_day_picks (
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    picked_at TEXT NOT NULL,
    PRIMARY KEY (child_id, task_id, day)
);

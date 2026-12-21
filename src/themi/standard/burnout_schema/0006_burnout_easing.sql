-- BO7: coming back from burnout mode a little at a time.
CREATE TABLE burnout_easing (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    started_at TEXT NOT NULL,
    ended_at TEXT
);
CREATE INDEX burnout_easing_member ON burnout_easing (member_id, ended_at);
-- What was brought up on which day of it.
CREATE TABLE burnout_eased (
    easing_id INTEGER NOT NULL REFERENCES burnout_easing (id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    PRIMARY KEY (easing_id, task_id, day)
);
-- What the partner keeps for them until it's over.
CREATE TABLE burnout_stays (
    easing_id INTEGER NOT NULL REFERENCES burnout_easing (id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    to_member INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    PRIMARY KEY (easing_id, task_id)
);
-- The date a task that can wait had, once it had passed.
CREATE TABLE burnout_dates (
    member_id INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    due_on TEXT NOT NULL,
    cleared_at TEXT NOT NULL,
    PRIMARY KEY (task_id, cleared_at)
);

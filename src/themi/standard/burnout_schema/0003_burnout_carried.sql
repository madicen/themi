-- BO5: what the partner has taken on while someone rests: the day they were told of it, what
-- they said, and what was said about it since (each once).
CREATE TABLE burnout_carried (
    burnout_id INTEGER NOT NULL REFERENCES burnout (id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    told_on TEXT,  -- the day of the partner's message with it; null: to be said (again)
    answer TEXT NOT NULL DEFAULT '',  -- 'got', 'much', 'later' or 'moved'
    chased_on TEXT,  -- still open the day before it was due
    late_on TEXT,  -- past its day
    person_told_at TEXT,  -- the person resting, on its last workable day
    PRIMARY KEY (burnout_id, task_id)
);
-- A day with a message to the partner, so there's one at most.
CREATE TABLE burnout_partner_days (
    burnout_id INTEGER NOT NULL REFERENCES burnout (id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    PRIMARY KEY (burnout_id, day)
);

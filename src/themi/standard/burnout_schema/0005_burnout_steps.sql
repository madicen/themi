-- BO6b: a routine's steps the plan gives the partner, in their routine until it ends.
CREATE TABLE burnout_steps (
    burnout_id INTEGER NOT NULL REFERENCES burnout (id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL,  -- routine_items; one taken off since is passed over
    to_member INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    answer TEXT NOT NULL DEFAULT '',  -- 'much': they said no, so it's back
    task_day TEXT,  -- with no routine for that part of the day: the day it's a chore on
    task_id INTEGER,
    PRIMARY KEY (burnout_id, item_id)
);

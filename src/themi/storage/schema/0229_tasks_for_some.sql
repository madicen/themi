-- HH6: a shared task that's for some of the house, not everyone (`task_people` says whom).
ALTER TABLE tasks ADD COLUMN for_some INTEGER NOT NULL DEFAULT 0;

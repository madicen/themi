-- WS3: the steps of a task ticked on the website's Tasks page, by their place in `steps`
-- (a JSON list of indexes). A chore's next round starts with none ticked.
ALTER TABLE tasks ADD COLUMN steps_done TEXT NOT NULL DEFAULT '[]';

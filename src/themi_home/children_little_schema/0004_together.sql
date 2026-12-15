-- KL4: "she helped" on a done Together chore, for today only. Rows from before today are
-- deleted whenever it's read or changed: no history and no count.
CREATE TABLE little_helped (
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL,
    day TEXT NOT NULL,
    PRIMARY KEY (child_id, task_id, day)
);

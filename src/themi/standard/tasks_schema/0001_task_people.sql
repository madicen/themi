-- HH6: who a task with `for_some` is for, while it's shared. Someone who leaves goes from it.
CREATE TABLE task_people (
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    PRIMARY KEY (task_id, member_id)
);
CREATE INDEX task_people_member ON task_people (member_id);

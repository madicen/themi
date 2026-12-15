-- KT6: a school project in steps, with the dates she picks. Steps never remind her.
CREATE TABLE child_projects (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    due_on TEXT NOT NULL,
    privacy_scope TEXT NOT NULL DEFAULT 'family',
    made_at TEXT NOT NULL,
    done_at TEXT
);

CREATE TABLE child_project_steps (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES child_projects(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    due_on TEXT NOT NULL,
    done_at TEXT
);

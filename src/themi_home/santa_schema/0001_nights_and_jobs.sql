-- SN3: what the grown-ups said about Santa's night, one row a year. He's held (circling the
-- last stop before home), sent on, and has been; `before` is the row as it was before the last
-- change (JSON), for Undo. `told_at`: when the evening's jobs went to the grown-ups; `asked_at`:
-- when they were asked whether he should come; `closed_at`: when the morning view was closed.
CREATE TABLE santa_nights (
    year INTEGER PRIMARY KEY,
    held_at TEXT,
    held_by INTEGER REFERENCES members (id) ON DELETE SET NULL,
    sent_at TEXT,
    sent_by INTEGER REFERENCES members (id) ON DELETE SET NULL,
    been_at TEXT,
    been_by INTEGER REFERENCES members (id) ON DELETE SET NULL,
    before TEXT,
    told_at TEXT,
    asked_at TEXT,
    closed_at TEXT
);

-- SN3: Santa's jobs ("the train set, it's in the garage"). Never tasks: tasks show on the
-- wall. `member_id`: who has it. What a job is never reaches a log.
CREATE TABLE santa_jobs (
    id INTEGER PRIMARY KEY,
    year INTEGER NOT NULL,
    what TEXT NOT NULL,
    member_id INTEGER REFERENCES members (id) ON DELETE SET NULL,
    made_by INTEGER REFERENCES members (id) ON DELETE SET NULL,
    made_at TEXT NOT NULL,
    done_at TEXT,
    removed_at TEXT
);
CREATE INDEX santa_jobs_year ON santa_jobs (year);

-- SN3: lines of a grown-up's own chat that the wall's talk sheet leaves out: the message that
-- used one of Santa's private tools (`way` 'in', its message_log id), and Themi's answer ('out',
-- its id in the chat).
CREATE TABLE santa_private (
    member_id INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    way TEXT NOT NULL CHECK (way IN ('in', 'out')),
    message_id INTEGER NOT NULL,
    PRIMARY KEY (member_id, way, message_id)
);

INSERT INTO action_categories (name, label, scope, tier, max_tier, updated_at) VALUES
    ('santa_side', 'Keep Santa''s side of Christmas Eve: his jobs, and when he comes', 'member', 1, 2,
     '1970-01-01T00:00:00+00:00');

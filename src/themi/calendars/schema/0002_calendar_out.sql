-- IN10b: the household's calendar as a private link, for any calendar app. One link at most;
-- making another shuts out the one before.
CREATE TABLE calendar_out (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    token TEXT NOT NULL,                 -- the secret end of the link, encrypted
    titles INTEGER NOT NULL DEFAULT 0,   -- 0: every event says "Busy"
    made_by INTEGER REFERENCES members(id) ON DELETE CASCADE,
    made_at TEXT NOT NULL
);
-- Whether its owner marked an event private at its service. A copy of one never goes out.
ALTER TABLE calendar_entries ADD COLUMN private INTEGER NOT NULL DEFAULT 0;

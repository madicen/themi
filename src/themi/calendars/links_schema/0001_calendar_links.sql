-- IN10a: a calendar someone added by its link (a school's, a team's). The link itself is the
-- account's secret (linked_accounts), encrypted.
CREATE TABLE calendar_links (
    account_id INTEGER PRIMARY KEY REFERENCES linked_accounts(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    plans INTEGER NOT NULL,  -- 1: its owner's own plans, busy time; 0: just to see
    about INTEGER REFERENCES members(id) ON DELETE SET NULL,  -- a child it's about
    read_at TEXT,
    problem TEXT NOT NULL DEFAULT '',  -- why the last try didn't read it, or read only some
    failing_since TEXT,
    told_at TEXT  -- its owner knows about `problem`
);

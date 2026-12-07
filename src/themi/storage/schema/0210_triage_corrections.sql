-- F82f (bug #332): an email someone said wasn't time-sensitive ("Not important" on its
-- notice), kept as an example triage learns from. The sender's levels don't change.
CREATE TABLE triage_corrections (
    id INTEGER PRIMARY KEY,
    email_id INTEGER REFERENCES emails(id) ON DELETE SET NULL,
    account_id INTEGER NOT NULL REFERENCES linked_accounts(id) ON DELETE CASCADE,
    member_id INTEGER REFERENCES members(id) ON DELETE SET NULL,
    sender TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    was TEXT NOT NULL DEFAULT '',          -- the category it had ('urgent')
    created_at TEXT NOT NULL
);
CREATE INDEX triage_corrections_account ON triage_corrections (account_id, created_at);

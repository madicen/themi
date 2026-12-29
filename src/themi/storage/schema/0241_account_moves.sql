-- IN14: someone moving from one of their accounts to another, one row for each use (mail, the
-- calendar). Both stay linked until it's finished, and until then it can be taken back.
CREATE TABLE account_moves (
    id INTEGER PRIMARY KEY,
    old_id INTEGER NOT NULL REFERENCES linked_accounts(id) ON DELETE CASCADE,
    new_id INTEGER NOT NULL REFERENCES linked_accounts(id) ON DELETE CASCADE,
    use TEXT NOT NULL,
    -- going; finished; back: taken back; over: finished, and they've since moved the other way
    state TEXT NOT NULL DEFAULT 'going',
    was_on INTEGER NOT NULL,                      -- whether the new one had this use on before
    made TEXT NOT NULL DEFAULT '{}',              -- JSON, by what came along: what it made
    started_at TEXT NOT NULL,
    ended_at TEXT
);
CREATE UNIQUE INDEX account_moves_going ON account_moves (old_id, use) WHERE state = 'going';

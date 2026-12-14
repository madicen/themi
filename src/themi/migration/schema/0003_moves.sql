-- MG5: moves out of this Themi (waiting for a guardian, in the 30-day hand-over, cancelled,
-- or purged), the guardians' confirms, receipts for what a purge deleted, and the audit
-- record both Themis keep (when, which classes, counts; never contents).
CREATE TABLE migration_moves (
    id INTEGER PRIMARY KEY,
    member_id INTEGER REFERENCES members(id) ON DELETE SET NULL,
    member_name TEXT NOT NULL,
    peer_id INTEGER REFERENCES migration_peers(id) ON DELETE SET NULL,
    peer_name TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('waiting', 'handover', 'cancelled', 'purged')),
    choices TEXT NOT NULL DEFAULT '[]',
    counts TEXT NOT NULL DEFAULT '{}',
    bundle BLOB,
    started_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    started_at TEXT NOT NULL,
    handover_at TEXT,
    ends_at TEXT,
    cancelled_at TEXT,
    purged_at TEXT
);
CREATE TABLE migration_confirms (
    move_id INTEGER NOT NULL REFERENCES migration_moves(id) ON DELETE CASCADE,
    guardian_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    confirmed_at TEXT NOT NULL,
    PRIMARY KEY (move_id, guardian_id)
);
CREATE TABLE migration_receipts (
    move_id INTEGER NOT NULL REFERENCES migration_moves(id) ON DELETE CASCADE,
    table_name TEXT NOT NULL,
    rows INTEGER NOT NULL,
    deleted_at TEXT NOT NULL,
    PRIMARY KEY (move_id, table_name)
);
CREATE TABLE migration_audit (
    id INTEGER PRIMARY KEY,
    direction TEXT NOT NULL CHECK (direction IN ('out', 'in')),
    event TEXT NOT NULL,
    member_name TEXT NOT NULL,
    peer_name TEXT NOT NULL,
    counts TEXT NOT NULL DEFAULT '{}',
    at TEXT NOT NULL
);

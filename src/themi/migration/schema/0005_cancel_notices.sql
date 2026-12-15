-- MG7: a cancel reaches the new Themi. On the old Themi, the notices waiting to be told (sent
-- again until answered). On the new one, the bundles whose move was cancelled (refused if
-- brought again), when an import was undone, and a receipt per table for what it removed.
CREATE TABLE migration_notices (
    id INTEGER PRIMARY KEY,
    move_id INTEGER REFERENCES migration_moves(id) ON DELETE CASCADE,
    peer_id INTEGER NOT NULL REFERENCES migration_peers(id) ON DELETE CASCADE,
    bundle_sha TEXT NOT NULL,
    what TEXT NOT NULL CHECK (what IN ('cancel')),
    queued_at TEXT NOT NULL,
    sent_at TEXT,
    tries INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT ''
);
CREATE TABLE migration_cancelled (
    bundle_sha TEXT PRIMARY KEY,
    peer_id INTEGER REFERENCES migration_peers(id) ON DELETE SET NULL,
    cancelled_at TEXT NOT NULL
);
ALTER TABLE migration_imports ADD COLUMN cancelled_at TEXT;
CREATE TABLE migration_undo_receipts (
    import_id INTEGER NOT NULL REFERENCES migration_imports(id) ON DELETE CASCADE,
    table_name TEXT NOT NULL,
    rows INTEGER NOT NULL,
    deleted_at TEXT NOT NULL,
    PRIMARY KEY (import_id, table_name)
);

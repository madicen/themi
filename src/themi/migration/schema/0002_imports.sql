-- MG4: bundles received (staged until applied; the same bundle is applied once), and each
-- moved row's old id beside its new one, so her links between items still resolve.
CREATE TABLE migration_imports (
    id INTEGER PRIMARY KEY,
    bundle_sha TEXT NOT NULL UNIQUE,
    peer_id INTEGER REFERENCES migration_peers(id) ON DELETE SET NULL,
    member_name TEXT NOT NULL,
    bundle BLOB NOT NULL,
    status TEXT NOT NULL DEFAULT 'staged' CHECK (status IN ('staged', 'applied')),
    member_id INTEGER REFERENCES members(id) ON DELETE SET NULL,
    report TEXT NOT NULL DEFAULT '{}',
    received_at TEXT NOT NULL,
    applied_at TEXT
);
CREATE TABLE migration_aliases (
    import_id INTEGER NOT NULL REFERENCES migration_imports(id) ON DELETE CASCADE,
    table_name TEXT NOT NULL,
    old_id INTEGER NOT NULL,
    new_id INTEGER NOT NULL,
    PRIMARY KEY (import_id, table_name, old_id)
);

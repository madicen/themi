-- MG2: this Themi's own keys (the private halves encrypted at rest), the one-time pairing
-- codes it showed, and the Themis it's paired with.
CREATE TABLE migration_identity (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    sign_private BLOB NOT NULL,
    box_private BLOB NOT NULL,
    sign_public TEXT NOT NULL,
    box_public TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE migration_codes (
    code_hash TEXT PRIMARY KEY,
    created_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT
);
CREATE TABLE migration_peers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    url TEXT NOT NULL,
    sign_public TEXT NOT NULL UNIQUE,
    box_public TEXT NOT NULL,
    paired_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    paired_at TEXT NOT NULL
);

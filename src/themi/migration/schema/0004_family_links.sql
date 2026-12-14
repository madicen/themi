-- MG6: a family link kept after a move: on the old Themi ('out'), the household's side; on
-- the new one ('in'), hers. Either side ends it.
CREATE TABLE migration_family_links (
    id INTEGER PRIMARY KEY,
    side TEXT NOT NULL CHECK (side IN ('out', 'in')),
    link_key TEXT NOT NULL,
    peer_id INTEGER REFERENCES migration_peers(id) ON DELETE CASCADE,
    move_id INTEGER REFERENCES migration_moves(id) ON DELETE SET NULL,
    member_id INTEGER REFERENCES members(id) ON DELETE CASCADE,
    member_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    ended_at TEXT,
    ended_by TEXT,
    UNIQUE (side, link_key)
);

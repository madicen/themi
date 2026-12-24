-- SN6: how the family does Christmas for each child: he's coming (also what no row means),
-- she's in on it, or he's not for them. `told_at`: when her guardians last heard that she'd
-- asked about him. What she said isn't kept.
CREATE TABLE santa_children (
    child_id INTEGER PRIMARY KEY REFERENCES members (id) ON DELETE CASCADE,
    choice TEXT CHECK (choice IN ('coming', 'in', 'not_ours')),
    set_by INTEGER REFERENCES members (id) ON DELETE SET NULL,
    set_at TEXT,
    told_at TEXT
);

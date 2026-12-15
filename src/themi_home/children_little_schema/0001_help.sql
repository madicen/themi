-- KL1: the help library. Ways a small child can join a family chore, by age: real tasks,
-- done beside an adult. No personal data. Seeded the first time it's read.
CREATE TABLE children_help (
    id INTEGER PRIMARY KEY,
    pattern TEXT NOT NULL,           -- words matching a chore's title: "laundry, socks"
    from_months INTEGER NOT NULL,
    to_months INTEGER NOT NULL,
    line TEXT NOT NULL,              -- "She could match the socks."
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE children_help_seeded (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    seeded_at TEXT NOT NULL
);

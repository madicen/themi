-- CH3: what each person says to Themi at the wall, and what it answers: the wall is a chat of
-- its own (themi.channels.page_chat), in a band of numbers of its own.
CREATE TABLE wall_messages (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    direction TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    text TEXT NOT NULL,
    buttons TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    edited_at TEXT,
    reactions TEXT NOT NULL DEFAULT '[]',
    reply_to INTEGER REFERENCES wall_messages(id) ON DELETE SET NULL,
    kind TEXT NOT NULL DEFAULT 'chat',
    log_id INTEGER,
    seen_at TEXT
);
CREATE INDEX wall_messages_member ON wall_messages (member_id, id);
CREATE TABLE wall_files (
    id INTEGER PRIMARY KEY,
    message_id INTEGER NOT NULL,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    data BLOB NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX wall_files_message ON wall_files (member_id, message_id);

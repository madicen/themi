-- IN20b1: Discord names a message by its channel and a number of its own; the outbox and the
-- message log keep Themi's numbers (from 6 billion). `part_of`: an earlier part of a message
-- too long for one, whose last part (with the buttons) is the message.
CREATE TABLE discord_messages (
    id INTEGER PRIMARY KEY,
    channel INTEGER NOT NULL,
    message INTEGER NOT NULL,
    part_of INTEGER REFERENCES discord_messages(id) ON DELETE CASCADE,
    member_id INTEGER REFERENCES members(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    UNIQUE (channel, message)
);
CREATE INDEX discord_messages_parts ON discord_messages (part_of);

-- The chats Themi reads: each person's direct messages, and the household's group (no
-- member). `last_seen` is the last message handled, where it carries on after being away.
CREATE TABLE discord_chats (
    channel INTEGER PRIMARY KEY,
    member_id INTEGER UNIQUE REFERENCES members(id) ON DELETE CASCADE,
    user_id TEXT,
    last_seen INTEGER NOT NULL DEFAULT 0
);

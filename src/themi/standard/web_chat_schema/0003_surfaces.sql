-- CH1: the website's messages have numbers of their own band (themi.channels.surfaces), so
-- none is ever the same as a Telegram message's. The outbox's rows for these follow.
UPDATE outbox SET telegram_message_id = telegram_message_id + 10000000000
    WHERE EXISTS (
        SELECT 1 FROM web_chat_messages w
        WHERE w.id = outbox.telegram_message_id AND w.member_id = outbox.member_id
        AND w.direction = 'out' AND w.text = outbox.sent_text
    );
PRAGMA defer_foreign_keys = ON;
UPDATE web_chat_messages SET reply_to = NULL
    WHERE reply_to IS NOT NULL AND reply_to NOT IN (SELECT id FROM web_chat_messages);
UPDATE web_chat_messages SET id = id + 10000000000,
    reply_to = CASE WHEN reply_to IS NULL THEN NULL ELSE reply_to + 10000000000 END;
-- What the message log calls it, and its line there.
ALTER TABLE web_chat_messages ADD COLUMN kind TEXT NOT NULL DEFAULT 'chat';
ALTER TABLE web_chat_messages ADD COLUMN log_id INTEGER;
-- CH2: when the page showed it to them. What's there already counts as seen.
ALTER TABLE web_chat_messages ADD COLUMN seen_at TEXT;
UPDATE web_chat_messages SET seen_at = created_at;
-- CH5: pictures and files Themi sent, for a month.
CREATE TABLE web_chat_files (
    id INTEGER PRIMARY KEY,
    message_id INTEGER NOT NULL,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    data BLOB NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX web_chat_files_message ON web_chat_files (member_id, message_id);

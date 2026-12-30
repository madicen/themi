-- AP8b: the website's chat on a phone. A browser someone pressed "Turn on notifications" in:
-- `address` is its push address and keys, encrypted; `address_hash` finds it again;
-- `session_hash` is the sign-in it was turned on from, so signing out there turns it off.
CREATE TABLE web_push_phones (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    address BLOB NOT NULL,
    address_hash TEXT NOT NULL UNIQUE,
    session_hash TEXT NOT NULL,
    added_at TEXT NOT NULL
);
CREATE INDEX web_push_phones_member ON web_push_phones (member_id);
-- Themi's own key, which the push servers know it by. Made once: a new one would cut off
-- every phone.
CREATE TABLE web_push_key (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    private_key BLOB NOT NULL
);
-- A notification whose push server couldn't be reached, tried again until it's seen or an
-- hour has gone.
CREATE TABLE web_push_waiting (
    phone_id INTEGER NOT NULL REFERENCES web_push_phones(id) ON DELETE CASCADE,
    message_id INTEGER NOT NULL,
    since TEXT NOT NULL,
    PRIMARY KEY (phone_id, message_id)
);

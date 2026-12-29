-- IN6a: every event Themi made, whichever feature it's for and whichever service it's at. The
-- key is Themi's and never changes; the id is what the service calls the event.
CREATE TABLE calendar_written (
    id INTEGER PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,
    what_for TEXT NOT NULL,                       -- task:12, event:40, copy:<event>...
    account_id INTEGER REFERENCES linked_accounts(id) ON DELETE CASCADE,
    calendar_id TEXT,
    event_id TEXT,                                -- NULL until the service has answered
    uid TEXT NOT NULL DEFAULT '',                 -- shared by every copy of it, anywhere
    state TEXT NOT NULL DEFAULT 'waiting' CHECK (state IN ('waiting', 'on', 'gone')),
    created_at TEXT NOT NULL,
    changed_at TEXT NOT NULL
);
CREATE INDEX calendar_written_event ON calendar_written (event_id);

-- What's on Google today: there the key is the event's id, and its UID is made from it.
INSERT OR IGNORE INTO calendar_written
    (key, what_for, account_id, calendar_id, event_id, uid, state, created_at, changed_at)
SELECT event_id, CASE WHEN source LIKE 'task-block:%' THEN source ELSE 'event:' || id END,
       account_id, calendar_id, event_id, event_id || '@google.com',
       CASE WHEN deleted_at IS NULL THEN 'on' ELSE 'gone' END,
       created_at, coalesce(deleted_at, created_at)
FROM themi_events WHERE event_id != '';
INSERT OR IGNORE INTO calendar_written
    (key, what_for, account_id, calendar_id, event_id, uid, state, created_at, changed_at)
SELECT event_id, source || ':' || source_id, account_id, calendar_id, event_id,
       event_id || '@google.com',
       CASE state WHEN 'synced' THEN 'on' WHEN 'deleted' THEN 'gone' ELSE 'waiting' END,
       created_at, coalesce(synced_at, created_at)
FROM calendar_events;
INSERT OR IGNORE INTO calendar_written
    (key, what_for, account_id, calendar_id, event_id, uid, state, created_at, changed_at)
SELECT c.event_id, 'copy:' || c.source_event_id, c.account_id, c.calendar_id, c.event_id,
       c.event_id || '@google.com', 'on', r.created_at, r.created_at
FROM calendar_copies c JOIN calendar_shown_on r ON r.id = c.rule_id
WHERE c.event_id != '' AND c.account_id IN (SELECT id FROM linked_accounts);

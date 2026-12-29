-- IN2: a linked account is a connection to any service, not only Gmail, with the uses it has
-- (its mail, its calendar), each switched on alone. Row ids stay, so nothing stored for an
-- account loses it. The makers of devices are open too, for the same reason.
-- themi: rebuild

CREATE TABLE linked_accounts_new (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,                       -- the service: google, microsoft, imap...
    kind TEXT NOT NULL DEFAULT 'oauth',           -- how it signs in: oauth, password or link
    address TEXT NOT NULL COLLATE NOCASE,
    refresh_token BLOB NOT NULL,                  -- encrypted: a token, an app password, a link
    labels TEXT NOT NULL DEFAULT '[]',            -- JSON list of labels to watch
    enabled INTEGER NOT NULL DEFAULT 1,           -- 0: refused by the service, or retired
    created_at TEXT NOT NULL,
    alerted_at TEXT,                              -- "link again" sent; cleared on relink
    urgent_senders TEXT NOT NULL DEFAULT '[]',
    scopes TEXT NOT NULL DEFAULT '[]',            -- what Google granted at the latest link
    gmail_tabs TEXT,
    gmail_tabs_checked_at TEXT,
    retired_at TEXT,                              -- no longer read or written, all of it kept
    UNIQUE (provider, address)
);

-- What each account is used for, and where the reader of each use left off.
CREATE TABLE account_uses (
    account_id INTEGER NOT NULL REFERENCES linked_accounts(id) ON DELETE CASCADE,
    use TEXT NOT NULL,                            -- mail, calendar, tasks, documents, contacts
    switched_on INTEGER NOT NULL DEFAULT 1,
    place TEXT,                                   -- where reading resumes (Gmail's history id)
    last_synced_at TEXT,
    poll_after TEXT,                              -- set after rate limits or errors
    poll_failures INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, use)
);

-- Before scopes were kept (0022), linking always allowed mail.
INSERT INTO account_uses (account_id, use, switched_on, place, last_synced_at, poll_after,
                          poll_failures)
SELECT id, 'mail', watched, history_id, last_synced_at, poll_after, poll_failures
FROM linked_accounts WHERE scopes = '[]' OR scopes LIKE '%/auth/gmail.modify"%';
INSERT INTO account_uses (account_id, use)
SELECT id, 'calendar' FROM linked_accounts WHERE scopes LIKE '%/auth/calendar.events"%';
INSERT INTO account_uses (account_id, use)
SELECT id, 'tasks' FROM linked_accounts WHERE scopes LIKE '%/auth/tasks"%';
INSERT INTO account_uses (account_id, use)
SELECT id, 'documents' FROM linked_accounts WHERE scopes LIKE '%/auth/drive.file"%';
INSERT INTO account_uses (account_id, use)
SELECT id, 'contacts' FROM linked_accounts WHERE scopes LIKE '%/auth/contacts.readonly"%';

INSERT INTO linked_accounts_new (id, member_id, provider, address, refresh_token, labels, enabled,
                                 created_at, alerted_at, urgent_senders, scopes, gmail_tabs,
                                 gmail_tabs_checked_at)
SELECT id, member_id, CASE provider WHEN 'gmail' THEN 'google' ELSE provider END, address,
       refresh_token, labels, enabled, created_at, alerted_at, urgent_senders, scopes, gmail_tabs,
       gmail_tabs_checked_at
FROM linked_accounts;
DROP TABLE linked_accounts;
ALTER TABLE linked_accounts_new RENAME TO linked_accounts;

CREATE TABLE devices_new (
    id INTEGER PRIMARY KEY,
    provider TEXT NOT NULL,                       -- the maker, or the hub it's read through
    external_id TEXT NOT NULL,
    name TEXT NOT NULL,
    appliance TEXT,                               -- washer, dryer, feeder...; NULL = unmapped
    credentials BLOB,                             -- encrypted, if the device has its own
    created_at TEXT NOT NULL,
    UNIQUE (provider, external_id)
);
INSERT INTO devices_new (id, provider, external_id, name, appliance, credentials, created_at)
SELECT id, provider, external_id, name, appliance, credentials, created_at FROM devices;
DROP TABLE devices;
ALTER TABLE devices_new RENAME TO devices;

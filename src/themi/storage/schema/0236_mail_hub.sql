-- IN3a: stored mail that could be any service's, not only Gmail's. Renamed in place and added
-- to, so every row, its id and what points at it stay as they are.
ALTER TABLE emails RENAME COLUMN gmail_id TO service_id;       -- the message's id at its service
ALTER TABLE email_sends RENAME COLUMN gmail_id TO service_id;
-- IN4: noted before it goes, so a try after a stop can look for it instead of sending again.
ALTER TABLE email_sends ADD COLUMN message_id TEXT;            -- the Message-ID it goes with
ALTER TABLE email_sends ADD COLUMN sent INTEGER NOT NULL DEFAULT 1;  -- 0: begun, not known sent

ALTER TABLE emails ADD COLUMN in_inbox INTEGER NOT NULL DEFAULT 0;  -- 0: archived or deleted
ALTER TABLE emails ADD COLUMN unread INTEGER NOT NULL DEFAULT 0;
ALTER TABLE emails ADD COLUMN tab TEXT NOT NULL DEFAULT '';    -- the inbox tab; '' = the main one
ALTER TABLE emails ADD COLUMN copy_of INTEGER REFERENCES emails(id) ON DELETE SET NULL;
CREATE INDEX emails_copy_of ON emails (copy_of);
CREATE INDEX emails_message_id ON emails (message_id_header);

-- `labels` stays as the service gave it when the email came, for that service only.
UPDATE emails SET
    in_inbox = labels LIKE '%"INBOX"%',
    unread = labels LIKE '%"UNREAD"%',
    tab = CASE
        WHEN labels LIKE '%"CATEGORY_PROMOTIONS"%' THEN 'promotions'
        WHEN labels LIKE '%"CATEGORY_SOCIAL"%' THEN 'social'
        WHEN labels LIKE '%"CATEGORY_UPDATES"%' THEN 'updates'
        WHEN labels LIKE '%"CATEGORY_FORUMS"%' THEN 'forums'
        ELSE ''
    END;

-- Which tabs an account shows apart from its main inbox, by the same names.
ALTER TABLE linked_accounts RENAME COLUMN gmail_tabs TO tabs;
ALTER TABLE linked_accounts RENAME COLUMN gmail_tabs_checked_at TO tabs_checked_at;
UPDATE linked_accounts SET tabs = replace(replace(replace(replace(tabs,
    'CATEGORY_PROMOTIONS', 'promotions'), 'CATEGORY_SOCIAL', 'social'),
    'CATEGORY_UPDATES', 'updates'), 'CATEGORY_FORUMS', 'forums')
WHERE tabs IS NOT NULL;

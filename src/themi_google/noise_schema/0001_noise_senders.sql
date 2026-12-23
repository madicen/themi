-- WS19: "Always archive from ..." on the Emails to archive page. A sender (an address, as it
-- came) whose mail that looks like noise is archived without asking, in one of the person's
-- own accounts. Pressing it is the person's own decision (requested), so the category asks
-- only when something else stages one.
INSERT INTO action_categories (name, label, scope, tier, max_tier, updated_at) VALUES
    ('email_archive_sender', 'Always archive noise from a sender', 'member', 1, 2,
     '1970-01-01T00:00:00+00:00');

CREATE TABLE noise_senders (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    account_id INTEGER NOT NULL REFERENCES linked_accounts(id) ON DELETE CASCADE,
    address TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE (account_id, address)
);

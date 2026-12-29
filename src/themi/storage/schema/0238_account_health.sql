-- IN7: what the Accounts page says about an account that stopped working, and since when.
ALTER TABLE linked_accounts ADD COLUMN lost_at TEXT;       -- its sign-in was refused
ALTER TABLE account_uses ADD COLUMN failing_since TEXT;    -- no answer since; NULL: it answers

-- IN8c: the servers of a mail account whose service Themi doesn't know, as its owner typed them,
-- and what was found there when it signed in. JSON; empty for every other account.
ALTER TABLE linked_accounts ADD COLUMN servers TEXT NOT NULL DEFAULT '{}';

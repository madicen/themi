-- IN9d: a whole series moved to another service: `part` is 'following', and this is 1.
ALTER TABLE calendar_moves ADD COLUMN whole INTEGER NOT NULL DEFAULT 0;

-- IN20a: which channel the household's group is on. Until now it could only be Telegram's.
ALTER TABLE family_group ADD COLUMN channel TEXT NOT NULL DEFAULT 'telegram';

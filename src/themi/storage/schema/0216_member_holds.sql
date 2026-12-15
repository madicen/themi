-- MG8: a member's old copy held during a move's 30-day hand-over (Account Migration Plan,
-- "Safety and privacy": read-only and visible to her alone). Until the time here, the
-- household's lists leave her out; a cancel clears it.
ALTER TABLE members ADD COLUMN held_until TEXT;

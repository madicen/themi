-- F99: what the family's facts said about a title when it was asked about, as a fingerprint
-- ('' for nothing): when that changes, the title is asked about again.
ALTER TABLE item_emoji ADD COLUMN known TEXT NOT NULL DEFAULT '';

-- KT1: who may see each thing she made: 'just_me', 'me_and_parents' or 'family'. Everything
-- made before (and everything a School age child makes) is the family's, as it was.
ALTER TABLE child_reminders ADD COLUMN privacy_scope TEXT NOT NULL DEFAULT 'family';
ALTER TABLE child_day_picks ADD COLUMN privacy_scope TEXT NOT NULL DEFAULT 'family';

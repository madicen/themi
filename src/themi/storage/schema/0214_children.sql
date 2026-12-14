-- KM1 (Children Master Plan): a household member is an adult (everyone before this), a child
-- (a profile the guardians run) or a young adult (the child's own account, Teen stage).
-- The birth date is encrypted (Fernet, like secrets); age is worked out, never stored.
-- The nickname is what the family calls them ("Allie"), empty for most adults.
ALTER TABLE members ADD COLUMN kind TEXT NOT NULL DEFAULT 'adult'
    CHECK (kind IN ('adult', 'child', 'young_adult'));
ALTER TABLE members ADD COLUMN nickname TEXT NOT NULL DEFAULT '';
ALTER TABLE members ADD COLUMN birth_date BLOB;

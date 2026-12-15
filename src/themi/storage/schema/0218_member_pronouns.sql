-- F87: each person's pronouns, chosen by them (a child's by a guardian). "they" until
-- someone says. Themi spoke of every child as "she" before this, so the children already
-- here stay "she" until a guardian changes it.
ALTER TABLE members ADD COLUMN pronouns TEXT NOT NULL DEFAULT 'they'
    CHECK (pronouns IN ('she', 'he', 'they'));
UPDATE members SET pronouns = 'she' WHERE kind = 'child';

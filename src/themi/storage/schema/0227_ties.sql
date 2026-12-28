-- HH3 (docs/research/family-assumptions.md, H1): how the adults here are tied, as they said it.
-- Partners: any number each. A row is one ask; it's a tie once `agreed_at` is set.
CREATE TABLE partner_ties (
    low_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    high_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    asked_by INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    asked_at TEXT NOT NULL,
    agreed_at TEXT,
    PRIMARY KEY (low_id, high_id),
    CHECK (low_id < high_id)
);
-- Who someone wants told, in their order, and what each may hear. Theirs alone to see.
CREATE TABLE people_to_tell (
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    person_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    place INTEGER NOT NULL,
    medicine INTEGER NOT NULL DEFAULT 0,
    tasks INTEGER NOT NULL DEFAULT 0,
    company INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (member_id, person_id),
    CHECK (member_id != person_id)
);
-- What an update changed for someone, to be said once (`Ties.say_changes`).
CREATE TABLE change_notices (
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    notice TEXT NOT NULL,
    PRIMARY KEY (member_id, notice)
);

-- Two adults keep what they had: each is the other's partner, and the one who's told.
CREATE TEMP TABLE adults_here AS
    SELECT id FROM members WHERE kind = 'adult' AND held_until IS NULL;
INSERT INTO partner_ties (low_id, high_id, asked_by, asked_at, agreed_at)
    SELECT MIN(id), MAX(id), MIN(id), strftime('%Y-%m-%dT%H:%M:%SZ', 'now'),
        strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
    FROM adults_here HAVING COUNT(*) = 2;
INSERT INTO people_to_tell (member_id, person_id, place, medicine, tasks, company)
    SELECT a.id, b.id, 1, 1, 1, 1 FROM adults_here a JOIN adults_here b ON a.id != b.id
    WHERE (SELECT COUNT(*) FROM adults_here) = 2;
-- With more, who it was for was a guess: nobody's told until they choose, and they hear so.
INSERT INTO change_notices (member_id, notice)
    SELECT id, 'people_to_tell' FROM adults_here WHERE (SELECT COUNT(*) FROM adults_here) > 2;
DROP TABLE adults_here;

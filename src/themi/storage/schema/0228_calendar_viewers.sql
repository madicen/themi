-- HH4: the people someone picked to see what's on their calendars ("People I pick").
CREATE TABLE calendar_viewers (
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    person_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    PRIMARY KEY (member_id, person_id),
    CHECK (member_id != person_id)
);
-- "Me and my partner" also showed the wall, where anyone at home sees it. Two adults keep
-- both; that the wall shows it is a switch of its own now.
INSERT OR REPLACE INTO member_preferences (member_id, module, key, value, updated_at)
    SELECT p.member_id, 'calendar', 'wall_details', 'true', p.updated_at
    FROM member_preferences p
    WHERE p.module = 'calendar' AND p.key = 'calendar_details' AND p.value = '"partner"'
    AND (SELECT COUNT(*) FROM members WHERE kind = 'adult' AND held_until IS NULL) = 2;
-- With more adults it showed every one of them, which isn't what it said: just them now, and
-- they hear so.
INSERT OR IGNORE INTO change_notices (member_id, notice)
    SELECT p.member_id, 'calendar_details' FROM member_preferences p
    WHERE p.module = 'calendar' AND p.key = 'calendar_details' AND p.value = '"partner"'
    AND (SELECT COUNT(*) FROM members WHERE kind = 'adult' AND held_until IS NULL) > 2;
UPDATE member_preferences SET value = '"me"'
    WHERE module = 'calendar' AND key = 'calendar_details' AND value = '"partner"'
    AND (SELECT COUNT(*) FROM members WHERE kind = 'adult' AND held_until IS NULL) > 2;

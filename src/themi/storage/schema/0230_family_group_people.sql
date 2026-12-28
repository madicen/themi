-- HH10: who Themi knows is in the linked Telegram group: Telegram says so when it's linked, and
-- whoever writes or taps there is. Someone on Telegram who isn't in it is asked on their own.
CREATE TABLE family_group_people (
    member_id INTEGER PRIMARY KEY REFERENCES members(id) ON DELETE CASCADE
);
-- A group linked before this counted everyone on Telegram: they stay counted.
INSERT INTO family_group_people (member_id)
SELECT id FROM members WHERE telegram_user_id IS NOT NULL AND EXISTS (SELECT 1 FROM family_group);

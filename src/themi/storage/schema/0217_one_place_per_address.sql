-- F83f (bug #339): "San Francisco Bird Hotel" was saved, "Bird Hotel" found nothing, and it
-- was saved again with the same address. Places one person (or the household) has twice at
-- one address are joined: the oldest keeps its id and name, and takes the others' names, and
-- their note, hours and minutes early where it has none.
CREATE TEMP TABLE doubles AS
SELECT p.id AS id, (
    SELECT MIN(o.id) FROM places o
    WHERE o.scope = p.scope AND o.member_id IS p.member_id
      AND LOWER(TRIM(o.address)) = LOWER(TRIM(p.address))
) AS kept
FROM places p;
DELETE FROM doubles WHERE id = kept;

UPDATE places SET
    aliases = TRIM(aliases || ', ' || (
        SELECT GROUP_CONCAT(
            d.name || CASE
                WHEN d.aliases = '' OR LOWER(d.aliases) = LOWER(places.aliases) THEN ''
                ELSE ', ' || d.aliases END, ', ')
        FROM places d JOIN doubles ON doubles.id = d.id WHERE doubles.kept = places.id
    ), ', '),
    note = CASE WHEN note != '' THEN note ELSE (
        SELECT MAX(d.note) FROM places d JOIN doubles ON doubles.id = d.id
        WHERE doubles.kept = places.id) END,
    hours = CASE WHEN hours != '' THEN hours ELSE (
        SELECT MAX(d.hours) FROM places d JOIN doubles ON doubles.id = d.id
        WHERE doubles.kept = places.id) END,
    arrive_early = CASE WHEN arrive_early > 0 THEN arrive_early ELSE (
        SELECT MAX(d.arrive_early) FROM places d JOIN doubles ON doubles.id = d.id
        WHERE doubles.kept = places.id) END
WHERE id IN (SELECT kept FROM doubles);

UPDATE walk_in_asks SET place_id = (SELECT kept FROM doubles WHERE doubles.id = place_id)
WHERE place_id IN (SELECT id FROM doubles);
DELETE FROM places WHERE id IN (SELECT id FROM doubles);
DROP TABLE doubles;

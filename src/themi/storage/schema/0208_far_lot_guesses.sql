-- F82c (bug #331): a guess from a lot more than 400 m from the door in a straight line
-- (more than 520 m to walk, at 1.3 for the streets) becomes what the new rule gives: no lot
-- found nearby, so the person's default applies. A said row is never touched.
UPDATE place_walkins SET minutes = NULL, source = '', note = 'no lot found nearby'
WHERE source = 'estimate'
  AND note LIKE '%about % m walk'
  AND CAST(substr(note, instr(note, 'about ') + 6,
                  instr(note, ' m walk') - instr(note, 'about ') - 6) AS INTEGER) > 520;

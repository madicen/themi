-- ST4: the sitter's day has to end after it starts (TripsSettings checks it now; before, only
-- the Trips page did). A pair that doesn't goes back to 8 am to 8 pm.
DELETE FROM household_settings
WHERE module = 'trips' AND key IN ('sitter_from', 'sitter_until')
  AND COALESCE((SELECT CAST(value AS INTEGER) FROM household_settings
                WHERE module = 'trips' AND key = 'sitter_until'), 20)
   <= COALESCE((SELECT CAST(value AS INTEGER) FROM household_settings
                WHERE module = 'trips' AND key = 'sitter_from'), 8);

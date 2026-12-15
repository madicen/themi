-- F83a (bugs #334, #337): a delivery order's second email ("Details of your no-contact
-- delivery from ...") made a second entry, and a receipt didn't find a spend said in looser
-- words ("Ethiopian food"). The doubles go, as `Expenses.remove` would take them off.
-- All are stamped with one time, so the Google Sheets copy can find them (its track's 0003).

-- The later email of one order: the same sender's domain, place and sheet, within 6 hours,
-- with the same amount or none.
UPDATE expense_entries SET removed_at = '2026-12-15T00:00:00+00:00', email_id = NULL
WHERE id IN (
    SELECT later.id
    FROM expense_entries later
    JOIN expense_entries first ON first.sheet_id = later.sheet_id AND first.id < later.id
        AND first.removed_at IS NULL
    JOIN emails le ON le.id = later.email_id
    JOIN emails fe ON fe.id = first.email_id
    JOIN expense_fields vendor ON vendor.sheet_id = later.sheet_id AND vendor.key = 'vendor'
    JOIN expense_fields amount ON amount.sheet_id = later.sheet_id AND amount.key = 'amount'
    JOIN expense_values lv ON lv.entry_id = later.id AND lv.field_id = vendor.id
    JOIN expense_values fv ON fv.entry_id = first.id AND fv.field_id = vendor.id
    JOIN expense_values fa ON fa.entry_id = first.id AND fa.field_id = amount.id
    LEFT JOIN expense_values la ON la.entry_id = later.id AND la.field_id = amount.id
    WHERE later.removed_at IS NULL AND later.origin = 'email' AND first.origin = 'email'
        AND lower(substr(le.from_address, instr(le.from_address, '@')))
            = lower(substr(fe.from_address, instr(fe.from_address, '@')))
        AND lower(lv.value) = lower(fv.value)
        AND fa.value IS NOT NULL AND (la.value IS NULL OR la.value = fa.value)
        AND abs(julianday(le.received_at) - julianday(fe.received_at)) <= 0.25
);

-- A spend said in chat, and its receipt's own entry: the same sheet, day and amount, and a
-- word of the place in both that isn't one any place has.
UPDATE expense_entries SET removed_at = '2026-12-15T00:00:00+00:00'
WHERE id IN (
    SELECT said.id
    FROM expense_entries said
    JOIN expense_entries read ON read.sheet_id = said.sheet_id AND read.origin = 'email'
        AND read.email_id IS NOT NULL AND read.removed_at IS NULL
    JOIN expense_fields vendor ON vendor.sheet_id = said.sheet_id AND vendor.key = 'vendor'
    JOIN expense_fields amount ON amount.sheet_id = said.sheet_id AND amount.key = 'amount'
    JOIN expense_fields day ON day.sheet_id = said.sheet_id AND day.key = 'date'
    JOIN expense_values sv ON sv.entry_id = said.id AND sv.field_id = vendor.id
    JOIN expense_values rv ON rv.entry_id = read.id AND rv.field_id = vendor.id
    JOIN expense_values sa ON sa.entry_id = said.id AND sa.field_id = amount.id
    JOIN expense_values ra ON ra.entry_id = read.id AND ra.field_id = amount.id
        AND ra.value = sa.value
    JOIN expense_values sd ON sd.entry_id = said.id AND sd.field_id = day.id
    JOIN expense_values rd ON rd.entry_id = read.id AND rd.field_id = day.id
        AND rd.value = sd.value
    WHERE said.removed_at IS NULL AND said.origin = 'chat' AND said.email_id IS NULL
        AND sv.value IS NOT NULL AND rv.value IS NOT NULL
        AND EXISTS (
            SELECT 1
            FROM json_each('[' || replace(lower(sv.value), ' ', '","') || ']') s
            JOIN json_each('[' || replace(lower(rv.value), ' ', '","') || ']') r
                ON r.value = s.value
            WHERE length(s.value) > 2 AND s.value NOT IN (
                'the', 'and', 'from', 'restaurant', 'cafe', 'food', 'kitchen', 'grill', 'house',
                'bar', 'bistro', 'place', 'takeout', 'delivery', 'dinner', 'lunch', 'breakfast',
                'brunch', 'meal', 'order', 'inc', 'llc'
            )
        )
);

UPDATE expense_asks SET status = 'cancelled'
WHERE status IN ('queued', 'sent')
    AND entry_id IN (SELECT id FROM expense_entries WHERE removed_at = '2026-12-15T00:00:00+00:00');

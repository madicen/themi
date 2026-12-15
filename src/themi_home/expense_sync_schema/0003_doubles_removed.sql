-- F83a: the doubled entries the spending track's 0005 took off go from the Google Sheets
-- copies too, as any removed entry does.
INSERT INTO expense_sync (entry_id, sheet_id, wanted_at, created_at)
SELECT en.id, en.sheet_id, en.removed_at, en.removed_at
FROM expense_entries en
JOIN expense_sheets s ON s.id = en.sheet_id
JOIN expense_book_links l ON l.book_id = s.book_id
WHERE en.removed_at = '2026-12-15T00:00:00+00:00';

-- SG10: when a product's item was last settled (matched by SG10's rules, or by a person).
-- NULL is a match from before them: the catch-up looks at the doubtful ones again, once.
ALTER TABLE safeway_item_products ADD COLUMN checked_at TEXT;

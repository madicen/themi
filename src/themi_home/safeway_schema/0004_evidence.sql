-- SG4: what else is known about a product for its item, beside the orders that bought it
-- (counted from `safeway_order_lines`): a person said it's the one (`said`), picked it
-- (`chosen_at`), Themi guessed it (`guessed_at`), or a person turned it down (`not_this`).
ALTER TABLE safeway_item_products ADD COLUMN said INTEGER NOT NULL DEFAULT 0;
ALTER TABLE safeway_item_products ADD COLUMN chosen_at TEXT;
ALTER TABLE safeway_item_products ADD COLUMN guessed_at TEXT;
ALTER TABLE safeway_item_products ADD COLUMN not_this INTEGER NOT NULL DEFAULT 0;

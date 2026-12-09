-- SG9: Safeway's "Buy it again": a product the family bought, with no date or count. It
-- counts as bought once, dated by the narrowest window ("Past 1 Months") it was seen in.
ALTER TABLE safeway_item_products ADD COLUMN history_days INTEGER;
ALTER TABLE safeway_item_products ADD COLUMN history_seen_at TEXT;

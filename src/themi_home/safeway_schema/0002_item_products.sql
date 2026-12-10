-- SG2: what each Safeway product is to the family: one family item per product name (as
-- Safeway writes it), matched once and kept. `item_key` is `safeway_orders.item_key` of the
-- item's name, for comparing names that differ only by case, hyphens, a size or a plural.
CREATE TABLE safeway_item_products (
    id INTEGER PRIMARY KEY,
    product_name TEXT NOT NULL UNIQUE,
    item_name TEXT NOT NULL,
    item_key TEXT NOT NULL,
    product_id TEXT,                 -- Safeway's pid, once known
    size TEXT NOT NULL DEFAULT '',
    aisle TEXT NOT NULL DEFAULT '',
    shelf TEXT NOT NULL DEFAULT '',  -- SG9: from "Buy it again"
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX safeway_item_products_item ON safeway_item_products (item_key);

-- An order whose lines have all been given an item (or tried for, when the model was out).
ALTER TABLE safeway_orders ADD COLUMN matched_at TEXT;

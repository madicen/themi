-- SG1: Safeway orders read from their emails by rule, one row per order number. A later
-- stage (placed, picked, delivered) replaces an earlier stage's lines.
CREATE TABLE safeway_orders (
    id INTEGER PRIMARY KEY,
    order_number TEXT NOT NULL UNIQUE,
    member_id INTEGER REFERENCES members(id) ON DELETE SET NULL,
    stage TEXT NOT NULL CHECK (stage IN ('placed', 'picked', 'delivered')),
    placed_at TEXT,
    delivered_at TEXT,
    history_only INTEGER NOT NULL DEFAULT 0,  -- read late (the backfill): teaches, ticks nothing off
    updated_at TEXT NOT NULL
);

-- An order's lines as Safeway wrote them: product names, sizes, quantities and prices
-- only. `bought` is what came (or, before delivery, what was ordered); `substitute` came in
-- place of `ordered_name`; `missing` is what was ordered and didn't come (`qty` of it).
CREATE TABLE safeway_order_lines (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES safeway_orders(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('bought', 'substitute', 'missing')),
    product_name TEXT NOT NULL,
    size TEXT NOT NULL DEFAULT '',
    qty INTEGER NOT NULL,
    price_cents INTEGER,
    aisle TEXT NOT NULL DEFAULT '',
    ordered_name TEXT NOT NULL DEFAULT '',
    item_name TEXT                       -- the family's item (SG2), NULL until matched
);
CREATE INDEX safeway_order_lines_order ON safeway_order_lines (order_id);

-- Every Safeway email read, so each is read once (the catch-up job reads the rest).
CREATE TABLE safeway_order_emails (
    email_id INTEGER PRIMARY KEY,
    order_number TEXT NOT NULL DEFAULT '',
    read_at TEXT NOT NULL
);

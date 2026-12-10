-- SG3: when an order's delivery was acted on (purchases, the list ticked off, the
-- out-of-stock message): once, at the delivered email, or a day after the picked one.
ALTER TABLE safeway_orders ADD COLUMN handled_at TEXT;

-- F113e: whether the filter's item has been given its "reset it on the fridge" step. Given
-- once, so a step someone takes out stays out.
ALTER TABLE fridge_filter_items ADD COLUMN reset_step INTEGER NOT NULL DEFAULT 0;

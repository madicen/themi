-- F113a: when the fridge last read each filter as having some life left in it. A person's
-- "changed it" after that outweighs a low reading: the fridge is still counting the old one.
ALTER TABLE fridge_filter_items ADD COLUMN fine_at TEXT;

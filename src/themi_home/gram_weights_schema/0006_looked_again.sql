-- F79b: whether F79a's lookup (the pages, then a second search) has tried this weight.
-- NULL: only the old lookup did (queued once more); 0: queued for it; 1: it tried.
ALTER TABLE gram_weights_meta ADD COLUMN looked INTEGER;

-- SG8: the cart as a person leaves it at checkout, and what it teaches.
ALTER TABLE safeway_item_products ADD COLUMN usual_qty INTEGER;  -- a changed quantity

-- A snapshot is kept until its order's delivered email is read (its lines then give the
-- email's products their ids), or for 14 days.
CREATE TABLE safeway_checkouts (
    id INTEGER PRIMARY KEY,
    helper_id INTEGER REFERENCES safeway_helpers(id) ON DELETE SET NULL,
    job_id INTEGER REFERENCES safeway_jobs(id) ON DELETE SET NULL,
    lines TEXT NOT NULL,           -- JSON: [{"id", "name", "size", "qty"}], as checked
    taken_at TEXT NOT NULL
);
CREATE INDEX safeway_checkouts_taken ON safeway_checkouts (taken_at);

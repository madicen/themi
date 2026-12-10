-- SG6: what Themi picked from the helper's search results, so the cart's message can say
-- which products are new. job_id is NULL for a pick the popup asked for.
CREATE TABLE safeway_picks (
    id INTEGER PRIMARY KEY,
    job_id INTEGER REFERENCES safeway_jobs(id) ON DELETE CASCADE,
    item_name TEXT NOT NULL,
    product_id TEXT,
    product_name TEXT,
    picked_at TEXT NOT NULL
);
CREATE INDEX safeway_picks_job ON safeway_picks (job_id);

-- FX4: which Maintenance item is each fridge filter's (made once; matched by name)
CREATE TABLE fridge_filter_items (
    filter  TEXT PRIMARY KEY CHECK (filter IN ('water', 'fresh_air')),
    item_id INTEGER NOT NULL
);

-- IN19: what's on the grocery list in a person's own Todoist or Microsoft To Do, and the row each
-- item stands for (`themi_home.grocery_sync`). `list_id`: another list with the name starts over.
CREATE TABLE grocery_app_items (
    account_id INTEGER NOT NULL REFERENCES linked_accounts(id) ON DELETE CASCADE,
    list_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    text TEXT NOT NULL,
    grocery_id INTEGER REFERENCES grocery_list(id) ON DELETE SET NULL,
    status TEXT NOT NULL CHECK (status IN ('shown', 'done', 'skipped')),
    confirmed INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, item_id)
);

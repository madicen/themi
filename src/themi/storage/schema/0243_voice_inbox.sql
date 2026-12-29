-- IN18: the inbox that Google Tasks filled (GT1a) takes items from any service that has one.
-- `list_id` is where the item is, as its service names it. Removed is also what was there
-- before its owner let Themi use the account, which is left alone.
ALTER TABLE google_task_inbox RENAME TO voice_inbox;
ALTER TABLE voice_inbox RENAME COLUMN task_id TO item_id;

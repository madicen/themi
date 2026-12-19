-- MV1: whether Themi can write to each calendar it reads (Google's accessRole: owner,
-- writer, reader or freeBusyReader), so an event can be moved to every calendar it can write
-- to. '' until the next calendar read fills it in.
ALTER TABLE member_calendars ADD COLUMN access_role TEXT NOT NULL DEFAULT '';

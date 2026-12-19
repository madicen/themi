# Move events: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| MV1 | Move events: the move itself | Move events | [x] 2026-12-18 |

### MV1 · Move events: the move itself
Status: [x] 2026-12-18
Depends on: K3, F34f, F55f, AR8a
Read first: the plan's "Calendars and what can't move", "How a move works" and "Trust, the
audit and the owner's note"; `themi_google/events.py` (`Events`, `change_event`, `_write`,
`themi_events`), `calendar_copies.py` (`COPY`), `connectors/gcal/client.py`, `entries.py`
(`KeptEntries`), `busy.py` (what fills `member_calendars`).
- `member_calendars` gains the calendar's `accessRole`, recorded at each read; "can write" is
  owner or writer.
- `CalendarClient`: `move_event(calendar_id, event_id, destination, send_updates)`,
  `instances(...)`, and `send_updates` on insert and delete. The fake learns them, plus
  `organizer.self`, `accessRole` and a refusal on a named call.
- `CalendarMoves` (Google Calendar module, behind a services key):
  - `where_to(event)`: every writable calendar in the household, named as F55f's `label` says.
  - `why_not(event, member | None)`: the plan's table of events that can't move.
  - `move(event, to, part, by, from_wall)`: each row of "How a move works", copy before delete.
    Updates `KeptEntries` and any `themi_events` row, and writes a `calendar_moves` row.
  - `undo(move_id)`: the move in reverse, reading the event from Google again.
- Category `calendar_move` ("Move an event to another calendar", per member, up to Tier 2),
  in the module's `actions` and its own migration. `calendar_moves` in that migration too,
  ownership household. The module has no schema folder yet: make its first one.
Energy: none (the plan's Energy: moving an event says nothing about energy; its load is read
where it sits by EM5's calendar input).
Tests: each row of the plan's move table, same account and across accounts; guests and
`sendUpdates`; a refused delete leaves the event only where it was; each why-not case; a
read-only calendar isn't offered; Undo of each case, including a split series getting its rule
back; `calendar_moves` holds no title; absent module.

Notes:
- A module of its own, `calendar_moves` ("Move events", Calendar group, icon `CALENDAR_MOVE`),
  as CR18b made twins and copies: `themi_google/calendar_moves.py`, its migrations in
  `calendar_moves_schema/` (`calendar_moves`, household; category `calendar_move`, per
  member, tier 1 up to 2). On in the family template, not the work one. Key
  `keys.calendar_moves`.
- `member_calendars.access_role` is a core migration (0221), since the table is the core's.
  `CalendarBusy` learns it with one calendar-list call at the next read when a chosen
  calendar has none; a person's implicit primary and the family calendar count as owner.
  New on `CalendarBusy`: `access`, `writable`, `account_of` (falls back to their account that
  reads the calendar, for an event further out than what's kept).
- A calendar is named by `Where.key`: someone's primary one by their address, since every
  account calls its own "primary". `move(..., to=key, part)` with part `one`, `this` or
  `following`; `undo(move_id)` within `UNDO_FOR` (2 minutes).
- What's kept follows by reading every calendar again after a move or Undo
  (`CalendarBusy.refresh`), not by `KeptEntries`: copies and twins follow that way too.
  `Events.moved` moves a chat-made event's `themi_events` row.
- Google refusing doesn't leave a failed action to try again: the executor says so in its
  result, the action is done, and there's no `calendar_moves` row (`move` returns None).
- `why_not` returns a word for the page: `copy`, `kept`, `private`, `read_only`; the invite
  check is `invite()` (one Google call). "Private" is the wall's: details not shown there.
- Known limit: cutting a series short (this one and every one after, from a later one) makes
  Google drop the old series' changed instances after the cut; they go across as one-offs.
  Undo gives the series its old rules back, so those come back as plain instances.
- The fake calendar learned repeating events (DAILY/WEEKLY, INTERVAL, COUNT, UNTIL, EXDATE,
  in the series' time zone), instances, `move`, `sendUpdates` (`sent_updates`), `find`,
  `live`, `add_series`; ids Google picks are `ev00001`-style now (5 characters or more).
- No family-facing words yet besides the audit's "Move <title> to another calendar".

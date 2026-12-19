# Move events: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| MV1 | Move events: the move itself | Move events | [x] 2026-12-18 |
| MV2 | Move events: the card on the portrait frame | Move events | [x] |
| MV3 | Move events: landscape and the phone | Move events | [x] |
| MV4 | Move events: the owner's note | Move events | [x] |

Design source: the [Themi Move Events Plan](https://claude.ai/artifact/79xwtp5WRHGB3gtX87wfUm).
Read it with the Claude Docs tools, like the other plans. How it looks is in the mock,
[Wall: move an event to another calendar](https://claude.ai/artifact/NYAv5eXrZhxnUtBRJkQeu9) (an
artifact, read with the artifact tools); where the mock and the plan differ, the plan wins.
Michael asked (2026-12-18) to move an event to another calendar from its card on the wall,
on the frame in portrait and landscape and on a phone. It is the one exception to the Wall
Plan's "Events are not edited from the wall". The prefix is MV.
Rules every MV prompt keeps (the plan's "Rules every MV prompt keeps"):

- Every move and every Undo is staged through `themi.autonomy.stage` under `calendar_move`,
  requested; every Google call goes through the calendar client.
- The copy goes in before the original is deleted; a failed delete takes the copy back out.
- `calendar_moves` keeps ids, calendars, the part moved and old recurrence rules, never titles,
  notes or guests.
- The move's table and category are the Google Calendar module's own (its own migrations, its
  `ownership`, its `actions`). The wall asks the module's service and shows no Move without it.
- The Undo window and the note's wait run on `themi.clock`; tests advance it.
- The fake Google Calendar learns what each prompt needs; no network.
- Every sentence the family reads is checked with Michael before a prompt is marked done.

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

### MV2 · Move events: the card on the portrait frame
Status: [x] 2026-12-18
Depends on: MV1, WL5a
Read first: the plan's "What the family sees"; the mock; `wall/_view_event.html`,
`wall/_sheet.html`, `wall_calendar_pages.py`, `wall_views.py` (`event`, `EventView`).
- Move to another calendar on the Event view, beside Send to <person>'s phone; the "Events are
  changed from your phones" line goes. No Move and a why-not box when `why_not` says so.
- The picker (`/wall/view/event/move`, GET): a row per calendar, with Here now, the row line,
  Not shown on the wall and Guests get a new invite. Keep it where it is.
- A repeating event asks Just this one / This one and every one after, then Pick another
  calendar.
- The POST stages the move (on a frame, as the person whose calendar it leaves, `from_wall` and
  the frame's name) and returns the card in the new calendar's tone with "Moved to ..." and
  Undo. Undo is offered while the card is open (`CLOSE_AFTER`). The timeline and the week strip
  redraw at once (an htmx trigger, not the next poll). Google refusing says so plainly.
- Send to <person>'s phone follows the new calendar.
Energy: none (as MV1).
Tests: page tests at 1080 × 1920 for the card, the picker, the repeating question, Moved with
Undo, Undo, the why-not box and a refusal; CSRF on both POSTs; staged once, as the right person;
a scenario: the cake pickup moves from Michael's calendar to the family calendar and shows in
the Family row.

Notes:
- `wall_moves.py` (themi_home) is the card's side: whether Move shows and the why-not words,
  the picker's rows, the repeating question, what "Moved to ..." says. The routes are in
  `wall_calendar_pages.py` (GET and POST `/wall/view/event/move`, POST `/wall/view/event/undo`).
- On a frame the move is staged as the person whose calendar it leaves, `from_wall` the frame's
  name ("wall" for a frame with none, so a frame is always told from a phone).
- The timeline and the week strip listen for `wall-refresh` (`HX-Trigger` on the move's and
  Undo's answer).
- Fixed on the way: the fake Google calls every account's own calendar "primary", so two adults
  who both chose theirs looked like one shared calendar (`_shared_calendars` in day_summary and
  `WallCalendars.known` now leave "primary" out; Google itself gives addresses). `FakeGcal.share`
  lets two accounts read one calendar, as a real family calendar is.
- Tests: `tests/integration/test_wall_moves.py`, `test_wall_moves_browser.py` (1080 × 1920).
- The full run found MV1's gaps: the schema folder in package data, `calendar_moves` in
  `test_module_lists.py`, and `handlers.json` gaining the `calendar_move` executor (expected).
- Wording (approved by Michael 2026-12-18): the picker's lead "Which calendar should it be on? Its time, place and
  guests stay the same.", its row lines, "Keep it where it is", the repeating question, "Moved
  to ...", "This one moved to X. The other Ys stay on Z.", "Moved to X, this one and every one
  after.", "Back on X.", "That can't be undone now, so it stays here.", "Google didn't take that
  move, so it's still on X.", and the why-not box (title "Moving"; for something Themi keeps in
  step that isn't a task: "Themi keeps this in step with something else it looks after, so it
  stays where it is.").

### MV3 · Move events: landscape and the phone
Status: [x] 2026-12-18
Depends on: MV2, WL12
Read first: the plan's "What the family sees" (Layouts) and the private row of "Calendars and
what can't move"; WL10 to WL12's Notes; `wall.css`'s landscape and phone rules.
- The picker and the repeating question in the landscape card: rows two to a line when more
  than four calendars are offered, so it fits 1080 high without scrolling.
- Phone, upright and sideways: the full-screen card, 44 px rows, one to a line; the same card
  from Today and from a person's day on the People tab.
- On a phone the move is staged as the member signed in. A private event can be moved there
  only by the person whose calendar it's on; on a frame it says it can be moved from their
  phone.
Energy: none (as MV1).
Tests: page tests at 1920 × 1080, 390 × 844 and 844 × 390 (card, picker with two and with six
calendars, repeating question, Moved with Undo); turning the phone keeps the picker open; the
private event on a frame and on each person's phone.

Notes:
- Landscape: `.sheet-moves.many` (more than four rows) is two to a line; the phone's rows are
  44 px, one to a line, upright and sideways (`wall.css`, after the phone-wide sheet rule).
- A person's day (People tab, and the frame's person page) had its schedule as plain lines:
  each is now a button that opens the event's card, and the card's Back says "Back to Erin's
  day" and goes there (`back=` on the address, kept by the picker's and Undo's buttons; only a
  person's page is taken).
- The private-event rule and the signed-in mover were MV1 and MV2's; MV3 tests them on phones.
- The page tests use three calendars for "a few" (the test household has Erin's, Husband's and
  the family's) and six for "many".
- Wording (approved by Michael 2026-12-18): "Back to <name>'s day".

### MV4 · Move events: the owner's note
Status: [x] 2026-12-18
Depends on: MV3
Read first: the plan's "Trust, the audit and the owner's note" and "Energy".
- When a move takes an event off someone's own calendar or puts one on it and they didn't
  make it, one line through the outbox ("Swim lessons moved from your calendar to the family
  calendar, from the kitchen frame."), kind `calendar` (the module's existing kind, row
  receptivity), low priority.
- The note is a scheduler job for when Undo ends. An undone move sends nothing; several moves
  of one event in the window send one note, from where it started to where it ended, or none.
- The Wall Plan's Event view line gets the exception (with the Claude Docs tools: "Events are
  not edited from the wall, except to move one to another calendar (Move Events Plan)").
Energy: no new kind; the note is the `calendar` kind's (receptivity), as the plan's Energy
says.
Tests: who gets the note from a frame and from a phone; none for the family calendar; undone
sends nothing; two moves send one; the kinds test still passes; a scenario of a whole move from
the frame with the note arriving after 2 minutes.

Notes:
- `CalendarMoves.notes(move_id)` decides; the queued job `calendar_moves.note` runs it when
  Undo ends. A later move of the event within a move's window says it instead (the chain from
  where it started to where it ended); back where it started, or undone, says nothing.
- Who's told: the owner of the calendar it left and of the one it joined, unless that's the
  family calendar (Themi's, or one more than one person reads), and not someone who moved it
  from their own phone. Low priority, kind `calendar`.
- The title is read from Google for the note (never kept); "An event" if Google doesn't answer.
- The Wall Plan's Event view line now has the exception.
- Wording (approved by Michael 2026-12-18): "<title> moved from your calendar to the family calendar, from the
  Kitchen frame." (also "from the wall" for an unnamed frame, "from Erin's phone", "Erin's Work
  calendar", "your calendar").

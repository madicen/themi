# Wall: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| WL1 | Wall: the module and the frame's sign-in | Wall | [x] 2026-11-20 |
| WL2 | Wall: the home screen, read-only | Wall | [x] 2026-11-20 |
| WL3 | Wall: today's timeline and the week ahead | Wall | [x] 2026-11-20 |
| WL4 | Wall: ticking things off | Wall | [x] 2026-11-20 |
| WL5a | Wall: the views, part 1 (Event, Day, Weather, Person) | Wall | [x] 2026-11-20 |
| WL5b | Wall: the views, part 2 (List, Dish, Note) | Wall | [x] 2026-11-20 |
| WL6 | Wall: time of day, night, and the frame | Wall | [x] 2026-11-20 |
| WL7 | Wall: event notes in the Event view | Wall | [x] 2026-11-20 |
| WL8 | Wall: deliveries from email in Themi's note | Wall | [x] 2026-11-20 |
| WL9a | Wall: the views' new card | Wall | [x] 2026-11-20 |
| WL9b | Wall: the small lists' cards and Things to cook | Wall | [x] 2026-11-20 |
| WL9c | Wall: the columns say where a tap goes | Wall | [x] 2026-11-20 |
| WL9d | Wall: the Person and Together pages | Wall | [x] 2026-11-21 |
| WL10 | Wall: the screen's shape, sizes and the frame's setting | Wall | [x] 2026-12-03 |
| WL11 | Wall: the landscape layout | Wall | [x] 2026-12-03 |
| WL12 | Wall: the phone's tabs, upright and sideways | Wall | [x] 2026-12-03 |

Design source: the [Themi Wall Plan](https://claude.ai/artifact/Rrt4bF7u69oPFetsw6BW4y).
Read it with the Claude Docs tools, like the other plans. Mock-ups: the
[Themi Wall canvas](https://claude.ai/artifact/Ybh1t657M2eNiwnEkKMA8a) (the home screen and
the Event, Day, List and Note views). Michael asked for it on 2026-11-19 and answered its
open questions on 2026-11-20: tapping a person's column header opens the Person view;
Things to cook opens the Dish view (tick what's in the house, add the rest to Groceries,
Start cooking); the weather opens the hourly Weather view; Groceries opens the List view;
the night view runs from 11 pm to the first morning routine, as a setting; Themi's note
only for open chores from yesterday, deliveries today and weather alerts.

A page, `/wall`, for the Cozyla frame: today's timeline, Michael · Together · Erin columns,
the week ahead, on one portrait screen that changes with the time of day. The prefix is WL
because W is the website redesign. Rules every WL prompt keeps:

- A shared screen guests can see: never email, private events (shown as "Busy"), private
  lists, energy, step-up plans, praise counts, usage or settings. A test in each prompt
  checks what it adds against this.
- Every change goes through `themi.autonomy.stage`, recorded as from the wall with the
  person it was for. Every message to a person goes through the outbox.
- Time from `themi.clock`: the now line, the part of the day, the night view and the
  2-minute close are all tested with a frozen clock.
- Wording follows the plan's "Wording": "from yesterday" in grey, never "late" or red, no
  points or comparisons.
- Server-drawn HTML; htmx only polls and swaps fragments. Drawn for 1080 x 1920 portrait
  (from WL10 also 1920 x 1080 landscape and a phone, picked by the screen's shape);
  touch targets at least 64 px, text at least 20 px on a frame.
- The `wall` module is in the home pack (`themi_home/wall.py`, templates under
  `themi_home/web/templates/wall/`), in the Your day group: the core's standard modules
  never name the wall (CR21b, `test_no_standard_module_names_cozyla_or_the_wall`). It reads
  the calendar through `themi.core.calendar_view`, tasks, routines and lists through their
  stores, and weather through the stored forecast. Being in the home pack, the Dish view
  can use the cooking module directly; no hook is needed.

### WL1 · Wall: the module and the frame's sign-in
Status: [x] 2026-11-20
Depends on: none
Read first: the plan's "How it fits Themi" (The frame's sign-in) and "A screen guests can
see"; `themi/web/auth.py`; `themi/web/passkey_pages.py` (another sign-in path).
- The `wall` module (Your day; off by default) with a settings page entry: Pair a frame,
  and the list of paired frames with name, when paired, last seen and Revoke.
- Wall devices: a migration for `wall_devices` (id, name, token hash, paired_at,
  last_seen_at, revoked_at). Pair a frame shows a 6-digit code valid 10 minutes, used
  once; `/wall/pair` on the frame takes it and sets a `themi_wall` cookie (a random token,
  stored hashed like session tokens, never logged).
- The wall cookie reaches only `/wall`, its fragments and its posts. Everything else
  answers as signed out. A member's own session can also open `/wall` (for a look from a
  phone), seeing the same household screen.
- `/wall` itself is a placeholder in this prompt ("Paired. The wall arrives in WL2.").
Tests: a code works once and not after 10 minutes; a wrong code is refused, and five wrong
tries lock pairing for 10 minutes; the wall cookie is refused on `/`, `/tasks`, `/admin`
and the API; revoking signs the frame out on its next request; the token isn't in the
database or the logs in clear; only admins can pair or revoke.

Notes:
- In the home pack, not the core as the plan said: the core's standard modules never name
  the wall (CR21b's architecture test). `themi_home/wall.py` holds `WallDevices` and the
  routes; its track is `themi_home/wall_schema` (frames, pairing codes, missed codes).
  The plan's "How it fits Themi" says so now.
- The admin page is `/wall/frames` (Admin menu, "Wall frames"), so it's listed on the
  module's page among its pages. Pair a frame shows the code on that page (not a redirect,
  so it's shown once). A new code retires any code still open.
- `/wall/pair` takes the code and an optional frame name ("Wall"). The frame's cookie is
  `themi_wall`, kept 400 days. Each frame has its own CSRF token for WL4's taps
  (`WallDevices.csrf_ok`).
- `/wall` is a placeholder; a member's own session sees it too.
- The module is off unless turned on (not in the family template).

### WL2 · Wall: the home screen, read-only
Status: [x] 2026-11-20
Depends on: WL1
Read first: the plan's "What the family sees" (parts 1, 2, 4 and 6) and "How it fits
Themi" (Where each part comes from, Staying current); the canvas's home screen.
- `/wall`: date and time, the weather (the day's icon, high, tonight's low), Themi's note,
  the three columns and the small lists. The timeline and week are WL3; leave their places.
- Columns: each person's routine steps for the part of the day it is now (time-of-day
  switching beyond the current part is WL6), their chores, and the top few to-dos in the
  wall's to-do order (F18d) with "More on the list". Together: chores with no single owner
  ("Either of you") and the family to-do list. A header line: "N done tonight" or the part
  of the day, never a score.
- Themi's note: at most one, from the heads-up rules, limited to open chores from yesterday,
  deliveries today and weather alerts; nothing when there's nothing.
- Small lists: Groceries still to buy (ticked ones as a count), Things to cook, the Cozyla
  note, from the lists module and its mirrors.
- Each part is a fragment polled with htmx: columns and note every 30 s, weather and small
  lists every 10 min. A failed poll keeps the last fragment and shows "Updated 7:40".
Tests: page tests for each part; Together gets ownerless chores and the family list, not
one person's; a private list and email never appear; no energy, no "late"; the note's three
kinds and its absence; a stale fragment shows "Updated"; a scenario: Michael and Erin's
evening as on the mock-up (routine steps, chores, to-dos in order).

Notes:
- `themi_home/wall_view.py`: `WallView.screen()` gathers the whole screen (`WallScreen`:
  header, weather, note, columns, small lists); the routes render it whole at `/wall` and
  one part at `/wall/part/{top,note,columns,smalls}` for htmx polls (30 s; small lists
  10 min). A signed-out frame's poll gets 401 with `HX-Redirect: /wall/pair`.
- A standalone page (`wall/home.html`, `home/wall.css`, `home/wall.js`), drawn for
  1080 x 1920: `font-size: calc(100vw / 67.5)` makes 1rem 16 px at that width. Member
  colours are classes `tone-p0`..`tone-p3` by member order; Together is `tone-family`.
- Columns: one per member in id order, Together in the middle. A person's routine is the
  one whose window holds now (`current_routine`: the latest started, evening running to an
  hour before quiet hours); chores are repeating tasks assigned to them, due by today;
  to-dos are their one-off tasks, three shown in F18d's order (the rank is copied into
  `wall_view._rank`, since the home pack can't import Cozyla's). Together: chores with
  `either`/`shared`, and shared one-off tasks (five shown). Snoozed and `off_displays`
  tasks are left off. The header's count is tasks done and steps ticked today.
- Themi's note: a weather alert in force, else the oldest chore from before today (one
  either of you can do first). Not deliveries: Themi has no deliveries-today source; the
  plan's line should drop them unless one is added.
- Small lists: Groceries (needed items; bought ones leave the list, so there's no "ticked"
  count to show) and up to two household lists with open items. The Cozyla note isn't in
  Themi, so it isn't shown.
- "Updated 7:40 PM" is client-side (`wall.js` on htmx's send or response errors), from the
  top part's `data-at`; only the markup is tested, not the script.
- Tests: `tests/integration/test_wall_screen.py`, `tests/scenarios/test_wall_evening.py`
  (the mock-up's evening). `with_wall()` there builds the family's app plus the wall and
  any fakes; WL3 onwards can reuse it.

### WL3 · Wall: today's timeline and the week ahead
Status: [x] 2026-11-20
Depends on: WL2
Read first: the plan's "What the family sees" (parts 3 and 5); `themi/drawing/layout.py`;
`themi/standard/day_card.py` (which events it takes); the canvas's timeline.
- Today's timeline: one row each for Michael, Erin and Family in their colours; the window
  from `layout.window` (8 am to 9 pm, stretched to take in earlier or later events); a
  label every two hours on a long day; all-day events as pills beside the heading;
  overlapping events stacked in their row by `layout.columns`. Private events as "Busy".
- The now line and the shading of the past are placed by the server and moved by a few
  lines of script between polls; finished events fade.
- "Tomorrow" as one line of coloured dots and titles under the timeline.
- The week ahead: seven days from tomorrow, up to three events each coloured by person,
  "+N" beyond three, "Free" on an empty day. Fragments: timeline every 30 s, week every
  10 min.
Tests: the window and stacking match the day card's for the same events; an evening event
stretches the window; a private event is "Busy" with no place or notes in the page; the now
line's position at a frozen time; an empty day is "Free"; "+N" past three.

Notes:
- `WallView.events(day)`: each member's own events (`DaySummary.events(scope="mine",
  tasks=False)`, so Themi's task copies stay off), each once; the family calendar's go in
  the Family row. A person's titles show only when they share their calendar's details
  with their partner (`CalendarPreferences.calendar_details == "partner"`, K1); anyone
  else's are "Busy". That's the plan's "a private event shows as Busy", read through the
  setting Themi already has. Places and notes never show on the home screen.
- `lay_out_today()` is pure: `layout.window` from 8 am (stretched for an earlier or later
  event), a `Timeline` from 0 to 100 for positions in %, `layout.columns` per row for
  stacking. Ticks are the day card's labels ("noon").
- No calendar module (no `keys.calendars`): no timeline and no week; the slots stay empty.
- Positions are `data-x`/`data-w`/`data-lane(s)`, placed by `wall.js`: the site's policy
  allows no inline styles. The script also moves the now line and the shaded past every
  minute by the frame's clock, between the 30 s refreshes. Parts `today` (30 s) and `week`
  (10 min).
- The week: seven days from tomorrow, all-day events first, three each and "+N more".

### WL4 · Wall: ticking things off
Status: [x] 2026-11-20
Depends on: WL2
Read first: the plan's "Tapping things" (the first two rows) and "How it fits Themi" (Taps).
- `POST /wall/tap` (CSRF as other posts; the wall device has its own token): tick and
  untick a routine step, chore or to-do, through `themi.autonomy.stage` as the person whose
  column it's in, marked as from the wall. The fragment comes back already changed.
- Together items ask "Who did it?" (Michael, Erin, Not yet) inline; the answer is the
  person. Ticks reach Cozyla through the existing sync; ticks made on Cozyla show at the
  next poll.
- Praise, follow-ups and whose-chore logic see the person, as they do for a tick in chat.
Tests: a tick and an untick reach the task store and the Cozyla mirror (fake); a Together
tick needs a person and records it; the audit row says from the wall; a follow-up for that
chore isn't sent after the tick; a revoked device's tap is refused; a scenario: Erin ticks
"Bring bins in" on the wall and Themi's evening heads-up doesn't mention bins.

Notes:
- `POST /wall/tap` (the frame's own CSRF token, or a member's session's) takes an item's
  key (`task-12`, `step-5-2026-11-19`). Only items showing on the wall now can be tapped
  (`WallView.find`); anything else answers with the columns, unchanged. The answer is the
  columns fragment, already changed.
- Staged as `wall_tap` (a new category in the wall's track, `0002_wall_tap.sql`: "Tick
  things off on the wall", automatic, family) with `requested=True`, as the person whose
  column it's in; a Together item asks "Who did it?" (each person, and Not yet) and is
  staged as the one picked. The audit has "Tick off <title> on the wall".
- `WallTaps.execute`: a task is `complete(..., ticked_on="on the wall")`, so the person gets
  the same warm word as for a tick on Cozyla, and the Cozyla sync sends it on; unticking a
  one-off is `reopen`. Steps are `Routines.tick`/`untick`.
- Things done today stay on the wall, struck through (`done_between`), Together's with
  "<name> did it". A chore's round can't be undone (Themi has no way to), so a done chore
  is shown but isn't a button.
- The prompt's "no follow-up after the tick" turned out not to be testable: a chore due
  today gets one nudge, and nothing follows within the evening either way. The test is
  instead the warm word reaching the right person.

### WL5a · Wall: the views, part 1 (Event, Day, Weather, Person)
Status: [x] 2026-11-20
Depends on: WL3, WL4
Read first: the plan's "Tapping things" (the rules above the table, and the Event, Day,
Weather and Person rows); the canvas's Event and Day views. Split from WL5 (2026-11-20).
- One view at a time, sliding up over the dimmed home screen; Close or Back, a tap on the
  dimmed screen, or 2 minutes with no touches closes it. A view never opens another (the
  Day view's arrows change its day in place).
- Event: whose calendar, time, "Happening now · N minutes left" or how long until it starts,
  place, leave-by when the travel lead-in has one, and Send to <person>'s phone through the
  outbox. No editing. The Busy rule from WL3 holds here too.
- Day: that day's timeline in the same rows, all-day pills, what's due that day, its
  weather once in range, arrows to the day before and after.
- Weather: the hourly forecast for the rest of the day, laid out like the Day view.
- Person: that person's whole day: events, morning, afternoon and evening routines with
  each step ticked or not, chores and to-dos for today; ticks as in the column.
Tests: each view's page test; Send to my phone queues one outbox message to that person;
the Person view shows all three parts of the day; the Event view shows a Busy event with
nothing else; the 2-minute close is in the page (the script closes it).

Notes:
- Split from WL5 (seven views in one prompt was too much); WL5b has List, Dish and Note.
- `themi_home/wall_views.py` (`WallViews`): `event`, `day`, `weather`, `person`. Each view
  is a fragment (`/wall/view/event?day&m&c&e`, `/wall/view/day/<date>`,
  `/wall/view/weather`, `/wall/view/person/<id>`) swapped into `#wall-view`, wrapped by
  `wall/_sheet.html`'s macro (backdrop, sheet, Close). `wall.js` empties it on Close, a tap
  on the backdrop, or `data-close-after` (120 s) without a touch. That timer is the
  script's, so it's tested only as markup, not with a frozen clock.
- Event: found again from the event's member, calendar id and event id (in each timeline
  block's address). The Busy rule holds: a Busy event shows only its time and whose.
  "Leave around" uses travel's `rough_drive` (no lookup). There's no event description in
  Themi's calendar store, so the plan's "notes shortened" isn't shown. Send to <name>'s
  phone: the owner, or anyone for a family-calendar event; the outbox, as a reply
  ("From the wall: ...").
- Day: today to 13 days out; another day's timeline has no now line or shading
  (`TodayLine.live`). Due that day: open tasks due that day, with whose. Weather from the
  forecast's day once it's in range.
- Weather: the stored forecast's hours from this hour to midnight, with a chance shown from
  10%.
- Person: their own events, every routine with its steps, chores due by today and to-dos due
  by today (or undated). A tap there posts `view=person/<id>`, answers with the view, and
  sends `HX-Trigger: wall-refresh`, which the columns part listens for.
- The timeline markup is a macro (`wall/_timeline.html`) shared by today and the Day view.
  Column headers, week days, the weather and timeline blocks are buttons now.

### WL5b · Wall: the views, part 2 (List, Dish, Note)
Status: [x] 2026-11-20
Depends on: WL5a
Read first: the plan's "Tapping things" (the List, Dish and Note rows); the canvas's List
and Note views.
- List (to-dos and Groceries): the whole list in order, an Add box, "Ticked off lately";
  an item's words offer Tomorrow, Next week, Give to <other person>, Make it a family to-do,
  Change the words. All through `stage`.
- Dish (a Things to cook item): its ingredients as a checklist; Add the rest to Groceries
  puts the unticked ones on the grocery list, once each; Start cooking opens the cook
  screen on the wall when the dish has a recipe. The home pack's cooking and recipes are
  used directly; without a recipe, the view shows the item alone.
- Note: the note, why Themi mentioned it, and its answers (for a chore: They're in, which
  asks who with Both of us; Later tonight; In the morning, which leaves it for the morning
  message).
Tests: each view's page test; Give to moves the task; Add the rest adds only unticked
ingredients and not ones already on the list; the Note's In the morning leaves the chore
for the next morning message and off the wall tonight.

Notes:
- List: `/wall/view/list/todo/<member id>`, `todo/family`, `groceries` ("More on the list";
  the Groceries card). Changes post to the same address with `op` (tomorrow, nextweek,
  give, family, words, add, bought) and go through `wall_tap` as the list's owner (the
  first member for the family list); `WallTaps._change` calls `reschedule`, `reassign`
  (`shared=True` for a family to-do), `update`, `create`. Only rows on that list can be
  changed. Adding to Groceries goes through the grocery list's own `grocery_list_add`
  category (so it may wait for a yes, as everywhere else). "Ticked off lately": one-offs
  done in the last 7 days. The category's label is now "Change to-dos and lists from the
  wall" (`0003_wall_lists_and_note.sql`).
- Dish: a household list whose name has "cook" in it ("Things to cook") makes each of its
  items a Dish button. The recipe is the cookbook's best match (exact, or every word in its
  name); its ingredients are `RecipeGroceries.known` (as already read, else by rule: no
  model call on the wall). Add the rest stages `grocery_list_add` with the unticked ones
  not already needed, as the first member.
- Start cooking differs from the plan: it asks who's cooking and starts their session
  (`Cooking.start`), so the cook screen is on their phone, not the frame. The cook screen
  is a member's own page (`/session`), and the frame isn't anyone's sign-in; opening it on
  the frame would need a cook-only sign-in for the frame (a follow-up, if wanted). Not
  covered by a test: starting reads the ingredients with a model call.
- Note: `WallView.note()` is now a `WallNote` (text, why, key, task). The Note view offers
  It's done (asks who for an either chore, with Both of us, staged as the first member),
  Later tonight (quiet until 9 pm, `wall_note_quiet`), In the morning (quiet until 6 am;
  the chore stays open and overdue, so the morning message's tasks have it), and Got it for
  a weather alert (quiet 12 hours).
- Changes made in a view answer with the view and `HX-Trigger: wall-refresh`; the columns,
  the note and the small lists refresh on it.

### WL6 · Wall: time of day, night, and the frame
Status: [x] 2026-11-20
Depends on: WL5b
Read first: the plan's "What the family sees" (By time of day) and "Setting up the frame".
- Columns switch routine part by the routine's own morning, afternoon and evening times;
  "Nothing set for this evening" for a person with none.
- The night view from the household's bedtime setting (default 11 pm) to the first morning
  routine: a dim screen with the time, tomorrow's plan and one reassuring line. A touch
  shows the full screen until 2 minutes without touches.
- An installable web app: a manifest (`display: fullscreen`, portrait, icon, start URL
  `/wall`) and a small service worker that serves the last screen when Themi can't be
  reached. The page asks for a screen Wake Lock and asks again when it's visible again.
- The module's guide: the setup steps from the plan, and what to do if the frame shows
  "Updated" for long.
Tests: morning, afternoon, evening and night at frozen times; a person with no evening
routine; a touch at night, then back to night after 2 minutes; the manifest's fields; the
bedtime setting moves the night view; a scenario: the wall at 11:33 pm shows tomorrow, not
Erin's morning "Walk dog".

Notes:
- Routines by part of the day came with WL2 (`current_routine`); WL6 tests morning,
  afternoon, evening and night at frozen times.
- `WallSettings` (household, `bedtime`, "23:00") is the module's `household` model, so
  it's on the module's page (MP5). Night runs from bedtime to the first routine anyone has
  (`WallView.morning()`, 8 am by default); a bedtime after midnight works too.
- The night view is its own part (`/wall/part/night`, every 60 s) carrying `data-night`;
  `wall.js` puts the body in `night` (the dim screen) and a touch adds `awake` for two
  minutes. The touch is the script's, so it's tested as markup only. Before midnight it
  shows "Tomorrow, <day>"; after, "This morning". Its plan: the day's first events and each
  person's first routine's first two steps.
- `/wall/manifest.webmanifest` (full screen, portrait, the home pack's icons) and
  `/wall/sw.js` (`home/wall-sw.js`, scope `/wall` via `Service-Worker-Allowed`): the page
  itself is kept and served when Themi can't be reached; its parts aren't, so the page
  shows "Updated" until they come back. Screen Wake Lock is asked for on load and again
  when the page is visible again.
- The guide (`themi_home/setup/wall.md`) has the frame's steps and the bedtime.
- Not looked at on the frame or in a browser: everything is tested through the pages. To
  try it: turn the Wall module on, restart, pair the frame from Wall frames.

### WL7 · Wall: event notes in the Event view
Status: [x] 2026-11-20
Depends on: WL5a
Read first: the plan's Event view ("the event's notes shortened").
Michael's follow-up on 2026-11-20: calendar events have notes; use them. WL5a left them out
because K1 never kept descriptions.
- The calendar read keeps each event's description as plain text (`calendar_entries.notes`,
  HTML tags gone, lines kept, at most 600 characters), on `Entry.notes`.
- The Event view shows them under "Notes", shortened at a word to 280 characters, only when
  the event's details are shown at all (a Busy event shows none).
- The notes never reach the model: `CalendarBusy.context` and `event_line` leave them out.
Tests: notes shown a line each, HTML stripped; long notes shortened; a Busy event's notes
hidden; a scenario that the notes are kept and that neither person's prompt has them, even
with details shared.

Notes:
- This changes K1's rule ("never descriptions"): they are kept now, for showing on the
  wall only. Jinja escapes them, and no prompt reads them. K1's test that there's no
  `description` column still holds (the column is `notes`); a new test next to it checks
  the model never sees them.
- Notes ride on `WallEvent.notes` ("" unless the details are shown), so the Event view
  needs no second read.

### WL8 · Wall: deliveries from email in Themi's note
Status: [x] 2026-11-20
Depends on: WL5b
Read first: the plan's "Themi's note" and "Which notes suit the wall".
Michael's follow-up on 2026-11-20: delivery information can come from emails. WL2 left
"a delivery today" out because Themi had no source for it.
- Email triage fills a `delivery` for any email about a parcel coming to the family: the
  shop's name only (never what's in it: the wall is shared and a parcel can be a present),
  the day it's expected or came, and `on_the_way`, `out_for_delivery` or `delivered`.
- `Deliveries` (Google pack, `keys.deliveries`) keeps them as a verdict listener, a row per
  email in `deliveries`, two weeks. An undated email counts for the day it arrived when
  it's out for delivery or delivered; an undated "on its way" is left out.
- The wall's note: a weather alert, then parcels that came today ("A delivery from Chewy
  came today. It may be at the door."), then chores from yesterday, then parcels due today
  ("Deliveries from Amazon and Chewy are due today."). "Got it" quiets it; a parcel that
  then comes is a new note.
- A household setting on the Wall module's page, `deliveries` (on), turns them off.
Tests: due, came, several shops, the order against a chore, other days and undated, Got it,
the setting, an email with no parcel; that the wall never shows what's in it; the parse.

Notes:
- Verdict listeners run before the first-sync check, so a parcel in mail found by a first
  sync still counts (it's data, not an action).
- Nothing tells the person on Telegram; the wall's note is the only place it shows.

WL9a to WL9d restyle the wall from Michael's mock-ups of 2026-11-20 (the Wall plan's "A second
look (WL9)"; the canvas "Themi Wall, second look", https://claude.ai/artifact/Jp23vHPueukDYKDKHcdsaZ,
shows the result). Every WL9 prompt keeps what the F-prompts added to the wall, unchanged in
behaviour, and its tests stay green without loosening:
- F52a/F52b: full screen on the frame, and the dark look (every new colour is a token in both
  looks, checked by `tests/unit/test_wall_look.py`).
- F53: each person's chosen colour and the columns' order. The new views and pages take the
  person's tone, never a fixed green or pink.
- F55c: a routine with steps still open stays after its window.
- F55d: the emoji beside chores, to-dos and routine steps, on the home screen and on the new
  Person and Together pages and in Done today.
- F55e: Themi's chameleon on the note.
- F55f: the week ahead's calendar chips, a tap hiding that calendar there, and "+N more"
  counting only what's shown. WL9 doesn't restyle the week ahead.
- WL7/WL8: an event's notes in its view, and deliveries in Themi's note.

### WL9a · Wall: the views' new card
Status: [x] 2026-11-20
Depends on: WL5b, F55f (both change `wall.css`; start after F55f is `[x]`)
Read first: the plan's "A second look (WL9)" (its table's first row); `_sheet.html`, every
`_view_*.html`, `wall.css` (the WL5a/WL5b blocks, light and dark), `wall.js` (`data-close`, the
2-minute close). From Michael's mock-ups of 2026-11-20 (the Groceries and Things to cook
pictures): a centred card over the dimmed home screen, not a sheet from the bottom.
- `sheet()` takes a kicker, a title, a kind line and a foot line, and draws a centred card:
  rounded, at most ~85% of the screen's height and scrolling inside, an ✕ in the corner (64 px
  target), the kicker small and in the view's colour, the title large, the kind line under it,
  the view's body, the foot line, and a full-width **Back to the wall** button filled with the
  view's colour (its text keeps 4.5:1 in both looks). The grip and the plain Close go.
- Each view's words. Kickers: Event and Day "Plan together" (or the person's name for one
  person's event), Weather "Today", List and Dish "Household", Note "From Themi". Kind lines,
  for example: Groceries "A short list for your next shop."; a to-do list "In Themi's order.
  Tap the words for more." (it replaces `sheet-note`). Foot lines: Groceries "2 items to pick
  up" and "Shared with Michael and Erin" (the household's members, by name); a to-do list
  "8 open"; others none. Plain, no scores, nothing that hurries.
- Groceries' rows grow to the mock-up's size (about 5.5rem, 1.6rem words, a large ring).
- Everything else about the views stays: one level deep, tapping outside closes, the 2-minute
  close, the Add box, the item menu, Send to my phone.
Tests: each view has its kicker, title and Back to the wall, and no grip; Back and ✕ carry
`data-close`; the Groceries foot counts the open items and names both people; a to-do list's
foot counts its rows; `test_wall_look.py`'s contrast check covers the filled Back button in
light and dark; the existing view tests pass unchanged except where they read the old Close.
Scenario: none (the wall is looked at).

Notes:
- `_sheet.html`: `sheet(label, tone, foot)` draws the card (✕ and **Back to the wall**, both
  `data-close`, so wall.js closes them as it closed Close); `head(kicker, title, lead)` its top.
  Styles only by class (the site's policy allows no inline styles); a view with no tone is
  neutral (`var(--tone, var(--fg))`, Back in `--on-fg`).
- Tones: Event its row's (`EventView.tone`), Day, Dish and Groceries the household's
  (`together_tone()`), a to-do list its owner's, Person the person's; Weather and the note
  neutral. Kickers: Event `whose` ("Erin's calendar"), Day `near`, Weather the date, kept from
  WL5a rather than the prompt's "Plan together", since they say more.
- Groceries' foot names the household in the wall's order ("Shared with Erin and Husband"),
  from `ListView.shared_with`; empty: "Nothing to pick up".
- Tests: `tests/integration/test_wall_card.py` (7); `test_wall_look.py` names the Back button
  and kicker pairs (already held by the "blocks" and "on a card" pairs). No existing test changed.
- Not looked at on the frame or in a browser.

### WL9b · Wall: the small lists' cards and Things to cook
Status: [x] 2026-11-20
Depends on: WL9a
Read first: the plan's "A second look (WL9)" (rows two and three); `WallView.smalls` and
`SmallList` (`wall_view.py`), `_smalls.html`, `dish_view` and `_view_dish.html`, the dish
routes in `wall.py`. From the mock-ups: "GROCERIES · Pound plus bar · Saltines · 2 items ·
Open list →" and "THINGS TO COOK · … · 4 ideas · Open ideas →".
- Groceries and Things to cook are two cards side by side at the foot of the wall: the name
  small and in caps in its colour, up to four items run together with " · " over two lines at
  most, then a foot row: the count on the left ("2 items", "1 item", "4 ideas"; empty:
  "Nothing needed" / "No ideas yet") and **Open list →** / **Open ideas →** on the right. The
  whole card is one button (at least 64 px tall). The Cozyla note keeps its own card, after
  them, only when there is one.
- **Open ideas** opens a Things to cook view (WL9a's card, kicker "Household", kind line
  "Ideas for whenever you're ready.", foot "4 ideas saved"): the dishes numbered 01, 02 …
  in big rows. Tapping a dish unfolds it in place, like the list view's item menu: its
  ingredients to tick and **Add the rest to Groceries**, and **<name> is cooking** when it
  has a recipe; tapping it again folds it. A dish with no recipe says so in one line. That
  replaces opening the Dish view from the home screen; `/wall/view/dish/{id}` stays for links
  and tests, drawn inside the new view with that dish unfolded.
- Groceries' card opens the Groceries List view as now.
Tests: the counts match the lists, singular and plural; the whole card is the button; the
note's card only when there's a note; Open ideas lists the dishes numbered in order; a dish
unfolds and folds; Add the rest to Groceries from an unfolded dish adds only the unticked
ingredients, once each, and the view stays open on that dish; Start cooking works from it.
Scenario: none.

Notes:
- `_smalls.html`: a card per list; Groceries and Things to cook are one `<button>` each
  (`/wall/view/list/groceries`, `/wall/view/dishes`) in the household's colour
  (`SmallList.tone`, `count`); another household list is a `<section>` with its count and no
  link. The " · " between items is CSS (`::before`), so the page's words are unchanged.
- No "No ideas yet" card in practice: the wall already leaves out a household list with
  nothing open (WL2), so an empty Things to cook has no card. The wording is in the template.
- `dishes_view` / `DishesView` and `_view_dishes.html` (replaces `_view_dish.html`):
  `/wall/view/dish/{id}` is the same view with that dish unfolded, and its add and cook
  POSTs come back to it with what they did.
- Changed tests: `test_wall_list_views.py::test_a_dish_shows_its_ingredients_to_tick` finds the
  dish's link in the Things to cook view, not on the home screen (the wiring moved);
  `test_wall_card.py::test_a_dish_is_a_household_card` kicker "Household".
  New: `tests/integration/test_wall_dishes.py` (7); `test_wall_look.py` dish-number pairs.

### WL9c · Wall: the columns say where a tap goes
Status: [x] 2026-11-20
Depends on: WL9a
Read first: the plan's "A second look (WL9)" (rows four and five); `WallView._person`,
`_together`, `_done_item`, `TODOS_SHOWN`, `FAMILY_TODOS_SHOWN` (`wall_view.py`);
`_columns.html`; where `done` comes from (the time each task was ticked).
- Each column's header gets a small ↗ at its right; the Together header becomes a button too
  (until WL9d, it opens the family to-do List view).
- Each column ends with a foot button in its colour: **View full day →** for a person (the
  Person view), **View shared list →** for Together. It sits at the bottom of the column, so
  the three line up.
- A ticked item stays in place, struck through, for 10 minutes after it was ticked, so a
  wrong tap can be undone there. After that it folds into one quiet line at the end of its
  section, "✓ 3 done" (Together: the same, never who did more). The header's "3 done tonight"
  is unchanged. A chore's round that can't be unticked folds at once.
- Past the items shown, one line "+2 more" (it replaces "More on the list"); a tap opens
  what the foot button opens.
Tests: a tick at 22:00 is struck through at 22:09 and folded into "✓ 1 done" at 22:11 (frozen
clock); the fold counts each section's own; "+N more" counts what isn't shown; each foot
button's target; the Together header is a button; `test_wall_evening.py`'s screen text
changes only by the folds and the new buttons (say which lines in the commit).
Scenario: `test_wall_evening.py` — Erin ticks "Clean the bird cage", it stays struck through,
and ten minutes later it's in "✓ 1 done".

Notes:
- `FOLD_AFTER` (10 minutes) in `wall_view.py`; `_done_tasks` now carries when each was
  ticked; `WallSection.folded` and `more` (now a count). The section stays while it has only
  folded ticks ("Chores ✓ 2 done").
- **Deviations** (both keep something the wall had):
  - Routine steps don't fold: a routine is this part of the day's short checklist, so its
    ticked steps stay struck through, as before. Only chores, to-dos and Together items fold.
  - "+N more" still opens the person's (or family's) to-do List view, not the Person view:
    the List view is the only place on the wall with an item's menu (Tomorrow, Next week,
    Give to, Make it a family to-do, Change the words).
  - A chore's round folds after ten minutes like the rest, not at once, so a tap always
    shows (and `test_a_done_chore_stays_ticked_and_cant_be_unticked` is unchanged).
- Together's header and foot open the family to-do List view until WL9d's Together view.
- Changed tests: `test_wall_screen.py` ("+1 more" for "More on the list");
  `test_wall_evening.py`'s column text gains the foot buttons, and the scenario ticks Erin's
  bathroom chore and sees it fold. New: `tests/integration/test_wall_fold.py` (5).

### WL9d · Wall: the Person and Together pages
Status: [x] 2026-11-21
Depends on: WL9c
Read first: the plan's "A second look (WL9)" (rows six and seven) and "Tapping things";
`WallViews.person`, `_routines`, `_tasks`, `PersonView` (`wall_views.py`); `_view_person.html`;
`WallView._together`; the timeline's events for today (`WallEvent`, "Busy" for private ones).
From the mock-ups "Michael's day", "Erin's day" and "Better together".
- The Person view becomes a whole page over the home screen, in the person's colour, with a
  "← The wall" button at the top (it closes like any view: the 2-minute close stays).
  Top: the date, "<Name>'s day" large in their colour, then a banner: "3 done tonight" (or
  the part of the day's word when nothing is done yet) and "4 chores and 3 to-dos on your
  list". Then two columns. Left, **Schedule**: today's events top to bottom with their times
  ("All day", "Noon", "6:30–8:30 pm"), a private one as "Busy", past ones faded; under them,
  when nothing else is on before bedtime, a quiet box "Room to breathe · Nothing else this
  evening" (morning/afternoon by the part of the day). Right: this part of the day's routine
  with "3 to do", then Chores, then the whole To-do list under "Work through these at your own
  pace." The other parts of the day's routines fold to one line each ("Morning routine · 4
  steps"), which unfold in place. Everything ticks in place, as now.
- A new Together view, the same page in the family colour: "Together", a banner "This
  evening" · "4 open · 3 done", then Family to-do and Either of you on the left and **Done
  today** on the right, each with who did it in grey; tapping a done one unticks it. Ticking
  an open one still asks "Who did it?". `/wall/view/together`; the Together column's header
  and foot open it (WL9c's stand-in goes).
- At the foot of both: "The whole family, at a glance →", back to the wall.
- Still nothing private, no email, no scores, no comparison between people.
Tests: the schedule's order and time words at a frozen time; a private event is "Busy"; Room
to breathe shows only when nothing else is on before bedtime; this part of the day comes
first and the others fold; ticks in place on the page; Together's Done today lists who did it
and unticks; ticking in Together asks who; the 2-minute close; nothing private on either page.
Scenario: `test_wall_evening.py` — tapping Erin's "View full day" shows her chores and
to-dos with "3 done tonight"; tapping Together's shows the family list and what's done.

Notes:
- `_sheet.html`'s `page()` (a whole page: "← The wall", "The whole family, at a glance", both
  `data-close`; the same 2-minute close) and `item()`. `_view_person.html` rewritten;
  `_view_together.html` new, at `/wall/view/together`; the Together column's header and foot
  open it.
- `PersonView` gains the page's fields (`schedule`, `breathe`, `routines` as `RoutinePart`,
  `chores`, `todos`, `opened`); `sections` still holds everything tappable, so a tap finds its
  item as before. `?open=<routine id>` unfolds a folded part; a tap there carries `open`, so it
  stays unfolded. A routine whose window is now stays open when all ticked; only the last one
  (F55c, its window over) folds once done.
- "Room to breathe": shown when no timed event of theirs ends after now ("Nothing else this
  evening"), including a day with nothing on the calendar.
- `TogetherView` and `/wall/tap` with `view=together`: an open one asks who (as the column);
  a done one-off unticks; "tap to undo" only shows when something there can be.
- **Follow-up:** a one-off task keeps no "who did it" (only a chore's round does, in
  `task_runs`), so Done today names who only for chores, as the column always has. Storing it
  needs a `completed_by` column and the tick paths to fill it.
- Changed test: `test_wall_views.py::test_the_person_view_is_their_whole_day`, because the
  page folds the other parts of the day: it now checks Morning is open at 9 am and that
  Afternoon and Evening each unfold to their step. New: `tests/integration/test_wall_pages.py`
  (11); `test_wall_evening.py` opens Erin's page and Together.
- Looked at: the home screen, Groceries, Things to cook, a person's page and Together,
  rendered from a test scenario and screenshotted at 1080 x 1920 in headless Chrome (dark).
  Not yet on the frame itself.

### WL10 · Wall: the screen's shape, sizes and the frame's setting
Status: [x] 2026-12-03
Depends on: WL9d, F69c
Read first: the plan's "Landscape and phone (WL10 to WL12)"; the
[Wall: landscape and phone mocks](https://claude.ai/artifact/QYgHbSgyPeE4BfoBM2fJvn) canvas;
`wall.css` (the `html.wall-root` font size, F58c's one-screen rule), `wall.js` (the resize
refit, the look's "follow the frame"), `wall-fit.js`; `wall/home.html`; `wall/frames.html` and
`WallDevices` (F52a's `display`, kept per frame the same way); the manifest route in `wall.py`.
Michael asked on 2026-12-03 for the wall to turn with the frame and to work on a phone.
- The page knows its shape: `portrait`, `landscape`, `phone` or `phone-wide`, as
  `data-shape` on `<html>`. A small script in the page's `<head>`, before the first paint,
  sets it: when the screen's shorter side is under 600 CSS px, `phone-wide` if wider than
  tall, else `phone`; otherwise `landscape` when wider than tall, else `portrait`. It listens on `matchMedia` (orientation and the 600 px width/height queries), so
  turning the frame or the phone changes it at once, without a reload, and then refits
  (`themiWallFit.fitWall`, F69c's flow). No user-agent sniffing.
- Sizes per shape, in `wall.css` keyed on `data-shape`: portrait keeps
  `font-size: calc(100vw / 67.5)`; landscape uses `calc(100vh / 67.5)` (`dvh` where it's
  used now), so 1920 x 1080 reads as the portrait frame does; `phone` and `phone-wide` use a
  plain 16 px with 44 px touch targets. Nothing else about portrait changes.
- Each frame's **Layout** on Wall frames, under its display: *Follow the screen* (default),
  *Always portrait*, *Always landscape*. A migration adds `wall_devices.layout` (null = follow).
  The page renders the frame's choice as `data-layout`; the script uses it in place of the
  screen's shape when set. A member's own session always follows the screen.
- The manifest's `"orientation"` becomes `"any"` (it locks portrait now), so the installed
  app turns with the frame.
- In this prompt landscape and the phone shapes only get their sizes: the portrait
  arrangement drawn at that size, on one screen, nothing cut off. WL11 and WL12 lay them out.
Energy: none (no new data stream, no outbox kind).
Tests: the Layout setting saves per frame, admins only, and renders as `data-layout`; a
member's session never gets one; the manifest says `"any"`; the head script is in the page
before the stylesheet's first use. Browser (headless Chrome, as `test_wall_flow_browser.py`):
at 1080 x 1920 the shape is portrait and 1rem is 16 px; at 1920 x 1080 landscape and 16 px;
at 390 x 844 phone and at 844 x 390 phone-wide; resizing the window from 1080 x 1920 to 1920 x 1080 flips the
shape with no reload; *Always portrait* holds portrait at 1920 x 1080.

Notes:
- `home/wall-shape.js`, a plain (not deferred) script in the head before the stylesheets: the
  site's CSP allows no inline script. It sets `data-shape`, listens on three `matchMedia`
  queries and `resize`, and sends `wall-shape` on window, which `wall.js` refits on.
- Sizes: portrait unchanged (`100vw / 67.5`); landscape `min(100vh / 67.5, 100vw / 120)`, so a
  wider-than-16:9 screen still fits; a frame held to portrait on a wide screen takes
  `min(100vw / 67.5, 100vh / 120)` (9 px at 1920 x 1080); phone and phone-wide 16 px.
- `wall_devices.layout` (`0011_wall_layout.sql`), `WallDevices.set_layout`, `LAYOUTS`; Wall
  frames has a Layout select per frame, posting to `/wall/frames/{id}/layout` (admins).
- Changed test: `test_wall_night.py`'s manifest check now expects `"orientation": "any"`.
- New: `tests/integration/test_wall_shape.py` (6), `test_wall_shape_browser.py` (2). The
  existing browser tests draw the page without the shape script, so they're portrait as before.

### WL11 · Wall: the landscape layout
Status: [x] 2026-12-03
Depends on: WL10
Read first: the plan's "Landscape and phone" (Landscape, at 1920 x 1080); the canvas's
artboard "Landscape frame (1920 x 1080)" (`Main.dc.html`), not "Landscape, bigger timeline";
`wall/home.html` and its parts (`_top`, `_note`, `_today`, `_columns`, `_week`, `_smalls`);
`wall-fit.js` (column fades); F69c's flow and `wall-flow.js`; `_sheet.html` (views and pages);
`_alerts.html`, `_night.html`.
- With `data-shape="landscape"` the screen is a grid: the top bar across (date and time left,
  Talk to Themi and Body double centred, weather right); under it a left side about three
  quarters wide and a rail about 430 px (at 1920) on the right.
- Left: the timeline card, its rows and now line as WL3 drew them, with the all-day chips
  and Themi's note on the card's heading line (the note keeps its tap and its ✕; on one line,
  cut short with an ellipsis). Under it the three columns side by side fill the rest of the
  height, each scrolling and fading at its foot as F70e's do, with their footers.
- Rail: the week ahead as seven rows (day, then that day's events in each person's colour,
  "Free" when empty; F55f's calendar chips kept), then the household lists as stacked cards
  (the strip's lists in its order, Choose lists last), the rail scrolling when they don't fit.
  The coverflow is portrait-only: `wall-flow.js` doesn't lay out in landscape.
- The same parts and fragments as portrait, rearranged with CSS (grid areas on `.wall-screen`
  keyed on `data-shape`); markup changes only where a part needs a wrapper. Polls, taps and
  ticks unchanged.
- Views and sheets open centred over the screen, no wider than the portrait frame (67.5rem);
  whole pages (WL9d's Person and Together) use the full width with their two columns. The
  alerts (WA) and the night view centre.
Energy: none.
Tests: page tests that every part is in the landscape page and nothing private is added
(shared with portrait). Browser at 1920 x 1080 with the scenario's evening (`with_wall()`,
`test_wall_evening.py`'s data): the timeline, three columns and rail sit side by side; nothing
spills past the screen (`scrollHeight` of `.wall-screen` equals its height); a long column
scrolls and fades; the rail's lists are stacked cards, not the flow; a view opened is centred
and no wider than 67.5rem; turning to 1080 x 1920 gives back the portrait page exactly
(the existing portrait browser tests unchanged). Look at it rendered dark and light, and note
it in Notes.

Notes:
- CSS only on the page (`wall.css`, keyed on `html[data-shape="landscape"]`): `.wall-screen`
  becomes a grid, areas `top top / today week / cols week / cols lists`, the rail 27rem. The
  week spans the timeline's row and the columns' top, so the lists get what's left under it
  and scroll. No markup changed. `#wall-view` is taken out of the grid (an empty cell over the
  top bar would catch its taps).
- Themi's note sits over the timeline card's heading, right, one line with an ellipsis (the
  head's chips get `padding-right` via `:has()`); with no timeline it's its own card there.
- The week ahead: one row a day, its events on the line, "Free" when empty.
- The lists: `wall-flow.js` stands down in landscape (and the phone shapes, for WL12):
  `stacked()` clears what it placed, no card is inert, no drag; it re-lays on `wall-shape`, so
  turning back upright gives the coverflow again. A list card's rows are one column in the rail.
- Views centre at 57.5rem (the portrait sheet's width); whole pages are full width; the night
  view centres at 67.5rem; the alerts centre at 67.5rem unless tucked.
- New: `tests/integration/test_wall_landscape_browser.py` (2). Looked at it in headless Chrome
  at 1920 x 1080, dark and light, with and without a calendar. Not yet on the frame itself.
- In the evening, today's past events crowd the timeline's left edge; portrait does the same
  (the timeline's window starts near now), so it isn't from this prompt.

### WL12 · Wall: the phone's tabs, upright and sideways
Status: [x] 2026-12-03
Depends on: WL10, WL9d
Read first: the plan's "Landscape and phone" (Phone, at 390 x 844; Phone sideways, at
844 x 390); the canvas's "Phone: Today tab", "Phone: Lists tab" and "Phone: People tab"
artboards (`Phone.dc.html`, play them) and "Phone sideways: Today", "Lists" and "People"
(`PhoneWide.dc.html`); Michael liked the sideways one on 2026-12-03;
WL9d's Person and Together pages (`_view_person.html`, `_view_together.html`,
`_sheet.html`'s `page()`); `_smalls.html` and the List view; `_week.html`; WL3's timeline
events (`TodayLine`, `WallEvent`).
- With `data-shape="phone"`: a slim top bar (time, short date, weather), the page between,
  scrolling, and a tab bar fixed at the foot: **Today**, **Lists**, **People** (icon and word,
  the current one marked, `aria-current`). The tab bar is hidden in the other shapes.
- **Today:** Talk to Themi and Body double side by side; Themi's note; today as a list (time,
  a bar in the person's colour, the title, past ones faded, a now line where now falls, "All
  day" ones first, "Busy" for private ones; Tomorrow underneath), built from the timeline's
  events, not a second calendar read; then the week ahead as a seven-day strip with a dot per
  person busy that day, the busy days listed under it. A tap on an event or a day opens its
  view as on the wall.
- **Lists:** each list the strip shows, in its order, as a card with all its items, ticking
  in place as the strip does (`/wall/smalls/tap`); Things to cook's rows open their dish;
  Choose lists at the end.
- **People:** a Michael · Together · Erin switcher (the column order, F53's colours), then
  that one's whole page as WL9d draws it (the same template parts, without its "← The wall"
  and "The whole family, at a glance" links). Ticks, "Who did it?" and folding as there.
- **Sideways** (`data-shape="phone-wide"`), the same tabs and parts, rearranged with CSS for
  the short height: the tab bar becomes a rail about 76 px wide down the left edge (icon over
  word, stacked); one slim top line holds the time, short date, Talk to Themi and Body
  double as small pills, and the weather. Today: Themi's note and today's list on the left,
  the week ahead and Tomorrow on the right. Lists: the cards in two columns. People: the name
  with the switcher beside it on one line, then the person's sections flowing in two columns
  (CSS columns, a section never split). Rows 44 px. Turning the phone keeps the tab, the
  person and the scroll position's part.
- The tab and the person are in the address, `?tab=today|lists|people&who=<member id or
  together>`, kept with `history.replaceState`, so a refresh or the installed app reopens
  where it was. The server renders the asked tab whole (it works without the script).
- Only the shown tab's parts poll; switching tabs fetches the new one (`/wall/part/...`, new
  parts as needed). Views open full screen on the phone, closing as now.
- The phone is a member's own session or a frame; either way the same household screen, the
  same guest rules.
Energy: none.
Tests: each tab's page renders from `?tab=` with the scenario's evening; Today's list order
and time words at a frozen time, a private event as "Busy", the now line between the right
events; Lists ticks in place; People shows the picked person's page and Together's done list;
nothing private, no email, no scores on any tab; a hidden tab's parts don't poll. Browser at
390 x 844: the tab bar stays at the foot while the page scrolls; tapping Lists and People
switches without a reload and the address follows. At 844 x 390: the rail is on the left
and the top line holds the buttons; Today's two columns sit side by side; People's sections
flow into two columns with none split; turning between 390 x 844 and 844 x 390 keeps the tab
and the person.
Scenario: `test_wall_evening.py` on a phone: Erin opens People, picks herself, ticks "Take
meds", and the frame's column shows it done.
Notes:
- One page for every shape: `home.html` draws all three tabs' parts, `data-tab` on `<html>`
  says which shows, and `wall.css` (`html[data-shape^="phone"]`) hides the rest. The tab bar
  is plain links (`/wall?tab=...`), so it works without the script; `wall.js` switches in
  place, keeps the address with `replaceState`, and an `htmx:beforeRequest` gate skips polls
  for parts not on the shown tab. The frames are unchanged (the tabs are hidden there).
- Today's list is `TodayLine.agenda` (the timeline's own blocks, so a private event is "Busy"
  there too), with the now line after `now_after`; all-day chips above it and Tomorrow under
  it as on the wall. The week ahead adds a list of the busy days under the strip.
- Deviation: the People tab's page is fetched by htmx (`hx-trigger="load"` on `#wall-view`,
  the server picks whose: `?who=`, else the signed-in member, else the first column), so it
  needs the script; the switcher and the rest of the tab are server drawn. It reuses WL9d's
  page as is, with its back link hidden by CSS.
- Deviation: the Lists tab's cards show their first items as the wall does, not all of them;
  a card's head opens the whole list. Ticking in place works as on the strip.
- Turning the phone keeps the tab, the person and the open page; the scroll position isn't
  carried across (the page is laid out afresh).
- New: `tests/unit/test_wall_agenda.py` (2), `tests/integration/test_wall_phone.py` (6),
  `tests/integration/test_wall_phone_browser.py` (4), and the scenario
  `test_erin_ticks_her_meds_from_her_phone`. `test_wall_landscape_browser.py` only had a long
  line split. Looked at in headless Chrome at 390 x 844 and 844 x 390, dark and light; not
  yet on a real phone.

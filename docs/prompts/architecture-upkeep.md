# Architecture upkeep: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| AR1a | Test setup: one database template with every module's tables | Architecture upkeep | [x] 2026-12-15 |
| AR1b | Test setup: one Chrome per test process | Architecture upkeep | [x] 2026-12-15 |
| AR1c | Test setup: test-changed for pages, and CI's halves | Architecture upkeep | [x] 2026-12-15 |
| AR2 | Module loading: declared order, and a failed install taken back whole | Architecture upkeep | [x] 2026-12-15 |
| AR3 | Scheduler: a slow job holds up nothing else | Architecture upkeep | [x] 2026-12-15 |
| AR4 | The build prompts: finished ones out of the way | Architecture upkeep | [x] 2026-12-15 |
| AR5a | One list of modules | Architecture upkeep | [x] 2026-12-15 |
| AR5b | A module says what its messages are | Architecture upkeep | [x] 2026-12-15 |
| AR6a | Tasks and the outbox: ways to ask, not tables to read | Architecture upkeep | [x] 2026-12-15 |
| AR6b | A check that modules keep to their own tables | Architecture upkeep | [x] 2026-12-15 |
| AR7a | The wall: cards and layers from the modules | Architecture upkeep | [x] 2026-12-15 |
| AR7b | The wall: alerts and columns from the modules | Architecture upkeep | [x] 2026-12-15 |
| AR7c | The wall: a router per view | Architecture upkeep | [x] 2026-12-15 |
| AR8a | Tables kept by their feature: emails and calendar | Architecture upkeep | [x] 2026-12-15 |
| AR8b | Tables kept by their feature: lists, routines and groceries | Architecture upkeep | [x] 2026-12-15 |
| AR8c | Tables kept by their feature: devices, appliances and the oven's timer | Architecture upkeep | [x] 2026-12-15 |
| AR8d | Tables kept by their feature: accounts, check-ins and the rest | Architecture upkeep | [x] 2026-12-15 |
| AR9a | Pauses hold what asks something or can wait | Architecture upkeep | [x] 2026-12-15 |
| AR9b | The wall: modules' cards with four people or more | Architecture upkeep | [x] 2026-12-15 |

Michael's answers to what AR5b and AR7a left open (2026-12-15).



From the architecture audit of 2026-12-15 (asked for by Michael): what was good enough for
twenty modules and isn't for a hundred. No design doc: each prompt says what was found, and
how to find it again. Rules every AR prompt keeps:

- Nothing the family sees changes. Golden files change only where the prompt says so. A
  behaviour that turns out to need a decision is listed in Notes for Michael, not changed.
- A prompt that finds a bug starts with a failing test for it.
- Measure before and after, and write both in Notes. Compare runs made one after the other:
  another session's tests can double a time.

### AR1a · Test setup: one database template with every module's tables
Status: [x] 2026-12-15
Depends on: none
- Found: tests copy a database already migrated (`tests/fixtures/db.py`), but it had only the
  core's tables. Since CR6 the modules have their own tracks, so every app a test built ran 27
  tracks again, most of `build_app`'s time. Every website a test built compiled its pages
  again too.
- The template holds every installed module's tables (`ownership.build`). `core_db()` is the
  core's alone.
- Compiled page templates are kept for the test process (`tests/fixtures/web.py`).
- With the tables always there, no test would notice code that reads the table of a module
  that's off. So a test on `core_db()` runs every job and opens every page with no features,
  with the standard modules only, and with the family's without connectors.
- Coverage measures `themi_cozyla` too; it was left out when the pack was made (CR21c).
Energy: none (no new data stream or outbox kind).
Tests: the template is the real schema, the core's and each module's; the absent-module test,
seen to fail on a planted breach; an ordinary fixture has no module migrations left to run.
Notes:
- Files run before and after, alone in one process: five website files 81-83s to 50s; seven
  mixed files 99-115s to 73-77s (the database part only).
- Three files that test what a module's own track brings (`test_expense_sheets`,
  `test_task_parts_track`, `test_autonomy`) use the core's tables alone (`make_core_store`),
  which is what they had before.
- `template_packages()` is read once per process, in production as well: it went over every
  installed package each time a template was loaded.
- What's left in a website test is mostly FastAPI working out its 260 routes for each app
  (about 0.2s). Not touched: caching it would reach into FastAPI's insides.

### AR1b · Test setup: one Chrome per test process
Status: [x] 2026-12-15
Depends on: none
- Found: each browser test started and stopped its own Chrome, built the website twice (once
  to serve it, once only to sign in), and waited in steps of a tenth of a second.
- `tests/fixtures/chrome.py` holds the harness, moved from `test_session_page_browser.py`
  (which still offers it, as 30 files import it from there). The first page starts Chrome;
  each page gets its own browser context (cookies, storage, window), thrown away after it.
  `pytest_sessionfinish` stops it. One that died is started again.
Energy: none.
Tests: two pages share a Chrome and nothing in it; a Chrome that died is started again; a
stopped Chrome leaves no profile. The last replaces the test that looked for each page's own
profile, and `free_port`'s test patches it in its new place: both reached into what moved.
Notes:
- The fold and cook screen files, old and new in turn: 83s to 57-64s, CPU 45s to 29s.

### AR1c · Test setup: test-changed for pages, and CI's halves
Status: [x] 2026-12-15
Depends on: AR1a
- Found: `make test-changed` ran every test when any file that isn't Python had changed. Of
  the last 600 commits, 74 changed `wall.css` and 73 `tools.json`.
- While testmon runs, the page files (templates, stylesheets, scripts) each test file opens
  are noted in `.test_reads/` (`tests/fixtures/page_reads.py`). A changed page runs the test
  files that read it, and a changed golden file the tests that mention golden files
  (`tools/changed_tests.py`). Anything else that isn't Python still runs everything, and so
  does a page no test has been seen reading.
- `.test_durations` refreshed: it was from 2026-11-08, with 3,600 of today's 6,900 tests, so
  CI's two halves were split half by guesswork.
Energy: none.
Tests: what each kind of changed file runs; only files newer than the last run count; a test
file's reads are kept and added to.
Notes:
- The first `make test-changed` after this is a full run, as there's no record yet.
- Not seen: pages read by a Themi a test starts as another process (the CLI and `make dev`
  tests). `make test-all` is still the check before a commit.

### AR2 · Module loading: declared order, and a failed install taken back whole
Status: [x] 2026-12-15
Depends on: none
Read first: `src/themi/modules/context.py`, `loader.py`; CR18b's and SP1's Notes.
- Bug: a module that looks for another with `maybe()` while it installs, and doesn't name it
  in `requires` or `optional`, loses the link when the other installs later, without a word.
  A new Themi's modules load in the order they were turned on, so it happens: Pantry turned
  on before Email triage never reads a receipt (no listener, no `pantry.receipts` job). The
  family's own order loses nothing. Found by installing the family's modules in shuffled
  orders and comparing every list of hooks, tools and jobs. Lost in some order:
  - `pantry` without `email_triage` (it names `gmail`, which isn't what it looks for);
  - `body_double` without `tasks` (its nudge button);
  - calendar's `Events` without `email_triage` (events from emails);
  - `children_baby` without `day_summary` (two morning blocks) and `pantry` (supplies);
  - `trips` without `tasks` (a task's trip detail);
  - the Cozyla to-dos without `lists` (`put_list_on_wall`).
- Declare them. Then the shuffle is a test: a dozen fixed seeds, each compared with the
  template's order, so the next one fails a test instead of a family.
- Bug: a module whose install raises is "taken back" (SP1), but only from the services, tools,
  channels, executors, mirrors and usage. What it added to the energy model (conditions, load
  sources, inputs, kinds), to the outbox (listeners, `child_safe`), and to another module's
  listeners (the task board's) stays, and runs. Take those back too. `ctx` hands a module
  what it needs to register, so prefer having it record each addition with how to undo it
  over copying more objects' insides.
Energy: none (no new stream; a module that failed no longer feeds the model).
Tests: the shuffle; each loss above as its own failing test first; a module that registers
one of everything and then raises leaves nothing behind.
Notes:
- Each module above names the other in `optional`. `pantry` names `email_triage` instead of
  `gmail`, which triage needs anyway. The Modules page shows these where it says what a
  module works with, so its words there changed for these six.
- `tests/scenarios/test_module_order.py`: the template's order against its reverse (every two
  modules the other way round) and 11 shuffles, about 2s; and each lost link by itself.
- The taking back copies every object a module can reach (`_Snapshot`: the services, what's
  provided, and Themi's objects those hold) rather than having `ctx` record each addition.
  There are about 60 places where a module adds to another's list directly, and the next one
  would have had to remember to go through `ctx`; this way there's nothing to remember.
- What's in a list or dict isn't followed (a module that changes an object inside one), and
  neither are module-level globals: nothing registers that way today.

### AR3 · Scheduler: a slow job holds up nothing else
Status: [x] 2026-12-15
Depends on: none
Read first: `src/themi/scheduler.py`, `src/themi/storage/db.py` (`transaction`), RC3c's Notes.
- Found: `run_due` awaits about 95 periodic jobs, then the queued ones, in turn. A job waiting
  on Gmail or a model (60s before one call times out) holds up the outbox's flush, cooking
  timers and body double blocks, which are queued jobs. Shown with a 3s job: the timer was 3s
  late. A job that never returns stops all of them, and nothing says so.
- Lanes: what people wait for (the outbox flush, timers, blocks) never waits for what talks to
  a service or a model. Each job still runs one at a time with itself.
- A limit on how long one periodic job may take, logged with its name when it's passed, and
  the slowest jobs shown where the admin pages show health.
- Jobs that interleave are new: before choosing the lanes, find every `db.transaction()` that
  holds across an `await`, and every pair of jobs that write the same rows. Say what you
  found in Notes.
- `run_due()` stays the way tests tick it, and in the order it has now.
Energy: none.
Tests: a job that hangs doesn't delay a timer or the flush; one never overlaps itself; a
stop waits for the job in progress, as now; scenario tests unchanged.
Notes:
- A job says it's `prompt` where it's registered (`ctx.periodic(..., prompt=True)`,
  `scheduler.handler(kind, prompt=True)`), and has a lane to itself: the outbox's flush,
  `cooking.timer`, `body_double.tick` and `music.watch`. Everything else shares the background
  lane, one after the other as before, so no two of those interleave that didn't.
- Limits: 10 minutes for a periodic job, 30 for a queued one (a session's step pictures). A
  periodic one runs again when it's next due; a queued one goes back with the usual backoff.
  Stopping it is what a restart already did to it.
- The Usage page (admins) lists the slowest jobs since the start, when one took a second or
  more. In memory only. `/health` is unchanged: it's read by the container's check.
- Looked for: no `db.transaction()` holds across an `await` (an AST search of all 43). Jobs
  in different lanes that touch the same rows: the cooking and body double jobs set single
  columns, guarded by `seq`, `fired_at` or `ended_at`, as they had to be for a tap on the page
  at the same moment. The flush and a job that sends: a task's nudge waits for one that was
  sent, and one still being sent wasn't seen, so two could have gone together. The outbox now
  counts one on its way as out, for the kinds with a gate.
- The daily limit still counts only what was sent: a job sending while the flush runs could
  go one over it, as a chat reply in that moment already could.

### AR4 · The build prompts: finished ones out of the way
Status: [x] 2026-12-15
Depends on: none
- Found: this file is 2.7 MB and 40,000 lines, nearly all of it done. 472 of the last 600
  commits changed it, it's the likeliest conflict between two sessions, and "implement the
  next prompt" starts by opening it.
- `docs/BUILD_PROMPTS.md` keeps how it works, the technical choices, one line per track, and
  the prompts not yet done. A finished track moves whole to `docs/prompts/<track>.md`, ids and
  Notes as they were. A prompt moves when it's done, in the commit that finishes it.
- The Progress table lists what's open; a finished prompt's line moves with it.
- `tools/prompts.py`: next (the first that can be taken, with its dependencies' state), show
  an id from whichever file, and a check that no id is in two places or missing. `make lint`
  runs the check.
- CLAUDE.md's "Implement the next prompt" says so, and its list of design docs moves to a
  file of its own that CLAUDE.md points at: it's read in full at the start of every session.
Energy: none.
Tests: the tool on a small made-up set; every id in today's file is found after the move.
Notes:
- BUILD_PROMPTS.md went from 2.7 MB and 40,000 lines to 66 KB and 1,100. 42 files in
  `docs/prompts/`, one per track. Every line of the old file is in one of them (compared line
  by line), except the headings of tracks with nothing left to do.
- `python tools/prompts.py next`, `show ID`, `file` (moves what's finished) and `check`.
  Split and moved prompts count as finished; deferred, parked and waiting ones stay, and
  `next` says why it passed them over.
- CLAUDE.md went from 15 KB to 8. The design docs are in docs/DESIGN_DOCS.md.
- A session with prompts of its own in the old file: keep its new text in BUILD_PROMPTS.md,
  then `python tools/prompts.py file`.

### AR5a · One list of modules
Status: [x] 2026-12-15
Depends on: AR2
- Found: a new module is written down in `pyproject.toml`, `family.toml`, `app.py`'s imports
  and `family_modules()`, and `core/keys.py` twice. `family_modules()` is a second copy of the
  family template with a test that they agree; only the tests and `make dev` use it, and what
  the Pi runs goes through `resolve_start`.
- Tests and `make dev` build their modules the way a real start does: the template's names,
  each built from its settings, with the fakes as the connectors. `family_modules()` goes, and
  `app.py` imports no pack.
- `core/keys.py` names every pack's classes from the core. Each pack keeps its own keys (CR10
  meant to); the core's file has the core's.
Energy: none.
Tests: golden files unchanged; `check_packs` drops its exemption for `themi.app`.
Notes:
- `themi.config.on_clients(clients)`: the template's modules on clients given by module name;
  one that needs a client and isn't given it is left out with what requires it. `make dev`
  uses it, and the tests' `family_modules` (`tests/fakes/wiring.py`) is one line around it.
  `build_app` takes the modules it's to load and no connectors, and `app.py` imports no pack.
- A new module is now written down in `pyproject.toml` and, if the family has it,
  `family.toml`.
- Parcels and weather, which aren't in the template, now install last in the tests, as they do
  when someone turns them on.
- `test_the_family_template_is_family_modules_in_order` is gone with the second list it
  compared; what `on_clients` gives is tested against the template instead.
- Keys: 52 home and 9 Google ones are in their packs' own `keys.py`, which take in the one
  before's (home has Google's and the core's). The core's file keeps 16 of the packs' that the
  core itself asks for, listed apart: they're what's left of the core knowing the packs.
- Bug found (F87): a page's fixed words kept the pronouns they were first drawn with until
  Themi started again ("Ways she can help"), as Jinja works a filter on fixed text out once.
  AR1a's shared compiled pages showed it. Fixed, with its test.

### AR5b · A module says what its messages are
Status: [x] 2026-12-15
Depends on: AR5a
- Found: `channels/pauses.py` lists by hand which outbox kinds each pause holds, so the core
  names feeders, litter boxes and Safeway, and a new kind is in no list until someone
  remembers. `google_task`, `gram_weight` and `parking_question` are in none. The kinds that
  go at once or aren't counted are a second list, in `outbox.py`.
- A kind is declared once, by its module, beside its energy row: which pauses hold it, whether
  it answers something, whether it breaks through. `pauses.py` and `outbox.py` read those.
- The holds are exactly today's. Kinds in no pause are listed in Notes for Michael to decide.
Energy: none (the rows move with their kinds, unchanged).
Tests: every pause holds what it held, from a list written before the change; a kind sent and
not declared fails, as `test_energy_kinds` does now.
Notes:
- `themi.channels.kinds.MessageKind(name, energy, held_by, timing)`, declared once in the
  module's `message_kinds` (it was `energy_kinds`). `timing` is "held", "answer" (held by a
  pause alone, not counted) or "at_once". The core's own are `kinds.CORE`; the ones several
  modules send are shared constants there and in each pack's `kinds.py`.
- `pauses.TOPICS` is now the pauses' names; `outbox.py`'s `ANSWER_KINDS`, `BREAKTHROUGH_KINDS`
  and `UNCOUNTED_KINDS` are gone.
- A kind counts whether its module is on or off, so a message left waiting by a module since
  turned off is held as it was.
- The trip pause held `fridge_filter`, which nothing sends (it's a button's name; the nudge
  goes as `maintenance`, which the trip holds), so it's gone from the list.
- For Michael to decide: 60 of 99 kinds are held by "pause everything" and by no other pause.
  Many should be (what they asked for, an oven left on). The ones worth a look, as they ask
  something or could wait: `google_task`, `gram_weight`, `parking_question`, `take_task`,
  `task_taken`, `which_list`, `selfcare`, `closing`, `business`, `cooking_note`,
  `expense_gsheet`, `calendar_twin`, `talk_actions`, `tracking`, `chores`, `todos` and the
  children's `child.cue`, `child.job_slip`, `child.jobs_season`, `child.milestone_ask`.
  Resting and burnout hold none of them today. Each is one word in its module's declaration.

### AR6a · Tasks and the outbox: ways to ask, not tables to read
Status: [x] 2026-12-15
Depends on: none
- Found: 12 files besides `tasks.py` write the `tasks` table. Six have the same code: send a
  task's nudge, then store its outbox id (feeders, litter box, vacuum, laundry, maintenance,
  the email audit). 24 files besides `outbox.py` read the `outbox` table, often by a
  `dedupe_key LIKE`, and two write it (`approvals.py`, `tasks.py`).
- `TaskBoard` gets what they do: send a task's nudge, set its category, its reason and its
  title. `Outbox` gets what they ask: is this still waiting, when did the last one like this
  go, which message was it, change a waiting one's words.
- Move them over, a commit per group. Where the copies differ, keep each one's behaviour.
Energy: none.
Tests: the new methods; the scenario tests of every module moved, unchanged.
Notes:
- `themi.channels.messages.Messages(db)`: what the outbox can be asked (`waiting`, `asked_at`,
  `last`, `find`, `count`, `status`, `is_waiting`, `shown_as`, `replied_since`…) and the few
  changes that are another feature's to make (`withdraw`, `reword`, `ended`). `Outbox` is one;
  the energy model and the command line make their own. `Outbox.settle` makes what was sent
  stop asking. A message is found by what it's about: the start of its dedupe key.
- `TaskBoard`: `send_nudge`, `withdraw_for`, `asked_at`, `last_nudge_sent_at`, and the quiet
  changes (`retitle`, `set_category`, `set_reason`, `set_importance`, `set_for_both`,
  `set_off_displays`, `from_elsewhere`, `end_snooze`, `close`, `raised_overdue`).
  `nudges_for(task_id)` and `nudged_task(row)` are the one place that knows the key's shape.
- Nothing outside `themi.channels` names the `outbox` table now, and nothing outside
  `tasks.py` writes `tasks` (they were 24 and 12 files). 20 others still read `tasks`; left, as the
  prompt says writes.
- Kept as they were: the email audit still withdraws nothing before its nudge, and laundry's
  sent ones are settled however old they are, where the task list looks back a limited time.
- One text changed and nobody sees it: renaming a task rewords a waiting nudge only while it
  still waits (a message that went between the two statements was reworded in the table).

### AR6b · A check that modules keep to their own tables
Status: [x] 2026-12-15
Depends on: AR6a
- `tools/check_tables.py`, in `make lint`: a module's code writes only its own tables and goes
  through another's methods for the rest. The owners are there already (`Module.ownership`,
  MG1), except that 200 of 335 tables are the core's, most of them a feature's. Say whose
  they are beside `CORE`; moving them between tracks isn't needed.
- What breaks the rule today is listed in the tool, and the list may only shrink (as
  `check_layers`' `KNOWN` did).
- A core migration that makes a feature's table fails it too: `talks` (0206) and `parcels`
  (0178) came after CR6 said they wouldn't.
- The same for private methods: about 135 uses of another object's `_name` in 43 files, most
  of them `_today`, `_tz`, `_owner` and `_bump`, which are public in all but name. Rename the
  ones others use; the check holds the rest.
- `check_layers` learns the packages made since: `energy`, `migration`, `drawing` and
  `themi_cozyla`.
Energy: none.
Tests: planted breaches are caught, as in `test_check_packs`.
Notes:
- `tools/check_tables.py`, in `make lint`: a table is changed only by its own feature's files.
  `WRITERS`, beside `CORE`, says which those are for the core's 200; a module's own tables are
  its own files' (those named like its class's file, and `ALSO` in the tool). Account
  migration may touch any.
- KNOWN has 38 (file, table) pairs, most often `devices` (5 connectors unlinking) and `emails`
  (6 files marking what they did with one). Two a reader wouldn't guess: the wall's pack
  changes `lists` and `list_items`, and the AI page changes `members`.
- It also fails a read of `outbox` outside `themi.channels`, and a core migration after 0218
  that makes a feature's table. It can't see a table whose name is put in by an f-string (two
  places: the litter box's named codes, the tween page's privacy scopes, both their own).
- Private names: pyright's `reportPrivateUsage`, on for `src`, does it, so there's no list to
  keep. 150 uses of 57 names were made public with pyright's own rename, so by what they
  refer to and not by their text: `_today`, `_tz`, `_owner`, `_bump` and the like without the
  underscore, a few with a clearer name (`_https` is `require_https`). 7 uses are left: of
  another object of the same class, `os._exit` and `__version__`.
- `check_layers` holds `drawing`, `energy` and `migration` to the core's rule, and knows
  `themi_cozyla`. No breach found.
- The whole suite: 7,089 passed.

### AR7a · The wall: cards and layers from the modules
Status: [x] 2026-12-15
Depends on: AR5a
Read first: the Themi Wall Plan; `wall.py`, `wall_view.py`, `wall_views.py`.
- Found: the wall looks up 22 modules by name and knows how each one's things are drawn and
  ticked. `wall.py`'s `routes` is one function of 1,646 lines with nearly 60 routes. The three
  files are where most of the last month's commits went.
- `ctx.wall(WallPart(...))`, as `ctx.dashboard_panel` does for the dashboard: a module adds
  its card, or a layer over the whole wall, and what a tap does. The wall keeps the frame, the
  columns, the order and who may see what.
- The baby card, the picture routines, "she helped" and the trip's away screen.
- The wall's frames, its taps and its side of a request leave `wall.py` for their own files.
Energy: none.
Tests: the wall's tests unchanged, each card with its module off; golden routes unchanged.
Notes:
- `themi.modules.wall`: `WallPart` (a card, a layer, who helped, and its routes) and `WallDesk`,
  what the wall gives those routes (who's looking, the form after its CSRF check, a part drawn
  again). `ctx.wall(...)` adds one; a name taken twice is an error.
- Moved to their modules, each in `themi_home/web/*_wall_pages.py`: the baby card, the picture
  routines, "she helped", the away screen. `WallScreen.baby/.little/.away` are gone: `cards`
  and `layers` hold whatever was brought, in `order`.
- Changed a little, unseen: with its module off, a part's address answers 404, where it used to
  answer an empty part, and its empty `<div>` isn't on the page.
- `wall_devices.py` (the frames), `wall_taps.py` (what a tick does) and `wall_desk.py` left
  `wall.py`, which is down from 2,170 lines. `WallDevices.csrf_ok` and `Trips.sitter_tap` had
  no users left and are gone.
- Test changed: `test_wall_fullscreen.py` imports `DISPLAYS` from where it is now.
- For Michael: with four people or more, Together becomes a strip and the cards at its top
  (baby, picture routines) aren't drawn there. It was so before; left as it is.

### AR7b · The wall: alerts and columns from the modules
Status: [x] 2026-12-15
Depends on: AR7a
- The alerts above the wall come from the modules that know them, each with what its own
  taps do: the fridge door, the kitchen's timers (cooking and the oven), her reminders.
- A school age child's column is the School module's, and so is a tick on it.
- The Google pack may not import the home pack, so leaving and the parcels stay the wall's.
Energy: none.
Tests: the wall's tests unchanged, each with its module off.
Notes:
- `WallPart` gained `alerts`, `timers`, `columns`, `tapped`, `answered` and `cancel`. The fridge's
  door is `fridge_wall.py`, the cook timers and the oven's `kitchen_wall.py`, a school age
  child's column and her reminders `school_wall.py` (one long function before, a section a
  method now).
- The order of the alerts is still the wall's (`ranked`), and so are its settings (kitchen
  alerts, sounds) and what's kept of an answer.
- The wall no longer reads `cooking_timers` for whose timer it is: `CookingTimers.owner_of`.
- Still the wall's own: leaving and the parcels (the Google pack may not import the home pack),
  the top note's leftovers, and a child's talk and projects in their views (KT6, KT7).

### AR7c · The wall: a router per view
Status: [x] 2026-12-15
Depends on: AR7b
- `wall.py`'s `routes` becomes a router per view, sharing the `Desk` from AR7a.
- Other big files (`tasks.py`, `travel.py`) aren't split for their size: only when a prompt is
  working in them.
Energy: none.
Tests: the wall's tests and its routes unchanged.
Notes:
- `wall.py`'s `routes` is 25 lines: it includes a router per view (`web/wall_*_pages.py`: home,
  tasks, calendar, talk, focus, lists, notes and alerts, frames) and the modules' own. What
  they share is on `Desk` (`wall_desk.py`: who's looking, a form, a sheet, a tick); Talk and the
  body double share `Talkers`. `wall.py` went from 2,170 lines to about 130, and the largest of
  the new files is 457.
- The same 58 addresses as before (compared by script).
- Tests changed, imports and a logger's name only: `test_wall_list_views.py`,
  `test_wall_page.py`, `test_wall_screen.py` and `test_wall_alerts.py` (the "Wall sound" line is
  logged by `themi_home.web.wall_note_pages` now).
- Still big: `wall_view.py` (2,013 lines) and `wall_views.py`. What's left there is the wall's
  own drawing; a card moves out of it when a prompt next works on it.

### AR8a · Tables kept by their feature: emails and calendar
Status: [x] 2026-12-15
Depends on: AR6b
- Found: `tools/check_tables.py` KNOWN has 38 places where one feature changes another's table.
  No bug is known from them; the risk is that a change to a feature misses a writer it doesn't
  know of. Each gets a method on the feature that keeps the table, and comes off the list.
- No generic `update(table, ...)`: a method says what happened. A second file is allowed
  (`ALSO`, `ALSO_WITH`) only when it's the same feature, and Notes say why. Where a method does
  more than the old SQL did, a test covers it and Notes list it.
- `emails` (triage, the audit, the buttons, expected mail, parcels, receipts): one `Emails`.
  `calendar_entries` and `calendar_events`: one place each. The audit's items and the sender
  offers triage writes.
Energy: none (no new data stream or outbox kind).
Tests: the existing ones unchanged, a test per method; the known list is shorter by what went.
Notes:
- 11 of the 38 are gone (27 left). `connectors/gmail/emails.py` `Emails` (sorted, counted as,
  tracking, amount, receipt), `connectors/gcal/entries.py` `KeptEntries` (add, change, remove),
  `calendar.py` `FollowedEvents` (the events that follow a task or a maintenance item, which
  had the same code twice), `EmailAudit.email_handled` and `senders.suggested`.
- `Emails` and `KeptEntries` need only the database, so a feature can use them with Gmail or
  the calendar off, as their SQL did.
- The one difference: an offer of senders that was made before keeps its id, where the job's
  own insert would have failed. `candidates` leaves those out, so it doesn't come up.
- Tests: `tests/unit/test_kept_tables.py`; none of the existing ones changed.

### AR8b · Tables kept by their feature: lists, routines and groceries
Status: [x] 2026-12-15
Depends on: AR8a
- `lists` and `list_items` (Cozyla, buying), `routine_items` and `wall_routine_once` (Cozyla's
  routines), `grocery_list` (OurGroceries). AR8a's rules.
Energy: none.
Tests: as AR8a.
Notes:
- Six more are gone (21 left). On `Lists`, `heard_list`, `heard_item`, `heard_change` and the
  like for what a mirror heard, and `sent`; `someday_asked` for buying. `Routines.heard_item`.
  `CozylaRoutines.just_for`. `MirroredGroceries`, the grocery list's side of OurGroceries.
- A mirror's changes don't go through `rename`, `tick` or `finish`: those mark a change as still
  to send, and tidy somebody's words. Writing them as separate methods says so.
- `routine_items` has triggers that tell the wall of a change (`0080_routines_wall.sql`). The
  order around them is as it was: the link is cleared, then the step removed.

### AR8c · Tables kept by their feature: devices, appliances and the oven's timer
Status: [x] 2026-12-15
Depends on: AR8b
- One "forget this provider's devices" for the five connectors; one class for appliances'
  cycles (dishwasher, laundry); the litter box's CatGenie rows. The oven cancels a cook timer
  with its own SQL, past `CookingTimers.cancel`: through it, or Notes say why not. AR8a's rules.
Energy: none.
Tests: as AR8a.
Notes:
- Ten more are gone (11 left). `forget_devices(db, provider)` beside the accounts store, for the
  five connectors' `unlink`. `CatGenieWatcher.asked`, moved from the litter box's commands.
- `themi_home/connectors/device_log.py` (`DeviceLog`): what a device said last, and a washer's,
  dryer's or dishwasher's run. The five watchers had the same statement each; they use it too,
  so `device_states` and `appliance_cycles` have one file as their home.
- The oven's timer: through `CookingTimers.cancel`, by `cleared_at_the_oven`, which finds whose
  it is. It isn't `changed`, which would go back to the oven.
- One difference: with the cooking module off, an oven timer cleared at the range no longer
  cancels the cook screen's row. Nothing shows or sends that row while the module's off.

### AR8d · Tables kept by their feature: accounts, check-ins and the rest
Status: [x] 2026-12-15
Depends on: AR8c
- `members`, `family`, `linked_accounts` and `meta`; `habits` and `replies`; Spotify's links and
  the recipe books. Then KNOWN is empty, and the check needs no list. AR8a's rules.
Energy: none.
Tests: as AR8a.
Notes:
- The last eleven are gone: KNOWN is empty, a test keeps it so, and CLAUDE.md says "stays empty".
- On `AccountStore`: the two picture caps, calendar labels, the family's calendar, and how the
  Gmail sync is going (`account_synced`, `account_sync_failed` and the like).
  `themi.storage.meta` has `remember` and `remembered`. `KeptHabits` in `habits.py` is for burnout
  mode and the check-in reviews, and needs only the database, as they run with habits off.
  `mark_wrong`, `unmark_wrong` and `label_wrong` are in `timing.py`. `SpotifyLinks.is_free`,
  `Recipes.drop_new_book`.
- New scenario: a new recipe book whose doc can't be read isn't kept, and its name is free again.
- `make lint` and `make test-all` ran once, for AR8a to AR8d together.

### AR9a · Pauses hold what asks something or can wait
Status: [x] 2026-12-15
Depends on: AR5b
- AR5b listed 60 kinds that only "pause everything" holds. Michael: use your best judgement for
  now. The rule: what asks something of them, or is a chore with no hurry, waits in burnout mode
  and while they rest, cook or have company on a job; what only someone at home could do waits
  out a trip; what their partner passed on goes with the partner's notes.
- What can't wait still comes: a child's bag, gear, sick day and doses, anything safety or
  travel, and the self-care check-ins burnout mode keeps on purpose.
- Something held past its use goes away unsent, and isn't said at the trip's end.
Energy: none (the rows keep their energy; only the pauses change).
Tests: the table of what each pause holds; a held milestone question goes away at the visit.
Notes:
- Of AR5b's 60 kinds, most are button names or only ever replies, which no pause holds. These
  changed (Michael: best judgement for now, so each is one word to take back):
  - burnout, a break, cooking and a body double now hold `parking_question`, `calendar_twin`,
    `expense_gsheet`, `gram_weight`, `bundle_offer`, `child.cue`, `child.job_slip`,
    `child.jobs_season` and `child.milestone_ask`;
  - a trip holds `child.cue`, `child.job_slip` and `child.jobs_season` too;
  - `talk_shared` is held with the partner's notes, and by nothing else, as `relay` is.
- Left alone, on purpose: the self-care check-ins burnout keeps, "Erin took that on"
  (`task_taken`: good news, nothing to do), the trip's own getting-ready messages, parcels, the
  oven and fridge door, doses and shifts, and a child's bag, gear and sick day.
- The two gram messages Themi sends unasked went out as plain chat, so nothing could hold them;
  they're `gram_weight` now.
- A milestone question has an expiry, the visit. A pause that outlasts an expiry drops the
  message: a missed-job slip or a "ways she can help" in burnout mode isn't sent later.

### AR9b · The wall: modules' cards with four people or more
Status: [x] 2026-12-15
Depends on: AR7a
- With four people or more, Together is a strip (F77c) and the cards at its top weren't drawn at
  all. Michael: the baby card should still show if there's a baby.
- The cards get a row of their own between the people and the strip, and only when one of them
  has something to show. The phone is as it was.
Energy: none.
Tests: the card with four people, its taps, no row without a baby; in Chrome, at the frame's
portrait and landscape sizes, nothing cut off or pushed off the screen.
Notes:
- `WallScreen.strip_cards`, and a `.wall-cards` row in `_columns.html`: the cards with something
  to show, between the people and the strip. It's every module's card, so the picture routines
  came back with the baby card.
- As F88 has it, by day the baby card is there from the first thing logged, not before.
- The columns give up the card's height (about 145px, 190 with its Undo) and still scroll.
  Looked at in Chrome with four and six people, upright and sideways.

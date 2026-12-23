# Trips: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| VA1 | Trips: the module, the group and the trip | Trips | [x] |
| VA2 | Trips: away mode | Trips | [x] |
| VA3 | Trips: getting ready | Trips | [x] |
| VA4 | Trips: will it last | Trips | [x] |
| VA5 | Trips: the leaving check | Trips | [x] |
| VA6 | Trips: food | Trips | [x] |
| VA7 | Trips: coming home | Trips | [x] |
| VA8 | Trips: from the calendar, the weather and Slack | Trips | [x] |
| VA9 | Trips: the wall and the pet-sitter checklist | Trips | [x] |
| VA11 | Trips: the readiness and sitter lists edited as rows | Trips | [x] |
| VA10 | Trips: on a real trip | Trips | [x] 2026-12-22 |

Design source: the [Themi Vacation Plan](https://claude.ai/artifact/Uob81ETGwiK3nRXheevSwC).
On 2026-12-08 Michael asked for a vacation mode: he and Erin are away 10 to 13 December,
some of what Themi tracks makes no sense while they're gone, and getting ready (feeders
filled, enough sani-solution for the trip, food prepped, clothes and electronics packed)
should be easier. The module is Trips (`trips`, its group "Trips", with vacation mode,
away and holiday as words for it). The prefix is VA. Michael answered the plan's questions
on 2026-12-08:

- This trip is glamping in La Honda, nearby, by car: a short leave time with no airport
  buffer, La Honda's weather, glamping extras in packing (warm layers, headlamps).
- A minder (someone outside Themi checking on the house) is an option, low priority.
  Without one, "still say" alerts go to those away.
- The template gains "Lock up: doors, windows, garage" (leaving day) and "Set the
  pet-sitter notes on the frame" (day before, only when a sitter is coming).
- The Roborock tries to run once a day while away (pets shed), and again the afternoon
  before they're home; a Safeway order for the return is offered.
- The work Themi sets a Slack out-of-office status for the trip, with the return date,
  and clears it on the day back.
- The wall gets an away screen, and an optional pet-sitter checklist by day, with a column
  per animal (bird, dog, cat). Household members edit it on the website or the wall (edits
  update the template); a sitter only ticks. Each animal's list is on or off per trip (the
  bird boards at a hotel, the dog stays with a friend); an animal that's off gets a
  drop-off task before and a pick-up task after.

VA1 to VA4 are wanted before the 10 December trip; the rest come after it.

Rules every VA prompt keeps:

- Days are household days in the household's timezone, from `themi.clock`. Tests freeze
  time and never sleep.
- Messages go through the outbox. Device actions (vacuum, oven off) and orders go through
  the trust tiers. A trip made from the calendar is asked about, never assumed.
- Away mode never drops a message silently: each is held, skipped (repeating chores only)
  or sent.
- Trips asks other modules through services and keys (`keys.supplies`, pauses, tasks,
  lists); it never reads their tables, and nothing reads its tables but it.
- Words offer, never press: "ready", "when you get a chance before Thursday", "want me
  to". Never "you need to", "don't forget", "before it's too late". A supply guess is said
  as a guess.
- A packing list is its owner's alone.
- No energy scores in words people see. The default run makes no network calls.

### VA1 · Trips: the module, the group and the trip
Status: [x] 2026-12-08
Depends on: none
Read first: the plan's "A trip"; `themi_home/groups.py`; `themi/modules/groups.py`;
`themi_home/leftovers.py` (a recent module with tools, schema and settings, FR1's Notes);
`themi_google/travel.py` (`mark_away`); `themi/core/keys.py`.
- `themi_home/trips.py`, module `trips` (title "Trips"), group `TRIPS` in
  `themi_home/groups.py` (words: trip, vacation, vacation mode, away, holiday, travel,
  getting away). Migration in `trips_schema/`: `trips` with the plan's fields (`name`,
  `leaves_on`, `back_on`, `leave_at`, `home_at`, `destination`, `getting_there`,
  `minder` (a name and a phone or email, optional), `status`, `made_by`, `made_at`) and
  `trip_people` (trip, member, `going` or `staying`). A `Trips` service under `keys.trips`
  with `current(now)`, `upcoming(now)`, `phase(trip, now)` (planned, getting ready, leaving
  day, away, coming home, landing day, back) and `away(member, now)`.
- Tools in a `trips` tool group: `plan_trip` (dates in their words worked out in code from
  the household day, as FR1's `day_from`; who's going, default everyone; it says back the
  days, who goes and whether the house is empty), `trip_update` (dates, people, place, how
  they get there, cancel, "we're back early", "another night"), `show_trip`. One trip at a
  time may overlap a day; a second overlapping one asks.
- `/trip` shows the current or next trip, with buttons to change or cancel it. The module
  page shows trips, past ones folded.
- Getting ready starts 3 days before leaving (a household setting), or at once for a trip
  made later than that.
Tests: "we're away the 10th to the 13th" makes the trip with both going and the house
empty, said back; "Erin's staying home" makes her `staying`; phases across the trip's days
with a frozen clock; a trip made 2 days out starts getting ready at once; cancel; back
early; another night; overlap asks; routing evals for trip words and the near-twins
(a calendar event "we're going to La Honda on Thursday" with no stay stays `travel`'s).
Scenario: plan this trip, then "what's the plan for the trip?".
Energy: none here (VA2 pushes the state). No outbox kind.
Notes: `themi_home/trips.py` (module `trips`, group `TRIPS` order 125, tool group `trips`
with `plan_trip`, `trip_update`, `show_trip`), schema `trips_schema/0001_trips.sql` (plus
`trip_done` once-per-trip markers, `trip_held`, `trip_items`). Days in their words come from
`trip_day` (the 10th, Dec 10, 10 December...), then `leftovers.day_from`. `Trips` has
`current`, `live`, `away_trip`, `away(member)`, `house_empty`, `phase`, hooks (`on_change`,
`on_start`, `on_tick`, `on_end`, `morning_lines`, `show_lines`, `weather_lines`) and a 10-minute
`trips.tick` that starts and ends trips. `/trip` shows it with [Call it off]. A trip with no
name is "the <first part of the destination> trip". Deviations: no `upcoming(now)` (`current`
gives the next one too); the module page doesn't list past trips yet (follow-up). Routing
evals: six trip cases in `routing_cases.json` (190, the test's bound); the near-twin case
(a day out stays `travel`'s) isn't there. `make install` is needed for the new entry point.

### VA2 · Trips: away mode
Status: [x] 2026-12-08
Depends on: VA1
Read first: the plan's "Away" and "Energy"; `themi/channels/pauses.py`;
`themi/standard/repeat.py` and `tasks.py` (repeating tasks); `themi/standard/habits.py`
(`ignored_streak`, `RETIRE_AFTER_IGNORED`) and `routines.py`; `themi_home/chore_chart.py`;
`themi_cozyla/cozyla_chores.py`; `themi_home/feeders.py`, `litter_box.py`,
`fridge_door.py`, `fridge_offline.py`, `oven.py`; `themi_google/parcels.py` (doorstep);
`themi/energy/model.py` (`STATE_KINDS`); `themi_google/travel.py` (`mark_away`).
- A `trip` pause topic: the kinds the plan's Away table marks Hold. Trips sets it for each
  person going from `leave_at` (or the start of leaving day) to `home_at` (or the end of
  coming-home day), through the pauses service, and moves or ends it when the trip
  changes. With someone staying, the home's kinds still go to them.
- Skip: a repeating chore due on a trip day while the house is empty gets its next due
  after the trip instead, through the tasks service (a "can be done anywhere" flag on a
  task keeps it). Chore chart and Cozyla chores skip those days. Habits and routines: a
  trip day is neither done nor ignored, so `ignored_streak` doesn't grow and nothing
  retires; a routine marked "on trips too" (a new per-routine flag) keeps going.
- Still say: the feeders' out of food and jammed, the litter box's out of sani-solution and
  errors, the fridge's door, too warm and offline, the oven on while the house is empty,
  and a parcel delivered to the doorstep. Each goes to the minder if there is one (a plain
  text or email through the outbox, no buttons), else to those away, with "nobody's home"
  words ("The back feeder is jammed and nobody's home. Anyone nearby who could look?").
  Low-level and maintenance alerts are held.
- Energy: the trip sets `services.energy.state(member, "away", True, until=…, reason="a
  trip")` for each person going; `travel.mark_away` leaves a day that a trip covers to the
  trip.
Tests: each Away row (held, skipped, still said, kept) with fakes, an empty house and one
with someone staying; a held message is released at the end, not dropped; a repeating
chore due Friday is next due after Sunday; a habit ignored on trip days isn't retired;
still-say to the minder and without one; the energy state set and moved with the dates;
golden pause topics. Scenario: the trip's Friday with a jammed feeder and a laundry cycle
done: only the feeder is heard.
Energy: What it says: the people going are away (capacity as usual, no learning). Whose:
each person going. How it enters: `services.energy.state(..., "away", ...)` from Trips.
Switch: none (states are always on). Kinds-table row: none (a state, not an outbox kind).
Notes: `trip_away.py`. Holding is the `trip` pause topic (`pauses.py`: task, habit,
routine, laundry, vacuum, feeder, litter box, fridge, meal and food kinds), per person going,
until the home time; urgent and reply messages still go. The `away` energy state is set from
the trip. With nobody home, a device problem that would have been a low-priority nudge (a
feeder out, the CatGenie's urgent states) goes out urgent with "Nobody's home right now: is
there anyone nearby who could look?". At the end `outbox.take_back` withdraws what waited:
check-ins (habit, routine, review, meal...) are dropped, a task nudge whose task is done is
dropped, the rest become one line each in `trip_held` for the welcome home. Anchored physical
and errand chores due during an empty-house trip skip to the second day back; floating chores
and calls aren't moved. The minder isn't messaged (they have no account): follow-up.

### VA3 · Trips: getting ready
Status: [x] 2026-12-08
Depends on: VA1
Read first: the plan's "Getting ready"; `themi/standard/lists.py` (personal lists,
staging inferred items); `themi/standard/tasks.py` (owners, due dates);
`themi/energy/matching.py` (`roomiest`); `themi/standard/morning.py` (module lines, as
`leftovers.morning_line`); `themi_home/leftovers.py`.
- The template: a household setting on the Trips page, one item a line (what, who, when,
  only if, checked by, kind), starting with the plan's rows including Michael's two
  additions. `trip_template_add` / `trip_template_remove` change it from chat.
- Making a trip (and on any change to it) builds the readiness list: house jobs become
  tasks (each person, either via `roomiest`, or a named person), due days counted back from
  leaving and never in the past; "only if" decided from the trip (empty house, nights,
  drive or fly). Tasks carry the trip's id, so a change to the dates moves them and a
  cancel closes them quietly.
- Packing: a personal list "Packing for <trip>" for each person going, from the template's
  packing items plus clothes for the days, then one staged "add these?" message of
  inferred items (electronics, glamping extras for La Honda, weather once forecast).
- The morning line for each person going, from getting ready to leaving day: how many of
  the trip's jobs are done and today's ones ("Trip on Thursday: 6 of 11 ready. Today: fill
  the feeders (either of you)."), through `morning_line`; never a separate push for it.
Tests: the starting template builds this trip's tasks with the right owners and days; a
trip made late squeezes days to today; "only if" rows in and out; a date change moves the
tasks, a cancel closes them; each packing list is seen only by its owner; inferred items
wait for a yes; the morning line counts. Scenario: plan this trip on 8 Dec and read the
morning message on 9 Dec.
Energy: none new. Readiness tasks are tasks: done-credit through EM3 as now. No new
outbox kind (the line rides the morning message).
Notes: `trip_ready.py` and `trip_template.py`. The template is the household setting
`template` (what | who | when | only if | checked by), validated on save. House jobs are tasks
(kind physical, effort 1; `either` goes to `matcher.roomiest`), rebuilt on each change and each
tick while getting ready; a job no longer needed is cancelled (or ticked uncredited when a
device condition says it's sorted). Once they've left, open readiness tasks are cancelled so
nothing nags while away. Packing: one personal list "Packing for <trip>" per person going,
made once; extras (laptop, battery pack, glamping things, laundry bag, drive snacks) are a
staged `list_add`, never added silently. Morning line: "The trip on Saturday: 0 of 5 ready."
and the day's jobs. Chat can't add to the template yet (the Modules page can): follow-up.

### VA4 · Trips: will it last
Status: [x] 2026-12-08
Depends on: VA3
Read first: the plan's "Will it last"; `themi_home/feeders.py`,
`themi_home/connectors/tuya/events.py` (`surplus_grain`, word levels, `LOW_PERCENT`);
`themi_home/litter_box.py` (`sani_left`, `cycles`, granules);
`src/themi/storage/schema/0104_catgenie.sql`, `0105_litter_box.sql`, `0162_sani_unit.sql`.
- `Supply(device, what, left, unit, per_day, sure)` and a `keys.supplies` registry that
  modules add to; Trips only reads it.
- Feeders and the litter box each keep one daily snapshot per device in their own schema
  (level or `sani_left`, `cycles`, at), kept 60 days, and offer their supplies: food left,
  sani-solution in cleans, granules against the household's "every N cycles". Rate = the
  median daily change over 14 days leaving out refill days; under 7 days of history, `sure`
  is false. Before any history, sani uses the box's cleaning schedule, else 3 a day, said
  as a guess; a feeder is unsure and keeps the "fill the feeders" job.
- On making the trip, each morning of getting ready and on leaving day, Trips checks each
  supply lasts until the trip ends plus 1 day with 20% spare; one that doesn't adds its
  template job with the run-out day in words ("about 9 cleans left at 3 a day, so it would
  run out Saturday"). A refill closes it.
Tests: a feeder at 60% using 10% a day lasts; at 30% it doesn't; word levels are unsure;
sani with 9 cleans at 3 a day runs out Saturday; no history uses the schedule and says
it's a guess; a refill day isn't counted as use; a new cartridge closes the job. Scenario:
plan this trip with 9 cleans of sani-solution left.
Energy: none. Supplies are the household's devices and say nothing about anyone's energy.
No outbox kind.
Notes: `supplies.py` (`Supply`, `daily_use` from daily snapshots: median day's use over
14 days, sure after 7, refills skipped), `trip_supplies.py` (conditions `sani won't last` and
`granules due`), migration `0212_supply_snapshots.sql` (`feeder_levels`, `litter_counts`,
written hourly, once a day, kept 60 days). Deviation: the sources are `services.supply_sources`
(a list each module appends to) rather than a `keys.supplies` service. With no history the
CatGenie is guessed at 3 cleans a day and says "(a guess)"; a lasting check needs 20% spare.

### VA5 · Trips: the leaving check
Status: [x] 2026-12-08
Depends on: VA3, VA4
Read first: the plan's "The leaving check"; `themi_home/oven.py`, `fridge_door.py`,
`dishwasher.py`, `feeders.py`; `themi_home/wall_alerts.py`.
- An hour before `leave_at` (9am without one), each person going gets one `trip_ready`
  message: what's done, what Themi read from devices (each feeder's level, sani lasting
  until when, dishwasher finished, oven off, fridge door shut) and what's still open, with
  who. Device-checked jobs tick themselves; an offline device says so and isn't counted
  done. A short supply still short is said once, as a suggestion.
- The oven on at leaving time offers "Turn it off?" (staged, as OV's off).
Tests: all done; an open job; offline oven; a feeder still at 40%; the oven on, offered.
Energy: `trip_ready` is declared `receptivity` in `Module.energy_kinds`. What it says: how
asks land, not capacity (the day's load is set by the trip). Whose: the person going.
How it enters: outbox outcomes. Switch: none new.
Notes: `trip_leaving.py`. One `trip_ready` message to each person going, an hour before
`leave_at` (9 am without one), once: each supply's line, the ovens (on: [Turn the lower oven
off], the oven's own `oven_off`), the fridge door, what's done and what's still open with whose.
Every feeder at 80% or more ticks "Fill all the feeders" (uncredited); enough sani-solution
ticks the cartridge job; the dishwasher module already ticks its job when a cycle starts. A
device that can't be read is said plainly and never counted done. `trip_ready` is declared
`receptivity`.

### VA6 · Trips: food
Status: [x] 2026-12-08
Depends on: VA3
Read first: the plan's "Getting ready" (Food); `themi_home/leftovers.py`,
`recipe_ideas.py`, `groceries.py`, `safeway.py`.
- Fridge items best by during the trip go into one "eat, freeze or toss" task naming them,
  2 days before; meal ideas lean on them (FR3).
- A grocery order arriving during the trip is held, and Themi asks once whether to move it
  to after. Perishables on the open grocery list: one staged ask the day before to take them
  off.
Tests: items best by Friday make the task, Monday's don't; an order Friday is held and the
ask sent once; perishables asked about, not removed silently.
Energy: none. No new outbox kind.
Notes: `trip_food.py`. Condition `fridge food`: leftovers best by from leaving day to the
day back, not in a freezer, named in the job's detail. The day before leaving, perishables on
the grocery list (a word list: milk, berries, greens, bread, meat...) are one staged
`trip_groceries_off` ask (new category, supervised; migration `trips_schema/0002`); what came
off is kept for VA7's order home. Deviation: there are no scheduled grocery orders in Themi (a
Safeway cart is filled on request), so there's no order to hold. Meal ideas already lean on
food best by soon (FR3): nothing new.

### VA7 · Trips: coming home
Status: [x] 2026-12-08
Depends on: VA2
Read first: the plan's "Coming home"; `themi_home/vacuum.py` and
`connectors/roborock/`; `themi_home/safeway.py`; VA2's Notes (held messages).
- The vacuum tries to run once a day while the house is empty (a household time, default
  11am) and again the afternoon before `home_at`; each run is staged as the `vacuum` side
  effect, agreed once when the trip is made. A failed run (stuck, bin full, offline) is one
  held line.
- A Safeway order for the evening they're back or the next morning, starting from the
  perishables taken off, offered when the trip is made and confirmed the day before
  (spending tier).
- The trip ends when the first person going is home (`home_at`, the calendar or "we're
  back"). One `trip_home` message each: what happened while away, the held messages that
  still matter as lines (ones since resolved are dropped and marked so), what's waiting.
- The landing day: "unpack" and "trip laundry" for either, non-urgent tasks due that day
  move a day unless someone says otherwise; the coming-home day is a travel-day load.
Tests: daily runs while empty, none with someone home; a failed run held; the run before
home; the order offered and confirmed; the welcome message with held lines resolved and
dropped; landing-day moves. Scenario: Sunday's homecoming after a trip with two parcels and
a low feeder that recovered.
Energy: What it says: leaving day and coming-home day are travel days. Whose: each person
going. How it enters: a `services.energy` load like EM5's driving loads, "a travel day".
Switch: the existing calendar and road load switch. `trip_home` is declared `neither`.
Notes: `trip_home.py`. The vacuum: one `trip_vacuum` ask when an empty-house trip is
made (new category, supervised); with a yes it runs (`start_clean`, new: `app_start` in the
Roborock session, library, watcher and fake) once a day from 11 am while they're away and 3
hours before home. A start that fails is a held line. The order home: the day before back, one
staged `safeway_cart` with the grocery list and what came off for the trip. Back home (home
time or "we're back"): one `trip_home` message each (declared `neither`): the held lines, and
tomorrow's "Unpack" and "Trip laundry" (roomiest; due the day after they're back); one-off,
untimed tasks not marked high due that day move a day. Leaving day and the day back are
8-point "travel day" loads (`services.energy.add_load_source("trips", ..., "calendar")`).
Deviations: the order isn't offered when the trip is made, only the day before; the
vacuum's time isn't a setting yet (11 am).

### VA8 · Trips: from the calendar, the weather and Slack
Status: [x] 2026-12-08
Depends on: VA1, VA3
Read first: the plan's "A trip" (Making one) and Away (Weather, Slack rows);
`themi_google/travel.py`; `themi/standard/weather.py`, `morning.py`;
`themi/standard/slack_status.py`, `slack.py`.
- An all-day calendar event at a place (as `mark_away` reads one) gets one offer to make it
  a trip; a tap makes it, and it's asked once per event.
- The morning message uses the destination's weather while away, plus one line about home
  ("All quiet at home", or what's waiting). Packing suggestions add weather items once the
  forecast reaches the trip.
- The work Themi sets a Slack out-of-office status (text with the return day, expiring at
  the end of `back_on`) when the trip starts and clears it when they're back; staged as a
  side effect on first use. Setup the user must do if the Slack app lacks
  `users.profile:write`: say so in Notes.
Tests: the offer once; the destination weather; the home line; the status set, expired
and cleared; no Slack link, nothing tried.
Energy: none new.
Notes: `trip_outside.py`, migration `trips_schema/0003`. `trips.calendar` (hourly):
an all-day event at a place spanning a night or more, in the next 60 days, is offered once
(per title and first day, whoever's calendars have it) with [Make it a trip] [No thanks]; a tap
makes it with those people. The destination is geocoded once (the travel client) and its
forecast fetched daily from getting ready; while away the morning's weather line is "In La
Honda: ..." (never home's), and the trip line says "All quiet at home." or how many things wait.
Packing: warm layers, rain jacket, sunscreen offered once when the forecast reaches the trip.
Slack: `slack_status` has an `away` state first: "Out of office, back Sat 24 Oct" with
:palm_tree:, expiring at the end of the day back, cleared if they're back sooner; through the
existing `slack_status` side effect. Setup: the Slack app's user token needs
`users.profile:write` (already needed by SL6).

### VA9 · Trips: the wall and the pet-sitter checklist
Status: [x] 2026-12-08
Depends on: VA1, VA3
Read first: the plan's "Away" (Wall row, Pet-sitter checklist); `themi_home/wall.py`,
`wall_view.py`, `wall_views.py`, `wall_alerts.py`; `themi_home/web/`.
- While the house is empty the wall shows an away screen: "Back Sunday" and the home's
  status, nothing that asks anything of anyone; wall alerts are off until coming-home day.
- The pet-sitter checklist: a per-trip "sitter coming" switch. During the day (household
  setting, default 8:00 to 20:00) the away screen shows big tap targets, one column per
  animal the household has (bird, dog, cat to start, from the plan's defaults), only the
  animals whose list is on for this trip. The sitter can only tick; ticks reset each day.
  Household members add, remove, reword and reorder items and add animals on the website
  or the wall, which updates the template. Feeder and litter items tick themselves from the
  devices. A tick shows in the home status for those away; an item still open by evening
  is one held line to them. An animal switched off adds a drop-off task before leaving and
  a pick-up task on the way home.
Tests: the away screen with and without a sitter; day and night; ticks reset; editing from
the website and wall changes the template; a sitter can't edit; an animal off hides its
column and adds the two tasks; device ticks.
Energy: none. The sitter's ticks are not a member's and say nothing about anyone's energy.
Notes: `trip_wall.py`, migration `trips_schema/0004`, the wall's `_away.html` layer
(polled, over everything, like the night screen) and `POST /wall/sitter`. While the house is
empty the wall shows "Back Saturday" and each supply's level; the wall's alerts are off except
on the day back. With a sitter (trip_update `sitter`) from 8:00 to 20:00 (settings
`sitter_from`, `sitter_until`) it shows one column per animal at home with big buttons; the
sitter can tick and untick, nothing else (unknown items are refused). Ticks are per day.
Items about the feeders (≥10%) or the litter box (a clean today, `LitterBox.cleaned_today`) tick
themselves and can't be unticked. At the end of the sitter's day, what's open is one held line;
the morning says "The sitter ticked 8 of 9 yesterday." `trip_update` takes `animals_away` /
`animals_home`: an animal off has no column, and gets "Drop off the <animal>" (leaving day) and
"Pick up the <animal>" (the day back) errands. The list is the household setting
`sitter_list` ("Animal | item", the plan's defaults), edited on the Trips module page.
Deviation: editing the list on the wall itself isn't built (the away screen is tick-only;
follow-up).

### VA11 · Trips: the readiness and sitter lists edited as rows
Status: [x] 2026-12-08
Depends on: VA3, VA9
Read first: VA3 and VA9 Notes; `themi_home/trip_template.py`, `themi/web/model_forms.py`,
`themi_home/web/maintenance_pages.py` (the row-and-form pattern). Mockup (Michael's go-ahead,
8 Dec): https://claude.ai/artifact/Y86WJNhxSCa6xaNQCGXgeK.
- The Modules page showed the readiness list and the sitter's list as `|`-delimited
  textareas. Replace them with a Trips page (`/trips/setup`, on the More menu under
  Household) that shows them as rows with a form under each, and writes the same lines.
- House jobs grouped by day (N days before, the day before, leaving day). Each row says who
  (Either of you, Each of you, a name, Themi checks), "Only if: ..." in words and "Ticks
  itself". Its form: the job, who as pills, when, only if (every condition the house can work
  out now, plus 2/3/5/7+ nights), and the device checks as checkboxes; Save, up, down, take
  off. "Add a job for <day>" under each day. Getting-ready days on the page too.
- Packing: a plain list with an add box (each person, or one person's own), up, down, take
  off. `{days}` shows as "[the trip's days]".
- Pet sitter: a card per animal with its items, "Ticks itself from the feeders / the litter
  box", up, down, take off, add, rename the animal or take it off with its list; add an
  animal with its first item; the sitter's day as two hour choices.
- The Modules page links to the page in place of the two textareas, and its save leaves them
  as they are: a household field with `json_schema_extra={"edited_on": "/page"}` shows as a
  link with its count (`model_forms`, kind "elsewhere").
- Everyone sees the page; only admins change it (as for any household setting).
Tests: rows and words on the page with no `|` shown; a job edited, added, moved and taken off
writes the expected line; a line that can't be read back isn't saved; packing; the sitter's
list by animal and the hours; a member who isn't an admin can't change them; the Modules page
links and its save leaves the lists alone; every default line reads back the same.
Energy: none. A settings page; no new data stream or outbox kind.
Notes: `themi_home/web/trip_pages.py`, `trip_setup.html`, `trip_template.line_of`,
`condition_words`, `CHECK_WORDS`; `icons.TRIPS`; list-editor styles at the end of
`themi.css`. Deviation from the mockup: reordering is up and down buttons, not dragging
(works without script; dragging can come later). There's no live wall preview beside the
sitter's list.

### VA10 · Trips: on a real trip
Status: [x] 2026-12-22
Depends on: VA1 to VA9
Read first: every VA prompt's Notes.
- Michael's checklist after a real trip: what was said, what was held, what was wrong.
  Fixes become F-prompts.
Energy: none.

Notes:
- Michael, 22 Dec: "The trip was pretty good. We'll work on it for next time." No fixes named here; what
  comes up for the next trip goes in as F prompts (a feedback session from the Pi picks up any reports).

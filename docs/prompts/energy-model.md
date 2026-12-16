# Energy model: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| EM1 | Energy model: energy remarks in conversation mode | Energy model | [x] 2026-12-01 |
| EM2a | Energy model: states (burnout, a break, sick) | Energy model | [x] 2026-12-01 |
| EM2b | Energy model: the kinds table, and re-learning the baselines | Energy model | [x] 2026-12-02 |
| EM3 | Energy model: things done, credited to whoever did them | Energy model | [x] 2026-12-02 |
| EM4 | Energy model: an inferred day level | Energy model | [x] 2026-12-02 |
| EM5 | Energy model: load from the calendar, the road and work | Energy model | [x] 2026-12-02 |
| EM6 | Energy model: learned modifiers and the journal's day read | Energy model | [x] 2026-12-02 |
| EM7 | Energy model: calibration | Energy model | [x] 2026-12-02 |
| EM8a | Energy model: receptivity | Energy model | [x] 2026-12-02 |
| EM8b | Energy model: what works, in words | Energy model | [x] 2026-12-02 |
| EM9 | Energy model: My week, switches and the docs | Energy model | [x] 2026-12-02 |

Design source: the [Themi Energy Model Plan](https://claude.ai/artifact/JFWjYWepXKm83LAghT7u47).
Read it with the Claude Docs tools, like the other plans. It refines "B. Energy engine (Shadow
Calendar)" in the Build Plan; where they differ, the Energy Model Plan wins. On 2026-12-01
Michael asked for the energy model to be reexamined against everything added since October.
A read-only look at the Pi that day found: Erin's energy remarks barely recorded since
conversation mode went on (2026-11-05), her burnout mode (since 2026-11-11) invisible to the
model, outcomes of every message kind teaching the hour baseline alike (ignored email and
approval cards lower Erin's read, server alerts raise Michael's), device signals nearly all
drains docked to both people, and cooking, tasks done, body-double endings and journal
entries never used. The plan's "Decisions for Michael" carry proposed answers; build to them
unless the doc says otherwise by the time the prompt starts. Answered in the doc (2026-12-01):
rest hints, the journal read and work load all start **on** (either person can turn them off);
burnout is named in the prompt line; dishwasher pace is dropped; baselines are re-learned once;
the bundling offer is made once per kind.
The prefix is EM.
Rules every EM prompt keeps (the plan's "Rules every energy prompt keeps"):

- Words only: no number about energy, receptivity or a nudge's success reaches a person, a
  prompt or a page. The numeric-score lint test covers every new template and prompt line.
- Every input is governed by a per-person tracking switch (`TRACKING_INPUTS`); off ignores
  what was recorded before. New switches are on My settings, `/tracking` and My week.
- Modules push, energy never pulls (the plan's "Fitting the module system"). Modules call
  `services.energy` (`record`, `state`, `declare_kind`, `declare_input`, `add_load_source`,
  `add_condition`) from `install(ctx)` and their own events. `themi.energy` reads only its
  own tables (`energy_*`, `prompt_outcomes`), never a module's, and imports no module.
- `EnergyLabeler` (`core/services.py`) gains each new call, and `NoEnergyReadYet` answers it
  harmlessly, so a module works without the model.
- A module's kinds and switches are declared by that module; a switch shows only while its
  module is on. `tools/check_layers.py` stays green: core never imports `themi.energy`.
- Each prompt's tests build the family, work and empty templates and check the energy read
  works with their modules. A prompt that adds a tool, job or prompt line says which golden
  file changes (`tools.json`, `jobs.json`, `system_prompt.txt`).
- A device-derived effort signal goes to the person who acted, or to nobody, never everyone.
- No baseline learning while a person is in a state.
- Nothing is ever said to anyone because of the model (a stopped session, a missed chore).
- Existing signals, baseline cells and switches keep working; history is re-learned, never
  deleted.
- **Energy checklist:** from now on every plan and prompt that adds a data stream or an
  outbox kind answers the plan's "Rule for every new data stream" in an **Energy:** line.

Notes:
- The backstop moved to `themi.core.energy_catch` (`energy_mark`, `catch_energy`), shared by
  `Agent._catch_energy` and the sidecar. On a chat turn that gets a sidecar pass, the agent
  skips the backstop and passes its mark through `Conversation.after_reply(energy_mark=)` to
  `Sidecar.schedule`; the pass runs it afterwards, failed or not. So the sidecar's record
  wins and nothing is counted twice; a turn whose reply failed still gets the backstop.
- `SIDECAR_TOOLS` gains `log_energy_note` and `log_energy_level`, as `QUIET` tools: no ✍
  reaction, no "where" line, and `undo` skips them. The partner check is the tools' own
  (`_someone_elses`). The sidecar prompt gains one bullet for them.
- Evals: `sidecar_cases.json` gains `energy-medium-day`, `energy-drain-dentist`,
  `energy-about-partner`, `energy-feeling-about-plan`; a case can `allow` a tool (EM1:
  `vent-long-day` allows an energy note); `vent-work` ("I'm fried") now expects one. Not run
  live yet: `make evals EVAL_ARGS='-k sidecar'`.
- Changed test: `tests/scenarios/test_sidecar.py`'s allowed sidecar tool set gains the two.
- Tests: `tests/scenarios/test_energy_conversation_mode.py`.

### EM1 · Energy model: energy remarks in conversation mode
Status: [x] 2026-12-01
Depends on: S1, CM1b
Read first: the plan's "Why" and "Inputs → What people tell Themi"; `sidecar.py`
(`SIDECAR_TOOLS`, its prompt), `starter_tools.py` (`log_energy_note`, `log_energy_level`),
`Agent._catch_energy`, `remarks.py`.
- The sidecar may call `log_energy_note` and `log_energy_level`; its prompt asks for them as the
  agent's system prompt does (S1), only for the speaker's own energy (`partner.about_partner_at`
  as the backstop checks).
- `_catch_energy` still runs after the turn and still records nothing when the sidecar did.
- Counted once: a remark the sidecar recorded isn't recorded again by the backstop, whichever
  runs first (both read the turn's mark).
Energy: restores the remarks input for anyone in conversation mode; no new switch.
Tests: starts with a failing scenario: Erin, in conversation mode, says "it's a medium energy
day, the dentist wiped me out" and one `day_level` and one `text_note` are stored; her afternoon
nudge waits as a medium day's would. Unit: a remark about the partner isn't recorded; the
switch off records nothing; not counted twice. Evals: the sidecar slice gains
`energy-medium-day` and a drain case.

Notes:
- Migration 0200 `energy_states` (member, kind, started_at, until, ended_at, reason); it
  backfills every `burnout` row (Erin's open one from 2026-11-11) and every `breaks` row.
- `EnergyModel.state(member, kind, on, until=, reason=)` (starting one already on moves its
  end), `states_between`, `states_at` (empty with "energy notes" off), `held`, `resting()`,
  `state_words`; `apply_states` and module-level `in_state(db, member_id, at)`.
  `STATE_CAPS` burnout 30, sick 40; a break holds `_raw` at its start; away changes nothing.
  `capacity` and `Projection.at` apply them.
- `EnergyLabeler` and `NoEnergyReadYet` gain `state` (keyword-only `until`, `reason`).
- The burnout module calls `services.energy.state` on start and end; breaks on `_begin`
  (until = the break's end + GRACE) and `_finish`. `Matcher._resting` reads
  `EnergyModel.resting()`: energy no longer reads the `burnout` table.
- `OutcomeTracker._resolve` skips `learn` when the member was in any state at `sent_at`
  (switch or not).
- Sick: `log_unwell(better, note)` (core tool, also a QUIET sidecar tool) and
  `starter_tools.unwell`: three days (`SICK_FOR`) or until better, plus a `text_note` of -1
  (so the backstop's "recorded since" check counts it); nothing stored with "energy notes"
  off. The backstop's `energy_remark` returns `sick` / `better` remarks first (first person
  only), and `catch_energy` turns them into the state.
- The prompt line: `label` returns the state's words (`STATE_WORDS`) before any band; the
  system prompt's energy bullet gains log_unwell and "never bring the state up".
- My week: a "Resting" card while burnout is on (`resting` in `week_pages`).
- Golden: `tools.json` gains `log_unwell`; `system_prompt.txt` gains the energy bullet's
  new lines (`make golden`'s test_golden part only).
- Tests: `tests/unit/test_energy_states.py`, `tests/scenarios/test_energy_states.py`.

### EM2a · Energy model: states (burnout, a break, sick)
Status: [x] 2026-12-01
Depends on: S1, F22d, B1
Read first: the plan's "The reworked model → Capacity" (step 6), "What people see";
`burnout.py`, `breaks.py`, `model.py`, `windows.py`, `outcomes.py` (`learn`), `prompts.py`
(the "How X seems" line).
- `energy_states` (migration): member, kind (`burnout`, `break`, `sick`, `away`), started_at,
  ended_at, reason. `EnergyModel.state(member, kind, start/end)` and `states_at(member, t)`.
- The burnout and breaks modules call `services.energy.state` at start and end; the existing
  burnout row backfills one open state (Erin's, from 2026-11-11). `Matcher._resting` reads
  states instead of the `burnout` table, so energy no longer reads a module's table.
- `EnergyLabeler` and `NoEnergyReadYet` gain `state` (and `states_at` for readers).
- Sick: a new state from clear first-person words ("I'm sick", "under the weather", "got a
  cold") through a `log_unwell` tool (core and sidecar) and the remarks backstop; ends when they
  say they're better or after 3 days.
- Capacity: burnout caps at 30, sick at 40, a break holds the read from its start; `away` is
  only declared here (EM5 sets it). Projections (windows, My week) apply them.
- `OutcomeTracker.learn` skips a member in any state at the message's send time.
- The prompt line names the state: "resting (burnout mode)", "on a break", "under the weather",
  with an instruction not to raise it unless they do. My week shows a Resting note in place of
  the week while burnout is on.
- Golden: `tools.json` gains `log_unwell`; `system_prompt.txt` gains the state instruction.
Energy: new states, governed by the "energy notes" switch (with it off, states still hold
messages as burnout and breaks do now, but don't change capacity).
Tests: starts with a failing scenario: an ignored nudge during burnout leaves that hour's
baseline cell as it was. Unit: each cap; a break holds; sick ends after 3 days; projections
honour states; the prompt line; Hypothesis bounds with states.

Notes:
- `themi.energy.kinds`: `KindTable` (rows capacity, capacity_half, receptivity, neither;
  `STEPS` 1, 0.5, 0, 0), `CORE_KINDS` for what core sends (chat, approval, not_ever, rule,
  praise: receptivity; system, server, slow_notice, usage: neither). Undeclared: receptivity.
  A conflicting second declaration keeps the first and logs.
- `Module.energy_kinds` (a tuple of (kind, row) pairs, like `requires`): `ModuleContext._install`
  passes each to `services.energy.declare_kind`. 52 module classes declare theirs as (kind, row) pairs (tasks,
  routines, habits, chores, body double, cooking: capacity; morning, summaries, reminders,
  meals, focus, closing: half; the rest receptivity; tracking: neither). Device chores are
  on their connector modules (laundry on ThinQ, vacuum on Roborock, feeder on Tuya,
  litter_box on CatGenie, oven on SmartHQ), since those install them.
- `EnergyModel.kinds` and `declare_kind`; `EnergyLabeler`/`NoEnergyReadYet` gain
  `declare_kind`. `OutcomeTracker(store, kinds)` (the app passes `energy.kinds`) learns at
  the row's step: `learn(..., weight)` scales the rate.
- Re-learn: `themi.energy.relearn` (`replay`, `relearn`, `relearn_once`), migration 0201
  `energy_relearns`. The `energy.expire_outcomes` job runs `relearn_once` first, so the first
  run after this update re-learns (jobs.json unchanged). `themi energy relearn [--force]` runs
  it by hand. Corrections from My week were never stored apart from the cells, so each cell
  keeps its difference from a replay under the old rules (every kind, no states) on top of
  the new replay. The old cells go to `energy_baseline_backup_<YYYYMMDD>`; `--force` starts
  again from that backup and the outcomes it knew.
- **Follow-up:** a migration to drop `energy_baseline_backup_*` after 2027-01-02 (a month).
  My week corrections could get their own table so a later re-learn needn't infer them.
- Changed test: `tests/unit/test_outcomes.py`'s tracker fixture gets a `KindTable` with its
  kinds as capacity, as the baseline learned before (the tracker's kinds are wiring EM2b
  added).
- Tests: `tests/unit/test_energy_kinds.py` (scans `src/` for every kind passed to an
  outbox send and checks it's declared), `tests/unit/test_energy_relearn.py`,
  `tests/scenarios/test_energy_kinds.py` (family, work and empty templates; ignored email
  cards leave Michael's evening as it was).

### EM2b · Energy model: the kinds table, and re-learning the baselines
Status: [x] 2026-12-02
Depends on: EM2a
Read first: the plan's "Which outcomes teach which read" and "Rule for every new data stream";
`outcomes.py`; every outbox `kind=` in the code.
- `services.energy.declare_kind(kind, row)` (capacity full, capacity half, receptivity only,
  neither). Each module declares its own kinds in `install(ctx)`, as the plan's table; core
  declares its own (system, server, chat...). `themi.energy` names no module's kind. Undeclared
  kinds: receptivity only.
- `OutcomeTracker.learn` takes the row's step (full, half or none) for the baseline.
  Receptivity itself comes in EM8a; until then non-capacity outcomes are only stored.
- `tests/unit/test_energy_kinds.py`: builds the family, work and empty templates and checks
  every literal outbox kind sent by an installed module's code is declared, so a new kind can't
  slip past.
- `themi energy relearn` (one-off, run by `themi update` once): backs up `energy_baseline` to
  `energy_baseline_backup_<date>`, then replays stored `prompt_outcomes` in order through the
  kinds table, skipping state days. The backup is dropped by a migration a month later (a
  follow-up line in Notes).
Energy: this is the fix for kind-blind learning.
Tests: starts with a failing scenario: Michael ignores five email cards in one evening and his
evening task nudge still goes then. Unit: steps per row; unknown kind; replay equals live
learning on a fixture; state days skipped; backup kept.

Notes:
- Declared switches: `TrackingInput(name, words, short)` (accounts), `AccountStore.inputs`,
  `declare_input`, `tracking_inputs()`; members keep any declared key that was set (on by
  default, like the core five); `update_settings` accepts declared names. The settings page
  and `/tracking` list them after the core five. `EnergyModel.declare_input(name, words,
  short, sources)` (and the protocol's) adds the switch and maps its sources
  (`source_input`); `record` of a source nobody declared stores nothing, and `record` now
  re-reads the member, so a switch just turned off counts.
- `THINGS_DONE` ("things_done", sources `done` and `session`) is declared by every module
  that records them: tasks, routines, Cozyla chores (its routines), body double, cooking,
  takeout.
- Task done: `TaskBoard.complete(credited=True)` records `done` = 0.25 × effort, +0.25
  when overdue, for `by` only. `credited=False` (laundry's dryer starting, the robot clearing
  itself) records nothing, and `board.uncredited` tells done hooks so.
- Routine checks (wall and Cozyla) record `done` instead of `device_activity`.
- `SESSION_SIGNALS` (body double: finished +1, stopped -0.5, left -1; switched nothing)
  and `COOKING_SIGNALS` (finished +0.5, stopped or left -0.5), from each module's end
  listener. Takeout's executor records -0.5 `session` for whoever approved the order.
- Laundry and the vacuum gain done hooks: -0.5 `device_activity` for a person's completion
  (litter box and feeders already did).
- Dishwasher pace no longer records (decided 2026-12-01); its row is still kept.
- `SOURCE_WEIGHTS` in `model.py`, 1.0 each, applied in `signal_effect`.
- Deviation: "snoozed twice, then let go" (-0.5) isn't built: nothing counts a task's
  snoozes (`task_snoozes` holds only the current one). Follow-up if wanted: a snooze count
  on tasks.
- Changed tests, each for wiring or a decided change: `test_routines.py` and
  `test_cozyla_routines.py` read `done` signals; `test_dishwasher.py` expects no signal (the
  pace row still); `test_feeders.py`'s switch-off test checks only `device_activity` (the
  task's `done` is its own switch); `test_commands.py` lists "Stop things done";
  `test_website.py` says "2 of 6 on"; `test_settings_form.py` adds `track_things_done`.
- Tests: `tests/scenarios/test_things_done.py`.

### EM3 · Energy model: things done, credited to whoever did them
Status: [x] 2026-12-02
Depends on: EM2b
Read first: the plan's "Inputs → What people do" and "What the house and devices show";
`tasks.py` (`complete`, snoozes), `body_double.py` (`_end`), `cooking.py` (`end`,
`end_listeners`), `takeout.py`, `routines.py`, `cozyla_routines.py`, `dishwasher.py`,
`litter_box.py`, `feeders.py`, `laundry.py`, `vacuum.py`.
- `services.energy.declare_input(name, label, default)`: a module's own switch, stored in the
  member's `tracking` JSON. `AccountStore` accepts declared inputs as well as the core five; My
  settings and `/tracking` list a declared switch only while its module is on.
- A "things done" switch, declared by the tasks module (default on), with sources `done` and
  `session`; routine checks move from `device_activity` to `done`.
- Each module records its own signal on its own event (tasks on completion, body double in
  `_end`, cooking through its end listener, takeout on approval, the device modules on their
  task's completion). Energy reads none of their tables.
- Task done: +0.25 × effort, +0.25 more if overdue, to whoever completed it. A task snoozed
  twice and then cancelled or rolled: -0.5.
- Body double ended: finished +1, stopped -0.5, left -1. Cooking session: finished +0.5,
  abandoned -0.5. Takeout staged at dinner and approved: -0.5 to the approver.
- Device chores: litter box, feeders, laundry moved, vacuum rescued signal only the person
  who did it (their task's completer); none when the device cleared itself. Dishwasher pace
  stops recording signals (its pace row stays, for the calibration log).
- `SOURCE_WEIGHTS` in `model.py` (one place for every source's multiplier, 1.0 to start).
Energy: positive evidence enters for the first time; the household-wide drain goes.
Tests: each source's value and person; switch off; a completed shared task credits only its
completer; the dishwasher no longer records; Hypothesis bounds. Scenario: a big task done in
the morning lifts the afternoon's read enough that a waiting low-priority nudge goes.

Notes:
- Source `day_hint` (energy notes switch). `combine`: a stated level that day wins as before;
  without one, any hint that day pulls towards `DAY_HINT_TARGET` 35 at `DAY_HINT_WEIGHT` 0.4.
  `suggested_level` returns "low" on a day with a hint (and no stated level), so the chores
  offered are the light ones: the pull alone could leave it at "medium".
- Recorded by `Focus.send` (the "Too much today" button, `focus_now`, and the morning
  message's Just one thing all go through it) and by the body double's end listener when a
  second session that day ends stopped or left (`BodyDouble.stopped_today`).
- Tests: `tests/unit/test_energy_day_hint.py`, `tests/scenarios/test_energy_day_hint.py`.

### EM4 · Energy model: an inferred day level
Status: [x] 2026-12-02
Depends on: EM2a
Read first: the plan's "Capacity" (step 5); `focus.py`, `morning.py` (Just one thing), `model.py`
(`combine`, `DAY_LEVEL_TARGETS`).
- Source `day_hint` (energy notes switch): "Too much today", `focus_now`, Just one thing, and
  two body-double sessions stopped or left in a day each record one; that local day pulls
  towards 35 with weight 0.4. A stated level the same day wins.
- `suggested_level` reads the pull too, so chores offered after "too much today" are the light
  ones.
Energy: overwhelm said in any form lowers that day's read.
Tests: the pull and its weight; a stated level wins; gone the next day; switch off. Scenario:
after "Too much today" a medium chore isn't offered that afternoon.

Notes:
- Already true: busy blocks come from every calendar the person chose (K1's
  `member_calendars`), not just primary. Nothing to change there.
- `Load(start, end, points, why)` and `EnergyModel.add_load_source(name, source,
  input_name)` (and the protocol's): `loads_between` asks each source, skipping one whose
  switch is off or that nobody declared, and leaving out one that raises. `load()` adds the
  loads on at that moment to the busy penalty, capped at `LOAD_SOURCES_CAP` 20.
  `capacity` and `Projection` use them. The `calendar_blocks` hook stays as it was (it also
  holds messages); the plan's "becomes a load source" wasn't needed.
- Travel (`TravelHeadsUps.loads`, "calendar" switch): 6 points from leave-by to the start,
  and from the event's end for the same drive home (events matched by start time: a
  heads-up's `event_id` is a title-and-place key); 6 points for 3 hours after the last of
  three or more events with places in a day. `mark_away` (run by the heads-up job): an
  all-day event with a place, not a video call, is the `away` state until it ends.
- Work: the Slack module declares the "work" switch (on by default, decided 2026-12-01) when
  it has a user token. `SlackStatus.meeting_loads`: for the token's person only, meeting
  hours (busy, timed, with guests or a video link) past 3 in a day take 4 points each,
  capped at 12, from 5 pm or the last meeting's end to midnight. `EmailTriage.reply_loads`
  (also "work"): needs-reply emails from the last week still in the inbox, a point each past
  five, capped at 6. With no Slack, "work" isn't declared, so neither counts.
- Tests: `tests/unit/test_energy_loads.py`, `tests/scenarios/test_energy_load.py`,
  `tests/scenarios/test_energy_work_load.py`.

### EM5 · Energy model: load from the calendar, the road and work
Status: [x] 2026-12-02
Depends on: EM2a, K4, PW1-5, SL6
Read first: the plan's "Inputs → What's on the calendar and the road"; `gcal/busy.py`,
`travel.py` (`leavings`, `walk_in`), `travel_plans`, `slack_status.py`, `triage.py`.
- `services.energy.add_load_source(name, fn)`: `fn(member, start, end)` returns load spans
  (start, end, points). The `calendar_blocks` hook becomes the calendar_busy module's source;
  travel and slack register their own. With a module off, its load is simply absent.
- Busy blocks from every calendar the person chose for Themi, not just primary (titles still
  not needed for load).
- Driving: 6 points from leave-by (with the walk-in) to arrival, and for the drive home.
- Three or more events with places in a day: 6 points from the last one's end for 3 hours.
- A trip (travel plan, or all-day events away from home): the `away` state, no learning.
- A "work" switch, declared by the slack module (default on; Michael only while Slack's user
  token is his): Slack meeting hours past 3
  in a day take 4 points each, capped at 12, that evening; "needs reply" emails past 5 take 1
  point each, capped at 6.
Energy: load gets the newer streams; the work switch is new.
Tests: each load's points and window; the caps; switches off; away stops learning. Scenario: a
long drive and a full day hold an evening chore nudge to the next morning.

Notes:
- Migration 0202: `prompt_outcomes.capacity` (internal) and `capacity_band` (`band_for`:
  low, steady, some, good), set by `OutcomeTracker.on_sent` through `outcomes.read` (the app
  wires `energy.capacity`); `energy_modifiers` (member, condition, mean, n, days, last_day).
- `themi.energy.modifiers.Modifiers` (`EnergyModel.modifiers`, `add_condition(name,
  condition, input_name)` on the model and the protocol): a capacity-teaching outcome's
  residual (its target minus the read at send) goes to `residual_listeners`; the app's
  listener updates the running mean of every condition that held that day. A condition
  counts from 10 days and a 5-point mean, capped ±8 each and ±12 together, added to the
  baseline in `_raw` and `Projection.at` (worked out once per day in a projection). An input
  nobody declared counts as off; `None` is for household conditions the module governs.
- Conditions: `late_night` (core, `themi.energy.conditions`; inbound messages 00:30-05:00
  and 05:00-08:00 the same morning, times only) under the core "rest hints" switch the app
  declares (on by default, decided 2026-12-01); `heavy_day_before` (calendar_busy: 4 hours
  busy the day before, "calendar"); `gray_stretch` (three days of WMO overcast, fog or
  drizzle and wetter), `hot_day` (a high of 90°F or more) and `early_dark` (sunset before
  5 pm), from the weather module's kept forecasts, registered only while its new
  `WEATHER_FOR_ENERGY` setting (on/off, advanced, default on) is on.
- Journal: the write-up's schema gains `day` (drained, steady, good, unclear); a word that
  isn't unclear records `day_read` (-1, 0, +1) with the note `journal:<id>` under the
  journal module's "journal read" switch (on by default). Deleting the entry calls the new
  `services.energy.forget(member, "day_read", note)`. A model answer without `day` records
  nothing.
- Changed tests: `test_commands.py` lists "Stop rest hints" and "Stop journal read";
  `test_website.py` says "2 of 8 on"; `test_settings_form.py` adds both switches.
- Tests: `tests/unit/test_energy_modifiers.py`, `tests/scenarios/test_energy_modifiers.py`.

### EM6 · Energy model: learned modifiers and the journal's day read
Status: [x] 2026-12-02
Depends on: EM2b, WX1
Read first: the plan's "Inputs → Learned modifiers" and the journal row; `weather.py`,
`sun.py`, `journal.py`.
- `prompt_outcomes.capacity_band` and `.capacity` (internal only) store the read at send time.
- `energy_modifiers`: per person and condition, running mean of residuals (the outcome's
  target minus the stored read) and days counted. Conditions: gray stretch, hot day, early
  dark, late night before, heavy day before. Applies at 10 days and 5 points, capped ±8 each
  and ±12 together.
- `services.energy.add_condition(name, fn, input)`: `fn(member, day)` says whether the
  condition held. The weather module registers gray stretch and hot day, the sun its early dark,
  calendar_busy the heavy day before; core registers late night.
- A "rest hints" switch (core, default on): first and last message times, for the late-night
  condition only. "Household weather" is the weather module's own setting (admin, default on,
  on its module page).
- A "journal read" switch, declared by the journal module (default on): the journal job also
  returns one word for the day
  (drained, steady, good) as structured output; stored as `day_read` (-1, 0, +1), fading like a
  remark. The word is never shown, and is dropped when the entry is deleted.
Energy: conditions count only once a person's own data shows they matter.
Tests: zero below the thresholds; caps; each switch; the journal read is on by default, can be
turned off, and is deleted with its entry; with the weather module off its conditions are
absent and nothing fails. Golden: `jobs.json` if the modifiers get their own job. No scenario until a modifier could apply (a fixture with 10 gray
days shows the evening read lower).

Notes:
- Migration 0203 `energy_calibration` (member, kind, shown, band, inputs JSON, at), kept a
  year. `themi.energy.calibration.Calibration` (`EnergyModel.calibration`).
- Moments, recorded inside the model so no module needs to know: `record` of a `day_level`
  (stated: low, medium, high), a `day_hint` (overwhelmed), or a `session` whose note is
  "body double <outcome>" (finished, stopped, left; cooking's aren't moments), and `state`
  starting burnout or sick. Each keeps the band read just before (`_before`) and the inputs
  that were on and saying something. The plan's "3 days before marked as lead-up" is left
  to the reader of the table (it's the moment's time less 3 days), not stored.
- Nudges: stated levels and session endings move that hour's baseline as an outcome does
  (stated 35, 55, 75; finished 70, stopped 40, left 30), never in a state, and pass their
  residual to the modifiers. Overwhelm and states don't nudge.
- `themi energy check [--days 30]`: per person, moments matched, and matched without each
  input (`read_without`, re-read now for the moment's time, so today's baseline stands in).
  CLI only.
- The simulator's energy page (`tools/dev/runner.py`) lists the latest moments.
- Tests: `tests/unit/test_energy_calibration.py`.

### EM7 · Energy model: calibration
Status: [x] 2026-12-02
Depends on: EM3, EM4
Read first: the plan's "Calibration".
- `energy_calibration`: member, moment kind, at, the band read just before, what was shown,
  active inputs. Kept a year. Moments: a stated level, "too much today", a body double ending,
  burnout or sick starting (the 3 days before marked as lead-up).
- Stated levels and session endings nudge that hour's baseline as outcomes do (finished 70,
  stopped 40, left 30; stated 35, 55, 75), outside states. Their residuals feed EM6.
- `themi energy check [--days 30]`: per person, how often the band matched, with and without
  each input (re-read without it). Counts and bands only; CLI only.
- The simulator's debug page shows the table (`make dev` only).
Energy: the way to tune every starting value in the plan.
Tests: moments recorded with the right band; nudges skipped in a state; the check's output on
a fixture; nothing reaches the website.

Notes:
- Migration 0204: `prompt_outcomes` gains part (night, morning, afternoon, evening), length
  (as reactions count it: 160 / 500 characters), phrasing, labelled (opened "Due ",
  "To do:" or "Check-in:"), buttons (none, one, choice), tapped (the button's label),
  burst (another message in the 10 minutes before), acted_later.
- `themi.energy.receptivity.Receptivity` (`EnergyModel.receptivity`): `facts` (the app sets
  `outcomes.facts`, kept on send), `rates` (smoothed per feature and per kind by part, over
  90 days, kinds whose row is "neither" left out), `speaking` (12 outcomes, a 15-point gap),
  `worst_part` (two or more parts with 8 outcomes each, and a 15-point spread).
- "Acted, later": `TaskBoard.complete` calls `services.outcomes.acted_later` with the task's
  nudge, which marks a snoozed outcome from the last day; it counts as acted in the rates.
- The outbox: `ReceptivityProvider.not_before` gains `kind` (core, `channels/outbox.py`;
  the outbox still imports nothing from `themi.energy`). `EnergyReceptivity`: for a normal
  or low message, when the capacity window falls in the kind's worst part of the day,
  `better_part` finds the first good moment outside it within the 24-hour horizon, else
  keeps the window. Never sooner; urgent and replies untouched.
- Changed tests: four test fakes of `not_before` take `kind` (`test_outbox.py`,
  `test_family_group.py` twice, `test_liaison.py`), the protocol EM8a changed.
- Tests: `tests/unit/test_receptivity.py`, `tests/scenarios/test_receptivity.py`.

### EM8a · Energy model: receptivity
Status: [x] 2026-12-02
Depends on: EM2b
Read first: the plan's "Receptivity" and "What nudges work"; `outbox.py` (receptivity
provider), `windows.py`, `outcomes.py`, `reactions.py`.
- `prompt_outcomes` gains part of day, length, phrasing, buttons (none, one, choice), button
  tapped, sent in a window or as fallback, sent in a burst; "acted, later" for a snoozed task
  done within a day.
- `themi.energy.receptivity`: smoothed rates per person for kind, kind by part of day (from 8
  outcomes), length, phrasing and buttons, each against the person's overall rate; a feature
  speaks from 12 outcomes and a 15-point gap.
- `ReceptivityProvider.not_before` (core, `channels/outbox.py`) gains the message's `kind`;
  `EnergyReceptivity` implements it. The outbox still imports nothing from `themi.energy`.
- The outbox: within the capacity window and the 24-hour limit, a normal or low message waits
  for a part of the day where its kind isn't the person's worst; never earlier than now; not
  for urgent or replies.
Energy: receptivity is the second read; nothing new is sent.
Tests: smoothing; silence under the thresholds; never earlier; urgent untouched. Scenario: email
cards Erin reads in the evening move from the morning to the evening.

Notes:
- `Receptivity.words`: at most three clauses from the features that speak, strongest
  first, then "<kind> land best in <part>" for a kind with a clear worst part
  (`KIND_WORDS`, `PART_WORDS`). `EnergyModel.what_works` (and the protocol's) gives it under
  the "reply timing" switch. `Services.what_lands` joins it with the reactions line; the
  turn's context says "What works with <name>: ..." and My week's card is "What works for
  you" ("From how you respond to its messages: ..."), shown when there's a line or the
  reactions switch is on.
- Shape hint: `Outbox.shape_hint` (set by the app) adds "Keep it short." to the reader's
  phrasing notes for the shield's rewrite when short messages clearly do better.
- Deviation: "templates that can offer a button do" isn't built: no nudge template has an
  optional button to turn on. The line still says when buttons help.
- Bundling: `themi.energy.bundles.Bundles` and migration 0205 `energy_bundles`. The energy
  job (now async, same name) offers each person at most one kind a day, each kind once
  ever, for kinds under 30% acted on with 20 outcomes whose row is receptivity or half
  (never capacity kinds like tasks): a low-priority message (kind `bundle_offer`,
  "neither") with [Yes, once a day] [No thanks] (button kind "bundle"). Yes:
  `Outbox.bundled` holds that kind's normal and low messages to 5 pm local (sent from 5 to
  5:30). It holds; it doesn't merge them into one message.
- Golden: `handlers.json` gains "bundle".
- Changed tests: `test_reactions.py` reads the new line and card words.
- Tests: `tests/unit/test_what_works.py`, `tests/scenarios/test_bundles.py`.

### EM8b · Energy model: what works, in words
Status: [x] 2026-12-02
Depends on: EM8a
Read first: the plan's "What nudges work → Used for", "What people see".
- One line in words from receptivity and reactions, at most three clauses, the strongest first
  ("task nudges in the morning usually get done; email cards often wait until evening"),
  replacing the reactions line for the model and on My week ("What works for you").
- Shape hints: a clear lead for short messages passes "keep it short" to the PDA shield's
  rewrite; for buttons, templates that can offer one do.
- The bundling offer: a kind under 30% acted on with 20 or more outcomes is offered once, in
  words, as one message a day; a yes is a per-person setting; a no is never asked again for that
  kind.
Energy: none new; uses EM8a.
Tests: the line's words and order; no numbers (lint); the offer once; shape hints only past the
thresholds.

Notes:
- `LearnedFrom` gains done, journal, devices and moments; `parts` says them in words
  (counts, never a score), and My week's line is built from them.
- A switch turned on says once what it reads: `/tracking`'s edited list gains "Now noticing
  ...", and the settings page's flash says it for each switch turned on in that save.
- Each switch's one plain line comes from its declaration (EM3); the Resting note was EM2a.
- The Build Plan's section B gains a bullet pointing to the Energy Model Plan and saying
  what changed (written 2026-12-02 with the Docs tools; the existing lines were left as
  they were rather than reworded).
- CLAUDE.md already links the plan and carries the energy checklist rule (2026-12-01).
- Tests: `tests/scenarios/test_my_week_inputs.py`.

### EM9 · Energy model: My week, switches and the docs
Status: [x] 2026-12-02
Depends on: EM1 to EM8b
Read first: the plan's "What people see"; `week.py`, `week_pages.py`, `site.py` (tracking
labels), `commands.py` (`/tracking`).
- "Learned from" counts every input that's on, in words; each switch has its one plain line; a
  switch turned on says once what it reads.
- The Build Plan's section B is updated to match (inputs, states, receptivity, calibration), with
  the Docs tools.
- CLAUDE.md: the plan's link, and new plans and prompts answer its energy checklist.
Energy: none new.
Tests: the page's words for each input; no numbers; the switches on both pages.

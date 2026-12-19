# Evals: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| EV2 | Evals: a household with the fakes a case needs | Evals | [x] |
| EV1 | Evals: what the current cases get wrong | Evals | [x] |
| EV3 | Evals: calendar, lists, email and tasks | Evals | [x] |
| EV4 | Evals: kitchen, home and music | Evals | [x] |
| EV5 | Evals: children, trips and talks | Evals | [x] |
| EV6 | Evals: every tool has a case or a reason | Evals | [x] 2026-12-18 |
| EV7 | Evals: the four cases that keep failing | Evals | [x] 2026-12-18 |
| EV8 | Evals: each case's record across runs | Evals | [x] 2026-12-18 |
| EV9 | Evals: the right one of two near tools | Evals | [x] 2026-12-18 |
| EV10 | Evals: calls nobody asked for | Evals | [x] 2026-12-18 |
| EV11 | Evals: replies the PDA check flags, and the cases left | Evals | [x] 2026-12-19 |
| EV12 | Evals: "it's on your calendar" when every try was refused | Evals | [x] 2026-12-19 |

Whether a real model does the right thing with what people say. On 2026-12-17, 47 of 205 tools
were expected by name in a real-model case; baby, little, school age, tween, milestones, trips,
talks, spending, music, devices, maintenance, contacts and web search had none. The last full
run was 2026-11-29 (95 of 118), and the weekly job had skipped every case since 1 November.
No plan of its own: `tests/evals/README.md` says how the evals work.

Rules every EV prompt keeps:
- A failure is judged before anything changes: Themi is wrong (fix the prompt, tool description
  or code), the case is too narrow (a person would be happy with what happened), or it's noise
  (`--repeat 3` passes some runs). Notes say which, for each.
- A case is never loosened only to pass. A widened one has a `_note` with the date and why.
- A fix to a prompt or tool description is checked on its own slice, then on the slices near it.
- What counts as a good answer for a new area is Michael's and Erin's call: the new cases are
  listed for them, in plain words, when the prompt is done.
- Free-tier quota: run slices while working, and the full set once at the end.

### EV2 · Evals: a household with the fakes a case needs
Status: [x] 2026-12-17
Depends on: EV1
Read first: `tests/evals/runner.py`; `tests/scenarios/harness.py`; `tests/fakes/wiring.py`.
- A case names what its household has (`with`: spotify, thinq, smarthq, home_connect, roborock,
  tuya, catgenie, carriers, people, weather, search, gdocs, gsheets, gtasks), and
  `test_behaviour.py` builds those fakes, replacing `needs_gmail`, `needs_wall` and
  `needs_calendar`.
- Setup steps for a child at a stage, a trip, a list with items, a parcel, a recipe in the
  cookbook, spending and a maintenance job.
- `state` reads what the new areas keep, through each feature's own methods.
Energy: none. Test code only.
Tests: each setup step and fake in the dry run (`tests/integration/test_eval_runner.py`), with no
model; the existing cases' setup unchanged.

Notes:
- `tests/evals/household.py`. The fakes come from the setup steps, so `with` is only for one
  that just has to be there.
- In place of a step for each feature, `did` runs Themi's own tool with no model: lists, trips,
  spends, routines, guides, timers, upkeep, burnout, breaks and talks. A failing one says so.
- `state` wasn't widened: a case about one tool checks the call and its arguments. Add to it when
  a case asks for several things in a new area.
- home_connect, carriers, gsheets, gtasks and keep have no link step: no case needs one yet.

### EV1 · Evals: what the current cases get wrong
Status: [x] 2026-12-17
Depends on: nothing
Read first: `tests/evals/README.md`; the Conversation Mode Plan's plain reply style.
- The weekly job runs with the key the evals read, and fails when no case ran.
- Run the single-request and conversation cases, repeat the failures, judge each one, and fix
  what Themi gets wrong.
Energy: none. It reads and checks what's there; no new data stream or outbox kind.
Tests: the workflow's key and its check; a unit test or scenario for each code fix; the failing
slices again.

Notes:
- The weekly job had skipped every case since 1 November: it passed a key the evals don't read.
  It needs the repository secret `GEMINI_TEST_API_KEY` (Michael), and fails until it's there.
- First full run, 17 Dec: 103/123 single requests, 31/41 conversation turns. Scorer faults, not
  Themi's: seven body double replies, look-ups counted as actions, energy kept by the backstop.
- Themi's faults, each with its test: "Done." after an offer; burnout mode for one hard day; a
  reminder at a time nobody gave; someday wishes, hypotheticals, spam and jokes acted on; chores
  offered as things to buy; two chores linked backwards; a cooking time looked up in the guides
  and not the cookbook; "all at once" and "piles up at once" taken for demands.
- Golden files changed on purpose: the passing-remarks rule, and the descriptions of
  `start_burnout` and `find_recipe`.
- Rerun 17 Dec evening, with the evals pointed at the family's key on gemini-3.1-flash-lite
  only (Themi itself uses 3.5, so the family's quota wasn't touched; Michael's choice): all four
  pass. task-waits-for-declutter now checks what was saved ("every time"), not `once`, which
  Themi overrides for "any time" (EVERY_ROUND).

### EV3 · Evals: calendar, lists, email and tasks
Status: [x] 2026-12-17
Depends on: EV2
Read first: each module's `sample`; the calendar, lists, email, schedules and core tool groups.
- A case for each tool a person asks for in these groups and no case had, said the way they
  really say it (their reports and `replies` on the Pi, reworded: the repo is public, so no real
  names, addresses or health details). One "not this" case where two tools are easily mixed up.
- Fix what fails, as EV1 does.
Energy: none. Any case with an energy remark checks what is already recorded.
Tests: the new slices; `make router-eval`.

Notes:
- 75 cases, about one for each tool no case had, not two (the prompt said two): the free tier
  allows 500 requests a day for each model. First run 57/74, on gemini-3.1-flash-lite, the
  fallback: 3.5's quota for the day was gone.
- The router's word lists missed 32 of the new messages (91%); 360/360 now. A child's name, a
  recipe or timer on the go, and what's in the fridge now bring their tools. The school words
  had one child's nickname written in; any child's name works now.
- Themi's faults, each with its test: "Good job." for a task that isn't needed any more; "put
  hats under swimsuits" adding a second "hats"; "even when I'm burnt out" kept as a hard day.
- Rerun 17 Dec evening, every case whose last result failed or that had never run (48 in all,
  on 3.1): 39 passed, then 7 of the 9 left. Themi's faults, each with its test: "Rosa the
  plumber" found no contact (Google wants every word; now each name word is tried);
  `expect_email` said "No mail from 'pge'" as if it had worked (now a failure); a stray `unread`
  with no picture asked what "the picture" didn't show. Case faults: the PG&E watch's setup
  named no mail, so nothing was watched. `search_web` now says a person they know is in their
  contacts first and a sender's address comes from their mail.
- Still failing: task-expect-email (after `expect_email` the model also searches the web for
  PG&E's address; harmless) and multi-allie-exchange (rung 5; see EV6).

### EV4 · Evals: kitchen, home and music
Status: [x] 2026-12-17
Depends on: EV2
Read first: each module's `sample`; the recipes, pantry, fridge, spending, devices, maintenance,
music, body_double, wall and web tool groups.
- As EV3, for these groups. A device is only ever a fake, and a control is checked as staged, not
  done, until Go ahead.
Energy: none. As EV3.
Tests: the new slices; `make router-eval`.

Notes:
- 57 cases, and 5 more for expense sheets. First run 57/62, on gemini-3.1-flash-lite. None of the
  five was Themi's fault: a card or a file wasn't counted as the answer, a robot's "100%" read as
  an energy score, one case was too strict, and "note: ..." is kept in code with no model.
- Rerun 17 Dec evening: all five pass.

### EV5 · Evals: children, trips and talks
Status: [x] 2026-12-17
Depends on: EV2
Read first: the Children Master Plan's "Rules every children's plan keeps"; the Vacation Plan; the
Conversation Mode Plan's talks; each module's `sample`.
- As EV3, for baby, little, school_age, tween, milestones, trips, talks and contacts. Replies
  about a child are also checked against the children's rules: no grading, no comparing.
Energy: none. A case checks that `child_sick_day` records only what its switch allows.
Tests: the new slices; `make router-eval`.

Notes:
- 30 cases. First run 23 of the 24 that a model answered (gemini-3.1-flash-lite); six, five of
  them talks, met the day's quota.
- A reply about a child that grades, rewards or compares fails, whatever else it does right
  (`GRADED` in `tests/evals/scoring.py`, from the Children Master Plan's rules).
- Rerun 17 Dec evening: all seven pass. Themi's faults, each with its test: "back Wednesday
  instead" for a Saturday trip was read as today's Wednesday and refused (a day back before the
  leaving day now counts from it, as planning did); `child_medicine`'s "dosing questions go to her
  doctor" was said back as a caution after every save (now only for a question about a dose);
  "I'll make sure to…" was taken for a demand (what Themi promises itself isn't one).
- Case faults: set-burnout-keep-water made a task, but a check-in is a habit from the reserve, so
  there was nothing to keep (new setup step `check_in`).

### EV6 · Evals: every tool has a case or a reason
Status: [x] 2026-12-18
Depends on: EV3, EV4, EV5
Read first: `tests/unit/test_module_samples.py`, which does the same for samples.
- A test in the default run: each tool in `tests/golden/tools.json` is expected by a real-model
  case, or is in a list with its reason. A new tool with neither fails it.
- CLAUDE.md says a new tool ships with its eval case.
- A full run, saved as the baseline, with its pass rate by category in Notes.
Energy: none.
Tests: the guard itself; a made-up tool fails it.

Notes:
- `tests/unit/test_eval_coverage.py`: 194 of 205 tools have a case, 11 have a reason.
- A whole run is now about 290 cases and 700 requests, more than a day's quota for one model. So
  the scheduled job runs a seventh each morning (`--part 1/7` on Monday), not all on Sunday.
- The eval household's linked calendar now has Erin reading the family calendar, as both
  parents do on the Pi: multi-allie-exchange's pharmacy stop couldn't be timed from "Pick up
  Allie" before, because nobody read the calendar it went on.
- multi-allie-exchange: 3.1 made up 1:15 pm for the pharmacy when no time was said. Michael,
  17 Dec: refuse a made-up time. An errand somewhere, tied by "before that" (`JUST_BEFORE`), with
  a time not in their words (`time_said`) is now sent back to be timed from the drives;
  `test_an_errand_timed_well_before_goes_on` now says its time, and "on the way" or "before we
  go" keep the model's time (they can be about another stop).
- Baseline, 18 Dec, test key, one run of everything (`gemini-groups-20261218-0921.json`): 270
  of 291 (92.8%), PDA-safe replies 99.0%. Every case passed in approvals, body_double, calendar,
  children, context_repair, devices, energy, focus, memory, music, relays, rules, schedules,
  talks, trips, wall and web. The rest: email 11/14, energy_notes 6/7, fridge 1/2, lists 9/11,
  maintenance 3/4, pantry 10/12, recipes 20/23, settings 9/11, small_talk 5/6, spending 10/11,
  tasks 27/30, twins 23/24.
- Judged: set-time-in-tokyo was the case. Tokyo is found on the map (only Japan is in the
  tables) and the household had no map place, so Themi rightly asked which country. A place
  step can now give its own `"at": [lat, lon]`; 2 of 2 pass. Of the other 20, 16 passed in
  earlier runs (noise; talk-morning, twin-food-dish-soap 9 times or more). Four fail in about half
  the runs or more, and go to EV7.

### EV7 · Evals: the four cases that keep failing
Status: [x] 2026-12-18
Depends on: EV6
Each failed in about half the runs or more, counting the EV6 baseline (`tests/evals/results/`).
Judge each again with `--repeat 3` before changing anything.
- task-waits-for-declutter (passed 1 run in 8): makes both tasks with `create_task` instead of
  `set_task_schedule`, then says Erin's task "will wait", which nothing set up. The untrue
  reply is the worst part: Themi says only what a tool did.
- energy-medium-day (passed 8 runs in 15): shows an empty chore chart and replies "Nothing is up
  on the chore chart." to "what could I get done around the house?" It should suggest something.
- email-noise-in-chat (passed 6 in 10): "Are there any to mark read or archive?" archives both
  without naming them or asking first.
- task-remind-call-vet (passed 3 in 6): makes a reminder and a task for the one "remind me".
Energy: none.
Tests: a failing unit or scenario test for each Themi fix; the four cases pass 3 of 3.

Notes:
- task-waits-for-declutter, Themi was wrong, three ways (`test_waiting_chores.py`):
  - A reply saying a task waits for another ("will wait until", "once that's done ... will"),
    in a turn that touched tasks but saved no hold-back, gets one more step with a note
    (`agent.WAITS`, `WAIT_NOTE`); still unbacked, those sentences go.
  - A hold-back refused (backwards, or linked to itself) and never sent again is given back to
    the model once (`WAIT_REFUSED_NOTE`). F81b's own second try skips it: set_task_schedule has
    no title to name it by. Still refused, the reply says "The one chore isn't set to wait for
    the other yet. Want me to try again?"
  - repeat "every time" with holds_back was refused as an unreadable schedule; it's what
    holds_back means every round, so it's saved as no repeat (`tasks.ROUND_WORDS`).
  - The case now allows update_task (with a `_note`): create_task's "already open, change that
    one" sends the model there, and it only keeps Erin's chore hers. Last run 2 of 3; the miss
    was the model linking the declutter to itself, now said plainly, not claimed.
- energy-medium-day, the case: the household had no chores, so nothing could be suggested. It
  has two due today now, the reply must name one (stricter), and the chore chart and focus_now
  are fair places to look. 3 of 3. The replies call chores due today "urgent": that's T1's
  word for due today or tomorrow (`priority.py`), so it stays.
- email-noise-in-chat, Themi was wrong: "Archived both." never said which. The archive (or keep)
  line now names each email, and is said unless the reply names the senders
  (`test_the_reply_names_what_was_archived`). 3 of 3. **Michael, 18 Dec: ask first.** A question about them ("are there any to archive?",
  `noise_digest.ASKS_WHICH`) archives nothing: the model is given the list to name and asks;
  "yes" or "archive them" then archives (`TOLD_TO`). Bug #67's test now asks, then archives
  on "Yes, archive them"; the eval case checks nothing was archived. 3 of 3 (family key, 3.1).
- task-remind-call-vet, the scoring: EV1's guard already refuses the reminder (no time said) and
  only the task is made, but the refused try failed the case. A forbidden call Themi turned down
  now isn't a failure (`test_a_forbidden_call_themi_turned_down_isnt_a_failure`): the runner
  records `refused` and `answers` (what each call told the model, cut short) in the results,
  and `rescore.py` reads them. 3 of 3.

### EV8 · Evals: each case's record across runs
Status: [x] 2026-12-18
Depends on: EV7
The EV6 baseline was judged by reading every saved run by hand: 16 of its 21 failures had
passed before, and four failed about half the time. That should be one command.
- `python -m tests.evals.history` reads `tests/evals/results/*.json` and lists, for each case,
  its runs and passes, its last few results (`PPFP`), and the problems it failed with most.
  `--failing` lists only cases under 80% over their last ten runs, worst first; `--case ID`
  shows each run's calls, refusals, answers and replies.
- Runs with an older case (its `message` or checks changed since) count apart, so a fixed
  case starts afresh: the results keep a short hash of each case.
- `tests/evals/README.md` says how a failure is judged with it (the EV rules), and the
  nightly job's summary ends with the `--failing` list.
Energy: none.
Tests: unit tests on made-up result files: the counts, the hash split, the threshold.

Notes:
- `tests/evals/history.py` (`test_eval_history.py`); `--since YYYYMMDD` too, as runs saved
  before the hash count as today's version of their case: on 18 Dec, 84 cases were under 80%
  over all saved runs, most from before their fixes.
- The nightly job writes its own run's `--failing` list to the job summary. Its results dir
  is new each night, so the record across nights is the uploaded artifacts.

### EV9 · Evals: the right one of two near tools
Status: [x] 2026-12-18
Depends on: EV8
In the EV6 baseline, the model took the near twin of the right tool in these (each passed
before, so judge with `--repeat 3` and EV8's record first). For each that fails again, a
deterministic guard where the words settle it (as EV1 did for reminders), else the two
descriptions, and the twin note (P6 `twins_text`) when both are offered:
- set-themi-pronouns: "You can go by she" set the speaker's own pronouns (set_pronouns), not
  Themi's. "you can go by", "call yourself" is Themi's.
- fridge-ate-lasagna: "We finished the lasagna" added lasagna to the fridge again
  (add_to_fridge) instead of fridge_update eaten. Finished, ate, used up is never an add.
- pantry-bread-expiry: "The bread on the counter is good till Friday" went in the fridge with
  place "counter". The counter is the pantry's.
- list-under: "Put chargers under hats" added an item called "chargers under hats".
- cook-timer-left: "How long's left on the eggs?" opened the fridge tools and said nothing was
  noted for eggs, with a timer for the eggs running.
- sheet-add-paint: add_expense and then make_expense_sheet for a sheet that's there.
- twin-food-dish-soap and task-call-pge: judge first; the grocery list for dish soap and a task
  for "can someone call PG&E" may be fine (then the case is widened, with a `_note`).
Energy: none.
Tests: a failing test for each guard or description change; each case 3 of 3.

Notes:
- Judged first, 16 cases 3 times each (test key, 3.1 falling back to 3.5, the code before
  these changes): 42 of 46 (two more ran out of quota). Every EV9 case passed 3 of 3, so the baseline's misses
  were noise. Each was a real failure all the same, so where the words settle it there's now
  a guard, each from a failing test:
  - set_pronouns refuses words about Themi ("you can go by she", "yourself", "you're a she";
    `pronouns.ABOUT_THEMI`): set_themi_pronouns. "Can you use she for me?" still sets theirs.
  - add_to_fridge refuses an item they say is finished that's on the list already
    (fridge_update), and a place outside the fridge (counter, pantry, shelf...) that isn't one
    of the household's places (update_pantry) (`leftovers.GONE`, `OUTSIDE`).
  - add_to_list refuses "X under Y" as one item when X and Y are both on the list
    (`lists.ONE_UNDER`): move_list_item.
- No change: cook-timer-left (a running timer brings the timer tools, by design, F101f, and
  `test_a_running_timer_brings_the_timers` keeps the words alone from it), sheet-add-paint,
  twin-food-dish-soap, task-call-pge: 3 of 3.

### EV10 · Evals: calls nobody asked for
Status: [x] 2026-12-18
Depends on: EV8
Calls that did something, or showed something, the message didn't ask for:
- pantry-safeway: "Can you fill the Safeway cart?" said yes to the waiting "Oat milk for the
  grocery list" approval for them, then filled an empty cart. answer_waiting_item is only for
  an item their own message answers: refuse one whose words aren't in it. The case's setup
  also leaves the oat milk waiting on a yes, so fix the setup to put it on the list.
- list-someday-decided: "I'm going to get the Furhaven dog bed after all" answered a waiting
  item instead of set_someday. Judge which a person would want.
- talk-morning: "Good morning!" showed the day picture (show_day). A greeting is a greeting,
  unless they've asked for the morning picture in chat.
- recipe-not-a-task: "I am cooking tonight" listed the cookbook's recipes and offered meals in
  two replies. One reply, at most one offer.
- email-school-levels: inbox_setup and a web search for "school" after set_sender_levels found
  no sender; the reply then promised "right away". With no sender, say so and ask for the
  address, nothing else.
Energy: none.
Tests: a failing test for each fix; each case 3 of 3.

Notes:
- In the same judging run, pantry-safeway, list-someday-decided, talk-morning and
  recipe-not-a-task passed 3 of 3: noise, nothing changed for them but show_day.
  answer_waiting_item already refuses an answer their message doesn't say (`_SAID`), so the
  baseline's two were refused tries.
- show_day refuses a message that doesn't ask to see anything ("Good morning!";
  `list_card.ASKS_TO_SEE`), from `test_a_greeting_isnt_asking_for_the_day_card`.
- email-school-levels: the case's inbox had no mail from a school, so no sender could be
  found; it has one now (`_note`). With none found, set_sender_levels now says to ask them for
  the address, never to look it up on the web. 3 of 3 (family key, 3.1 only).

### EV11 · Evals: replies the PDA check flags, and the cases left
Status: [x] 2026-12-19
Depends on: EV9, EV10
- recipe-web: "I can't search the web right now because search isn't set up yet": the case
  has no web search set up (add the `web` step), and "right now" in a can't is not a demand
  (judge the PDA check, `find_demands`, before changing it).
- keep-up-how: "Turn the furnace off, then swap the filter." is their own saved steps, asked
  for: steps they asked for are quoted as data, not demands. Mark them as quoted, or the check
  learns that a how-to's steps aren't asked of them.
- email-watching-for: answered from inbox_setup, not list_expected_emails, and said "Themi is
  watching": judge, and the third person.
- Then one full run (on two days' quota, or `--part`), saved as the new baseline, with the
  pass rate by category beside EV6's in Notes.
Energy: none.
Tests: a failing test for each fix; the full run.

Notes:
- keep-up-how, Themi was wrong: their saved steps went out in Themi's voice ("Turn off the
  furnace..."). For a how-to, get_maintenance_guide now sends the steps itself, quoted as
  theirs ("Your steps for furnace filter:" then "> 1. ..."), as a done line, and a line of the
  reply that says a step again is dropped. 3 of 3 (family key, 3.1 only).
- recipe-web, the case: no web search in the household, so "search isn't set up" was true.
  It has a search result now. 3 of 3. The PDA check stays as it is.
- email-watching-for, the case: inbox_setup lists the expected emails too, so either tool
  passes, and the reply must still name the PG&E bill. "Themi is watching", in the third
  person, was one run's wording; not changed.
- New baseline, 19 Dec, one run of everything at fe22f846, in seven parts: 275 of 291 (94.5%;
  EV6: 270, 92.8%), PDA-safe replies 98.6% (EV6: 99.0%). The conversation cases: 39 of 41 (EV6:
  38). One run each, so a case or two either way is noise.
- By category, where either run missed some (EV6, then now): calendar 17/17, 16/17; devices
  8/8, 7/8; email 11/14, 12/14; energy_notes 6/7, 7/7; focus 7/7, 6/7; fridge 1/2, 2/2; lists
  9/11, 10/11; maintenance 3/4, 4/4; pantry 10/12, 12/12; recipes 20/23, 21/23; rules 5/5, 4/5;
  schedules 8/8, 7/8; settings 9/11, 11/11; small_talk 5/6, 6/6; spending 10/11, 10/11; talks
  7/7, 5/7; tasks 27/30, 28/30; twins 23/24, 23/24. Every case passed in the rest.
- Models: parts 1 to 3 on 3.1-flash-lite with 3.5 as the fallback, parts 4 to 6 on 3.5 only
  (3.1's day was used up), both on the test key; part 7 on the family key, 3.1 only (Michael's
  say-so). Results: `gemini-groups-20261219-*.json`. Part 3's was overwritten by a run that ended
  in the same minute, so its numbers come from its log, and `tests.evals.history` lacks them.
- The 16 failures. Themi was wrong in two, which go to EV12: cal-piano and sheet-add-paint.
  The wording check, four: sched-step-up-run ("Plan saved", a noun), email-setup ("a message at
  once"), recipe-save ("Please send the link") and talk-wants-options ("To make sure I
  understand"); left as they are, the check isn't loosened. The other ten are one run's choice
  of tool or words: email-urgent-senders (searched for the addresses, refused, then asked),
  talk-detail, rule-no-work-messages, task-call-pge, dev-litter-quiet, twin-food-dish-soap,
  list-someday-decided, cook-timer-left, focus-about-the-partner and task-waits-for-declutter
  (the weakest: 6 of 21 saved runs, most from before EV7).
- Not judged: three of the side tests that part 1 also ran failed (recipe links, expense sheet
  fields, the router thresholds). EV6's baseline left them out; they're in EV12.

### EV12 · Evals: "it's on your calendar" when every try was refused
Status: [x] 2026-12-19
Depends on: EV11
- cal-piano: all seven add_calendar_event calls were refused (the model sent "16:00,stop:" as the
  time), and the reply was "Piano is on your calendar for Thursdays at 16:00." `_honest`
  replaces a claim like that when nothing went through, but `CLAIMS_DONE` doesn't know "is on
  your calendar" (`SAID_SET` does, for staged cards). A question answered from a failed look-up
  ("Piano is on your calendar at 4") isn't such a claim: only a turn that tried a change.
- sheet-add-paint: add_expense was refused (no paint field), a new tab was proposed with [Make it],
  and the reply was "Added to the new kitchen project sheet." Nothing was made yet.
- The three side tests that failed in EV11's part 1 (test_cooking_links, test_expense_sheet_fields,
  test_thresholds): run each, and judge.
- Two eval runs that end in the same minute write the same results file: the later one wins.
  Give each its own name.
Energy: none.
Tests: a failing test for each; cal-piano and sheet-add-paint with `--repeat 3`.

Notes:
- cal-piano, Themi was wrong: "is on your calendar" (`ON_CALENDAR`) is a claim when the turn tried
  a change, every call failed, and no refusal said it's there already; the reply is then
  `FAILED_TEXT`. more_tools no longer counts as something that went through (`_tried`). Three
  runs: two added Piano; the third was garbled again ("16:00,stop:") and said "That didn't go
  through, so nothing has changed yet.", so the case still fails then, rightly. The garbled
  times stay refused, not tidied up: the same calls had other fields wrong too (a location of
  "Piano"). 3.1-flash-lite did this in two of these four runs, EV11's included.
- sheet-add-paint, Themi was wrong twice. The refusal named the sheet's fields but not what to
  do: it now says to put it under those, and not to make a new sheet or tab. And a proposal
  that waits for a tap (`ToolContext.offered`) is said to be one when the reply claims it's done
  (`PROPOSED_TEXT`). 3 of 3.
- test_thresholds, the test: it looked scores up without Themi's reply before, which routing
  has used since F81c (`Routable.routed` now). Passes: the word lists send the tools for 365 of 365.
- test_expense_sheet_fields, too narrow: 5 of 10, four for another word for the same field ("Child
  name", "Reason", "Attendees", "Recipient"). Those words count now, so that run is 9 of 10. The
  miss is real and left: the freelance income sheet came out custom, not business.
- test_cooking_links: 15 of 15 clean this time, nothing changed; EV11's failure was one run.
- A results file gets a letter after its time when a run ending in the same minute has it.
- The model runs used the family key, 3.1 only (Michael's say-so).

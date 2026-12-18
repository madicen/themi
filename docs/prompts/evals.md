# Evals: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| EV2 | Evals: a household with the fakes a case needs | Evals | [x] |
| EV1 | Evals: what the current cases get wrong | Evals | [x] |
| EV3 | Evals: calendar, lists, email and tasks | Evals | [x] |
| EV4 | Evals: kitchen, home and music | Evals | [x] |
| EV5 | Evals: children, trips and talks | Evals | [x] |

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

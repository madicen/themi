# Evals: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| EV2 | Evals: a household with the fakes a case needs | Evals | [x] |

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

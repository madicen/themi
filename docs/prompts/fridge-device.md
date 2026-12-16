# Fridge device: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| FX1 | Fridge device: the real profile, the module, and reading the fridge | Fridge device | [x] 2026-12-07 |
| FX2 | Fridge device: asking about the fridge | Fridge device | [x] 2026-12-07 |
| FX3 | Fridge device: the door left open | Fridge device | [x] 2026-12-07 |
| FX4 | Fridge device: filters into Maintenance | Fridge device | [x] 2026-12-07 |
| FX5 | Fridge device: controlling the fridge, staged | Fridge device | [x] 2026-12-07 |
| FX6 | Fridge device: too warm, and not heard from | Fridge device | [x] 2026-12-07 |

Design source: the [Themi Fridge Device Plan](https://claude.ai/artifact/2RDRuC5ufKwjQH49cJCcGB).
On 2026-12-07 Michael asked for the LG fridge (LRMVS3006S) as an integration module, like
the other appliances, in the Fridge group (FR1 makes the group). ThinQ already discovers it
as `DEVICE_REFRIGERATOR` and leaves it "Not used". LG's SDK (`thinqconnect`'s
`refrigerator.py`, read 2026-12-07) gives the key paths: `doorStatus.doorState` (location
MAIN only), `temperatureInUnits.targetTemperatureC/F` and `unit` (FRIDGE, FREEZER,
CONVERTIBLE), `waterFilterInfo.*`, `refrigeration.freshAirFilter*`, `expressMode`,
`rapidFreeze`, `expressFridge`. It gives no enum words, units, push codes or current
temperature: those come from the fridge's own profile, which FX1 reads first. The prefix is
FX. Michael answered the plan's questions on 2026-12-07: the door's 3 and 10 minutes, the
message to everyone with fridge alerts on, and waking the wall stay as planned; a too-warm
warning follows the FDA and USDA limits (FX6, only if the fridge reports a current
temperature); a message after 2 hours without hearing from the fridge (FX6); and FX5 builds
every control LG's API allows that makes sense for a person.

Rules every FX prompt keeps:

- One LG account, watcher and push connection: the fridge rides `thinq`'s, never a second.
- A reading Themi didn't get is unknown, never assumed: "set to" is never told as the
  fridge's actual temperature.
- Only FX5 may change the fridge, through the trust tiers; everything else reads.
- Fixtures are the real fridge's profile and state, anonymised (device id, alias), in
  `tests/fixtures/thinq_fridge/`, with a README saying when and how they were read.
- Messages go through the outbox; time comes from `themi.clock`; the default run makes no
  network calls (the fake ThinQ in `tests/fakes/thinq.py` grows a fridge).

### FX1 · Fridge device: the real profile, the module, and reading the fridge
Status: [x] 2026-12-07
Depends on: FR1
Read first: the plan's "What LG tells Themi" and "The module";
`themi_home/connectors/thinq/` (`client.py`, `events.py`, `watch.py`, `push.py`);
`ThinqModule` in `themi_home/home_modules.py`; `themi/accounts/store.py` (`APPLIANCES`).
- **With Michael first** (needs the family's LG token, so it's his to approve): on the Pi,
  read the fridge's `GET /devices/{id}/profile` and `/state` once, through `ThinqAccount`,
  with the database opened read-only. Save both anonymised as fixtures. Note in Notes what
  they show: the door words, whether a current temperature exists, the filter fields and
  units, the modes this model has, and the `notification.push` codes. Correct the plan
  where it guessed.
- `connectors/thinq/fridge.py`: `FridgeReading` (door, set temperatures by location with
  their unit, filter percents and state, modes) from a state report or a status push; a
  partial push changes only what it names. `ThinqClient.profile(device_id)`.
- `appliance` `fridge` added to `APPLIANCES`; `DEVICE_REFRIGERATOR` maps itself to it when
  `lg_fridge` is on, and stays unmapped otherwise. The watcher hands fridge reports and
  pushes to the fridge reader instead of `read_report`'s run states.
- Module `lg_fridge` (title "Fridge (LG ThinQ)", group FRIDGE, `also_in` HOME, kind
  connector, requires `thinq`), `themi_home/fridge_device.py`; migration with
  `fridge_readings` (latest value and when it changed, per field). `ThinqModule`'s title
  becomes "LG ThinQ", summary "The LG washer, dryer and fridge."
Tests: the fixtures read into every field; a partial push; mapping with and without the
module; the washer, dryer and WashTower tests pass unchanged; the Modules page lists Fridge
(LG ThinQ) under Fridge and as a guest in Home and devices.
Energy: none new. What it says: the door, settings and filter life, nothing about anyone's
energy. Whose: the household's. No `services.energy` push, no switch, no kinds-table row, no
outbox kind.

Notes:
- **What the real fridge showed** (read on the Pi with Michael's approval on 2026-12-07; the
  fixtures are in `tests/fixtures/thinq_fridge/`, and the plan has a "What FX1 read"
  section):
  - The device is `DEVICE_REFRIGERATOR`, model `2REF11EIDA__4`, alias "Refrigerator".
  - Door: `MAIN` only, `OPEN` or `CLOSE`.
  - Temperatures: set temperatures only, for FRIDGE, FREEZER and CONVERTIBLE, shown in °F.
    The state report gave the freezer in °F only. There is **no current temperature**, so
    FX6's too-warm part is skipped.
  - Writable ranges: fridge 33–43°F (1–7°C); freezer −7–5°F (−23 to −15°C); flex drawer
    30–41°F with all but 30, 33, 37 and 41 excepted (−1, 1, 3 or 5°C).
  - Filters: `waterFilter1RemainPercent` (31%) and `freshAirFilterRemainPercent` (0%), read
    only. There's no `waterFilterState`, `usedTime` or fresh-air mode word.
  - Modes: only `expressMode` (express freeze) is writable. There's no rapid freeze, express
    fridge or eco; power save and sabbath are read-only.
  - Push codes: `DOOR_IS_OPEN`, `FROZEN_IS_COMPLETE`, `TIME_TO_CHANGE_WATER_FILTER`,
    `TIME_TO_CHANGE_FILTER`, `WATER_FILTER_RESET_COMPLETE`, `FILTER_RESET_COMPLETE`.
- `connectors/thinq/fridge.py`: `fields(report)` flattens a report (`door`,
  `set.FREEZER.F`, `unit.FRIDGE`, `water_filter_percent`, modes); `push_fields` also turns
  the push codes into fields (`DOOR_IS_OPEN` → door OPEN, `TIME_TO_CHANGE_*` → filter state
  REPLACE, `*_RESET_COMPLETE` → OK, `FROZEN_IS_COMPLETE` → express off); `FridgeReading`
  reads them back. `ThinqClient.profile` and `ThinqAccount.profile`.
- The watcher learned `watch_kind(lg_kind, appliance, reader)`. A reader's devices skip the
  run states; poll hands it `report(device, report, "poll")` and listen hands it
  `push(device, message)`. Linking maps `DEVICE_REFRIGERATOR` to `fridge` only when
  `lg_fridge` registered it. A fridge linked earlier ("Not used") is mapped on the first
  poll: one `GET /devices` per process (`map_kinds`).
- `fridge_device.py`: `FridgeDevice` (`keys.fridge_device`): `values`, `reading`,
  `changed_at`, `heard`, `read_now`, `profile()` (read once, kept in `fridge_profiles`),
  and `listeners` getting a `Change` (fields named, changed fields with their old values,
  push or poll). Tables: `fridge_readings`, `fridge_profiles`, `fridge_heard`.
- `LgFridgeModule` is in `family_modules` whenever ThinQ is, and in the family template.
  ThinQ is now "LG ThinQ", "The LG washer, dryer and fridge." The Accounts page's ThinQ
  appliance select offers Fridge when the module is on.
- Tests changed: `test_modules`' key count is 81; `test_module_lists` knows `lg_fridge`
  (no jobs, needs thinq).

### FX2 · Fridge device: asking about the fridge
Status: [x] 2026-12-07
Depends on: FX1
Read first: the plan's "Asking, and express freeze"; `themi_home/appliances.py`;
`home_groups.DEVICES`; FR1's `fridge` tool group.
- `appliance_status` takes `fridge`: door (with how long ago), set temperatures ("set to",
  and said as set, not actual, unless FX1 found a current temperature), filter life. Live
  read, kept as a poll would; last seen with its time when LG can't be reached. The
  `CONVERTIBLE` location is called by the Leftovers place whose words include "flex
  drawer" when there is one (FR1's places), so "what's the flex drawer set to?" works.
- `DEVICES` gains fridge, freezer and filter words and examples ("Is the fridge door
  shut?", "What's the freezer set to?"). "What's in the freezer?" stays Leftovers' (food).
Tests: each answer live and as last seen; never seen; routing evals both ways against the
Leftovers near-twins.
Energy: none new (as FX1).

Notes:
- `appliance_status` takes `fridge`, through `FridgeDevice.read_now` (kept as a poll would).
  For example: "Refrigerator (fridge), read just now: the door is shut (since 9:05 am today);
  set to: the fridge 37°F, the freezer -2°F, the flex drawer 37°F (what each part is set to;
  the fridge doesn't report its actual temperature, so never say it is that cold); the water
  filter has about 31% left; the fresh-air filter has about 0% left". The fridge has no
  current temperature (FX1), so it's always "set to".
- The units are the fridge's own (it shows °F). A part reported only in the other unit is
  said in that one.
- A filter-change push code adds "(the fridge says it's time to change it)". Express freeze
  is said when it's on.
- As last seen: "couldn't be read just now. As of 9 am today: …", using `fridge_heard`'s time.
  Never seen: "…and Themi hasn't seen it yet."
- CONVERTIBLE is named for the Leftovers place whose words include "flex drawer" ("the flex
  drawer"), else "the convertible drawer".
- `DEVICES` gained fridge-door, set-to, express-freeze, filter and "how cold" words, and four
  fridge examples. The group allows 20, so four near-duplicate laundry examples went ("How
  long is left on the laundry?", "Is the dishwasher finished?", "What's the dryer at?", "Is
  the load of towels still going?"). Routing cases `fridge-device-*` cover four appliance
  questions and one food one ("anything in the freezer we should use?" goes to
  `show_fridge`).
- Golden: `appliance_status`' spec, `more_tools` (the devices description), and the
  system prompt's appliance rule.

### FX3 · Fridge device: the door left open
Status: [x] 2026-12-07
Depends on: FX1, and the wall alerts (WA prompts)
Read first: the plan's "Door left open"; `themi_home/wall_alerts.py` (`WallAlert`,
`kitchen_alerts`, `AlertAnswers`, `ranked`); `themi_home/trills.py`.
- `fridge_door_openings` (opened, closed, how seen: push or poll), kept 30 days.
- Open 3 minutes: a wall alert (key `fridge-door-<opening id>`, counting up, one chirp, Got
  it), shown whether the wall is awake or asleep. Open 10 minutes and no Got it: one
  `fridge_door` message to each member with fridge alerts on (a member preference, default
  on). Still open 30 minutes after Got it: that message once more. Closed: the card goes,
  and "The fridge door is shut now." follows only where a message went.
- Times count from the first sighting; from polling the words say "at least". A door push
  code from FX1's profile counts as open at once.
Tests: each step with the clock advanced; Got it; closed before 3 minutes says nothing;
polling's "at least"; the push code; once per opening; the preference. Scenario: the door
left open 12 minutes, then shut.
Energy: one new outbox kind, `fridge_door`. What it says: nothing about energy. Whose: the
household's, sent to members with the preference on. How it enters: not as an input; its
kinds-table row: time-critical, sent at once, never held for a good window, once per
opening. No switch.

Notes:
- `fridge_door.py` (`FridgeDoor`, on `FridgeDevice.door`), with migration 0002
  `fridge_door_openings`: opened, closed, how first seen (push or poll), told_at, again_at,
  got_it_at, and who was told. Closed openings older than 30 days are dropped by the job.
- A `door` field going OPEN opens an opening; anything else closes it. The fridge's
  `DOOR_IS_OPEN` push is the door open at once (FX1's fields).
- The wall: `wall_alerts.fridge_alert`, kind `fridge`, key `fridge-door-<id>`, from 3
  minutes open and until Got it. It counts up from first seen, "Open since 9:00" or "Open
  since at least 9:00" (polled), with a fridge icon and Got it. Its rank is the same as a
  timer that's up, above everything else.
- The wall has no sleep state for alerts (they render over the night layer), so it isn't
  gated on the night, unlike parcels. The chirp is the existing `got-it` trill (one tiny
  chirp), so no new sound file. The wall's Sounds setting applies; "Kitchen only" mutes it.
- Got it (`answer_alert`) also sets `got_it_at`.
- Job `fridge.door`, every minute:
  - 10 minutes open and no Got it: "The fridge door has been open (at least) 10 minutes." to
    each member with `FridgePreferences.fridge_alerts` (default on);
  - 30 minutes after Got it, once: "The fridge door is still open: (at least) 34 minutes
    now.";
  - shut: "The fridge door is shut now.", only to those told.
- All of these are `Priority.URGENT` (sent at once, through quiet hours), kind
  `fridge_door`, row `neither`, with dedupe per opening and step.
- `FridgePreferences` lives in `fridge_device.py` (the module's `preferences`), so FX6 can
  use it too.
- Golden `jobs.json`: `fridge.door`. `test_module_lists` knows the job.

### FX4 · Fridge device: filters into Maintenance
Status: [x] 2026-12-07
Depends on: FX1
Read first: the plan's "Filters"; `themi_home/maintenance.py` (`Maintenance.set`, `find`,
`log`, `due`, `offer`).
- With `maintenance` on: a "Fridge water filter" item made once (an existing one matched by
  `find`), and "Fridge fresh-air filter" when the fridge reports one. While the fridge
  reports, the item is due at 10% or less left, or when the filter state asks for a change,
  instead of its every-N-days timing.
- Remaining life jumping from under 50% to over 90% logs the item done, source `fridge`, no
  member; a person's log the same day isn't doubled.
- The due offer may add a filter to the things-to-buy list, named from the item's notes;
  no part number is guessed.
Tests: made once and matched; due at 10%; the jump logs once; same-day person log; no
fresh-air item without one; the buy offer with and without notes.
Energy: none new. The logged change has no member, so it's nobody's effort; the offer uses
Maintenance's existing kind.

Notes:
- `themi_home/fridge_filters.py` (`FridgeFilters`, on `fridge.filters`), installed by
  `lg_fridge` when `maintenance` is on (`optional = ("maintenance", "buying")` orders it
  after them). Migration `0003_fridge_filters.sql`: `fridge_filter_items` (filter → item).
- Items are made on the fridge's first reading, not at install (install runs before the
  clock is set in tests, and a fridge never read has nothing to say). Water filter always,
  fresh-air only when `fresh_air_filter_percent` is reported (the real fridge: 0%, so it
  comes due at once on the Pi). Every 180 days, first due 180 days on, no owner, no
  member, not put on the calendar (`Maintenance.add_item`). An item the family has is
  matched by `find`; one a person removed isn't made again.
- Due: `Maintenance.reporters` (new hook, `is_due`): at 10% or less or the state REPLACE
  (from the push codes), while the fridge was heard from in the last day; else its
  interval.
- New filter (under 50% → over 90%): `Maintenance.done_by_device` writes a run with no
  member and finishes an open offer. **Deviation:** `maintenance_runs` has no source
  column, so the source is in the run's notes ("Logged by the fridge: the filter reads
  100% (a new one)."); no migration to core for one word.
- "Add one to buy" on the due nudge (`Maintenance.nudge_buttons`, kind `fridge_filter`,
  only with `buying` on) stages `buying.add` under the list-add category, named "Fridge
  water filter (notes)" from the latest notes a *person* left (the fridge's own don't name
  a filter).

### FX5 · Fridge device: controlling the fridge, staged
Status: [x] 2026-12-07
Depends on: FX2
Read first: the plan's "Asking, and controlling the fridge"; `themi/autonomy/stage.py`;
another staged device action (e.g. `feed_pet`, `litter_box_clean`); FX1's Notes (which
properties the profile marks writable, the temperature ranges, the fresh-air filter's
words).
- `ThinqClient.control(device_id, payload)` (`POST /devices/{id}/control`). The module
  docstring stops saying it's read-only and lists what it can send; anything else is
  refused before it leaves Themi.
- Tool `fridge_control`, one `fridge_control` action through the trust tiers, starting at
  Ask first. It covers what the profile marks writable, of:
  - express freeze, rapid freeze, express fridge, on or off
    (`{"refrigeration": {"expressMode" | "rapidFreeze" | "expressFridge": bool}}`);
  - the set temperature of the fridge, freezer or convertible drawer
    (`{"temperatureInUnits": {"locationName": ..., "targetTemperatureF" | "C": n}}`) in the
    household's unit, within the profile's range ("the flex drawer" is `CONVERTIBLE`, as in
    FX2); outside it, refused with the range ("The
    freezer goes from −8 to 5°F.");
  - the fresh-air filter mode (`{"refrigeration": {"freshAirFilter": word}}`), one of the
    profile's words.
- Door, filter life, eco, power save and sabbath stay read-only (no setter in LG's SDK);
  if FX1 found any marked writable, add it here and say so in Notes.
- After a change is sent, the fridge is read again, and the answer says what it reads now.
Tests: staged, nothing sent before yes; each payload; on and off; a temperature in and out
of range, in °F and °C; a filter word not in the profile; a control the profile lacks is
refused in words; the client refuses any other payload. Scenarios: "turn on express freeze,
we just did a big shop"; "set the fridge to 36".
Energy: none new. The approval uses the tiers' existing kind.

Notes:
- `ThinqClient.control` / `ThinqAccount.control`: `POST /devices/{id}/control` with
  `x-conditional-control: true` (as LG's SDK sends it). Only `fridge.allowed_payload`'s
  shapes go (one switch of express freeze, rapid freeze, express fridge as a bool; one
  part's set temperature; the fresh-air mode); anything else raises before any call.
- `fridge.writable(profile)` reads what the profile marks `w`: switches, each part's °F and
  °C range with its `except` values, the fresh-air words. The real fridge: express freeze
  and the three set temperatures only (FRIDGE 33–43°F, FREEZER −7–5°F, the convertible
  drawer 30, 33, 37 or 41°F); nothing read-only turned out writable.
- `themi_home/fridge_controls.py`: tool `fridge_control` (devices group), category
  `fridge_control` (migration `0004`, family, tier 1, max 2: Ask first, a rule can make it
  automatic). Not `requested`, so even asked in so many words it waits for Go ahead.
  Refused in words before staging: a switch or part this fridge lacks, a unit it lacks, a
  temperature outside its range ("The freezer goes from −7 to 5°F."; with skipped values,
  "The flex drawer takes 30, 33, 37 or 41°F."), a fresh-air word not in the profile.
- Unit: the weather module's units when it's on, else the unit the fridge shows for that
  part, else °F. "flex drawer" and the Leftovers place's name are the convertible drawer
  (`part_name` moved into `fridge_device.py`, shared with `appliance_status`).
- After the change the fridge is read again: "Set the fridge to 36°F. The fridge reads 36°F
  now." Offline or refused by LG: the action fails (can be retried).
- The devices group lost two laundry examples ("When will the dryer be done?", "How far
  along is the dishwasher?") for the two FX5 ones (the limit is 20). Golden: tools.json,
  more_tools, handlers.json (also FX4's `fridge_filter` button, missed in FX4's commit).

### FX6 · Fridge device: too warm, and not heard from
Status: [x] 2026-12-07
Depends on: FX3
Read first: the plan's "Too warm" and "Fridge offline"; FX1's Notes (is there a current
temperature?); FX3's Notes.
- Too warm: **skipped** (FX1: the fridge reports no current temperature). As planned, if a
  model ever does: the fridge above 40°F (4°C) or the
  freezer above 0°F (−18°C) for 30 minutes, one message to each member with fridge alerts
  on; still above at 2 hours, one stronger message (perishables that long above 40°F should
  be thrown out, per the USDA and FDA pages the plan cites). Once each per warm spell; one
  line when it's back under. Without a current temperature, this part is skipped and Notes
  say so.
- Not heard from: no report or push from the fridge for 2 hours, one message: "Themi hasn't
  heard from the fridge for 2 hours. It may have lost power or Wi-Fi." Once per outage, one
  line when it's back. LG being unreachable for every device (Themi's side, or LG's) isn't
  the fridge's outage and sends nothing.
- Both ride the `fridge_door` kind.
Tests: 29 and 31 minutes warm; the 2-hour message; a spell that cools at 1 hour; once per
spell; °C reports; skipped without a current temperature; 2 hours of silence; back; LG down
for every device says nothing.
Energy: none new. Both ride `fridge_door` (time-critical, at once); nothing about anyone's
energy, the household's, no switch.

Notes:
- Too warm: **skipped**, as the prompt says: the family's fridge reports only what each
  part is set to, no current temperature (FX1's read of the real fridge). Nothing was built
  for it; a test checks hours of a normal fridge say nothing.
- `themi_home/fridge_offline.py` (`FridgeOffline`), job `fridge.offline` every 5 minutes;
  migration `0005_fridge_outages.sql` (kept 30 days after it's back).
- "LG answers" is the new `ThinqWatcher.reached_at`: set by a poll when LG hands back any
  appliance's report, or says the appliance isn't connected (1222). The message goes when
  the fridge has been quiet 2 hours and LG answered after it went quiet, within the last
  90 minutes (polls are hourly while pushes come in). LG down (a 503, the token refused,
  rate limited) never sets it, so says nothing. Pushes received don't count as LG
  answering; only polls do.
- One message per outage to members with fridge alerts on; the back line ("Themi can hear
  the fridge again.") only to those told. Both `fridge_door`, urgent.
- Follow-up to watch on the Pi: whether LG answers a powered-off fridge's state with
  "not connected" (what this assumes) or with its last state; if the latter, Themi keeps
  hearing it and never says it's quiet.

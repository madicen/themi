# Milestone 5: Devices (Phase 2): finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| 30 | LG ThinQ connector | 5 Devices | [x] |
| 31 | Laundry module and rescue protocol | 5 Devices | [x] |
| 32 | SmartLife / Tuya feeders | 5 Devices | [x] 2026-11-04 |
| 33 | Seasonal and long-term maintenance | 5 Devices | [x] 2026-11-04 |
| CG1a | CatGenie litter box: unofficial client, sign-in by text code, captures | 5 Devices | [x] 2026-11-04 |
| CG1b | CatGenie litter box: errors and supplies become chores | 5 Devices | [x] 2026-11-04 |

### 30 · LG ThinQ connector
Status: [x] 2026-10-31
Depends on: 29
Read first: "Integrations" → LG ThinQ row; "Setup checklists" → Phase 2.

Build:
- `themi.connectors.thinq` using LG's official ThinQ Connect API and personal access token. Use
  the official SDK if it fits; check LG's current docs. Read-only.
- Device discovery, and mapping each device to an appliance type (washer, dryer) on the website.
- Status via push events where supported, with polling as a fallback. Normalise into
  `ApplianceEvent(appliance, state: running | finished | idle, at)`.
- A fake for tests.

Tests:
- Discovery and mapping.
- Event normalisation from recorded payloads (stored in `tests/fixtures/thinq/`).
- Push and polling paths.
- Credentials encrypted.

Commit when done.

Notes (2026-10-31):
- Asked for directly on 2026-10-31, ahead of 29 (still `[~]`), as H1 was.
- `themi.connectors.thinq`, without LG's SDK: it's built on aiohttp and Themi's
  connectors use httpx, so `ThinqClient` is a small client of its own, with the wire details
  (headers, LG's public API key, regional servers by country, error codes) taken from the
  SDK's source (`thinqconnect`, read 2026-10-31). LG publishes no call limit; error 1306
  is waited out for an hour, an educated guess.
- `ThinqAccount`: the family's one token, encrypted in `thinq_account` (migration 0089) with
  its country and a client id made once and kept (LG blocks callers that keep making new
  ones). Linking checks the token by listing the appliances before keeping it.
- Discovery: washers and dryers map themselves; anything else (a WashCombo, the fridge) is
  "Not used" until set on the Family page. A WashTower becomes two devices,
  `<id>:washer` and `<id>:dryer`.
- `ApplianceEvent(device_id, appliance, state, at)`; the device id is there as well
  because a house can have more than one of a kind. States: LG's words in
  `events.py` (a paused cycle counts as running, wrinkle care as finished, a delayed start
  as idle); an unknown word is logged and ignored.
- `ThinqWatcher`: `devices.thinq_push` (every minute) keeps the push connection up and
  drains what it brought; `devices.thinq` (every 5 minutes) reads each appliance while
  pushes aren't connected, and hourly when they are. Only a change becomes an event; the
  first state seen is just the starting point, so linking doesn't announce an old load.
- Pushes: register the client, a fresh key and signing request traded for a certificate,
  `/route` for the broker, then MQTT over mutual TLS (`connectors/thinq/mqtt.py`, paho-mqtt,
  the optional `themi[thinq]` extra). The connection's thread only queues messages, so
  everything else stays on the loop. A connection that fails is tried again after 15
  minutes; polling carries on meanwhile.
- Not tested against LG itself: the payloads in `tests/fixtures/thinq/` follow LG's docs
  and SDK rather than captures, and the paho connection is only reached for real. When the
  family's appliances are linked, a captured payload that differs should become a fixture.
- Setup: README, "The washer and dryer, through LG ThinQ".

### 31 · Laundry module and rescue protocol
Status: [x] 2026-10-31
Depends on: 30, 20
Read first: "Module behaviour" → C (Laundry); "Testing" → Phase 2 row.

Build:
- Cycle tracking from `ApplianceEvent`s.
- Washer finished → an effort-1 physical task matched to the person with more spare capacity →
  a gentle two-option prompt.
- Dryer started → resolved.
- Past the freshness threshold (default 8 hours, set per family) → the prompt becomes "add soap
  and run a rinse", timed to finish as that person's next good window begins (rinse duration is
  configurable).
- A new washer cycle supersedes the old wet load.

Tests:
- Scenario: washer finishes while Erin is low, so her husband gets the prompt.
- Scenario: the load is ignored for 8 hours, and the rescue is suggested with correct timing.
- Dryer resolution.
- Superseding cycles.

Commit when done.

Notes (2026-10-31):
- `themi.core.laundry`, fed by 30's `ApplianceEvent`s. The washer finishing makes a wet load
  (`laundry_loads`, migration 0090) and a one-off "Move the wet load to the dryer" task
  (physical, effort 1). Washer and dryer runs are kept in `appliance_cycles`.
- "The person with more spare capacity" is `Matcher.roomiest`: the most spare room right
  now, with no hand-over cost (the laundry has no usual owner, so `assign`'s default owner
  doesn't fit); ties go to the first member. `TaskBoard.create` takes the `assignment`.
- The nudge is the task's own (`own_nudges`, like the email audit): "The washer finished at
  10 am. Into the dryer now, or later?" with Moved it / Later, as the outbox kind `laundry`,
  so "/pause laundry" holds it. The task stays off the wall's lists (`off_wall`): it comes
  and goes with the washer.
- The dryer starting completes the task, which edits the sent nudge ("Marked done").
  The washer starting again supersedes the load: the task is taken off the list and the
  nudge says "That load's being washed again". Tapping Moved it, or saying it's done,
  closes the load too. None of this changes anything outside Themi, so nothing is staged
  through the trust tiers.
- `laundry.fresh`, every 15 minutes: a load past the family's fresh hours (Family page,
  default 8; the rinse length too, default 30 minutes) becomes "Rinse the washer load".
  The rinse is timed with `next_window` to finish as that person's next good window
  begins. The message names both times ("started around 6 pm, it'd be done about 6:30
  pm") and goes out in the half hour before the start, never after (its deadline). A load
  put off with Later gets the rinse when it comes back.
- Deviation: when that start falls in quiet hours or a busy time, where nothing can reach
  them, the rinse starts as soon as a message can (often as quiet hours end, when the
  window opens) and finishes that much into the window, so the times it names are always
  ones they can act on.
- Follow-ups: laundry as an energy input ("device activity", as the plan lists it) isn't
  done; the cycles are kept for it. A WashCombo is "Not used" until mapped, since its
  "finished" can mean washed or dried.
- Changed after first use (Michael, 2026-10-31; the plan says a rinse, Michael's word wins):
  the first nudge waits half an hour after the wash ends (`MOVE_AFTER`), so a load moved in
  the meantime never gets one; the dryer starting takes back a nudge not yet sent. Its
  deadline is its send time, so the daily message limit doesn't hold it to morning (quiet
  hours, busy times and pauses still do). Later on it asks again in an hour (the button's
  `minutes`, honoured by `TaskBoard.on_button`), not the usual few hours. The rescue is a
  rewash, not a rinse ("Rewash the washer load"; the setting's column keeps its name). A
  washer seen running, then off (a 5-minute read missed the finish) counts as finished.

### 32 · SmartLife / Tuya feeders
Status: [x] 2026-11-04
Depends on: 29, 20
Read first: "Integrations" → SmartLife row; "Module behaviour" → C (feeders).

Build:
- `themi.connectors.tuya`: Tuya cloud API (signed requests via `httpx`). Link the SmartLife
  account per the Tuya docs, and map devices on the website.
- Capture raw data points per feeder model into fixtures so a mapping can be written for the
  family's models.
- Low food or a fault becomes an effort-1 task via matching.
- Feeding events optionally feed the energy hook.

Tests:
- Request signing.
- Data-point mapping from captured fixtures.
- Task creation.
- Credentials encrypted.

Commit when done.

Notes (2026-11-04):
- Asked for directly; 29 was closed the same day (see its notes).
- `themi.connectors.tuya`: Tuya's cloud API over httpx, no SDK. `sign` is pinned to both of
  Tuya's published signature examples. The query is signed unencoded and sent encoded, as
  Tuya's own connector does. A project token is renewed with its refresh token, and a
  token Tuya stops taking (1010-1012) is swapped once per call. Error codes from Tuya's
  global list (checked 2026-11-04): a wrong key (1001/1004/1005) or a lapsed plan or API
  (28841001-6, 28841101-6) is the account's problem until linked again, and the admins hear
  once. 1110/1113/1199 wait 10 minutes (a guess; Tuya doesn't say), and 2001 means offline.
- `TuyaAccount`: one cloud project (`tuya_account`, migration 0103): the Access ID, the
  Access Secret encrypted, and the data centre. Devices come from
  `/v1.0/iot-01/associated-users/devices` (the linked SmartLife accounts), paged. The device
  list's `local_key` is never kept. `devices` already allowed `tuya` and `feeder`, so no
  rebuild was needed.
- Discovery: category `cwwsq` (Tuya's pet feeder) maps itself to `feeder`; anything else is
  "Not used" until set on the Accounts page (W3 moved device rows there, not the Family page).
- Data points (`events.py`): Tuya's standard feeder status set (checked 2026-11-04) has a
  food level (`surplus_grain` %), `feed_report` and a battery, but no fault. So the reading
  goes `MODELS` (per product id, empty until captures exist), then the standard codes, then
  by name: a code with fault/alarm/error in it is decoded by its type from the device's
  specification (a bitmap's labels, an enum, a flag), and a food flag or level enum is the
  food. Labels are sorted into food low or out, stuck (a jam), or another fault in plain
  words. "Low" is 20% or under, my choice. An unknown label is still a fault, and is logged
  once.
- Captures: each device's raw specification and status are kept (`tuya_devices`), listed
  on the Accounts page under "Its data points", and `themi tuya capture --out DIR` writes
  one JSON per device without ids, keys, names or places. The fixtures in
  `tests/fixtures/tuya/` follow Tuya's published standard and a typical fault bitmap. They
  aren't captures: once linked, the real ones belong there, with a `MODELS` line for any
  model the rules misread.
- `TuyaWatcher`, job `devices.feeders` every 10 minutes: the status each run, the
  specification once, the feeding log (`/logs`, type 7, the feed codes) hourly into
  `feeder_feeds`. The first read is the starting point, as in 30. Running low then out is
  a change of words for the same problem (an event), not a new one.
- `themi.core.feeders`, like the vacuum's: one effort-1 physical task per live problem,
  `Matcher.roomiest`, on the wall's lists (a feeder problem lasts, unlike the vacuum's), as
  a chore for either of you when it starts in quiet hours. Its own nudge waits 10 minutes
  (outbox kind `feeder`, "/pause feeders", held in burnout mode). Out of food and stuck
  are due at once, so the daily limit doesn't hold them. Running low, then out, asks again.
  The feeder showing it's sorted closes the task: done if asked, cancelled if not.
- Energy (deviation): feedings carry no person (scheduled, or from the app), so they're
  kept for status but don't feed the energy hook. A person marking a feeder chore done is
  the "device activity" signal instead: -0.5 (a small chore's effort) for them, through
  the done hook, only when their device-activity input is on. The feeder clearing it
  itself counts for nobody.
- `appliance_status` covers `feeder`: the food (and % left), other problems, the last
  feeding ("today", "yesterday" or the day), and open chores with whose they are. The
  devices group's words and examples now cover feeders, kibble and "been fed".
- Not tested against Tuya itself. No routing cases were added (a person should label them,
  as with P7a's).
- Follow-ups: the plan's refill-level disagreements go to 34's alignment prompts. A water
  fountain (`cwysj`) could share this with its own words. The dev control panel (D5) has no
  feeder controls, so `make dev` runs without the Tuya fake (done in D5d).
- Setup: README, "The pet feeders, through SmartLife / Tuya": a Tuya cloud project (Smart
  Home), the SmartLife account linked by QR, the feeders on "DP Instruction" mode if
  offered, then the Access ID and Secret on the Accounts page. Tuya's free IoT Core plan
  needs extending every so often. Restart applies migration 0103. Then please run
  `themi tuya capture` and share the files, so the mapping can be checked against the
  family's real feeders.

### 33 · Seasonal and long-term maintenance
Status: [x] 2026-11-04
Depends on: 26, 19
Read first: "Module behaviour" → C (Maintenance).

Build:
- Migration for `maintenance_items`: name, interval in days, active months, step-by-step guide,
  and a history of past runs with notes.
- Manage items on the website and via chat.
- At most one nudge a day, only in a good window.
- A `get_maintenance_guide` tool. Mark done with notes.
- Due dates go to the calendar (prompt 26).

Tests:
- Due calculation across active months.
- The one-a-day limit.
- Window timing.
- History recorded.

Commit when done.

Notes (2026-11-04):
- Taken ahead of 32, whose dependency 29 was still `[~]` then; 33's (26, 19) are done.
- `themi.core.maintenance`, migration 0102: `maintenance_items` (name, interval in days,
  active months as JSON month numbers, the guide as JSON steps, an optional owner, the
  first due date) and `maintenance_runs` (day, who, notes). `calendar_events.source` now
  allows 'maintenance' (the table is rebuilt; nothing points at it).
- Due: the interval after the last run, else the day it was added (so a new item with no
  last-done date is due at once). Out of season it waits for the next active month's first
  day; one overdue as its season ends waits for the next season.
- The offer (`maintenance.offer`, every 15 minutes): one new item a day for the household
  (my reading of the plan's "at most one of these a day"), soonest due first, only while
  the person it's for is in a good window right now (receptive or better, outside quiet
  hours and busy times; someone tracking nothing always is, as with the outbox), and not
  in burnout mode. For the owner if set, else `Matcher.roomiest`. It becomes an effort-2
  physical task with the guide as its steps (my choice of effort; the plan gives none),
  nudged through `own_nudges` as the outbox kind `maintenance`, so the existing
  "/pause maintenance" holds it. The nudge names the interval and the last run, quotes the
  steps and the last note. Later asks again the next day. While one offer is open no other
  is made, unless it's been open a week. Cancelled, the item waits a week.
- Done: tapping Done, `complete_task` or ticking it on the wall records a run (a done
  hook); `log_maintenance` records one with notes, offered or not, and an earlier day if
  they said; said again the same day, it adds to the notes.
- Chat: `set_maintenance` (add or change; empty values keep what's there),
  `remove_maintenance`, `get_maintenance_guide` (one item's steps and notes, or every item
  with its next due date), `log_maintenance`. A new tool group, "maintenance", with words,
  12 examples and three routing cases (`maint-*`, written by me: a person should check
  the labels, as P7a's were).
- Calendar: an item's next due date is one all-day event (source 'maintenance', event id
  letter `m`), staged once as `calendar_write`; that yes covers moving it each time it's
  done and deleting it with the item, as 26 does for tasks. Its description has the
  steps. Unlike task events, it goes on the calendar when the wall's lists are synced too:
  the calendar is the only place a due date months away shows.
- Website: a Maintenance page (More, then Household) for everyone: add, change, done with
  notes, past runs, remove.
- Follow-ups: no twin set (P6) with `set_task_schedule` yet, since that needs eval
  cases with a real model; the descriptions tell them apart for now. Maintenance isn't an
  energy input.

### CG1a · CatGenie litter box: unofficial client, sign-in by text code, captures
Status: [x] 2026-11-04
Depends on: 32
Read first: "Integrations" → CatGenie row (no official API, risk high); "Module behaviour" →
feeders and litter box; 32's notes (the connector this one copies).

Asked by Michael, 2026-11-04: the litter box's errors as tasks, and warnings such as low
sani-solution or low litter. Found while starting 36's CatGenie question (2026-11-04):
- No official API. The community client [kclif9/catgenieapi](https://github.com/kclif9/catgenieapi)
  (`catgenie` 0.1.6 on PyPI, MIT) is reverse-engineered from the Android app's calls to
  `https://iot.petnovations.com`. Its source was read, not run.
- Sign-in is a phone number and a code sent by text: `ums/v1/users/generateLoginCode/v2`, then
  `ums/v1/users/loginByPhoneNumber/v2`. The phone goes in a `str1` field, AES-CBC with a static
  key from the app and a zero IV. That gives a refresh token (about 10 years) and access
  tokens (30 minutes), renewed at `facade/v1/mobile-user/refreshToken/v2`.
- Requests need a phone's TLS fingerprint (curl_cffi, `impersonate="chrome131_android"`).
  Ordinary Python TLS gets a 200 with an empty body. The app's HMAC signatures aren't checked
  by the server, per the package.
- `GET device/device/v2` per device: `remainingSaniSolution` (%), `lastClean`, `reportedStatus`,
  `operationStatus` (`state`, `progress`, `error`, `stepNum`), `activeErrors` (shape unknown),
  `configuration.activation.count` (lifetime cycles), and `dome`, `fanShutter`, `lowHeater` flags.
- `GET notification/v1/push/user`: the app's alerts, each with a JSON `data` holding a numeric
  `type` and an `errorType`. Nothing says what the codes mean.
- No granule (litter) level anywhere in the API.

Decide first, with the user (Fixed technical choices): curl_cffi as a dependency. Our other
clients are our own over httpx, which can't pass the TLS filter. Record the change there once
agreed, and check curl_cffi installs on the Pi and in `python:3.13-slim`.

Build:
- `themi.connectors.catgenie`: our own small client over curl_cffi's `AsyncSession`, with the
  package as the reference (credited). Not the package itself: it needs Python 3.13+, its
  models forbid unknown fields, and it brings pycryptodome (AES comes from `cryptography`).
  The base URL is settable (`CATGENIE_URL`) so tests point it at a local fake. Read-only:
  devices, a device's status, notifications. No start, stop or settings (the plan's device
  connections only read).
- Linking on the Accounts page: phone number, "Send code", then the code. The refresh token
  is encrypted at rest and redacted from logs; the phone number isn't kept once linked. A
  refresh token that stops working tells the admins once, to link again, as Tuya's does.
- Discovery: each device becomes a `devices` row, provider `catgenie`, appliance `litter_box`
  (both already allowed).
- `CatGenieWatcher`, job `devices.litter_box` every 10 minutes: each device's status, and new
  notifications by id. The raw device JSON and notifications are kept for captures (migration
  0104, like `tuya_devices`). The first read is the starting point, as in 30 and 32.
- Breakage: an empty 200, non-JSON, a 401 after a refresh, or a 5xx counts as a failure, never
  as "no devices" or "no problems". The admins hear once when it stops working, and it picks up
  again by itself.
- `themi catgenie capture --out DIR`: one JSON per device plus the notification history, without
  ids, MAC addresses, names, phone numbers, tokens or account ids.
- `appliance_status` covers `litter_box`: online, cleaning now (with progress), last clean,
  sani-solution left. No chores yet (CG1b).
- `tests/fakes/catgenie.py`, an HTTP fake for sign-in, refresh, devices and notifications.
  Fixtures in `tests/fixtures/catgenie/` follow the package's documented shapes and say they
  aren't captures.

Tests:
- Linking against the fake: the code sent, the code exchanged, the tokens stored encrypted, the
  phone number not kept.
- Refresh before expiry and after a 401; a refused refresh token tells the admins once.
- An empty 200 is a failure, not an empty account.
- Discovery maps to `litter_box`; status reads; capture strips every identifying field.

Commit when done.

Notes (2026-11-04):
- curl_cffi agreed by Michael (asked to implement after it was raised); recorded under Fixed
  technical choices. 0.17.0 has an abi3 aarch64 wheel. `pyproject.toml` needs
  `make install` (or the Docker image rebuilt) on the Pi.
- `themi.connectors.catgenie.client`: our own client. The wire is a small seam (`Wire`):
  `CurlWire` (curl_cffi, `chrome131_android`) for real, `HttpxWire` over a transport for the
  fake. AES comes from `cryptography`; random parts from `secrets`; time from `themi.clock`.
  The app's HMAC headers aren't sent (the package says the server doesn't check them), and
  the `config/v1/url` preflight is skipped (the package makes it but ignores the answer). No
  `CATGENIE_URL` setting: like Tuya, tests use the transport, so it wasn't needed.
- Errors: an empty 2xx or non-JSON is a failure ("its edge may be filtering"), never an empty
  account; a 401 renews once and tries again; a refused refresh token (400/401/403) is
  `SignInLost`: kept as the account's problem, the admins told once (CG1b's job) and no more
  calls until linked again. A renewal that hands back a new refresh token replaces the kept
  one. The access token's `expiration` (ms) is used when given, else 30 minutes.
- Phone numbers: "+<digits>", or 10 digits taken as US. Only passed through a hidden form
  field between the two steps, as Roborock's email is; never stored or logged (a test checks
  every table).
- `CatGenieWatcher`, job `devices.litter_box` every 10 minutes: one device-list call and one
  notifications call. Migration 0104: `catgenie_account`, `catgenie_devices` (raw report),
  `catgenie_notifications` (each once; the first read is marked `first` and never raised),
  and `litter_states` (problems as kind -> words, sani-solution, cycles, a live alert). The
  watcher already emits `LitterBoxEvent`s (error, alert, solution) for CG1b, and hands every
  reading to `reading_listeners` (for the granules' count).
- Alerts (my reading, until captures say better): a notification whose `errorType` is set
  is a problem from its time until the box is seen to clean after it (`lastClean` later,
  not cleaning now). `ALERT_TYPES` (by numeric `type`) is empty until captures show which
  types are errors.
- `CODES` is empty: each error reads "it shows an error (heater fault)", from the code. The
  `activeErrors` entries' shape is unknown, so a dict's `errorType`/`error`/`code`/`type`/
  `name` is taken, else its JSON. Times without a zone are taken as UTC, as the package does.
- `appliance_status` covers `litter_box` (state, sani-solution, errors, last clean). The
  devices group's words and two examples cover litter, CatGenie, sani-solution, cartridge
  and granules. Log redaction now masks JWTs too.
- Accounts page: a "Litter box" row: phone, Send code, the code, Link; the box's state and
  what it reports (its id and MAC left out); Unlink. Admins only.
- Not tested against PetNovations itself.
- Setup: `make install` (curl_cffi), restart (migration 0104), link on the Accounts page.
  Then please run `themi catgenie capture` a few times as the box shows different things
  (cleaning, cartridge low, dome off, any error) and share the files.

### CG1b · CatGenie litter box: errors and supplies become chores
Status: [x] 2026-11-04
Depends on: CG1a, and the family's captures from it
Read first: as CG1a, and CG1a's notes.

Build:
- `themi.connectors.catgenie.events`: a device read plus new notifications become
  `LitterBoxEvent(device, problems, sani_left, cycles, at)`. Problems come from
  `operationStatus.error`, `activeErrors` and the notifications' `type` and `errorType`,
  mapped from the captures in `tests/fixtures/catgenie/`, never guessed (as 32's mapping was).
  An unknown code is still a problem, in plain words, and is logged once.
- Sani-solution: running low at 20% or under (32's line for food), out at 0. A jump up (a new
  cartridge) closes it.
- Granules: there's no sensor, so a "top up the granules" chore comes every N cleaning cycles
  since the last top-up, from the lifetime count. N is a household setting on the Accounts
  page, off until set. Marking it done starts the count again.
- `themi.core.litter_box`, like `themi.core.feeders`: one effort-1 physical task per live
  problem, `Matcher.roomiest`, on the wall's lists, a chore for either of you when it starts in
  quiet hours. Outbox kind `litter_box`, "/pause litter", held in burnout mode. An error that
  stops cleaning is due at once; low solution and granules aren't. The box showing it's sorted
  closes the task: done if asked, cancelled if not. A person marking it done is the
  device-activity energy signal, as in 32.
- The devices group's words and examples cover litter, the litter box, CatGenie, the cartridge,
  sani-solution and granules.
- Dev control panel: litter box controls (online, an error, solution left, cycles), as D5d did
  for the feeders, so `make dev` runs with the fake.

Tests:
- Mapping from the captured fixtures: each captured error in its words; an unknown code a plain
  problem.
- Low then out asks again; a new cartridge closes it; the granule count across a done.
- Task creation, quiet hours, "/pause litter", the burnout hold.
- Scenario: an error becomes a chore and closes when the box clears it; low solution becomes a
  chore.

Commit when done.

Notes (2026-11-04):
- Asked for together with CG1a, before any captures (its dependency): built as 32 was, on
  fixtures in the documented shapes. `CODES` and `ALERT_TYPES` stay empty until the family's
  captures come in, so every error reads "it shows an error (<the code in words>)".
- The mapping (`events.py`, written in CG1a): problems are `error` (the box's
  `operationStatus.error` and `activeErrors`, joined), `alert` (a notification naming an
  error, live until a clean after it), `solution` (low at 20% or under, out at 0; a jump up
  clears it) and `granules`.
- `themi.core.litter_box.LitterBox`, like `themi.core.feeders`: one effort-1 physical task
  per live problem, `Matcher.roomiest`, on the wall's lists, for either of you when it
  starts in quiet hours. Its own nudge waits 10 minutes (outbox kind `litter_box`,
  "/pause litter" or "/pause catgenie", held in burnout mode). An error or an alert, and no
  sani-solution, are due at once (my reading: we can't yet tell which errors stop it
  cleaning, so all do); running low and the granules wait for the usual limits. Running
  low, then out, asks again. The box showing it's sorted closes the task: done if asked,
  cancelled if not. A person marking it done is the device-activity energy signal (-0.5).
  The admins hear once when the sign-in is refused.
- Titles: "Check the CatGenie", "Change the CatGenie's sani-solution cartridge", "Top up the
  CatGenie's granules". The app's name for the box is kept as it is ("the CatGenie"), not
  lowered as the feeders' are.
- Granules (migration 0105, `litter_granules`): per box, every N cleans (off when blank),
  counted from the lifetime cycle count when it was set or last done. Set on the Accounts
  page under the box. Done or taken off the list, the count starts again (a granule problem
  is gone once done, as no sensor will say so). A count that goes backwards (a reset box)
  starts again from there. `appliance_status` says the count when it's on.
- Migration 0105 also has `litter_problems`, as `feeder_problems`.
- The dev control panel has a "Litter box (CatGenie)" section (sani-solution, an error, an
  alert in the app, cleans) and its faults (offline, an empty answer, the sign-in refused,
  working again, which relinks); `make dev` links the fake CatGenie on the first run.
- Follow-ups: the family's captures, then `CODES`/`ALERT_TYPES` with tests (and whether
  `dome`, `fanShutter` and `lowHeater` mean anything a person should hear about). No routing
  cases were added (a person should label them, as with P7a's).
- Setup: restart (migration 0105). Optionally set the granules' number on the Accounts page.

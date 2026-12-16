# Parking and walk-in: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| PW1 | Parking and walk-in: one walk-in for every leave time | Parking and walk-in | [x] 2026-12-01 |
| PW2 | Parking and walk-in: parking minutes per place | Parking and walk-in | [x] 2026-12-01 |
| PW3 | Parking and walk-in: the map's guess | Parking and walk-in | [x] 2026-12-01 |
| PW4 | Parking and walk-in: asking about new places | Parking and walk-in | [x] 2026-12-01 |
| PW5 | Parking and walk-in: on a real trip | Parking and walk-in | [x] 2026-12-06 |

Design source: the [Themi Parking and Walk-in Plan](https://claude.ai/artifact/6qUc14jvMPECFKKoBG21J2).
Read it with the Claude Docs tools, like the other plans. On 2026-12-01 Michael asked for the leave
time to cover more than the drive: parking, the walk from the car, and time to settle in
before an event starts. Michael's answers (2026-12-01): a person's time to settle moves the
leave time itself, not just when the heads-up comes (that's "getting ready takes"); it
follows the event's calendar, the largest of everyone on a family-calendar event; Themi asks
about parking at new places, from the daily job only, also for events added in chat; only
free APIs, so no Google Maps Platform (it needs a card). Answers in the doc (2026-12-01):
the minutes for a place nothing is known about are per person (Erin 5, Michael 0; the
largest on a family-calendar event); saved places with "arrive early" set are checked once,
in case that was for parking.
The prefix is PW.
Rules every PW prompt keeps:

- leave by = arrive − drive − stop − walk-in; walk-in = the place's parking and walk + the
  person's time to settle. One function, `walk_in(owner, entry, place)`, works it out for
  every leave time (heads-up, `drive_to_event`, `heads_up_at`, `stop_before`, day card, wall).
- "Arrive early" still means inside, at the event; the walk-in comes before it. Getting
  ready still comes before leave by. A stop on the way gets no walk-in.
- A walk-in of 0 adds no words anywhere.
- The wall never looks anything up (WA1): it reads `travel_headsups.walk_minutes`.
- Map calls go through the UC3 tally; a place's guess is worked out once and kept.
- Place names, notes and map answers reach the model only inside delimited data blocks.
- The default run makes no network calls; `tests/fakes/travel.py` answers TomTom and
  Overpass.

### PW1 · Parking and walk-in: one walk-in for every leave time
Status: [x] 2026-12-01
Depends on: K4, RS4, WA1
Read first: the plan's "The new leave time", "Per-person time to arrive" and "What the
family sees"; `travel.py` (`_consider`, `heads_up_at`, `drive_to_event`, `_leave_line`,
`stop_before`, `_send`, `on_family_calendar`, `leavings`); `wall_alerts.py`; `day_card.py`.
- `TravelPreferences.arrive_settle_minutes` (0 to 60, default 0), titled "Time to arrive
  and settle in", with a description that sets it apart from "Getting ready takes".
- `walk_in(owner, entry, place)`: a personal-calendar event uses its person's minutes; a
  family-calendar event the largest of everyone who gets its heads-up (on, reachable). The
  place's minutes are 0 until PW2.
- Every leave time above takes it off; `travel_headsups.walk_minutes` (migration) keeps
  it; `Leaving` carries it; the wall's "there about" adds it; the day card's lead covers it.
- Wording from the plan's table: the heads-up "…, plus 11 to park and get in: leave
  around 2:14."; `drive_time` gives the breakdown.
Tests: starts with a failing scenario: one person's 5 minutes on a family-calendar event
move the heads-up for both, and the wall's card matches. Unit: personal versus family, the
largest of two, a stop's leg unchanged, 0 adds no words, `heads_up_at` moves with it.

Notes:
- `WalkIn(place, settle)` and `TravelHeadsUps.walk_in(owner, entry, place)`: DB only, never
  a lookup. A family-calendar event's people (`_going`) are its owner and everyone else
  reachable, with heads-ups on, whose calendar has the event (as `_still_on` matches it).
  `place` is 0 until PW2.
- Taken off in `_consider` (also in its rough "close yet" check), `heads_up_at`,
  `drive_to_event` (and its own leave line), and `stop_before` (the leg to the event only).
  `rough_lead` (= `rough_drive` + walk-in) replaces `rough_drive` for the day card and the
  wall's "Leave around"; the leave card's "gets you there around" adds `walk_minutes`.
- Migration 0198: `travel_headsups.walk_minutes`; `Leaving.walk_minutes`.
- Wording: the heads-up ", plus 5 to settle in" / ", plus 6 to park and get in" / ", plus 11
  to park, get in and settle"; drive_time's result ", 6 to park and walk in, 5 to settle".
- Added beyond the prompt: the settings page's "Time to arrive and settle in" input
  (`settings/calendars.html`; `test_settings_form` lists it), and a `set_time_to_settle`
  chat tool in the calendar group (golden `tools.json` gains it, `make golden`).
- **Setup:** Erin sets her time to settle in (settings page, or tell Themi).
- Tests: `tests/scenarios/test_walk_in.py` (family event for both, personal, the largest of
  two, drive_time's breakdown, `heads_up_at`, `rough_lead`, chat), and the 0-60 check in
  `test_travel_preferences.py`.

### PW2 · Parking and walk-in: parking minutes per place
Status: [x] 2026-12-01
Depends on: PW1, F57b
Read first: the plan's "Per-place parking and walk-in"; `places.py` (`SavedPlace`,
`named_place`); `knowledge_pages.py`, `knowledge.html`; the `geocodes` table.
- `place_walkins` (migration): keyed by the place's position rounded to 4 decimals;
  minutes, source (`said`, `estimate`), note, asked_at, updated_at.
- Per-person setting "Parking and walk-in when unknown" (`TravelPreferences`, 0 to 30,
  default 0; Erin sets 5, Michael 0). A family-calendar event uses the largest among the
  people getting its heads-up, as with time to settle.
- `walk_in` takes the place's minutes: said, else estimate (PW3), else that default.
- The one-time "arrive early" check: a saved place with `arrive_early` set and no `said`
  walk-in is asked about once, to whoever set it (`created_by`, else its member), at most
  one a day, through the outbox: "Smile Dental has *arrive 10 min early*. I now count
  parking separately. Was that for parking?" A yes (`set_place_walk_in(..., from_early=True)`)
  moves the minutes to the walk-in as `said` and clears `arrive_early`; a no or no reply
  leaves both. The saved places page marks these until answered.
- Chat tool `set_place_walk_in(place, minutes, note)`: saves directly, like `set_early`;
  0 is kept. The saved places page shows and edits the minutes and their source.
Tests: two spellings of one place share minutes; said beats the default; 0 is kept; the
family-calendar default is the largest; a yes to the "arrive early" check moves the minutes
without counting them twice; a scenario: "parking at the children's hospital takes 15
minutes" moves its next heads-up.

Notes:
- `themi_google/walk_ins.py`: `WalkIns` over `place_walkins` (migration 0199), keyed by
  `spot(place)`; `said` (None takes it back and lets the map guess again) and `guessed`
  (PW3's, never over `said`). `walk_in` takes said or guessed, else the largest
  `unknown_walk_minutes` of the people going (`TravelPreferences`, 0 to 30, default 0).
- Chat: `set_place_parking(place, minutes, note, early)`; minutes -1 is "not said"; early
  'for_parking' / 'not_parking' answers the "arrive early" check. `remember_place`'s
  arrive_early now says "inside", not parking (its golden spec changed).
- The "arrive early" check: `places.early_check` ('' / 'asked' / 'done'; a place saved or
  edited since is 'done'). Job `travel.ask_parking` (every 30 min, asks 10 am to 1 pm local,
  one question a day per person, `walk_in_asks` keeps them): to its saver (`created_by` or
  its member), or for a family place with neither, the first person free that day. Kind
  `parking_question`, normal priority: quiet hours, busy times and the daily limit apply.
  PW4 adds new places to the same job and budget.
- Pages: settings "Parking and walk-in when unknown"; Places shows each place's minutes
  (said, or "a guess from the map"), a "Parking and walk-in" field (blank takes it back),
  and a notice on places whose "arrive early" is unchecked.
- Golden: `tools.json` (set_place_parking, remember_place) and `jobs.json`
  (travel.ask_parking), by `make golden`; `test_settings_form` lists the new field.
- **Setup:** Erin sets "Parking and walk-in when unknown" to 5; Michael leaves it at 0.
- Tests: `test_walk_in.py`'s PW2 block (two spellings, the default and 0, the family's
  largest default, the check asked once, yes without counting twice, no, the Places page).

### PW3 · Parking and walk-in: the map's guess
Status: [x] 2026-12-01
Depends on: PW2, UC3
Read first: the plan's "Estimating from the map"; `themi/connectors/travel.py`;
`tests/fakes/travel.py`; TomTom's nearby/category search and POI categories docs; the
Overpass API's usage policy.
- Confirm the parking category codes (7313 garage, 7369 open area: from a third-party list)
  against TomTom's POI categories; record them in Notes.
- `TravelClient.parking_near(place, radius_m=800)`: TomTom, else (no key, or none found)
  Overpass `amenity=parking`. Tallied.
- The guess: straight line to the nearest × 1.3 at 75 m a minute, + 2 (open lot) or 4
  (garage), rounded up, at most 20; none found: the person's default, noted "no lot found
  nearby".
  Worked out once per place, when its heads-up is first looked up; never over `said`.
- `drive_time` says "(a guess from the map)" for an estimate.
Tests (unit, with fakes): lot versus garage, nothing found, no key (Overpass), a failure
(the default, nothing kept, tried again next day), said never overwritten; a live test in
`tests/live`, skipped without a key.

Notes:
- Category ids not confirmed: TomTom's pages (supported category codes, nearbySearch,
  poiCategories, read 2026-12-01) name PARKING_GARAGE and OPEN_PARKING_AREA but give no
  numeric ids; 7313 and 7369 come from a third-party list. A result is read by its
  classification code (or id), so a wrong id only finds nothing (then Overpass).
  `tests/live/test_tomtom_live.py::test_pw3_...` checks the ids against poiCategories.
  Run with the family's key on 2026-12-01: both live tests passed, so 7313 (garage) and
  7369 (open parking area) are TomTom's. Near Stanford Hospital it found 10 lots (4
  garages); the guess was 3 min ("Stanford Hospital & Clinics (lot), about 60 m walk"):
  the map can't see the walk inside, which is what asking about new places is for.
- `TravelClient.parking_near` (TomTom nearbySearch, 800 m, tallied; else or when empty
  Overpass `amenity=parking`, not private, multi-storey or underground is a garage) and
  `walk_guess` (straight line × 1.3 at 75 m/min, + 2 lot / 4 garage, rounded up, at most
  20). `TravelHeadsUps.guess_parking` runs once per place, after `_consider`'s "close yet"
  check and in `heads_up_at`, `drive_to_event` and `stop_before`; nothing found keeps "no lot
  found nearby" (the person's default then); a failed search keeps nothing and waits a day
  (in memory, so a restart tries again).
- Not changed: without a TomTom key the rough drive (`estimate`) already rounds up and adds
  5 minutes it calls parking; the walk-in now comes on top. Worth a look if no-key leave
  times feel early.
- Tests: `tests/unit/test_parking_guess.py`; `test_walk_in.py`'s PW3 block (a garage, kept;
  nothing found; no key; a failure, tried a day later; said never guessed over).

### PW4 · Parking and walk-in: asking about new places
Status: [x] 2026-12-01
Depends on: PW2, PW3
Read first: the plan's "Asking about a new place"; the outbox; `travel.heads_up`'s job.
- Job `travel.ask_parking`, daily in the late morning: events in the next 3 days that
  would get a heads-up, at a place with no `said` minutes, not yet asked. One question per
  person per day, soonest first, normal priority (quiet hours, busy times, limits apply).
- Who: the event's person; a family-calendar event's creator when known, else the first
  person who'd get its heads-up.
- Wording from the plan: an offer, with the guess it uses anyway. Marked asked when sent;
  no follow-up. The reply reaches `set_place_walk_in` through the model.
Tests: starts with a failing scenario: a new place is asked about once; the reply "about
10, the garage is across the street" moves the next heads-up 10 minutes earlier. Unit: one
a day, never twice for a place, a said place never asked, quiet hours hold it.

Notes:
- In PW2's `travel.ask_parking` job, before the "arrive early" checks and sharing their
  one-a-day budget: `_ask_new_places` takes events in the next 3 days (`ASK_AHEAD`) that
  would get a heads-up, soonest first, at a place with nothing said and never asked
  (`walk_in_asks` kind 'new', by spot). The map's guess is worked out first, so the question
  says it ("allowing about 6 minutes, going by the map"), else the person's default.
- Who: the event's person; a family-calendar event goes to the first person (member order)
  whose calendar has it and who has no question yet that day. Entries carry no creator, so
  "whoever created it" isn't used.
- Events added in chat are asked about by the job too (Michael, in the doc), never at once.
- Tests: `test_walk_in.py`'s PW4 block (asked, answered, the heads-up moves, never again;
  one a day soonest first; said or too far ahead isn't asked; quiet hours hold it).
- PW1 to PW4 built in one go (2026-12-01): `make lint` green, `make test-all` green once at
  the end (Python suite and the 57 extension tests).

### PW5 · Parking and walk-in: on a real trip
Status: [x] 2026-12-06
Depends on: PW4
Read first: the plan; PW1 to PW4's notes.
- With Michael, deployed on the Pi: set the time to settle, a real event at a new place;
  the question, the heads-up, the card on the frame and the day card agree. Check the usage
  card's TomTom count. Fix what it finds.
Tests: notes from the trip; any fix starts with a failing test.

Notes:
- Done 2026-12-06: Michael's real trips (5 Dec: Pick up ativan, Pick up Allie at the in-laws) turned up F81h and F82c to F82e: a far-off lot guessed for a house, the question held a day, the "1 minute" answer lost.

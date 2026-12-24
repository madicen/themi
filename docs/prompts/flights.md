# Flights: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| FL1 | Flights: the module, AirLabs and following a flight | Flights | [x] |
| FL2 | Flights: the watcher | Flights | [x] |
| FL4 | Flights: the pickup on the wall | Flights | [x] |
| FL5 | Flights: finding flights in email and the calendar | Flights | [x] |
| FL7 | Flights: Trips | Flights | [x] |
| FL8 | Flights: learning the times | Flights | [x] |
| FL9 | Flights: adsb.lol for the last half-hour | Flights | [x] |
| FL6 | Flights: departures and drop-offs | Flights | [x] |
| FL3 | Flights: timing a pickup | Flights | [x] |

### FL1 · Flights: the module, AirLabs and following a flight
Status: [x] 2026-12-22
Depends on: PW5
Read first: the plan's "What Flights is", "Finding flights" and "Flight data"; the canvas's
Main board; `themi_google/travel.py`; `themi_google/parcels.py` (a module with a source).
- The Flights module in the Trips group (not a starter), requiring travel times. Its own
  migrations: `flights` (number, operating number, date, airports, use, who drives, last
  reading) and `travellers` (a member or a guest: name, pronouns, usually checks a bag, needs
  assistance, Global Entry), owned by the household.
- `FlightSource` and the AirLabs source: `flight` for today, `schedules` for a later date;
  readings parsed into fields; the checks in "Checking the data" (an arrival before or just
  after takeoff thrown away, codeshares followed by the operating flight); the call counter
  against 1,000 a month.
- The Flights page on More with the AirLabs key (`setting(...)`) and the followed flights.
- The `follow_flight` tool ("Mom's on UA 1532 Thursday, can you get her?") with its eval case;
  days worked out in code. It sends `flight_watching` with its buttons (checked bag,
  carry-on only, someone else is getting her, not a pickup).
**Energy:** a new kind, `flight_watching`, declared `receptivity`; nothing about energy yet
(the load comes in FL3); no switch.
Tests: AirLabs answers parsed (the probe's shapes); the bad codeshare row thrown away; the
counter stops at the limit; the tool's days; the buttons change the flight; the key redacted.
Scenario: Michael says Mom's on UA 1532 Thursday, and Themi confirms the flight and its
gate time.
Notes:
- Setup: `AIRLABS_API_KEY` is in Michael's local `.env` from the probe (2026-12-22). Flights
  isn't in the family template (as Parcels isn't): turn it on from Modules, with the key.
- Deviation: the key is the module's own setting (`FlightsSettings.airlabs_api_key`, a
  secret `env_field`, encrypted, on the Flights module's Modules page), not a household
  `setting(...)`: household settings can't hold a secret. The Flights page links to it and
  shows the month's calls.
- Deviation: no `schedules` call. A flight days away is read with `flight` (the nearest
  operation of the number) and moved to the day asked, its scheduled clock times only
  (`Reading.moved_by`, "usually due at..."); further than a week off says nothing. One call
  instead of a day's list for an airport.
- Tables: `flights`, `flight_travellers`, `flight_people` (who flies on which), `flight_told`
  (what was said once, and the leave time it was said with: FL2 measures moves from it).
  The last reading is kept as JSON in `flights.reading`.
- "Mom" says she (`RELATION_PRONOUNS`, the word itself, never a name); a name alone is they
  until someone says, and the Flights page sets a guest's pronouns and habits.
- Buttons go with one tap (a message's tokens are one group), so the bag reply offers the
  others again. "Someone else is getting her" asks who and sends the times to them here, not
  in FL3.
- `flight_moved` and `flight_cancelled` are declared now (FL2 sends them): `test_message_kinds`
  lists them among the at-once kinds.

### FL2 · Flights: the watcher
Status: [x] 2026-12-22
Depends on: FL1
Read first: the plan's "Flight data" (When Themi checks) and "When Themi speaks".
- A job on `themi.clock` that checks each followed flight on the plan's schedule (6 hours, 30
  minutes, 10 in the air, until at the gate), keeping the last good reading and when it was
  read; past 800 calls in a month only today's flights every 15 minutes; at 1,000 it stops
  and says so once.
- `flight_moved` when the leave time moves 15 minutes or more (smaller moves fold in), and
  `flight_cancelled` at once for a cancellation or a diversion. Calls on the usage card.
**Energy:** two new kinds, `flight_moved` and `flight_cancelled`, `receptivity`, sent at once,
not held by burnout. No switch.
Tests: the schedule by phase on a frozen clock; a 10-minute slip folded, a 20-minute one sent;
cancelled and diverted; a failed call keeps the last reading; the monthly limits.
Scenario: Mom's flight slips 55 minutes over a morning, and Michael gets one message.
Notes:
- `flights.watch` runs every 2 minutes and asks only the flights that are due
  (`phase_every`). A provisional reading (another day's, moved) is asked every 6 hours, or
  every 30 minutes within the day. A pickup stops at the gate time; a drop-off and our own
  flight stop once airborne. A flight is `done` 3 hours past the gate (or takeoff).
- The move is measured from the time last said (`flight_told` "said"), set when
  `flight_watching` goes and when a button changes the times. FL3 and FL6 give the leave
  time through `FlightWatch.leave_times`; until then it's the gate time, or the departure.
- A move about a flight more than a day off goes as `flight_watching` (held through the night),
  not as the at-once `flight_moved`.
- "Landed" counts with the plane at or below 50 m, or on a second reading that agrees.
- "Tell me the new flight" asks for it in words; the model's `follow_flight` follows it.
  Rebooking from email is FL5's.
- The out-of-calls message goes once a month to each person, from the first flight that
  hits the limit.

### FL4 · Flights: the pickup on the wall
Status: [x] 2026-12-22
Depends on: FL3
Read first: the plan's "The wall"; the canvas's Wall-Pickup board; the Wall Alerts Plan.
- The pickup card in Today: title, flight and route, the driver, a plain status chip, the
  progress bar, the three tiles (at the gate, out, leave); cancelled as dashes with what's
  known. Teal for a pickup.
- "Flights we're following" beside Today, two weeks ahead.
- The out-the-door countdown takes over at the leave time, as for any event.
**Energy:** none. No new stream or kind.
Tests: each status; the "was 3:40" note; a guest's card shows only name, flight and times;
no energy score; light and dark.
Notes:
- Deviation: the pickup card is at the top of the Together column (a module's card,
  `WallPart.card`), not inside the Today card: Today is the calendar's own. "Flights we're
  following" is under it in the same part, for the next two weeks; a flight further off is
  on the Flights page.
- The chip's words: On time, About N min late/early (from 10 minutes, rounded to 5), In the
  air, Landed, At the gate, Diverted, Cancelled, Not checked yet. "was 3:40" when the gate
  time is 5 minutes or more off the schedule's. No position words ("Over Nevada"): that
  needs a place lookup for the plane, left for later.
- The countdown is travel's own leave card from the pickup's heads-up (FL3), with no change
  to the wall. Its title shows only when the driver shares calendar details, as for any event.
- The drop-off (purple) and our flight (orange) tints are in `wall.css` now; their cards
  come with FL6 and FL7.
- On the phone's Together page too (`on_phone`).

### FL5 · Flights: finding flights in email and the calendar
Status: [x] 2026-12-22
Depends on: FL2
Read first: the plan's "Finding flights"; `themi_google/triage.py` (the event fields).
- With Flights on, a flight confirmation fills flight fields (number, date, route,
  passengers, seats, bags bought, assistance), checked in code; a forwarded itinerary is the
  same; the operating flight of a codeshare is followed.
- A rebooking email makes the new flight the one followed, and says so.
- A calendar event with a flight number in its title or notes offers to follow it.
- Each found flight sends `flight_watching` to confirm before it's watched.
**Energy:** none new: what's found enters as FL3's load once confirmed.
Tests: confirmations from a few airlines' fake emails; a forwarded one; a codeshare; a
rebooking; an event's flight number; an email's instructions stay data.
Notes:
- `themi_home/flight_find.py` (`FlightFinder`): triage's `verdict_listeners` (with `email_triage` an optional dependency of Flights), skipping the first sync and noise, and an email without a real airline's number and a flight word. One structured read (`AITask.EMAIL_TRIAGE`, the email in `as_data`); code keeps a flight only with a known airline code (`AIRLINES`), its number written in the email, a date from today to 330 days ahead, three-letter airports.
- Each email is read once and each flight offered once (`flight_seen`, migration 0002). Passengers who are members make it our flight, otherwise a pickup the inbox's owner drives. The offer is `flight_watching` ("Found in your email: UA 1532, ORD to SFO, tomorrow, Thursday 22 Oct, for Linda Smith. Follow it?") with Follow it / It's our flight (or It's a pickup) / No thanks; nothing is asked of AirLabs before the tap.
- A rebooking (`replaces` names a watching or cancelled flight within three days) changes the number, operating flight and day, drops the old reading and the told keys, and says "UA 1532 was rebooked: Linda Smith is now on UA 2210, ..."; it isn't offered as a new flight.
- The calendar: the hourly `flights.calendar` job, events in the next 14 days (not Themi's own) with a flight number in the title or notes; "Pick up/meet/get X" is a pickup of X, "drop off X" a drop-off, else ours.
- Wording here waits on FL6's review with the rest.

### FL7 · Flights: Trips
Status: [x] 2026-12-23
Depends on: FL6, FL4
Read first: the plan's "Timing a departure and a drop-off" (Our flight and Trips) and "The
wall"; the canvas's Wall-Departure board; `themi_home/trips.py`, `trip_wall.py`.
- A trip's flights out and home are followed when both modules are on; the flight out sets
  the trip's `leave_at`, the flight home its `home_at` (landing, the pickup steps, the drive
  home), through the `Trips` service.
- The departure card on the wall from the evening before (the times row and the ticks), and
  the away card with the flight home.
**Energy:** none new: the travel day's load (`TRAVEL_LOAD`) moves to the real times.
Tests: leave_at and home_at follow the flights; each module alone still works; the cards.
Scenario: a trip's flight home lands two hours late, and coming home moves with it.
Notes:
- `themi_home/flight_trips.py` (`FlightTrips`, installed when Trips is on): a trip's flights are its people's own followed flights on its days, worked out each time (no link table): out is our flight on the leaving day, home the last one on the day back or the day before. Following them is still saying them in chat (or FL5's email and calendar): a trip's `getting_there` is only drive/fly, so it holds no flight numbers to follow by itself.
- The flight out sets `leave_at` (FL6's leave time, rounded down to 5 minutes); the flight home sets `home_at` (the gate time, FL3's steps to the curb, the drive home from the arrivals curb, rounded up to 5), and a landing late enough to cross midnight moves `back_on` a day later. On each reading, a button's change, the first message, and every 30 minutes (`flights.trips`). The travel day's load (`TRAVEL_LOAD`) is whole days, so it follows `back_on`.
- The wall (`FlightWall`): from 8 pm the evening before until it's in the air, our flight or a drop-off is a departure card: Up by (our flight), Leave, Bag drop with when it closes, At the gate (boarding), Departs (with "was" after a delay, or the gate); ticks: Checked in, and with Trips "Ready for the trip: 6 of 11" from the readiness list. While away, "Away · Honolulu, home Saturday 24 Oct": the flight home, when it lands, when they're home (`extra_cards`).
- Not done: "bags packed" and "vacation mode set" ticks: Trips' readiness count stands for them (packing is on that list); the sitter's checklist stays on Trips' own wall card.
- The wording here (the card titles and ticks) goes with FL6's review.

### FL8 · Flights: learning the times
Status: [x] 2026-12-23
Depends on: FL3, FL6
Read first: the plan's "Learning".
- Gate to curb per traveller and airport (from Got her), taxi in per airport, security and the
  walk to the gate per airport, terminal and lane; the median of the last five; a said time
  wins ("SFO security is more like 20 minutes").
- The Flights page shows each with where it came from.
**Energy:** none.
Tests: the median; a said time wins; one odd day doesn't swing it.
Notes:
- `themi_home/flight_learn.py` (`FlightLearning`): `flight_observed` (each time seen) and `flight_said` (a said time), migration 0004, household-owned. A learned time is the median of a place's last five, used only once there are three (so a first odd day can't set it alone); a said time wins over it, then the defaults.
- Kept per: the gate to the curb per airport, traveller and a bag or not ("SFO:4:bag"; the bag is an addition to the plan's traveller-and-airport, as it changes the time by 25 minutes); taxi in per airport (`observe("taxi", ...)` is there for FL9); security per airport, terminal and lane ("SFO:2:precheck"), with a said time per airport.
- Got her is timed against the gate time (`learned-curb`, once). "We're at the gate" is the new `flight_time` tool (what=at_gate): security is the time from the departures curb, less bag drop and the walk to the gate; the curb time stands for "when they parked", as nothing else knows it. `flight_time` also keeps a said time ("SFO security is more like 20 minutes"). Its eval case is `flight-time-said`; the flights tool group hears "SFO security", "security line", "at the gate" (not "the security cameras").
- The Flights page has "Times Themi has learned": each with its minutes and source (said by whom, learned from how many, or seen and not used yet).

### FL9 · Flights: adsb.lol for the last half-hour
Status: [x] 2026-12-23
Depends on: FL3
Read first: the plan's "Flight data"; adsb.lol's API docs (not yet read: check the callsign
and hex lookups and the limits first, and stop if they differ from the plan).
- Optional, on the Flights page: in the last 30 minutes, the plane's position every 2 minutes
  by `hex` from AirLabs; landed, taxiing and stopped at the gate; "landed" confirmed on the
  ground; attribution for ODbL.
**Energy:** none.
Tests: the phases from recorded positions; the limit per day; off means AirLabs every 5.
Notes:
- adsb.lol's docs and OpenAPI document (read 23 December 2026) agree with the plan: `GET /v2/hex/{icao_hex}` (and `/v2/callsign/{callsign}`), no key for 500 requests a day per IP (a 24-hour bucket from the Unix epoch; 429 with Retry-After over it), data under the ODbL 1.0, `alt_baro` is "ground" on the surface. New since the plan: optional keys (`x-api-key`, free ones up to 1,000 a day) and a note that keys may be required later; the client sends one when given, but no setting asks for it yet.
- `themi/connectors/flights/adsb.py` (`AdsbClient`, `Position`), counted on the usage card (`adsb.calls`, 500 a day, UTC). Only the plane's address leaves the house.
- `themi_home/flight_close.py` (`CloseWatch`, job `flights.close` every 2 minutes): a pickup's last 30 minutes before the arrival until 40 after, while the plane hasn't stopped: in the air, landed (on the ground over 40 knots), taxiing, stopped (3 knots or less). On the ground it's landed (the landing message goes as before); stopped twice in a row sets the gate time from the first stop (`Pickups.gate_seen`), and the taxi in is learned for the airport (FL8). AirLabs is asked every 15 minutes as a backup while adsb.lol watches; off, out of the day's lookups (it stops 20 short), or without an address: every 5.
- The setting is the household's "Watch the landing closely" (`FlightsHousehold.adsb`, off), on the Flights page for admins, with the day's lookups and the ODbL credit; the wall card says "Position from adsb.lol (ODbL)" and "Taxiing" when it came from there.
- Our own flight and drop-offs don't use it (nothing to time once they're in the air).

### FL6 · Flights: departures and drop-offs
Status: [x] 2026-12-23
Depends on: FL3
Read first: the plan's "Timing a departure and a drop-off" and "When Themi speaks"; the
canvas's Timing and Telegram-Departure boards.
- The timing back from the scheduled departure: boarding, the walk to the gate, security
  (PreCheck), bag drop before the airline's cutoff, parking or the curb, the drive and
  getting ready.
- The delay rule: half a posted delay at most, never past bag drop on the scheduled time.
- `flight_check_in` (check-in open), `flight_plan` (the evening before, with up-by), and
  `flight_changed` (gate change, posted delay).
- A drop-off: the same, ending at the departures curb, for the driver.
**Energy:** three new kinds, `receptivity`; `flight_changed` sent at once. The drop-off's
drive is FL3's load; our own flight's load is the trip's travel day (FL7).
Tests: each step; the delay rule with and without bags; check-in once; the plan's up-by from
getting-ready time; a gate change.
Scenario: HA 11 at 7:25 am: the plan at 8 pm, a posted delay that moves nothing with bags.
Notes:
- Wording approved by Michael on 23 December 2026, with three changes: "Got it: you're on HA 11" ("you and Husband are on" for two) for our own flight, "Doing it now means..." at check-in (it can open after midnight), and "Getting ready starts around 3:05 pm." when leaving after 11 am ("Start getting ready at..." came out as "Up next: start..." through the outbox's demand-free phrasing, so it's said as a statement).
- `flight_times.departure`: boarding 30, the walk to the gate 10, security 10 with PreCheck or 25, bag drop 10 and done before the airline's cutoff (45 domestic, 60 abroad by default; `CUTOFFS` per airline and `AIRPORT_CUTOFFS` for HNL, JFK and STT, checked against the airlines' own pages on 23 Dec 2026: AS 50, B6 60, HA 45 to the mainland, the earliest close where a page gives a range), all from the scheduled departure. Each step is learnable (`Departures.learned`, for FL8: boarding, walk_gate, security, bag_drop).
- The delay rule (`delay_shift`): half a posted delay, rounded down to 5 minutes; with a bag never past bag drop on the scheduled time. A delay only hinted at isn't in AirLabs, so there's nothing to say about it yet.
- `themi_home/flight_depart.py` (`Departures`): our flight is an event on each flier's day at the departures curb (travel adds the place's parking, the drive, getting ready and its heads-up); a drop-off is the driver's, with no walk-in, and its drive is Flights' load (`flight_dropoffs`, the calendar switch). Our flight's drive is still travel's ordinary load until FL7 moves it to the trip's travel day.
- `flight_check_in` (24 hours before, once; Checked in / Remind me tonight at 7 pm, else in an hour), `flight_plan` (8 pm the evening before, to each goer, "up by" when leaving before 11 am, from travel's getting-ready minutes), and `flight_changed` (our flight before it goes: a gate change from one gate to another, a posted departure 10+ minutes from the last said; it says what it means for leaving and takes the place of a `flight_moved`).
- Departures also get Checked bag / Carry-on only buttons. Travellers have PreCheck (migration 0003, the Flights page's form). `Airport.departures` names SFO's, LAX's and SEA's departures curbs.
- `flight_plan` also goes to a drop-off's driver: Michael decided so on 23 December 2026 (the plan doc's table said only "our flight").

### FL3 · Flights: timing a pickup
Status: [x] 2026-12-23
Depends on: FL2
Read first: the plan's "Timing a pickup", "When Themi speaks" and "Energy"; the canvas's
Timing and Telegram-Pickup boards; the travel module's leave times and walk-ins.
- The steps from the gate to the curb (taxi in, off the plane, customs from `dep_country`,
  bags, the walk out), each a default until FL8 learns it.
- The pickup as a leave time through travel: the arrivals curb, the time she's out, a walk-in
  of 0 or the place's parking ("park and meet at baggage"); the travel heads-up and leave
  message with the cell phone lot; already on the way and later, a place to wait.
- `flight_landed` (landed, at the gate, the belt) with Got her; "someone else is getting her"
  asks who and sends the times to them.
- The driver's load through `services.energy`, moving with the flight.
**Energy:** load coming for the driver (the drive both ways and the wait), pushed through
`services.energy` under the existing calendar and the road switch (EM5); `flight_landed` is a
new `receptivity` kind, sent at once.
Tests: each step on and off (bags, abroad, Global Entry, wide-body, assistance); the leave
time through travel; Got her recorded; someone else driving; the load moves with a delay.
Scenario: `tests/scenarios/test_flight_pickup.py`: a pickup at 5:20 pm holds an evening chore
to the morning, and when the flight lands an hour earlier the nudge comes back that evening.
Notes:
- Wording approved by Michael on 23 December 2026, with three changes: "Got it: Mom's on UA
  1532..." (as FL6's "you're on"), "What is it instead?" after Not a pickup, and "What's the
  new flight? Something like 'UA 1532 tomorrow' works." (a question, so the outbox's
  demand-free phrasing leaves it be). The rest as built (`flight_pickup.py`,
  `flight_follow.py`, `flight_watch.py`):
  - Moved: "Mom's flight is running later. It's now due at the gate at 4:35 pm. So leaving
    around 4:35 pm works. Nothing to do before then." Once it's time to leave: "If you're on
    the way already, the cell phone lot is a good place to wait."
  - Travel's heads-up, with Flights' line: "If she isn't out when you get there, the cell
    phone lot is 4 minutes from arrivals."
  - Landed: "She's landed. At gate 72 in about 7 minutes." At the gate: "At the gate. Her
    bags come out on belt 4." [Got her] → "Glad Mom's here. I've stopped following UA 1532."
- Travel got four hooks (`TravelHeadsUps.extra_entries`, `walk_ins_for`, `notes`,
  `loaded_elsewhere`) and reads calendars through `_calendars()`, which adds modules'
  entries for travel alone: nothing else in Themi sees the pickup as an event.
- Deviation: travel has no message at the leave time (its heads-up comes when getting ready
  starts, and the wall counts down), so the cell phone lot rides on the heads-up.
- The driver's load is Flights' own load source ("flights", under the calendar switch):
  leave to out "driving to the airport", then the drive home, moving with each reading;
  after Got her only the drive home from then. Travel skips its heads-up row's load for the
  same event (`loaded_elsewhere`), so it isn't counted twice.
- Deviation, the scenario: `test_flight_pickup.py` checks the load moving an hour earlier
  with the flight, not a chore held to the morning: the drive is `DRIVE_LOAD` (6 points),
  which doesn't reliably cross the receptive window by itself, so asserting a held chore
  would test the baseline, not Flights.
- The leave time in Flights' own messages uses travel's rough drive (distance, from places
  already found: the curb is looked up when the flight is followed), so it can be a few
  minutes off the heads-up's TomTom time (3:50 against 3:40 in the scenario).
- Airports with a cell phone lot are a short table in `flight_times.AIRPORTS` (SFO, OAK, SJC,
  LAX, SEA, HNL); any other is its code and the reading's name, with no lot named.

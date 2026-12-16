# Route stops: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| RS1 | Route stops: getting ready once, before the first leg | Route stops | [x] 2026-11-28 |
| RS2 | Route stops: TomTom along the route | Route stops | [x] 2026-11-28 |
| RS3 | Route stops: stop kinds, choosing a station, keeping it | Route stops | [x] 2026-11-28 |
| RS4 | Route stops: timing through the stop | Route stops | [x] 2026-11-28 |
| RS5 | Route stops: asking in chat | Route stops | [x] 2026-11-28 |
| RS6 | Route stops: the wall card | Route stops | [x] 2026-11-28 |
| RS7 | Route stops: on a real trip | Route stops | [x] 2026-12-06 |

Design source: the [Themi Route Stops Plan](https://claude.ai/artifact/AbESWAW9ATp2dqH37oqw9z).
Read it with the Claude Docs tools, like the other plans. On 2026-11-28 Michael asked whether
Themi could work "the car needs gas" into the drive to an event. Scenarios that day showed a
named station works (F41d's stop before an event), "be there by" works without saying why,
and "we need to get gas on the way" fails ("Ask them what time"). They also showed a stop
event's onward leg taking getting-ready time a second time. Michael's answers to the plan's
open questions (2026-11-28): Themi picks one station unless asked for options; brands and
minutes at the pump follow the event's calendar owner (family or person); Skip gas on the
wall; a family-calendar event's stop applies to everyone it's sent to; a trip with no event
gets one made; the leg from a stop event gets no wall card; coffee and food come after V1.
The prefix is RS.
Rules every RS prompt keeps:

- Never made up: a station, detour or time comes from TomTom or from what the person said;
  otherwise Themi asks.
- Getting ready is counted once, before the first leg from home.
- The wall never looks anything up (WA1); cards come from `travel_headsups` rows.
- TomTom calls go through the UC3 tally. One along-route search per ask; one route per
  heads-up, as today.
- Station names and addresses reach the model only inside delimited data blocks.
- A private event's heads-up and card don't name the station to someone who can't see it.
- The default run makes no network calls; `tests/fakes/travel.py` answers every TomTom call.

### RS1 · Route stops: getting ready once, before the first leg
Status: [x] 2026-11-28
Depends on: K4, F41d, WA1
Read first: the plan's "What it does today" and "Rules it keeps"; `travel.py` (`_consider`,
`_before`, `_planned_start`, `_send`); `tests/scenarios/test_travel.py`'s F41d block.
- A leg whose drive starts at an earlier stop event (`_before`, not home or a said place)
  takes no getting-ready time: its heads-up never comes before that stop starts (at the
  usual time if that's later), says "leave there around", never "start getting ready".
- That leg gets no wall card: the person it's for isn't home (open question 6). Its
  `travel_headsups` row says it's away from home; `leavings()` skips it.
Tests: starts with a failing scenario, the gas-station run from the plan: Get gas 2:12-2:27
before a 3 pm dentist; at 2:12 no dentist card on the wall, and the dentist heads-up says
"leave there around 2:27" with no getting ready. `test_back_to_back...` keeps its 12:36
heads-up (the in-laws stop starts at 12:36). The first leg's card is unchanged.

Notes:
- `Origin.stop_start` (set by `_before`) and `_ready_for`: a leg from the event before gets
  the usual getting-ready lead, cut so it never comes before that event starts. The first
  plan (always at the stop's start) failed `test_across_a_day...`: with hour-long events
  back to back it came 45 minutes early. No "start getting ready now" on such a leg.
- Migration 0194 adds `travel_headsups.away`; `leavings()` skips those rows, so the wall
  shows no card for the leg from a stop. Its heads-up still goes.
- Not changed: chat's `drive_time` still says "start getting ready around" for every leave
  time (Michael, 2026-11-11), also from the event before. RS4 touches that path; revisit
  there if it reads wrong for a stop.
- Tests: `test_rs1_the_leg_from_a_stop_takes_no_getting_ready` (scenario, 30 min getting
  ready), `test_rs1_the_leg_from_a_stop_gets_no_card` (wall). `make test-changed` ran all
  5602 (the migration), green; `make lint` green.

### RS2 · Route stops: TomTom along the route
Status: [x] 2026-11-28
Depends on: UC3
Read first: the plan's "How it works" (Finding stations along the drive);
`themi/connectors/travel.py`; `tests/fakes/travel.py`; TomTom's Routing and Along Route
Search docs.
- `TravelClient.route_points(start, end, arrive_at)` (the route's points, with its time) and
  `along_route(points, category, max_detour, limit=10)` (stations: name, brand, address,
  place, extra seconds, opening hours if given). A route with a waypoint:
  `route(start, end, arrive_at, via=...)`. All tallied; the search is a POST.
- Check against TomTom's docs, and record in Notes: the petrol category id, the route-points
  cap (thin the points if needed), opening hours, how the free tier counts the search.
- The fake answers all three from stations a test places; it counts calls.
Tests (unit): parsing, an empty answer, a failure, the waypoint route's time; a live test in
`tests/live`, skipped without a key.

Notes:
- `TravelClient.route(..., via=, keep_points=)` (a plain route now asks for
  `routeRepresentation=summaryOnly`), `along_route(points, filters=, query=,
  max_detour_seconds=, limit=)` (POST, tallied like every TomTom call), `Station` (name,
  brand, address, place, `extra_seconds`, `hours`, `open_at`), `thin()` to `MAX_POINTS` (400).
- TomTom's docs (read 2026-11-28, docs.tomtom.com): along-route search is
  `POST /search/2/searchAlongRoute/{query}.json`, body `{"route":{"points":[{lat,lon}]}}`,
  `maxDetourTime` up to 3600 s (required), `limit` up to 20, `sortBy=detourTime`,
  `openingHours=nextSevenDays`; results carry `detourTime` (seconds, negative when quicker),
  `poi.name`, `poi.brands`, `poi.openingHours.timeRanges`, `address.freeformAddress`,
  `position`. Calculate Route takes waypoints as `a:via:b`, returns points by default.
- Not settled by the docs, for RS7's live run: the route-points cap (none stated; 400 sent);
  the petrol category id (7311 not confirmed), so gas searches with `fuelSet=Petrol` and an
  empty query, which the docs allow; whether `arriveAt` works with a waypoint; how the free
  tier counts the search. `tests/live/test_tomtom_live.py` (`THEMI_LIVE_TOMTOM_KEY`) checks
  the first three.
- Settled live, 2026-11-28 (San Francisco to Palo Alto, the family's key, 6 requests, all
  200): the route came with 864 points and the search took 400; `fuelSet=Petrol` and
  `categorySet=7311` each found 10 stations, 8 of them with hours; `arriveAt` with a
  waypoint works (37 min through an Arco 2.7 min out of the way, 34 direct); each search is
  one request on the tally.
- Fake: `fake_travel.station(name, street, lat, lon, extra=, brand=, hours=)`; waypoint
  routes sum their `leg()`s; `fake_travel.searched` keeps each search's body.

### RS3 · Route stops: stop kinds, choosing a station, keeping it
Status: [x] 2026-11-28
Depends on: RS2
Read first: the plan's "Stop kinds", "Choosing the station", "Settings"; open questions 1,
2, 4; `TravelPreferences`; `_plan`, `_save_plan`; migration for `travel_plans`.
- The stop-kind table (gas: its words, its category, 10 minutes at the stop).
- `choose_stations(found, prefs, arrive_at)`: drop closed and avoided, sort by extra time,
  a preferred brand within 3 minutes of the best wins, none within 8 minutes is none. Returns
  the best, or the best three when options were asked for.
- Settings: preferred brands, avoided brands, minutes at the pump, for the family (the
  travel module's page) and for each person (My settings). An event uses its calendar
  owner's: a family-calendar event the family's, a personal event that person's.
- A migration adds the stop to `travel_plans` (kind, name, address, lat, lon, minutes). A
  stop on a family-calendar event is kept for everyone its heads-up goes to; on a personal
  event, for that person.
Tests (unit): each choosing rule; whose settings apply; a family event's stop seen by both.

Notes:
- `themi_google/route_stops.py`: `KINDS` (gas: `fuelSet=Petrol`, 10 min), `kind_for`,
  `choose_stations(found, prefs, reach_at, options=)`, `RouteStopSettings` (the family's:
  preferred and avoided brands, minutes at the pump; the travel module's `household`),
  `stop_prefs`, `KeptStop` (`short`: "Shell, Oak St").
- `TravelPreferences` gains the same three per person; blank or 0 is the family's.
  `TravelHeadsUps.stop_prefs(owner, entry)` uses the family's for a family-calendar event
  (`on_family_calendar`: the entry's calendar is one in `calendars` or Themi's own).
- Migration 0195 adds the stop to `travel_plans`; `save_stop` / `kept_stop`. On a family
  event one stop is everyone's (saving clears others' rows; reading finds anyone's).
  Saving drops the event's sent heads-ups (everyone's on a family event), so new ones go,
  as `_save_plan` does: no heads-up key change was needed.
- Tests: `tests/unit/test_route_stops.py`, `tests/scenarios/test_route_stops.py`.

### RS4 · Route stops: timing through the stop
Status: [x] 2026-11-28
Depends on: RS3
Read first: the plan's "Timing through the stop", "The heads-up row and the wall".
- A kept stop makes every drive to the event a waypoint route plus the stop's minutes:
  `_consider`, `heads_up_at`, `drive_to_event`, `stop_before`. Getting ready once, before it.
- The heads-up says the stop ("about 37 min with traffic plus gas at the Shell on Oak St:
  leave around 2:13 pm"); its key includes the stop, so adding or removing one sends a new
  heads-up. A failed route falls back to the estimate plus the stop's minutes, and says so.
- `travel_headsups` gains the stop's short name and minutes; `Leaving` carries them.
Tests: scenario: the heads-up at the moved time; a stop added after a heads-up sends a new
one; a failed waypoint route; the wall makes no lookup.

Notes:
- `_route(..., via=)`: a kept stop's drive goes through it; a failed lookup is two estimates.
  `_consider`, `heads_up_at` and `drive_to_event` add the stop's minutes to the drive; the
  words add `KeptStop.words` after the traffic words ("about 37 min with traffic plus gas
  at the Shell on Oak St"), in the heads-up and in `drive_time`'s own line.
- Not done: `stop_before` (F41d's stop event) ignores a kept stop; both at once seemed
  unlikely. Say if it's wanted.
- The heads-up's dedupe key adds `-via-<stop>`, or `-direct` once a stop was taken off
  (`travel_plans.stop_kind = 'none'`), so each change sends a new heads-up past the outbox.
- Migration 0196: `travel_headsups.stop_name` ("Shell, Oak St") and `stop_minutes`;
  `drive_minutes` stays the drive alone. `Leaving` carries both for RS6.

### RS5 · Route stops: asking in chat
Status: [x] 2026-11-28
Depends on: RS4
Read first: the plan's "What the family sees" (In chat); open questions 1 and 5;
`drive_time` and `add_calendar_event`'s `before`; F41c (Themi says leave lines itself).
- `drive_time` gets `stop`: a kind ("gas"), a place ("the Costco"), or "none". A kind
  searches and chooses (RS3); a place is found on the map and timed as a waypoint; none takes
  it off. "What are my options?" lists the best three and keeps none until one is picked.
- `add_calendar_event` with `before` and a kind word for its place ("gas station") goes to
  the stop, not to a failed lookup.
- A trip with no event ("we're heading to Grandma's, need gas"): Themi offers the trip as an
  event through the usual add-event card, with the stop kept with it.
- Themi says the stop line itself, word for word. Nothing within the limit, or no key: the
  plan's asks (extra minutes, or a station they know); never a made-up station.
Tests: scenarios: "we need to get gas on the way", "use the Costco instead", "skip the gas",
"what are my options?", "we're heading to Grandma's, need gas", nothing found, no key.

Notes:
- `TravelHeadsUps.plan_stop(owner, entry, words, options=)`: "none" (and "skip", "no
  stop") takes it off; a kind ("gas") searches the route's points and `choose_stations`;
  a name ("Costco") is the station of that name along the way (search widened to 20 min),
  else that place on the map (`address_for`, `_place`), said without a detour figure.
  Themi's line goes before `drive_time`'s own leave line, word for word: "Gas at the Shell,
  400 Oak St on the way: adds about 12 min (2 min out of the way, 10 at the pump). Dentist
  at 3 pm: about 37 min with traffic plus gas at the Shell on Oak St. Leave around ..."
- `drive_time` gains `stop` and `options`. Options return the stations inside a
  `<data source="stations along the way">` block and keep none.
- `add_calendar_event` gains `stop` (a trip with no event: kept under the new event's title
  until it has an id, as `keep_arrival`; `kept_stop` looks there too), and refuses a `before`
  stop with no place ("gas station"), sending the model to `drive_time` stop.
- Nothing found, no key, a failed search: ToolFailed naming what to ask; never a station.
- Tests: the RS5 block of `tests/scenarios/test_route_stops.py`. Golden `tools.json`: the
  specs of `drive_time` and `add_calendar_event` change (their new `stop` and `options`
  arguments and words); nothing else.

### RS6 · Route stops: the wall card
Status: [x] 2026-11-28
Depends on: RS4, WA2
Read first: the plan's "What the family sees" (The wall card); WA1 and WA2's notes;
`wall_alerts.py` (`leave_alert`), `wall_alert_answers`.
- The detail line names the stop ("Erin · gas at Shell, Oak St on the way · 37 min drive
  with traffic"); behind adds the stop's minutes ("there around 3:09 with gas"); a private
  event says "a stop on the way", no station.
- Skip gas, on getting ready, almost and behind: an answer that takes the stop off the plan
  and asks travel to time the event again on its next run; never a lookup from the page.
Tests: integration on the wall part, as `test_wall_alerts.py`; `test_wall_look.py` for the
longer detail line.

Notes:
- `leave_alert`: the detail line adds "gas at Shell, Oak St on the way · " (a private
  event: "a stop on the way · "); behind's time adds the minutes at the stop and its line
  says "with gas" ("with the stop" when private). Migration 0196 (not yet released, so
  edited in place) also keeps `stop_kind`; `Leaving.stop_noun`.
- Skip gas (`skip_stop`, "Skip the stop" when private) on getting ready, almost and behind;
  not on Time to go, which keeps only We're off. The tap calls `TravelHeadsUps.skip_stop`:
  the stop comes off for everyone the heads-up went to and `_consider` runs at once, so the
  card and a new heads-up come back for the direct drive (one route lookup, from the tap,
  never from the poll). Nothing goes in `wall_alert_answers`.
- `test_wall_look.py` needed nothing: the detail line wraps and the buttons are a flex row.
  How a three-button card and the longer line look on the frame is for RS7.

### RS7 · Route stops: on a real trip
Status: [x] 2026-12-06
Depends on: RS5, RS6
Read first: the plan; RS1 to RS6's notes.
- With Michael and the real TomTom key: one real "gas on the way" ask, the heads-up, the
  card on the frame, Skip gas. Check the usage card counts the calls. Fix what it finds.
Tests: notes from the trip; any fix starts with a failing test.

Notes:
- Done 2026-12-06: Michael's real trip covered the gas ask, the heads-up, the frame card, Skip gas and the usage card's TomTom count.
- 2026-11-28: the TomTom half is done (RS2's Notes: the live run). RS1 to RS6 were built in
  one go; `make lint` and `make test-all` (5643 passed, 57 extension) once at the end.
- **Waiting:** Michael, with this deployed on the Pi: one real "we need to get gas on the
  way" before an event, the heads-up on Telegram, the card on the frame (three buttons and
  the longer detail line from across the room), Skip gas, and the usage card's TomTom count.

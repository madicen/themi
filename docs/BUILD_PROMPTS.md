# Themi build prompts

The prompts for building Themi that aren't done yet, in order. Say **"implement the next
prompt"** and Claude takes the first one that can be started (`python tools/prompts.py next`).

- Design source of truth: [Themi Build Plan (V1)](https://claude.ai/artifact/PWX3iYKmbKy1UmCQrVF2Z1).
  Most tracks have a design doc of their own: [DESIGN_DOCS.md](DESIGN_DOCS.md). Each prompt
  lists the sections to read first.
- Workflow rules live in [CLAUDE.md](../CLAUDE.md).
- Status: `[ ]` not started · `[~]` in progress · `[x]` done. When a prompt is done,
  add the date and a few lines under **Notes**: deviations from the plan, follow-ups,
  anything the next prompt needs to know.
- A finished prompt goes to its track's file in [prompts/](prompts/), with its line of the
  table below: `python tools/prompts.py file` moves them, in the commit that finishes them.
  `python tools/prompts.py show AR3` shows any prompt, wherever it is. `make lint` checks that
  each is in one place.
- A prompt that turns out too big gets split into `NNa` / `NNb` here before work starts.
- A new track goes at the end, under a `##` heading of its own.

## Progress

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| 36b | CatGenie fallback: schedule estimates and a check-in task | 7 Research | waiting (Michael's call) |
| F101a | Bug: the cat's vaccines aren't the baby's checkup | Feedback | [ ] |
| F101b | Bug: "tomorrow at <event>, remind me to ask about..." is a reminder at that event | Feedback | [ ] |
| F101c | Bug: the station Themi found on the way is said, and remembered when asked | Feedback | [ ] |
| F101d | Bug: "Safeway" is the nearest Safeway, not one 2,905 km away | Feedback | [ ] |
| F101e | Bug: leaving now with a stop, a Maps link when asked, and Themi's own address can be searched | Feedback | [ ] |
| F101f | Bug: "How much longer on the timer?" is answered from the timers | Feedback | [ ] |
| F101g | Bug: a step shows the ingredients it uses, from its own part of the recipe | Feedback | [ ] |
| F101h | Bug: every time in a step has its timer, and a note isn't a step | Feedback | [ ] |
| F101i | Bug: in landscape, the wall moves down under a tucked alert | Feedback | [ ] |
| F101j | Bug: "the Whoosh and the A.I. are our litter boxes" is remembered, not a bug report | Feedback | [ ] |
| F101k | Bug: a report from the cook screen says who sent it, when, and from which version | Feedback | [ ] |
| BD4e | Body double: ready-made pictures when live ones can't be made | Body double | proposed |
| CR10b3 | Core refactor: a distribution per pack | Core refactor | deferred |
| CR13 | Gate: tutoring design | Core refactor | waiting (tutoring spec) |
| CR14 | Tutoring pack for one family | Core refactor | waiting (tutoring spec) |
| CR15a | Multi-family host: instance database and family registry | Core refactor | waiting (tutoring spec) |
| CR15b | Multi-family host: routing messages and the website | Core refactor | waiting (tutoring spec) |
| CR15c | Multi-family host: the tutor's summaries and registering families | Core refactor | waiting (tutoring spec) |
| SL7 | Slack: "Add to Themi" from a message (To-dos sync parked) | Slack | parked |
| OV8 | Oven: preheat ahead of a planned dinner | Oven | [~] |
| PT6b | Package tracking: what Telegram tells them (problems, delivered) | Package tracking | [~] |
| PT7 | Package tracking: the FedEx lookup | Package tracking | deferred |
| MU2 | Spotify: my speaker, and moving the music now | Spotify playback | [ ] |
| MU3 | Spotify: moving the music after this song | Spotify playback | [ ] |
| FD4 | Food deliveries: on the frame | Food deliveries | [ ] |
| FD7 | Food deliveries: a Safeway order on the frame | Food deliveries | [ ] |
| VA10 | Trips: on a real trip | Trips | [ ] |
| SG10 | Safeway learning: a real fill, checkout and delivery | Safeway learning | [ ] |
| KT3 | Tween: the family group | Children: Tween | [~] blocked (Michael: Telegram or not) |
| KT4 | Tween: her web chat and safety signals | Children: Tween | [~] blocked (open questions) |
| KN1 | Teen: the young-adult member | Children: Teen | [~] blocked (Michael: her chat, Telegram or web; KT3, KT4) |
| KN2 | Teen: sharing and the family view | Children: Teen | [ ] waiting (KN1) |
| KN3 | Teen: the shared car | Children: Teen | [ ] waiting (KN1) |
| KN4 | Teen: the drive log | Children: Teen | [ ] waiting (KN1) |
| KN5 | Teen: work shifts and her own email | Children: Teen | [ ] waiting (KN1) |
| KN6 | Teen: her energy read | Children: Teen | [ ] waiting (KN1) |
| KN7 | Teen: turning 18 | Children: Teen | [ ] waiting (KN1) |
| KN8 | Teen: moving out | Children: Teen | [ ] waiting (KN1) |

## Tracks

Each track's finished prompts. `tools/prompts.py` writes this list.

| Track | Ids |
| --- | --- |
| [Account migration](prompts/account-migration.md) | MG |
| [Architecture upkeep](prompts/architecture-upkeep.md) | AR |
| [Body double mode](prompts/body-double-mode.md) | BD |
| [Children](prompts/children.md) | KM, KB, KG, KL, KS, KT |
| [Conversation mode rework](prompts/conversation-mode-rework.md) | CV |
| [Conversation mode](prompts/conversation-mode.md) | CM |
| [Cooking companion](prompts/cooking-companion.md) | CK |
| [Cooking feedback](prompts/cooking-feedback.md) | CF |
| [Core refactor](prompts/core-refactor.md) | CR |
| [Day card](prompts/day-card.md) | DC |
| [Energy model](prompts/energy-model.md) | EM |
| [Expense sheets](prompts/expense-sheets.md) | EX |
| [Food deliveries](prompts/food-deliveries.md) | FD |
| [Fridge device](prompts/fridge-device.md) | FX |
| [Fridge](prompts/fridge.md) | FR |
| [Gram weights](prompts/gram-weights.md) | GW |
| [Milestone 1: Foundation](prompts/milestone-1-foundation.md) | numbers |
| [Milestone 2: Trust and memory](prompts/milestone-2-trust-and-memory.md) | numbers |
| [Milestone 3: Shadow Calendar](prompts/milestone-3-shadow-calendar.md) | numbers |
| [Milestone 4: Gmail and pantry](prompts/milestone-4-gmail-and-pantry.md) | D, F, S, G, L, H, E, M, P, C, X, B, T, Rx, O, R, K |
| [Milestone 5: Devices (Phase 2)](prompts/milestone-5-devices.md) | CG |
| [Milestone 6: Liaison and food (Phase 2)](prompts/milestone-6-liaison-and-food.md) | numbers |
| [Milestone 7: Research](prompts/milestone-7-research.md) | R, GT, GK, T, F, V, D, W, SW |
| [Modules page](prompts/modules-page.md) | MP |
| [Morning message](prompts/morning-message.md) | MM |
| [Oven](prompts/oven.md) | OV |
| [Package tracking](prompts/package-tracking.md) | PT |
| [Parcel lookup](prompts/parcel-lookup.md) | PD |
| [Parking and walk-in](prompts/parking-and-walk-in.md) | PW |
| [Recipes](prompts/recipes.md) | RC |
| [Route stops](prompts/route-stops.md) | RS |
| [Safeway learning](prompts/safeway-learning.md) | SG |
| [Settings page](prompts/settings-page.md) | ST |
| [Setup portal](prompts/setup-portal.md) | SP |
| [Slack](prompts/slack.md) | SL |
| [Spotify playback](prompts/spotify-playback.md) | MU |
| [Trips](prompts/trips.md) | VA |
| [Usage](prompts/usage.md) | UC |
| [Wall alerts](prompts/wall-alerts.md) | WA |
| [Wall](prompts/wall.md) | WL |
| [Weather](prompts/weather.md) | WX, MM |
| [Website chat](prompts/website-chat.md) | WC |

## Fixed technical choices

Decided up front so prompts don't re-litigate them. Change one only with the user's agreement,
and record the change here.

- Python 3.12+ (Docker image `python:3.13-slim`), package `themi` under `src/themi`.
- FastAPI + uvicorn for HTTP; Jinja2 templates + HTMX (vendored, no CDN) for the website.
- `python-telegram-bot` (v21+, async) in long-polling mode.
- AI SDKs: `anthropic` (Claude), `google-genai` (Gemini), `openai` (Ollama, LM Studio and any
  other OpenAI-compatible server via `base_url`).
- Own REST clients over `httpx` for Google (OAuth, Gmail, Calendar) and Tuya, so they are easy
  to point at local HTTP fakes.
- Passkeys (SP7b, 2026-11-08) use Duo Labs' `webauthn` (py_webauthn), pinned to 2.x
  (`>=2.7,<3`): the WebAuthn checks (attestation, signatures, counters) are its, not
  Themi's. It brings `cbor2` and `pyOpenSSL`; the tests' fake authenticator uses `cbor2` too.
- CatGenie's client runs over `curl_cffi` instead, agreed with the user on 2026-11-04 (CG1a):
  PetNovations' cloud quietly drops requests whose TLS doesn't look like a phone's, which
  httpx's does. It has wheels for the Pi (aarch64) and `python:3.13-slim`. Tests and
  `make dev` still go through an httpx transport, behind the client's small wire seam.
- SQLite (stdlib `sqlite3`, WAL, FTS5) with a small numbered-migration runner. No ORM.
- Migrations come in tracks (CR6, 2026-11-07). The core's 144 files are the frozen
  baseline (track `core`); a new feature table goes in its module's own track
  (`Module.migrations`, numbered from 0001), applied after the core's in load order.
  Only a new core table goes in `src/themi/storage/schema/`.
- `cryptography` Fernet for secrets at rest; key from `THEMI_SECRET_KEY` or a key file.
- Tests: pytest, pytest-asyncio, Hypothesis, coverage.py. Lint/format: ruff. Types: pyright.
- Version control: jj (colocated with git). Each major change is its own `jj commit`.
- One process runs the bot, scheduler and website on one asyncio loop.
- The default AI backend is Gemini's free tier on `gemini-3.5-flash-lite` for every task.
  Changed from prompt 05's `gemini-3.8-flash` with the user's agreement on 2026-10-25: that
  model allowed 20 free requests a day, and flash-lite scored well in prompt 28's evals. The
  plan named no Gemini model before; its provider table now lists flash-lite.
- The Safeway cart helper is a Chrome extension in the family's own browser (Manifest V3,
  plain JavaScript, no build step and no npm packages), chosen with the user on 2026-10-30
  over a headless browser on the server or a local daemon: it uses the session they already
  signed into, so Themi stores no Safeway password and bot checks see a real browser. It
  tests with Node's built-in `node --test`.

## Milestone 7: Research

### 36b · CatGenie fallback: schedule estimates and a check-in task
Status: waiting (Michael's call, 2026-11-08)
Depends on: 36a, CG1b

36 asked for a fallback for when there's no way to read the box: cleaning-schedule
estimates plus a quick check-in task. CG1a/CG1b now read the box directly, so the fallback
only matters if the unofficial client breaks. Decide first (Michael): build it now, build it
only if CatGenie breaks, or drop it. If built: while the CatGenie module is off or its
sign-in has failed for a day, estimate cleans from the lifetime cycle count's usual pace
and offer a weekly "quick look at the litter box" check-in (solution, granules, any error
light), as a household chore. `docs/research/catgenie.md` has the proposal.

### F101a · Bug (2026-12-16): the cat's vaccines aren't the baby's checkup
Status: [ ]
Depends on: KB6, KG4
Read first: `BabyVisits.is_hers`, `visits`, `morning_block` and `ask` (`themi_home/baby_visits.py`),
`themi_home/milestones_visit.py` (what it asks before a visit).

What the Pi shows (found behind Erin's bug #343):
- The family calendar has "Britney vaccines / eye cyst", Fri 18 Dec, 2 pm. Britney is a cat.
  `VISIT_WORDS` has "vaccin", and with one baby in the family any title with such a word is hers
  unless another baby is named. So it's Allie's next visit.
- On 15 Dec Themi told Erin "Allie's 4-month visit is Dec 18" and asked a milestone question for it.
- Two questions that aren't about Allie are filed under that visit (F101b), and Friday's morning
  message would list them for both parents.

Build:
- Words only a child's visit has ("well-baby", "well-child", "pediatric", "peds") count with no
  name, as now. The ones a pet or an adult has too ("vaccine", "shots", "immunization") count only
  with her name, or when the title names nobody at all ("Vaccines, 2 pm").
- A title names somebody when it has another family member's name or a pet's that Themi knows (a
  feeder's, a fact's), or begins with a capitalised word that isn't a visit word or a common one
  ("Britney vaccines", "Merlin's shots"). When unsure, it isn't hers.
- `child_checkup` next says there's none on the calendar; a question asked then waits for her
  next visit, as now.

Tests: `test_baby.py`: "Britney vaccines / eye cyst" isn't hers; "Allie vaccines", "Vaccines",
"Pediatrician" and "4-month well-baby" are; nothing in the morning message and no milestone
question before the cat's visit. Starts failing.

**Energy:** none: which calendar events are hers. No new data stream or kind.

Data/Setup: update the Pi before Friday 18 Dec if possible. Either way, clear the two questions
first: "clear the questions for Allie's visit" in chat does it.

Notes:

### F101b · Bug (2026-12-16): "tomorrow at <event>, remind me to ask about..." is a reminder at that event
Status: [ ]
Depends on: F101a, KB6
Read first: `child_checkup` (`themi_home/baby_visits.py`), `add_reminder`
(`themi/standard/reminders.py`), `tests/evals/routing_cases.json`.

What the Pi shows (Erin's bug #343, 15 Dec 23:13: "tomorrow is Wednesday", and a thumbs down on
reply 754):
- Erin asked to be reminded, tomorrow at an event on Erin's own calendar at 9:30 am, to ask
  about two things. Themi ran `child_checkup` twice and said "Added to your questions for Friday."
- Wrong day, wrong event and wrong person: the child wasn't mentioned. The tool's "add a question
  ('ask about her rash')" matched "ask about", and it takes any question with no check.
- The answer hid it: the tool had said "Added to Allie's questions for...", and the reply said
  "your questions".

Build:
- "Remind me to ask about X (and Y) at <event>" is `add_reminder` on the event's day at its start,
  one reminder with everything in it. No time is asked for when the event has one. The person's
  own calendar is read for it, and "tomorrow" is tomorrow's event, not the series' next other one.
- `child_checkup` ask refuses, and names `add_reminder`, unless their message (or the one before)
  is about the child: the name, "the baby", her pediatrician, checkup or visit. It also refuses
  when they name a day and her visit isn't on it.
- Its answer is said word for word (`Done`), so whose questions they are can't be lost.
- The reminder goes to the person who asked only. It isn't on the wall, in the partner's morning
  message or in the family's facts.

Tests: scenario in `test_reminders.py`: an event every weekday at 9:30, a child's visit on Friday,
the ask on Tuesday night: one reminder, Wednesday 9:30, both things in it, nothing in
`child_visit_questions`, nothing said to the partner. `test_baby.py`: "ask the pediatrician about
her rash" still files it. Routing evals for both. Use made-up topics, not the ones in the report.

**Energy:** none: an ordinary reminder (`add_reminder`'s kind).

Data/Setup: update the Pi. Mark #343 reviewed once live.

Notes:

### F101c · Bug (2026-12-16): the station Themi found on the way is said, and remembered when asked
Status: [ ]
Depends on: RS5, RS6, F81d
Read first: the Route Stops plan's "What the family sees"; `Proposal.then` and where it's used
(`themi/core/tools.py`), `add_calendar_event` (`themi_google/events.py`), `plan_stop`,
`next_event` and `_drive_time` (`themi_google/travel.py`).

What the Pi shows (Michael's bug #351, 16 Dec: "this conversation was a complete failure"; replies
759 to 765):
- Michael asked for gas on the way to Safeway. At 16:35 Themi found it: `travel_plans` has the
  Valero, 584 North Rengstorff Avenue, kept with the Safeway event. It was never said.
- `plan_stop_for_new` returns the line ("Gas at the Valero... on the way"), and it goes in
  `Proposal.then`. `then` is only said when the event is made at once. Here it was a card, and
  the card, the tool's answer and "Done. On your calendar..." all leave it out.
- "What's the address for the gas station?", four minutes later: the event's start (16:35) had
  passed, so `drive_time` found no event and the model searched the web instead. Six answers
  followed with a Chevron on Leong Dr, a Safeway station on Leong Dr, then "There are no Safeway
  fuel stations in Mountain View."

Build:
- A staged proposal's `then` lines are on its card and in what's said when it's approved, for every
  tool that sets them. The model's result has them too, in a data block where they hold outside
  text, so it can answer about them.
- The card for an event with a stop: "Safeway, Wed 16 Dec, 4:35-5:35 pm (at 570 N Shoreline Blvd),
  with gas at the Valero, 584 North Rengstorff Avenue on the way".
- A question about the stop ("what's the address for the gas station?", "where am I getting gas?",
  "which station?") is answered from the kept stop, for an event today that started up to an
  hour ago too. A new stop can still be asked for then ("the Chevron instead").
- `drive_time`'s refusal for an event that has just started says so, with its kept stop, instead
  of "No upcoming event of theirs matches".

Tests: `test_route_stops.py` (scenario): the Pi's messages on the fakes: the card and the done line
name the station; "What's the address for the gas station?" four minutes after the start gives
that address with no web search. `test_staging.py`: `then` on a card, and said once, not twice,
when it's done at once. Starts failing.

**Energy:** none: words on a card and a lookup. No new kind.

Data/Setup: update the Pi. Mark #351 reviewed once F101c to F101e are live.

Notes:

### F101d · Bug (2026-12-16): "Safeway" is the nearest Safeway, not one 2,905 km away
Status: [ ]
Depends on: F29e, F57b, PW3
Read first: `TravelClient.geocode` and `parking_near` (`themi/connectors/travel.py`), `place`,
`_place` and `_too_far` (`themi_google/travel.py`), `_located` (`themi_google/events.py`), the
Safeway module's chosen store, `tests/fakes/travel.py`.

What the Pi shows (Michael's bug #350, 16 Dec: "why did I have to tell it to search the web?"):
- "I need to leave to go to Safeway... which Safeway should I go to?" got "Which Safeway would you
  like to head to?". "The one that's closest to me" got "Which Safeway address should I use?".
  Only "Look it up on the internet" worked.
- `geocode` looks the word up with no idea where home is, and takes the first hit: `geocodes` has
  "safeway" in southern Illinois. `_too_far` then tells the model to check the address with them.
- 570 N Shoreline Blvd is 5 minutes away.

Build:
- A place with no street number or town is searched near home: TomTom's search with home's position
  and a radius (`FAR_KM`), nearest first. With no key, Nominatim bounded to the same area. An
  address with a number or a town is looked up as now.
- The order stays: their saved places and what they told Themi, then the family's own store where a
  module knows it (Safeway's chosen store), then the map near home.
- One clear nearest is used and said with its street ("the Safeway at 570 N Shoreline Blvd").
  "Which X?" with several near gives the nearest two or three with their drive times, in a data
  block; "the closest" picks the first. Themi never asks them for an address it can look up.
- Nothing near home: it says so, and asks for the town.
- `geocodes` rows for such names are kept apart from addresses, so "safeway" isn't read back from
  Illinois. The old row is dropped when it's farther than `FAR_KM` (a migration).
- The search is tallied (UC3) like the rest of TomTom's.

Tests: `test_route_search.py`: the near-home search with and without a key, and a failure. Scenario
in `test_travel.py`: the Pi's first message names the nearest Safeway in the first reply with no
question; "the closest one" too; a saved place of that name wins; nothing near asks for the town.
Starts failing.

**Energy:** none: a map lookup. No new data stream or kind.

Data/Setup: update the Pi. Mark #350 reviewed once live.

Notes:

### F101e · Bug (2026-12-16): leaving now with a stop, a Maps link when asked, and Themi's own address can be searched
Status: [ ]
Depends on: F101c, F101d
Read first: the Route Stops plan's open question 5; `_drive_time` and `maps_link`
(`themi_google/travel.py`), `_no_map_links` (`themi/core/agent.py`), `_personal` and `search_web`
(`themi/standard/web_search.py`).

What the Pi shows (Michael's bugs #350 and #351, replies 756 to 766):
- "If I leave now, where should I get gas, and which Safeway should I go to?" is a question with no
  event. `drive_time` refuses a stop without one, so nothing was answered.
- "Give me a Google Maps link" got "Here is the [Google Maps link for 889 Leong Dr]": the model
  wrote a link, `_no_map_links` took it out, and the words stayed. There's no tool for one.
- `search_web` refused six searches for "a number or address they didn't say in this message".
  The number was from Themi's own reply a moment before. The guard allows what the web gave this
  turn, not what Themi said in the last few.
- 570 N Shoreline was said to have a gas station, then not to. Neither came from a page that
  said so.

Build:
- `drive_time` with an address and a stop and no event, leaving now: the same along-route search,
  timed through the station from home. It answers with the station, its address, the minutes and an
  Open in Maps button through the stop. Nothing is kept. A trip later ("at 5", "tomorrow") is an
  event with a card, as the plan's question 5 decided.
- After that answer, "okay, leaving now" adds no event. "Put it on my calendar" does.
- A map link they ask for is Themi's own: a button built from the last place or trip it named (a
  kept stop, a drive, an event's place). With none, it asks which place.
- `_no_map_links` never leaves the words around a link it took out. A line that was only
  introducing one goes whole.
- `_personal` lets through a number or address that's in Themi's own replies to this person in the
  last hour, when that reply had it from the web, the map or a place they can see. The family's
  home address, and anything from memory, an email or a calendar, is still refused.
- The web rules: a feature of a place (a gas station, its hours) is said only when the page says so
  for that address. Otherwise Themi says it couldn't confirm it.

Tests: scenario `test_route_stops.py`: the Pi's first message, answered in one reply with the
station, the store and a button, nothing on the calendar; "Give me a Google Maps link" after it.
`test_web_search.py`: an address Themi found last turn may be searched; the home address, one from
an email and one from an event may not. `test_agent_parts.py`: the Pi's line with a dropped link. A
routing eval for each message.

**Energy:** none: answers to a question. No new data stream or kind.

Data/Setup: update the Pi. If Michael would rather have an event even when leaving now, change the
first point. Mark #351 reviewed once live.

Notes:

### F101f · Bug (2026-12-16): "How much longer on the timer?" is answered from the timers
Status: [ ]
Depends on: RC3c, WA6, F73b
Read first: `CookingTimers.on_text`, `left_text`, `LEFT` (`themi_home/cooking_timers.py`),
`appliance_status` (`themi_home/appliances.py`), `wall_timers` (`themi_home/oven.py`),
`cooking_voice.py`, the recipes tool group (`themi_home/home_groups.py`).

What the Pi shows (Michael's bug #352, 16 Dec 16:57: "yes there is"):
- At 16:56 Michael asked "How much longer on the timer?" and Themi said "There is no active timer."
  Timer 49 (33 min, the cake) was running, with 3 minutes left.
- `LEFT` is matched against the whole message and knows only "how long left", "how much time is
  left", "how long to go" and "time left". The question went to the model.
- The model has `start_timer` but nothing that reads timers. It ran `appliance_status`, which lists
  the oven's timer only, and made the rest up.

Build:
- A `show_timers` tool with `start_timer`: each running timer's name, time left and end, and one
  that's just gone off; the cook timers, the chat's, and the oven's own set on the range. With
  none: "No timers are running." Its description: use it for any question about a timer, and
  never say there is or isn't one without it.
- It says the asker's timers first. The wall shows everyone's kitchen timers, so the partner's are
  said too, with whose they are.
- `LEFT` takes the everyday ways: "how much longer (on the timer)", "how long (is) left on the
  timer/cake", "how much time is left on it", "when does the timer go off". One that names
  something no timer matches ("how long left on the wash") goes on to the model, as now.
- `appliance_status`'s answer ends with "For kitchen timers, use show_timers." when one runs.

Tests: `test_cooking_timers.py`: each wording, with one timer, two, none, and the wash. Scenario in
`test_chat_timer.py`: the Pi's question with the cake's timer at 3 minutes. A routing eval.
Starts failing.

**Energy:** none: reading a timer. No new kind.

Data/Setup: update the Pi. Mark #352 reviewed once live.

Notes:

### F101g · Bug (2026-12-16): a step shows the ingredients it uses, from its own part of the recipe
Status: [ ]
Depends on: CK2, CF1, CF3, F83e
Read first: the Cooking Companion Plan on linking steps; `themi_home/cooking_links.py`;
`display_fix` and `_used` (`themi_home/cooking_notes.py`); `tests/unit/test_cooking_links.py`;
`tests/evals/test_cooking_links_evals.py`.

What the Pi shows (Michael's bugs #346, #347, #349 and #354, 16 Dec, all on Chocolate Cake, left
with [Note] while cooking; `rule_links` on the recipe gives the same here):
- Step 1 uses 3 lines and showed 13, step 4 uses none and showed 11: "cake pans" and "cake batter"
  were read as the ingredient group "For the Cake". Step 1 also took the frosting's milk and
  vanilla.
- Step 2 showed the frosting's powdered sugar and second cocoa powder, and left out the sugar, the
  boiling water and the oil. Step 5 left out the butter. Those words are on the `GENERIC` list, so
  the rule won't link them. `gaps` doesn't ask about a step where it found something else.
- The model had been asked, because of step 6, and `cooking_links` has its answer for all six
  steps. It was right for every one. It's used for the gaps only, joined to the rule's lines.

Build:
- Once the model's checked links are cached for the recipe's words, they are each step's lines. The
  rule is used until then and when the call fails. This changes the plan's "by rule first": say so
  in Notes, and suggest the new wording in the plan.
- Every recipe being cooked gets the one call, not only one with a gap: one a recipe until its
  words change, at the start of the session, as now.
- The rule, for when it stands alone:
  - A group's name counts only in a step outside that group, and not when it describes something
    else ("cake pans", "cake batter", "cake tin").
  - An item on two lines is the one in the step's own group. Groups match on a word they share
    ("For the Frosting" and "Katy's Frosting").
  - A generic word in a step ("the sugar", "oil") is the one line of the step's own group that ends
    in it. When two do, the step is a gap.
- Something made in an earlier step ("the batter", "the buttermilk") shows as one line naming it and
  its step ("The batter, from step 2"), not its ingredients. Only when the steps say so.
- Their own fixes still come last (CF3). A fix that changes nothing on the screen isn't kept or
  called fixed. The Pi's fix 8 added the flour to step 4: a migration undoes it.

Tests: `test_cooking_links.py`: the cake's six steps by the rule alone and with the cached answer
(steps 1, 2, 4, 5 as above), each bug's number in a test's name; the existing rule tests stand.
The eval gets the cake, and runs the rule against the model over its recipes: report both scores
in Notes, and keep the rule first if the model's is worse. Starts failing.

**Energy:** none: what a step shows.

Data/Setup: update the Pi. Mark #346, #347, #349 and #354 reviewed once live. Ask Michael about
#354: "Missing ingredients" on step 4 was taken to mean the batter.

Notes:

### F101h · Bug (2026-12-16): every time in a step has its timer, and a note isn't a step
Status: [ ]
Depends on: RC3c, CF7, RC1a
Read first: `durations` and `PER_STEP` (`themi_home/cooking_timers.py`), `timer_fixed`
(`themi_home/cooking_notes.py`), `NOTE` and the step loop in `themi_home/cookbook.py`.

What the Pi shows (Michael's bugs #348 and #353, 16 Dec, on Chocolate Cake):
- Step 4: "bake... about 33 - 37 minutes (start checking at 30 minutes)... Let cool for 15 minutes".
  It offered 33 min and 30 min. A step gets two timers, and "start checking at 30" took the
  second, so the 15 minutes was cut.
- Step 3 is "*Note: Batter will be loose and thin...". He looked for the baking time there. `NOTE`
  doesn't allow the asterisk, so the cookbook's note became a step of its own with nothing to do.

Build:
- A time to start checking ("start checking at 30 minutes", "check after 10 minutes") right after a
  cooking time is part of it, not a timer of its own. When it's earlier than the low end, the
  button says so: "Timer 33 min (33-37, check at 30)".
- Up to three timers a step. Past three, the rest are in the step's drawer.
- A note among the steps ("*Note:", "**Note:", "Note:", "(Note: ...)") goes under the step before it,
  as small text. The steps after it stay steps: a plain `NOTE` line ends them today, so that only
  holds when no step follows.
- A timer they added by a fix isn't shown twice once the step offers it.
- Recipes are read again when the parser changes (the version number by `NOTE`). Fixes and links
  kept by step number move with their step's words, or are dropped, never left on another step.

Tests: `test_cooking_timers.py`: the cake's step 4; "simmer 10 minutes, check after 5"; a step with
three separate times. `test_cookbook_parser.py`: a note between steps, one after the last, and
"Recipe Notes:" as before. A scenario of the cake's five steps, with step 3 the baking and its
timers. Starts failing.

**Energy:** none: a step's buttons and text.

Data/Setup: update the Pi; the cookbook reads itself again. Mark #348 and #353 reviewed once live.

Notes:

### F101i · Bug (2026-12-16): in landscape, the wall moves down under a tucked alert
Status: [ ]
Depends on: WA7, WL11
Read first: `wall.css` (WA7's `alerts-tucked` block, WL11's landscape `.wall-screen`),
`tests/integration/test_wall_alerts_tuck_browser.py`, `test_wall_landscape_browser.py`.

What the Pi shows (Michael's bug #345, 16 Dec, 0.13.3, with a screenshot: "the banner for leaving
soon just awkwardly hovers over the rest of the UI when trying to interact with the wall in
landscape mode"):
- After a tap on the wall the leave card is a strip. It lies over the foot of the clock, the
  weather and the top of Today.
- `body.alerts-tucked .wall-screen` gives the wall 8.75rem at the top for it. The landscape rule
  `html[data-shape="landscape"] .wall-screen` sets `padding` later with the same weight, so it
  wins and the wall never moves. The layer's own landscape `padding-top: 9rem` beats the strip's
  1rem the same way. The phone has its own rule for this (F83c); landscape has none.

Build:
- Tucked in landscape, the strip is at the very top, and the clock, the weather and everything
  under them start below it. The columns and the lists give up the height, and still scroll.
- The strip may be shorter there than in portrait, as the height is scarce. Its words and countdown
  stay readable from across the room.
- The same with two alerts side by side, and with every kind of card. Nothing moves when the cards
  are full size. Portrait and the phone don't change.

Tests (`test_wall_alerts_tuck_browser.py`): at 1920 x 1080 and 1280 x 800, tucked: the strip's box
meets none of the clock, the asks, the weather, Today or the week; a chore, a list item and Talk
to Themi are each what a tap at their centre hits; back to full size, the wall is where it was.
One alert and two. Starts failing.

**Energy:** none: layout only.

Data/Setup: update the Pi. Mark #345 reviewed once live.

Notes:

### F101j · Bug (2026-12-16): "the Whoosh and the A.I. are our litter boxes" is remembered, not a bug report
Status: [ ]
Depends on: F99, CG1b
Read first: `log_feedback` (`themi/standard/feedback.py`), `remember_fact`
(`themi/standard/memory.py`), `_the` and the device's name (`themi_home/litter_box.py`), the CatGenie
connector, `themi/standard/item_emoji.py`.

What the Pi shows (Michael's #355, 16 Dec 17:30, the only message; Themi answered "I've noted that
down."):
- A plain fact about the house was saved with `log_feedback` as a bug. It isn't in memory, so F99's
  emoji and everything else that reads facts still don't know it.
- Themi has both as litter boxes already (devices 6 and 7), under the maker's names: "AI -
  CGU7225298" and "Whoosh - SFU8011679h". The family sees those: the task "Check the Whoosh -
  SFU8011679h", and the trip message's "The AI - CGU7225298: enough sani-solution until Monday."

Build:
- `log_feedback` is for something Themi did or should do. A message that only says what something
  is, or whose it is, is refused there and sent to `remember_fact`.
- What was saved is said as it is ("I'll remember: ..."; "Bug report #N is saved"), so the wrong
  one shows at once.
- A device's name loses a serial number at its end (the one the maker's own data gives), everywhere
  it's said or shown: "the Whoosh", "the AI". Open tasks' titles follow. Two devices that would
  then share a name keep it.
- The emoji picker is told what kind of device a name in a title is, from the devices themselves,
  with no fact needed: "Check the Whoosh" is a litter box's.

Tests: `test_feedback.py`: the Pi's message saves a fact and no report; "the litter box page is
wrong" still makes a report. `test_litter_box.py`: both names, a name with no serial, two alike.
`test_item_emoji.py`: the Whoosh with no fact. A routing eval.

**Energy:** none: a fact, and names.

Data/Setup: update the Pi, then tell Themi the fact once more. Mark #355 reviewed now; it isn't a
fault in anything else.

Notes:

### F101k · Bug (2026-12-16): a report from the cook screen says who sent it, when, and from which version
Status: [ ]
Depends on: CF3, 25
Read first: `_item_lines` (`themi/standard/feedback.py`), `CookingNotes.report`
(`themi_home/cooking_notes.py`).

What the Pi shows (found while reading the reports): #346 to #349, #353 and #354 print as "from
someone," with no time and "Themi ?". `_item_lines` reads the name, time and version from the
snapshot, and the cook screen's snapshot has only `cooking`. The report's own row has the member
and the time.

Build:
- The name and local time come from the row when the snapshot hasn't them, so the six on the Pi
  read right too.
- `CookingNotes.report` adds the version, and says it came from the cook screen rather than "via
  chat". It keeps its own snapshot: no conversation is added.
- `themi feedback` prints what the step showed (its lines and timers) under such a report, and the
  fix Themi made, if any. That took a database query to find.

Tests: `test_feedback_book.py`: a cook-screen report with no member in its snapshot; a new one with
its version, what was shown and its fix; a chat report as before. Starts failing.

**Energy:** none: the maintainer's report.

Data/Setup: none.

Notes:

## Body double mode

From Erin's spec "Body Double Mode Suite & Chameleon UI Engine" (shared 2026-11-06; pasted
in chat, not in the repo), the spec that idea #34 (F14a) waited for. Its idea: Themi keeps
someone company while they work, in one of three modes, picks the mode it thinks suits the
task and learns from how sessions go, shows a small cartoon chameleon whose scene changes
with the mode, makes a picture for each step of a guided task, and plays music.

The three modes:
- **Silent Anchor**: quiet company for deep work. No messages while it runs, a subtle
  elapsed timer, a cozy scene (the chameleon reading or working at a desk or windowsill).
- **Sprint Partner**: work and break blocks (25/5 by default, the person's own lengths
  otherwise). A big timer with the chameleon perched on top: sweeping it during chores,
  dozing, painting, stretching or doodling on a break. Chat on a break fills most of the
  page, with the countdown kept in a corner.
- **Guided Step-Through**: one step at a time, each with its own picture in a large bubble,
  the chameleon on a branch in the corner. Pictures are made in the background when the
  session starts; the person can ask for any one to be redone ("show a top-down view").

Agreed changes to the spec (2026-11-06), because the plan's rules win:
- Telegram can't animate, so the chameleon lives on one new page, the **session page**, on
  the website and opened from chat as a Telegram Mini App (the site is already HTTPS through
  Tailscale Funnel). Everything a session does also works in chat alone; the page adds the
  picture.
- The spec's `ShadowCalendarLog` isn't a new log. The Shadow Calendar already exists
  (`themi.energy`). Each session row keeps the hour of the week, the energy level at the
  start (internal only, never shown) and how it ended; learning reads those rows.
- The learning isn't a stub. A small counting model (BD2) suggests a mode; it never switches
  modes on its own. A suggestion is a choice with buttons, never a demand (PDA).
- "Zero interruptions" is B1's pause machinery: task nudges, check-ins and summaries wait in
  the outbox; replies, approvals and urgent alerts still come.
- Image generation goes through `themi.ai.router` like every model call, with a daily cap.
  Pictures are files under `data/`, served only to their owner.
- Music playback is a side effect, so Spotify actions go through trust tiers. YouTube Music
  is left out: it has no official API. "Intelligent conversational radio" is left out for
  now; BD5c's suggestions cover the predictive part.
- The scene is original art (hand-drawn SVG and CSS), cozy and lofi-flavoured, never a copy
  of Lofi Girl's scene or anyone else's character.
- The spec's "154 BPM focus beats" is read as a typo; the built-in loops are slow (about
  60-90 BPM) lofi and ambient tracks with free licences (CC0 or similar).
- Words, never scores: no energy, no completion rates, no "you usually fail at this".

Open decisions (defaults used until Michael or Erin say otherwise):
- Spotify playback control needs Premium. BD5b checks the account; without Premium, Themi
  sends the playlist as a link instead of playing it.
- The image provider and the daily cap are chosen in BD4a (default: the person's Gemini key,
  12 pictures a day each).

### BD4e · Body double: ready-made pictures when live ones can't be made
Status: proposed (2026-11-17), Michael's call after BD4d is live
Depends on: BD4d
- About 20 generic pictures of the chosen Themi (dishes, laundry, sweeping, wiping,
  tidying, trash, plants, cooking, paperwork, a phone call, ...), drawn once with BD4d's
  reference and picked by hand, shipped with Themi. A step's keywords pick one when the
  daily cap is reached or a picture fails, instead of text alone. If live pictures still
  disappoint after BD4d, these become the main pictures.

## Core refactor

From Michael's request (2026-11-07): turn Themi into a small core plus modules, so the same
code runs a family Themi, a work Themi (just Michael) and a tutoring Themi. Tutoring starts
as one family per instance and later becomes one instance hosting many families that the
tutor registers, each kept fully separate.

Design source of truth for this track: the
[Themi Core Refactor Plan](https://claude.ai/artifact/GPx1CsQiMWCNadYNxxDmCR), read with the
Claude Docs tools like the Build Plan. Where it and a prompt here disagree, the doc wins:
say so and update the prompt. Every prompt reads its "Rules every refactor prompt keeps"
section first.

Decisions (2026-11-07, with Michael):
- **One repo, one image.** A monorepo with workspace packages (split late, in CR10). An
  instance is the standard image plus a mounted `themi.toml` and `.env`. Secrets are never
  baked into an image.
- **Modules run in process**, found through the `themi.modules` entry point group. Each
  declares its name, requirements, settings, member preferences, migrations and setup steps,
  and adds everything else through a `ModuleContext` in `install(ctx)`.
- **Core never imports a module.** Tasks, lists, reminders, memory and rules, journal,
  energy and calendar are standard modules: shared, but still modules.
- **One SQLite file per family** in the multi-family host, plus an instance database. No
  family ID column.
- **The family instance behaves the same at every step.** No `themi.toml` means the family
  template with today's env variables, so the Pi deployment keeps working untouched.

How to run this track (CLAUDE.md, "Run the core refactor track"): take the first CR prompt
that isn't `[x]`, do it, commit, and go straight on to the next. Stop at a gate, a Blocked
note, or the end of the track.

Golden files (made in CR1, under `tests/golden/`) guard what the scenario suite can't see:
- `tools.json`: every tool name with its group, for the family template.
- `jobs.json`: every periodic job name with its interval.
- `routes.json`: every website route with its method.
- `system_prompt.txt`: the family's composed system prompt, with a fixed member and clock.

`make golden` rewrites them. A prompt may change a golden file only where its own text says
what changes, and the commit says so. Otherwise a diff in them is a bug in the prompt.

### CR10b3 · Core refactor: a distribution per pack
Status: deferred (2026-11-07)
- Separate installable distributions (`themi-core`, `themi-google`, `themi-home`), so an
  image can leave a pack out. Worth it once an image without the home pack is wanted.

### CR13 · Gate: tutoring design
Status: waiting for the tutoring spec (2026-11-08)
Depends on: CR12
Gate: stop here. This prompt is a conversation with Michael and the tutor, not code.
- Settle: the roles and what each can see (especially what a parent sees of a student's
  conversations), what a session, homework and progress are, which existing modules the
  tutoring template uses, what's new, and how families are invited.
- Write the decisions into the refactor doc's Tutoring section, then replace CR14 below
  with prompts sized for one session each.

Notes:
- **Blocked:** a gate. The run stopped here on 2026-11-07, as planned. Questions for
  Michael and the tutor:
  1. Roles: who's in a tutoring workspace (the tutor, each parent, each student), and which
     of them is an admin?
  2. Privacy: what can a parent see of a student's conversations with Themi (nothing, a
     summary, everything)? Students are minors, so this decides a lot.
  3. What's a session, homework and progress to you: what does Themi keep, and who sees it?
  4. Which existing modules fit (tasks, reminders, calendar, lists, focus, body double), and
     what's new (a sessions module, homework, progress notes, invoices)?
  5. How are families invited: by the tutor in chat, on the website, with codes?
  6. For the later multi-family host: anything the tutor needs across families beyond
     "what's on today"?
- Ready for it: templates, roles with module limits (CR9; `Role` needs widening to the
  template's role names), per-member preferences, migration tracks for new tables, the
  setup wizard, and rewording for template-specific words.

### CR14 · Tutoring pack for one family
Status: waiting for the tutoring spec (2026-11-08)
Depends on: CR13
Written by CR13.

### CR15a · Multi-family host: instance database and family registry
Status: waiting for the tutoring spec (2026-11-08)
Depends on: CR14
Read first: the refactor doc's Tutoring section; CR9's two-workspaces test.
- An instance database (its own core track) with the tutor as admin and the family
  registry (name, database file, created, status).
- The host builds one app graph per family database with the same loader, and runs each
  family's periodic jobs. One family's job failing doesn't stop another's.
- `THEMI_DB_PATH` keeps meaning a single-family instance; `[host] families_dir` in
  `themi.toml` turns the host on.
Tests: two families' jobs run separately; a failing family; isolation (data written in one
can't be read from the other's app).

### CR15b · Multi-family host: routing messages and the website
Status: waiting for the tutoring spec (2026-11-08)
Depends on: CR15a
- One Telegram bot: an inbound message goes to the family of its sender's Telegram
  account, looked up in the instance database. Parents and students belong to one family.
- The tutor's messages carry a family context: a `/family` switch, or a guess from a
  student's name that the tutor confirms with buttons. Nothing runs against a family until
  it's settled.
- The website: the tutor gets a family switcher; everyone else sees only their own family.
Tests: routing for each role; the tutor's switch and guess; a parent can't reach another
family's pages.

### CR15c · Multi-family host: the tutor's summaries and registering families
Status: waiting for the tutoring spec (2026-11-08)
Depends on: CR15b
- Each family's app exposes a narrow summary interface (sessions today, homework due,
  open questions). The tutor's "what's on today" reads only through it, never raw queries.
- A model call carries one family's data, except the tutor's cross-family summary, which
  carries only summary lines.
- Registering a family (website and chat): creates its database from the tutoring
  template and issues invite codes for its parents and students. Removing one archives its
  file.
Tests: the summary across two families; a model call's input checked for one family's data
only; registering and removing a family; a scenario from registration to a parent's first
message.

## Slack

Design source: the [Themi Slack Module Plan](https://claude.ai/artifact/JrGh1duN5kCKLmZjx4eHjB).
Read it with the Claude Docs tools, like the other plans. Its decisions (2026-11-08):

- The company workspace, as a custom app a workspace admin approves. The plan's "Setting up
  the bot in the company workspace" is what the module guide and DEPLOY.md say.
- Socket Mode. Every event goes through one dispatcher that doesn't care how it arrived, so
  the HTTP Events API can be a second transport later.
- Pairing by Slack email, with the invite code as the fallback.
- Themi answers inside the thread the person wrote in.
- The work template is Slack only for now.
- Themi writes Michael's Slack status and Do Not Disturb from its own state, and never reads
  them back (SL6, with a user token).

Deviation from the plan (2026-11-08): no `slack_sdk`. Its async client needs aiohttp, while
Themi talks HTTP through httpx everywhere and its fakes are httpx-shaped; a thin Web API
client over httpx and a Socket Mode loop over `websockets` (already installed, through
google-genai) do the same with nothing new to install.

### SL7 · Slack: "Add to Themi" from a message (To-dos sync parked)
Status: parked (2026-11-12)
Depends on: SL6
From /idea #1 (2026-11-10): "have themi sync with the slack todo list". Michael means
Slack's To-dos (Later, renamed in October 2026). Slack has no public API for them: the
2023 changelog says items saved for Later are invisible to apps and `stars.*` is frozen,
and the official Slack MCP server has no tool for them. Third-party MCP servers reach them
through the web app's internal `saved.*` methods with a browser session, which Themi won't
use. Full sync waits for an official API.
- When picked up: a way to turn a Slack message into a Themi task from Slack itself. Either
  a message shortcut ("Add to Themi", a `message_action` through SL2's dispatcher) or an
  agreed emoji reaction on any message the bot can see. The task links back to the message
  (`chat.getPermalink`). Decide which with Michael first.

## Oven

Design source: the [Themi Oven Module Plan](https://claude.ai/artifact/LPAkQkcza7v4iFCG25AjiK).
Read it with the Claude Docs tools, like the other plans. Michael approved it on 2026-11-15.

The range is a Café CHS950P (induction, double oven, built-in WiFi on SmartHQ): two ovens,
upper and lower. Themi reaches it through `gehomesdk` (unofficial, the library behind Home
Assistant's `ge_home`), behind an `OvenClient` protocol so GE's official API can replace it.
Rules every OV prompt keeps:

- Heat (preheat, proof, a new temperature) is the `oven_heat` category: always confirmed by
  a person, and no rule can make it automatic. A heat card older than 10 minutes is refused
  and refreshed.
- Off is always allowed, never staged, and works whatever the trust settings.
- A remote start needs Remote Enable pressed at the range. When it's off, Themi says so and
  asks the cook to press it; it never fails silently.
- Every write is read back; no new state within 30 seconds is told plainly.
- No test reaches SmartHQ. The fake range (`tests/fakes/smarthq.py`) runs on `themi.clock`.

### OV8 · Oven: preheat ahead of a planned dinner
Status: [~] blocked 2026-11-15 (no meal plan yet)
Depends on: OV4
Read first: `themi_home/meals.py`.
- A planned dinner whose recipe preheats gets a card at its preheat time ("Preheat at 5:40
  for 6:00 dinner?"), to whoever's cooking. It is OV4's `oven_heat` action, never automatic.
Tests: card time from the recipe; no card without a preheat step; Remote Enable off.

Notes:
- **Blocked:** Themi has no meal plan with recipes and dinner times (meals log what was
  eaten; recipe ideas and [Cook this] start cooking now; GW4's notes say the same). A
  preheat card needs a planned dinner to hang on. Needed: Michael's decision on what a
  meal plan is (where it lives, who sets it, a time per dinner), as its own prompt
  first. Once it exists, the card is OV4's `OvenControl.heat()` from a [Preheat] button
  (`offered_at` the card's time), sent at the dinner's time less the preheat (about 15
  minutes at 25°F a minute).

## Package tracking

Design source: the [Themi Package Tracking Plan](https://claude.ai/artifact/1LNv3ZfV3MMuZvc3GgAuVk).
Read it with the Claude Docs tools, like the other plans. Michael asked on 2026-11-20 how
realistic it is to get tracking numbers from email and look up how a delivery is going, and
answered the plan's open questions the same day: a parcel nudges only the member whose
email found it; "Tell me when it's delivered" is a per-member setting, off by default; chat
answers "where's the Chewy order?" from parcels; the `tracking_number_data` set is vendored
only after PT1 vets it, with hand-written patterns as the fallback.

WL8 keeps a row per shipping email and combines them by shop name. These prompts give each
parcel an identity (its carrier and tracking number), read the carriers' own alert emails,
ask UPS and USPS through their free tracking APIs, and say more on the wall, in Telegram,
in the morning message and in chat. The prefix is PT. Rules every PT prompt keeps:

- Code finds tracking numbers; the model only matches found numbers to parcels. A number
  the model returns that code didn't find is dropped.
- Only a tracking number leaves the house, and only to the carrier that issued it. Themi
  never follows a link from an email. Link addresses aren't stored.
- Every line a person sees names the shop only: never what's in the parcel, never the
  tracking number. The wall is a shared screen, and a parcel can be a present. A test in
  each prompt that adds a line checks this.
- Carrier answers are outside text: code parses them into fields, free text is cut to 80
  characters and shown as plain text, never given to a model as instructions.
- Time from `themi.clock`; messages through the outbox; offers that make something (a
  reminder) through `themi.autonomy.stage`; carrier keys encrypted at rest and redacted.
- The default test run makes no real calls: carrier clients take an `httpx` transport,
  faked in `tests/fakes/carriers.py`.

### PT6b · Package tracking: what Telegram tells them (problems, delivered)
Status: [~] 2026-12-07 (built and green; waiting for Michael to approve the wording)
Depends on: PT6a
Read first: PT6 above; the plan's "A nudge for problems"; `themi/channels/outbox.py`;
`themi.autonomy.stage`.
- The problem nudge: one Telegram message through the outbox to the member whose email
  found the parcel, once per parcel per problem, normal urgency; a signature needed today
  goes at once. Its offer to add a reminder makes a task through `themi.autonomy.stage`.
  "Tell me about problems" (on), per member, on the Parcels module.
- "Tell me when it's delivered", per member, off by default: on, one message when the
  parcel comes, under quiet hours and the daily limit.
- Sentences from `parcel_words.py`, worded with Michael before it's marked done.
Tests: the nudge once per problem, quiet hours, the signature exception, the setting; the
reminder offer staged; the delivered message on and off.
Scenario: a UPS lookup's "delivery attempted" sends Michael one nudge and shows on the
wall, and the next day's "delivered" replaces it.
**Energy:** no new stream or kind. The messages use the existing outbox kind `parcels`
(declared by the Parcels module as a receptivity kind in EM2b), so they count as Themi
reaching out like PD5's; they say nothing about anyone's energy, and add no switch.
Notes:
- Built and green (2026-12-07). Waiting for Michael's OK on the wording before it's [x]. The
  sentences, all in `parcel_words.py` (the problem part is PT6a's approved sentence):
  - Problem: "UPS couldn't deliver the parcel from Chewy. It's now due tomorrow. Want me to
    put a reminder in for the morning?" [Remind me]. A held parcel: "The delivery from Etsy
    has a hitch (Held at Post Office). Want me to ...?"
  - Remind me (the tap is their yes, so it's done, then told): a task at 9 the next
    morning, "Look out for the parcel from Chewy" (attempted) or "Check on the parcel from
    Chewy"; the reply "I'll remind you tomorrow at 9 am about the parcel from Chewy."
  - Signature today (urgent, at once): "The parcel from Chewy needs someone to sign for it
    when it comes today, between 2:15 and 4:15 pm." It has no reminder button (decided
    here: it's for today, so a morning reminder doesn't fit).
  - Delivered (off by default): "The parcel from Chewy came at 1:40 pm. It was left at the
    front door." From email alone: "The parcel from Chewy came today. It may be at the
    door."
- `parcels.tell` (every minute) in the Parcels module: what's been told is kept in
  `parcel_told` (migration 0211), one row per parcel per problem kind ("attempted", or the
  carrier's words), signature day, or delivered. Only news from the last day is told, and
  news seen while a setting is off is marked told, so turning it on brings nothing old.
- The settings are `ParcelsPreferences` (`parcel_problems` on, `parcel_delivered` off),
  on the Parcels module's page and a "My parcels" row on Settings (`settings/parcels.html`):
  the Settings form saves every module's checkboxes, so the row has to be there.
- New action category `parcel_problem_remind` (member, can be automatic, like PD5's).
- The scenario uses Erin (the seed family's linked inbox) for "Michael"; a new fake
  answer `ups_delivered_next_day.json` is UPS's delivered a day later.

### PT7 · Package tracking: the FedEx lookup (deferred)
Status: deferred
Depends on: PT4
Read first: the plan's "Part 3: Carrier lookup" and "Aggregators and what's left out".
- A FedEx Track API client behind `Carrier`, like PT4's. Until then FedEx parcels rely on
  FedEx Delivery Manager emails (PT3).

## Spotify playback

Design source: the [Themi Spotify Playback Controls Plan](https://claude.ai/artifact/NFsesrCEXzDXS18S3dXUPg).
Read it with the Claude Docs tools, like the other plans. Erin asked (2026-12-03) for "stop
after this song is done" and "after this song, transfer to my speaker". Spotify's Web API has
no stop-after-track setting and no song-ended event, so Themi watches the player near the
song's end and acts when the song changes. The prefix is MU.
Rules every MU prompt keeps:

- Every wait uses `themi.clock` (`clock.sleep` in the watcher), so tests advance a frozen clock;
  the far wait is a scheduler job, and the near wait a short-lived task that never holds up the
  scheduler.
- Each ask is staged once through `themi.autonomy.stage` (category `music`, interactive,
  requested); the pause or move at the boundary carries it out and isn't staged again.
- Any later message (speaker missing, Spotify stopped answering) goes through the outbox as a
  reply to the ask. A stop or move that worked says nothing more.
- No polling when no watch is active. The fake Spotify in `tests/fakes` gets a scripted player
  (song, progress, length, device, playing) that moves with the frozen clock; no network.
- Wording (the confirmations, the speaker-missing message) is checked with Michael before a
  prompt is marked done.

### MU2 · Spotify: my speaker, and moving the music now
Status: [ ] waiting (the plan: Erin's speaker and headphones are Bluetooth, so a Spotify
transfer can't swap them; this waits for the locked-phone Shortcut test in the plan's
"Swapping Bluetooth on Erin's iPhone", which decides between a Shortcut message and dropping
the move)
Depends on: MU1
Read first: the plan's "Moving playback"; `music.py` (`pick_device`, `SpotifyPlayback`,
`CHOSEN_KINDS`); the module page's Spotify part (`home_settings.py`).
- `SpotifyClient.transfer(access, device_id, play=True)` (`PUT /me/player`).
- Device matching: exact name ignoring case, then a name containing the words; two matches →
  asks which, naming both; none → lists the devices Spotify sees. "My phone" / "my headphones"
  is their one Smartphone device.
- "My speaker": `SpotifyPlayback.my_speaker` (the device's name, not its id). `set_my_speaker`
  tool; the first `mine` with none set asks which, offering the speakers listed. A field for it
  on the Spotify part of their module page.
- `move_music(device, when="now")` stages `music.move`, which reads the devices once more and
  transfers; the song carries on where it was.
Tests: exact and partial match, two matches, none, my speaker unset then set, back to my phone,
the module page field saves and shows; a free account.
Energy: none (as MU1).

Notes:

### MU3 · Spotify: moving the music after this song
Status: [ ] waiting (the plan: Erin's speaker and headphones are Bluetooth, so a Spotify
transfer can't swap them; this waits for the locked-phone Shortcut test in the plan's
"Swapping Bluetooth on Erin's iPhone", which decides between a Shortcut message and dropping
the move)
Depends on: MU2
Read first: the plan's "Moving playback" (after the song, speaker missing); MU1's and MU2's
Notes.
- `move_music(device, when="after_song")`: a watch with action `move` and the device's name,
  through MU1's `music.stop_after` path. The confirmation names the song and the speaker.
- At the boundary the watcher reads the devices again: listed → transfer, then seek to 0; not
  listed → leaves the music where it is and sends one message ("Kitchen speaker wasn't on, so
  it's still on your phone."), no retry.
Tests: move after one song lands on the speaker from the next song's start; speaker missing at
the boundary (one message, music still playing on the phone); a skip and a restart mid-watch as
in MU1; one scenario for "after this song, move it to my speaker".
Energy: none (as MU1).

Notes:

## Food deliveries

Design source: this section, building on the doorstep alert in the [Themi Parcel Lookup and
Doorstep Plan](https://claude.ai/artifact/U4tSzd55jRRNPauAdyaFsN) ("The doorstep alert",
"Not there: the follow-up"). There is no plan of its own; where this section and the PD plan
differ for a food order, this section wins. On 2026-12-06 Michael asked for the wall's
doorstep alert when a DoorDash order arrives. The Pi's mail (kept since 2026-10-20) shows
DoorDash sends two emails per order, both from `no-reply@doordash.com`, and triage sorts both
as `receipt` with no parcels, so the wall never hears of them:

- at ordering: "Order Confirmation for Michael from Chipotle Mexican Grill", with "The
  estimated delivery time for your order is 6:03 PM - 6:17 PM";
- at drop-off: "Details of your no-contact delivery from Chipotle Mexican Grill", with "Your
  Dasher, … dropped off your no-contact order", a link to the drop-off photo, and "you can
  contact your Dasher through the DoorDash app up to 30 minutes after they dropped it off".
  On 2026-12-05 it came at 6:18 pm, at the end of the window. Six orders since 2026-10-27
  (Chipotle, Sweetgreen, Tane Vegan Izakaya), every one no-contact.

The other services: the Pi has no Uber Eats, Instacart or Grubhub order emails (one Grubhub
terms update), and their delivered emails' wording couldn't be confirmed from their help pages.
So DoorDash gets an exact rule, and the rest are left to the triage model, accepted only from
a known delivery service's sender. A hand-it-to-me DoorDash order's email hasn't been seen;
the rule allows "Details of your delivery from …" as a guess (FD4 checks it with a real one).
Michael approved the card's words on 2026-12-06 ("Dinner's here!", "From Chipotle Mexican
Grill"). The prefix is FD.
Rules every FD prompt keeps:

- A food order is a parcel with `kind = 'food'`: one table, one doorstep path. Food and
  parcels never join or fold into each other.
- Only the restaurant's name reaches the wall: never the items, the total, the Dasher's
  name, the address or the photo link.
- An email's text reaches the model only inside its delimited data block, as triage does
  today. The DoorDash rule reads only the sender and the subject (and, from FD3, the
  confirmation's one sentence with the delivery time, by a fixed pattern in code).
- The order's spending is untouched: the emails stay `receipt`, and expenses keep reading them.
- Messages go through the outbox; time comes from `themi.clock`; the default run makes no
  network calls. Fixtures are the real emails anonymised (name, address, Dasher, links), in
  `tests/fixtures/food_emails/`, each saying where its shape came from.

Safeway (FD5 to FD7, added 2026-12-09). Michael asked what it would take for Themi to notice
a Safeway delivery. Safeway isn't covered by FD1 to FD3: its sender isn't in `SERVICES`, so
even the model's `food` flag is dropped, and its wording isn't DoorDash's. The dev copy of
the Pi's mail (`data/dev-prod/themi.db`, to 2026-11-04) has one whole delivery, Erin's order
of 2026-11-03, four emails from `safeway@p.safeway.com`, each with the order number:

- "Your delivery order has been placed." (10:04 pm the night before; `confirmation`), with
  "Delivery Date & Time Tuesday, November 03, 2026 9:00 AM - 10:00 AM";
- "Your delivery order is ready!" (7:44 am; `receipt`), "Your order will arrive today.", the
  same line written "Tuesday November 03, 2026 9:00 AM - 10:00 AM";
- "Your Safeway order is on its way" (9:12 am; `confirmation`), "Tuesday, Nov 03, 2026 9:00
  AM - 10:00 AM";
- "Your order has been delivered!" (9:44 am; `receipt`), "Your order was delivered at 9:44
  AM." It came within a minute of the time it states.

Also from Safeway: "Your recent Safeway online order #193607358" (2026-10-21, a rating of an
order four days earlier; nothing at the door), and Albertsons' sign-in codes from
`groceries.albertsons.com`. The footer says the emails may also come from `status.safeway.com`.
No pickup, cancellation or changed-time email has been seen. Every email gives Safeway's
customer support number, 1-877-505-4040.

For a Safeway order the rules above hold, with these differences:

- The store's name ("Safeway") reaches the wall, as a restaurant's does: never the items, the
  total, the address, the driver or the order number.
- The Safeway rule reads the sender, the subject and, by fixed patterns in code, three
  things in the body: the order number, the "Delivery Date & Time" line and the "delivered
  at" sentence. The order number is kept only to tie the four emails together. It is never
  shown or given to a model.
- Safeway is rule-only: the model's parcels from a Safeway sender (food or not) are always
  dropped, so a rating or promotion email never makes a card.

### FD4 · Food deliveries: on the frame
Status: [ ]
Depends on: FD2 (FD3 if built)
Read first: FD1 to FD3's Notes.
- With Michael, one real DoorDash order followed end to end on the Cozyla: the confirmation
  (FD3), the drop-off email's lag behind the actual drop-off, the card and chirp, Got it. If
  one order is hand-it-to-me, check its email's subject against the rule's guess and fix the
  pattern. If an Uber Eats or Instacart email turns up in anyone's mail, add its exact rule
  to `food_orders.py` with a fixture.
Tests: notes from the frame; any fix starts with a failing test.
Energy: none.

Notes:

### FD7 · Food deliveries: a Safeway order on the frame
Status: [ ]
Depends on: FD6
Read first: FD5 and FD6's Notes.
- With Michael, one real Safeway delivery followed end to end on the Cozyla: the placed
  email the night before (nothing on the wall), "comes today" in the morning, "is on its way",
  the delivered email's lag behind the doorbell, the card and chirp, Got it.
- If anyone places a pickup order, or an order is cancelled or moved, add its real subject
  to `safeway_subjects.json` with a test. A pickup must make nothing at the door. A
  cancellation should drop the order from the note; a moved order should move its day (the
  order number keeps it one row). Write the rule for each from the real email.
Tests: notes from the frame; any fix starts with a failing test.
Energy: none.

Notes:

## Trips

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

### VA10 · Trips: on a real trip
Status: [ ]
Depends on: VA1 to VA9
Read first: every VA prompt's Notes.
- Michael's checklist after a real trip: what was said, what was held, what was wrong.
  Fixes become F-prompts.
Energy: none.

## Safeway learning

Design source: the [Themi Safeway Learning Plan](https://claude.ai/artifact/QjFpvSRNVwCvR8vFR3NbuS).
On 2026-12-09 Michael asked for a smarter Safeway helper: it picks the wrong products and
brands ("pound plus bar", a Trader Joe's chocolate bar, became a 3 lb pack of ground beef;
soy milk isn't the green Silk carton; "cereal" is a guess), and receipts should teach it and
tick the grocery list off. The prefix is SG. Michael answered the plan's questions on
2026-12-09: a vague item asks which to add, from the family's common ones; search results
may go to the model as data and it picks; a message may name the Safeway product; "Where's
it from?" is asked in the result message; the list is left alone until delivery (an item
may be unavailable); soy milk is Silk Organic Unsweetened, set by the backfill; a summary of
the family's brands may go to the model.

The tests of 2026-12-09 (the plan's "What the tests found"): the email rule read the Pi's
9 itemized Safeway emails whole (quantities match Safeway's "Items (N)"); "Buy it again" on
safeway.com is a 13-month purchase history with product ids (`/abs/pub/xapi/purchases/
purchasehistory/product-grid`); the checkout page's address is unknown (the cart was empty),
so the snapshot is taken on the cart page's Checkout button; brand words help Safeway's
search, and the word check alone keeps protein bars for "pound plus bar".

Rules every SG prompt keeps:

- Safeway's text (email lines, search results, carts, purchase history) is data. It reaches
  the model only inside `as_data` blocks, with schemas that return a choice, never words
  shown to the family as Themi's.
- The helper's token reaches only `/api/safeway/`; every new call checks lengths, digits-only
  product ids and counts, as `check_results` does. The extension never removes from or
  checks out the cart, and never calls an account API with the sign-in token beyond the
  search and cart calls 35b recorded.
- Order lines keep product names, sizes, quantities and prices; never names, addresses,
  payment details or links from the emails.
- Messages through the outbox (kind `safeway`); model calls through `themi.ai.router`,
  background; time from `themi.clock`; tests use fakes and anonymised fixtures.
- Energy: none for every SG prompt. What the family buys says nothing about anyone's
  capacity or receptivity. No `services.energy` push, switch, kinds-table row or new
  outbox kind.

### SG10 · Safeway learning: a real fill, checkout and delivery
Status: [ ]
Depends on: SG3 to SG9
- With Michael: reload the extension; a real fill from the list; the result message (New,
  Left off, a vague question); checkout (the snapshot, and the checkout page's address for
  NOTES.md); the order's emails; the list ticked off at delivery; the website's history;
  "Learn from past purchases".
Tests: notes from the run; any fix starts with a failing test.

Notes:
- Waiting for the run with Michael. What SG5 to SG9 left to check on the real site:
  - Reload the unpacked extension (now 0.4.0) at chrome://extensions.
  - SG6: a real job's candidates step answers within the minute; the "New:" line reads well
    with Safeway's long product names.
  - SG7: Michael confirms the aisle-word rule ("eggs" with no history counts as vague).
  - SG8: does Checkout navigate away before the cart is read? Record the checkout page's
    address in NOTES.md.
  - SG9: the real product-grid request, so `windowFrom` reads its date filter, and where
    `productsInfo` sits in the response.

## Children

Design source: the [Themi Children Master Plan](https://claude.ai/artifact/4tcW3QJnYCKcNXqn2yh2ow)
for KM, and the [Themi Children: Baby Plan](https://claude.ai/artifact/VLvuirirrLRmtZwtw7Gr5v)
for KB. On 2026-12-13 Michael asked for children's accounts planned through the years, for
their daughter, born August 2026, following *Hunt, Gather, Parent*: children join the
family's work rather than getting chore lists, with no rewards, little interference and
autonomy that grows on purpose. The prefixes are KM (the foundation) and KB (Baby, 0 to 1).
Little (KL), School age (KS), Tween (KT) and Teen (KN) were written from their plans on
2026-12-14 (see "Later stages" below): each waits for its build date, and its plan is reread
before its first prompt. Michael answered
the master plan's questions on 2026-12-13:

- Her name is Alex, and the family calls her Allie (a nickname, as F13's nicknames work).
- Night wakings count toward the energy model by default; a parent can turn it off.
- Grandparents and regular sitters get a sitter card only, the same shape as the Trips
  plan's pet-sitter checklist, never a member or an account.
- Stage modules run per child, and siblings can see each other's wall columns.

Rules every K prompt keeps (the master plan's "Rules every children's plan keeps"):

- A child is a household member, not a user. Nothing that works over "the members" today
  (nudges, chores, the energy model, the morning message, the wall's people columns, the
  router's per-member keys) picks up a child unless the prompt says so.
- Together, not assigned: no chore list of the child's own, and no points, stickers,
  streaks, allowance links or leaderboards. A tick means "done", never "earned".
- No scores: no ratings, totals shown as judgments, percentiles unless asked, or comparisons
  with other children. No milestone checklist.
- Child data stays local. Health rows (doses, vaccines, growth, allergies) and the birth
  date are encrypted at rest and redacted from logs. A model call gets a summary with her
  name, never rows, the birth date, a school or a photo.
- Anything about a child reaches both guardians. Messages go through the outbox; a message
  to a child needs a child-safe kind (KM4).
- Themi never gives medical guidance: a dose answer quotes what the parents saved from the
  doctor, and development questions point to the pediatrician.
- Time comes from `themi.clock` (age is worked out, never stored). Side effects go through
  the trust tiers, model calls through the router. The default run makes no network calls.

### Later stages: how these prompts are used

Written 2026-12-14 from the Little, School age, Tween and Teen plans (Michael asked for them
all at once). Each stage's prompts wait for its build date, and the plan is reread before
the first of them. If the plan changed in the meantime, the plan wins, and the prompt is
rewritten before it's built. A `[ ] waiting` prompt is skipped by "implement the next
prompt" until its line no longer says waiting.

- Little (KL): build before her first birthday, August 2027. Ready now.
- School age (KS): early 2031. Tween (KT): early 2035. Teen (KN): early 2039.
- Each stage is its own `StageModule` (KM3), as the Baby stage is: `children_little`,
  `children_school`, `children_tween`, `children_teen`. Its first prompt makes the module and
  moves her settings across from the stage before (KM3 left that for KL).

### KT3 · Tween: the family group
Status: [~] (Michael's go-ahead to build now, 2026-12-14; blocked on Michael's decision, see
Notes)
Depends on: KT1
Read first: `themi/channels/telegram.py`; the Tween plan's "Her own chat" row and its answered
question on Telegram's minimum age.
- Themi in a Telegram group with her and both parents. Replies there are family-scoped:
  nothing "just me" or "me and my parents" is shown in the group.
- If Telegram's terms don't allow her age where the family lives, this prompt is dropped and
  the family thread lives in KT4's web chat instead (ask Michael).
Energy: none.
Tests: a family-scoped reply in the group; a private item never shown there.

Notes:
- **Blocked:** the prompt says to ask Michael whether to drop this. The Tween plan's answered
  question says Telegram's minimum age is 18+ in the EU, UK and Australia (December 2026), so
  the web chat is her long-term home and Telegram waits until 18. The plan's feature table
  still says "First the family Telegram group". Michael decides: drop KT3 (the family thread
  lives in KT4's web chat), or build the group where the family lives allows her age.

### KT4 · Tween: her web chat and safety signals
Status: [~] (Michael's go-ahead to build now, 2026-12-14; blocked on the plan's two open
questions, see Notes)
Depends on: KT1, KT2
Read first: the plan's "Mock: her own chat", "Her chat", and "Safety signals: default set";
`themi/standard/web_chat.py`; KM4.
- A `/me` chat page for a child login on a family tablet (the `chat` grant), with the
  child-safe agent tool set, the child audience and the router's child-safe model settings.
  No web browsing and no email for her. It's her chat until 18 (Telegram waits until then).
- Themi writes to her as it does to the adults: plain, short, offering, never telling. If she
  says she's tired, it may offer to move her own reminders later that evening, in her scope.
- Safety signals from the plan's default set, matched on meaning; when unsure, it asks her
  gently first. A note to a parent says which signal and when, never her words, and goes in her
  privacy page's log. She's told how this works when her chat is turned on.
- The list is reviewed by a parent and a counsellor before this ships.
Energy: none (her chat isn't evidence about anyone; her energy isn't read).
Tests: the tool set has no browsing or email; a signal notes a parent without her words and
logs it; a joke ("I'll die if I fail this test") isn't a signal; she sees the log.

Notes:
- **Blocked:** the Tween plan still has two open questions only Michael can answer: who hears
  when a safety signal is about a parent ("he hits me" naming her dad), and which crisis line
  to show where the family lives. The prompt also says the default signal list is reviewed by
  a parent and a counsellor before this ships. Until those are settled, nothing of KT4 is
  built. KT1's privacy page and safety log (`child_safety_notes`) are ready for it.

### KN1 · Teen: the young-adult member
Status: [~] blocked (Michael: her chat, Telegram or web; KT3, KT4)
Depends on: KT1 to KT8
Read first: the Teen plan's "What Themi does from 13 to 18" and "Energy, trust tiers and
privacy"; KM1's Notes (`list_members` and `young_adult`).
- Module `children_teen` (stage `teen`). `members.kind = young_adult`: her own login, her own
  chat and per-member keys, with every read path scoped to her. `list_members()` now includes
  her.
- Her own account, private by default: her morning message, calendar, tasks, reminders and
  lists.
- Her chat stays the website chat (KT4). The Teen plan's table says "her own Telegram chat",
  but the Tween plan's later answer (December 2026) moved Telegram to 18. Ask Michael which
  holds before building.
- Trust tiers: the lowest for anything touching family things (the car, the Safeway order, the
  shared calendar). Inside her scope she can raise her own tiers, never above a parent's.
- The Tween safety exceptions carry on, and her chat always offers crisis lines when those
  words come up.
Energy: none (her own model is KN6).
Tests: her rows unreadable by a parent; `list_members` includes her; her tiers can't go above
a parent's; a family thing at the lowest tier.

Notes:
- **Blocked:** (2026-12-14) the prompt says to ask Michael before building:
  - Does her chat at 13 move to Telegram, as the Teen plan's table says? Or does it stay the website chat until 18, as the Tween plan's December answer has it (Telegram's age rules: 18 in the EU, UK and Australia)?
  - It also depends on KT1 to KT8. KT3 (the family group, Telegram or not) and KT4 (her chat, and the plan's open questions on safety words and which crisis line) are blocked on Michael too. KN1's "her chat always offers crisis lines" is KT4's work.
  - Everything else here (the `children_teen` module, `young_adult` members in `list_members`, her rows scoped to her, the tier ceiling) can be built once the chat question is answered.
- KN2 to KN8 wait on KN1.

### KN2 · Teen: sharing and the family view
Status: [ ] (Michael's go-ahead to build now, 2026-12-14)
Depends on: KN1
Read first: the plan's "Mock: what she shares".
- Her sharing settings (her schedule, where she's driving, her jobs), changeable any time; the
  defaults carry over from her Tween privacy page, so nothing private becomes visible.
- The parents' family view on the wall and the day card: plain times of what she shares,
  nothing more.
- She can see everything kept about her, and ask for anything from before 13 to be deleted,
  apart from the health records her parents keep.
Energy: what she shares can be calendar evidence for a parent only when it involves that parent
(a pickup). No new kind.
Tests: the defaults carried over; the family view shows only what she shares; a deletion
request leaves the health records.

Notes:

### KN3 · Teen: the shared car
Status: [ ] (Michael's go-ahead to build now, 2026-12-14)
Depends on: KN1
Read first: the plan's "Mock: her morning and the car".
- The car as a family resource with bookings: "Can I have the car Saturday 6 to 10?" checks the
  family calendar and books it.
- A clash asks the parent who has it ("Ask him"), with Yes and No; she hears the answer.
Energy: none.
Tests: a free slot is booked; a clash sends one ask; Yes and No reach her.

Notes:

### KN4 · Teen: the drive log
Status: [ ] (Michael's go-ahead to build now, 2026-12-14)
Depends on: KN1
- `drive_log`: a parent taps to log supervised practice (time, day or night). The total is
  shown against the state's requirement, set by hand (California in December 2026: 50 hours,
  10 at night).
Energy: none.
Tests: day and night logged; the total against the requirement; the requirement edited by
hand.

Notes:

### KN5 · Teen: work shifts and her own email
Status: [ ] (Michael's go-ahead to build now, 2026-12-14)
Depends on: KN1
Read first: `themi_google/triage.py`; the expense sheets.
- If she connects her email, triage works for her as for the adults, in her scope.
- Schedule emails from her job become shifts on her calendar; pay goes into a simple budget
  sheet if she wants one.
Energy: none (her shifts are hers; KN6 decides whether her model reads them).
Tests: a schedule email fixture makes shifts; nothing reaches a parent; the budget is optional.

Notes:

### KN6 · Teen: her energy read
Status: [ ] (Michael's go-ahead to build now, 2026-12-14)
Depends on: KN1
Read first: the Energy Model Plan's per-member model.
- The per-member energy model for her, opt-in, off by default, behind her own switch. Only
  she sees it; no parent setting turns it on, and her parents' models never read it.
Energy: a new per-member model owned by her. Every stream in it is hers, entering through
`services.energy` as an adult's does, behind her switch; the kinds-table rows are the adults'.
Tests: off by default; a parent can't turn it on or read it; her parents' models unchanged.

Notes:

### KN7 · Teen: turning 18
Status: [ ] (Michael's go-ahead to build now, 2026-12-14)
Depends on: KN1 to KN6
Read first: the plan's "Mock: turning 18".
- The handover, which she confirms: her history choices, an export, guardian access ended, and
  her move to an `adult` member. Telegram can be added now.
- The parents get one message when she confirms ("Her account is now hers"), and nothing about
  which history choice she made.
Energy: none.
Tests: nothing changes on the birthday until she confirms; guardian access ends; the one
message; the export.

Notes:

### KN8 · Teen: moving out
Status: [ ] (Michael's go-ahead to build now, 2026-12-14)
Depends on: KN7, MG1 to MG6
Read first: the Account Migration Plan.
- When she moves out, she takes her account to a Themi of her own with the account migration
  module (MG), with a family link if she wants one. Until then she stays in the household.
Energy: none.
Tests: a scenario of her move with a family link, through MG's fakes.

Notes:

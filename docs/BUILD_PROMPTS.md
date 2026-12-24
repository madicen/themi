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
| F112a | Bug: a flight two weeks off has its times, and the right leg's | 7 Research | [ ] |
| F112b | Bug: a flight with no times yet isn't asked about every half-hour | 7 Research | [ ] |
| F112c | Bug: "let me check on it" checks | 7 Research | [ ] |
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
| SG10 | Safeway learning: a real fill, checkout and delivery | Safeway learning | [~] |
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
| FL10 | Flights: FlightAware as a source | Flights | deferred |
| SN1 | Santa: the module, his route, and "where's Santa?" | Santa | [ ] |
| SN2 | Santa: the card and the tracker on the wall | Santa | [ ] |
| SN3 | Santa: the grown-ups' side: jobs, waiting, "he's been" | Santa | [ ] |
| SN4 | Santa: the night line and Christmas morning | Santa | [ ] |
| SN5 | Santa: presents off the wall | Santa | [ ] |
| SN6 | Santa: each child's choice, and "is he real?" | Santa | [ ] |

## Tracks

Each track's finished prompts. `tools/prompts.py` writes this list.

| Track | Ids |
| --- | --- |
| [Account migration](prompts/account-migration.md) | MG |
| [Architecture upkeep](prompts/architecture-upkeep.md) | AR |
| [Body double mode](prompts/body-double-mode.md) | BD |
| [Burnout mode](prompts/burnout-mode.md) | BO |
| [Children](prompts/children.md) | KM, KB, KG, KL, KS, KT |
| [Conversation mode rework](prompts/conversation-mode-rework.md) | CV |
| [Conversation mode](prompts/conversation-mode.md) | CM |
| [Cooking companion](prompts/cooking-companion.md) | CK |
| [Cooking feedback](prompts/cooking-feedback.md) | CF |
| [Core refactor](prompts/core-refactor.md) | CR |
| [Day card](prompts/day-card.md) | DC |
| [Energy model](prompts/energy-model.md) | EM |
| [Evals](prompts/evals.md) | EV |
| [Expense sheets](prompts/expense-sheets.md) | EX |
| [Flights](prompts/flights.md) | FL |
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
| [Move events](prompts/move-events.md) | MV |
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
| [Website pages](prompts/website-pages.md) | WS |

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

### F112a · Bug (2026-12-24): a flight two weeks off has its times, and the right leg's
Status: [ ]
Depends on: FL1, FL2, FL5, FL6
Read first: the Flights Plan's "Flight data", "Finding flights" and "Checking the data"; `Flights.ask`,
`on_day` and `read` (`themi_home/flight_book.py`), `themi/connectors/flights/airlabs.py`, `follow_flight`
and `first_time` (`flight_follow.py`), `FlightFinder.calendar` (`flight_find.py`), FL1's Notes.

What the Pi shows (Michael's bug #367, 24 Dec 11:23, on 0.14.1: "it is definitely not checking on the
schedule right now"):
- "Mom flies out on the 5th of January on flight UA 2199. We'll need to drop her off." got "I couldn't check
  its times yet." AirLabs did answer: `flight` gave today's UA 2199, 12 days before the 5th, and `on_day`
  drops anything over `NEAREST_DAYS` (7) away. (flight 1, reply 832)
- The time was on the family calendar all along: Gmail's event "Flight to Denver (UA 2199)", place "San
  Francisco SFO", 5 Jan 2:35-5:14 pm Pacific. The hourly look at the calendar had found it a minute before
  (`flight_seen`), and `follow_flight` doesn't look there.
- **Not reported, and worse:** UA 2199 is two flights a day, and `flight` gives one of them. A probe on 24 Dec
  got Los Angeles to San Francisco, 10:50 am; Mom's is San Francisco to Denver. From 29 Dec the 5th is within
  7 days, so Themi could take the Los Angeles leg as Mom's: the wrong time, and a drive to LAX.
- AirLabs' `routes?flight_iata=UA2199` works with the free key and gives both legs, with days and clock times
  (SFO to DEN 2:25 pm, daily). `schedules?flight_iata=` gave only the leg then in the air.

Build:
- A followed flight knows its leg: the airports it leaves from and lands at, kept on `flights` (a migration).
  From, in order: the calendar event with that number on that day (the code in its place: "San Francisco
  SFO"), the email FL5 read, then `routes`. With several legs and nothing booked to say which, a drop-off or
  our own flight is the one leaving a home airport, a pickup the one landing at one. If that still leaves two,
  ask which; never pick one.
- Every reading is checked against the leg. One for another leg is never kept, whatever its day. Look for a
  way to ask AirLabs for one leg (`flight` or `schedules` with `dep_iata`); if there's none, the times stay
  as they were until the right leg is the nearest.
- Times for a day `flight` can't reach: the calendar event's (they're that day's, so they beat a usual time),
  else `routes`' for that weekday, as a provisional reading. Both ends in their own time zones, and a landing
  after midnight is the next day.
- `flight_watching` says the time and the route: "It leaves San Francisco at 2:35 pm, from the calendar."
  or "It usually leaves San Francisco at 2:25 pm." "I couldn't check its times yet" is only for when nothing
  has them, and then says why.
- Flights already followed get their leg and times at the next check, so Michael needn't add Mom's again.
- `routes` counts on the usage card, and is asked once per flight, not at each check.

Tests: `routes` for UA 2199 as a recorded fixture (both legs), and the `flight` answer for its Los Angeles leg.
Unit tests: the leg from the calendar, from a home airport, and asked when unclear; a reading for the other leg
thrown away on the day itself; the zones and a landing past midnight. A scenario, starting failing: the
calendar has the event, Michael says what he said, and Themi says 2:35 pm from San Francisco; a week before,
the source answers with the Los Angeles leg and nothing changes or is sent. The same without the calendar
event: "usually" 2:25 pm.

**Energy:** nothing new enters. A drop-off's drive is worked out for the right airport.

Data/Setup: update the Pi before 29 Dec, when the wrong leg can first be taken. Mark #367 reviewed once
F112a and F112c are live.

### F112b · Bug (2026-12-24): a flight with no times yet isn't asked about every half-hour
Status: [ ]
Depends on: FL2, F112a
Read first: `phase_every`, `every` and `due` (`themi_home/flight_watch.py`), the Flights Plan's "When Themi
checks".

What the code does (found while looking into #367, not reported): with no reading, `phase_every` gives
`DAY_OF`, every 30 minutes, however far off the flight is. Mom's, 12 days away, would take 48 of the month's
1,000 AirLabs calls a day, for an answer that can't change yet. Two such flights reach the 800-call limit in
under 9 days, and then only the day's own flights are checked.

Build:
- With no reading, the pace comes from the flight's day: every 6 hours while it's more than a day off, every 30
  minutes from the day before, as for a flight with times.
- After a failed call (the source is down), one more try within the hour, then the same pace.

Tests: unit tests on a frozen clock, starting failing: no reading and 12 days off is 4 checks a day; the day
before is every 30 minutes; a failure is tried again once. FL2's schedule tests stand.

**Energy:** none.

Data/Setup: update the Pi.

### F112c · Bug (2026-12-24): "let me check on it" checks
Status: [ ]
Depends on: CV1, F60a, F112a
Read first: `UNBACKED`, `PROMISED`, `_unbacked`, `NOT_LOOKED_NOTE` and the end of `_converse_turn`
(`themi/core/agent.py`), `follow_flight`'s "Already following it" (`themi_home/flight_follow.py`).

What the Pi shows (Michael's bug #367, 24 Dec):
- "When will you be able to track it?" got "as soon as the airline publishes the schedule for that date,
  usually a few months in advance", for a flight 12 days away. Only `more_tools` ran; the reason was made up.
  (reply 833)
- "has the schedule not been published?" got "The airline schedule for that date should be published by now—let
  me check on it." No tool ran, and nothing came after. (reply 834: tools run, none)
- The guards catch "I've added" and "I'll note", not "let me check". And there was nothing right to call:
  `follow_flight` on a flight already followed repeats what's kept, without asking the source.

Build:
- A look-up tool, `check_flight`: a followed flight by number or by who's on it ("Mom's flight"). It asks the
  source now, within the call limits, keeps a good reading, and gives the times, where they came from, when
  they were read, and, when there are none, the real reason and when Themi looks next. In the Flights group.
- A reply that says it's about to look ("let me check", "I'll look into it", "checking now") when no tool ran
  gets one more step to do it, as an unbacked claim does. Said again with nothing run, that sentence is cut;
  if nothing is left, it says plainly that it hasn't been checked.
- Not caught: "let me know", "I'll keep an eye on it" about something Themi does watch, an offer ("want me to
  check?"), and "let me check" after a look-up ran.

Tests: unit tests of the pattern both ways, with the replies above. A scenario, starting failing: the model
says "let me check on it" with no call, gets the note, calls `check_flight`, and Michael hears the time; when
it says it twice, the promise isn't sent. An eval case for `check_flight` ("has the schedule not been
published?", with a flight followed).

**Energy:** none: a reply to a question.

Data/Setup: update the Pi.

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
Status: [~]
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
- 22 Dec: Michael has done a real fill and checkout, and does another on 23 Dec. What the Pi recorded:
  the last fill job is 31 Oct (job 2, before SG5 to SG9 on 9 Dec), `safeway_checkouts` and `safeway_picks`
  are empty, and the helper (token 3) was last seen 10 Dec. So none of the checks above is on record yet.
  For the 23 Dec run: start the fill from Themi (the list, so a job is made), reload the 0.4.0 extension
  first, and afterwards check that `safeway_jobs` has the job, `safeway_checkouts` the snapshot, and
  record the checkout page's address in NOTES.md.
- 23 Dec, the run (filled from the popup, so no job and no result message). What the Pi recorded:
  - The placed email was read in 2 minutes: 57 lines, 87 items, as Safeway counts them.
  - No snapshot. The cart page's address and button match, so most likely the page left before the
    read begun at the click finished (not proved). Now the cart is read ahead and the click only sends it.
  - The fill: 49 on the list, 29 sent to Themi to pick (answered in 1.6 s), 7 picked nothing for, 1
    pick out of stock. Three of the 7 were SG7's aisle words with no history (cream cheese,
    shredded cheese, tortillas); raspberries and russet potatoes were searched with a brand from
    something else ("BUBBL'R Antioxidant Sparkling raspberries"). Michael saw about 25 added, so
    more were lost than that; a popup fill's results stay in Chrome, so the Pi can't say which.
  - "pound plus bar" still had October's ground beef as its remembered product.
  - Wrong matches: tortillas, buns and bread as "bagel", Bubbl'r as "spindrift ... raspberry lime",
    Karo Light as "dark corn syrup", arugula as "spinach".
- Fixed 23 Dec: `names_for` (a family name sharing no word with its product is asked again without
  it), a stricter ITEM_SYSTEM with the grocery list's names first, `recheck` (migration 0008: old
  doubtful matches named again, once, by `safeway.orders`), Move on the website's Safeway page
  ("It's something else"), `brand_search` (same last word), the plain name searched when a brand
  search misses, the word check on remembered products, `also_called` (delivery ticks off, and a
  second cart leaves out, the list's own name for a product Themi added), and the popup says why
  each item was left out (`why`; "Not tried" after a stop). Extension 0.4.1.
- `names_for` can lose a true synonym that shares no word ("oatmeal" for "Oats Old Fashioned").
- **Wording to confirm with Michael:** the popup's "None of
  Safeway's results looked right.", "Themi couldn't choose this time.", "Pick one", "Not tried"; the
  website's "It's something else" and Move.
- Setup: update the Pi, reload the extension (0.4.1), then reload open Safeway tabs.
- Still to check: the snapshot on the next real checkout (and the checkout page's address); a fill
  started from Themi, with its message; the list ticked off at this order's delivery; Buy it
  again's date filter.
- 23 Dec, Michael on SG7's aisle-word rule: an item with no history is searched and Themi picks,
  like anything else new; it's no longer "not found". A word with several products bought still
  asks ("Which cereal should I add?"). The plan says so too since 23 Dec (it used
  to say "With no history, a vague item is not found").
- "tortillas" was refused because the family's were filed as "bagel" and "white corn tortillas".
  After the update, check that `recheck` moved them, and use Move if it didn't.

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

## Flights

Design source: the [Themi Flights Plan](https://claude.ai/artifact/ERHZ9Y2rrT9KgtFgnqovod).
Read it with the Claude Docs tools, like the other plans. How it looks is in the interactive
mock, Themi flights: pickups and departures, https://claude.ai/artifact/7Wpg9q5HWd1ywbBQgi8PfH
(a design canvas, read with the artifact tools). Michael asked on 2026-12-22 for a flight
module that follows a flight and says when to leave: a pickup (anyone landing), a drop-off,
and our own flights, carried by Trips. AirLabs' free key is the main source (probed the same
day: every field a pickup needs, 1,000 calls a month, no card); Gmail finds flights and the
facts around them; adsb.lol and FlightAware are optional.

The prefix is FL. Rules every FL prompt keeps (the plan's "Rules every FL prompt keeps"):

- Times are worked out in code from the data and `themi.clock`, never by a model. A model
  only reads fields out of an email; code checks each (a real airline code, a flight number,
  a date ahead).
- Only a flight number, a date and an airport code leave the house, and only to the flight
  source. Never a traveller's name or a booking reference.
- A source's answer is outside text: code parses it into fields; free text is cut to 60
  characters, shown plain, never given to a model as instructions.
- Messages through the outbox; offers through `themi.autonomy.stage`; a traveller's pronouns
  through `spoken()`.
- Keys encrypted at rest and redacted, set on the Flights page as `setting(...)` fields. Each
  source sends its own generic user agent (AirLabs' Cloudflare refuses Python's, error 1010).
- The flights and travellers tables are the Flights module's, owned by the household; Trips,
  travel and the wall ask the `Flights` service, and Flights asks Trips' service.
- Calls are counted against each source's limit; Themi stops before a limit, never past it.
- No real calls in the default run: sources take an `httpx` transport, faked in
  `tests/fakes/flights.py` with recorded answers (the probe's shapes, a codeshare with
  nonsense times, a cancellation, a diversion).
Notes: FEATURES.md has a new The website section, page by page, and the noise digest's line names Always archive. The README's website paragraph names Undo, find and the settings on the page, with a new picture of Home on a computer (home-wide, light and dark; make pictures takes it in test_website). phone-home was taken again. week and day-card came out the same (DC14/DC15 had already updated them). The setup guides needed no change: what they name is still there. I looked over the session's pages again on a phone, light and dark, and fixed two things in Usage: a share under 1% reads Under 1%, and on a phone the cells name Today and This month. Tests: tests/unit/test_docs_pictures.py.

### FL10 · Flights: FlightAware as a source (deferred)
Status: deferred
Depends on: FL2
Read first: the plan's "Flight data" and "Decisions for Michael".
- FlightAware AeroAPI behind `FlightSource` (a card on file): gate and runway times apart,
  `baggage_claim`, and the incoming plane's warning; the counter against the $5 a month.

## Santa

Design source: the [Themi Santa Plan](https://claude.ai/artifact/9CfDznGVnCbVD9EDuksS24). Read
it with the Claude Docs tools, like the other plans. How it looks is in the mocks, Themi Santa
tracker mocks, https://claude.ai/artifact/7PsvdznikwxRKajn54cRtK (a design canvas, read with
the artifact tools); where the two differ, the plan wins. Michael asked on 2026-12-24 for a
Santa tracker. Build it before December 2027: the family's daughter is a baby this year. The
plan's "Decisions for Michael" have defaults, which these prompts follow until he says
otherwise.

The prefix is SN. Rules every SN prompt keeps (the plan's "Rules every SN prompt keeps"), with
the Children track's own rules above:

- Never leverage: no naughty or nice list, no "he's watching", no "he won't come if", and no
  link to behaviour, sleep or chores. The wall never mentions bedtime.
- Themi never tells a child he's real or that he isn't.
- The grown-ups' side (jobs, presents, what a parent said about them) is never on a frame, in
  the wall's talk sheet or in a child's column.
- "He's been" needs a grown-up's word, unless the household turned waiting off.
- Where he is comes from `themi.clock`, `zoneinfo` and the fixed list of cities. No network, and
  no model decides it.
- The card goes at the end of December 25, with no countdown to the next one.
- The mocks' family (Sam, Robin, June, Portland) is made up: tests use the fakes' own names.

### SN1 · Santa: the module, his route, and "where's Santa?"
Status: [ ]
Depends on: KM3
Read first: the plan's "Where Santa is", "Rules every SN prompt keeps" and "Settings, data,
messages and energy"; `themi_home/flights.py` (a module, its settings and page);
`themi_home/groups.py` (`CHILDREN`); `themi/standard/sun.py` (place and time worked out offline);
`TravelHeadsUps.home` in `themi_google/travel.py`.
- `themi_home/santa.py`: `SantaModule` (`santa`, group `CHILDREN`, `optional` children, travel,
  parcels and wall), with its summary, sample, aliases and cost ("Free"), and an icon of its own.
- `SantaHousehold`, with `setting(...)` fields: he reaches us around (23:45, from 20:00 to 02:00)
  and grown-ups are up around (07:00). The other two settings come with the prompts that use
  them (SN3, SN5).
- `themi_home/santa_route.py`, with no database and no clock of its own: the stops (name,
  position, time zone), `route(year, home, arrival, tz)` and `where(route, now)`, which gives the
  stop or the two he's between, his position, the miles from home rounded to 50, and what's
  next. Same-midnight stops are 20 minutes apart, east to west. Home goes in at the arrival
  time; stops in home's zone, or within 30 minutes of the arrival, are left out. An arrival after
  midnight is on the 25th.
- No home saved: the time without a distance. No travel module: the same.
- One tool, `where_is_santa`: his place in words on December 24 and 25, and the date he sets off
  on any other day. The words are fixed text from code.
- Its page is the module's own page; nothing on More yet.
**Energy:** none. It says nothing about anyone's energy; no stream and no kind.
Tests: each stop's time against `zoneinfo`; the order never goes back east (Honolulu's and
Kiritimati's longitudes); a home in Pacific, Eastern, London and Sydney time; arrival at 20:00
and at 01:30; no home; a time before the first stop and after the last; the tool on December 23,
24, 25 and in July. A scenario: "where's Santa?" on Christmas Eve. Its eval case.

### SN2 · Santa: the card and the tracker on the wall
Status: [ ]
Depends on: SN1
Read first: the plan's "On the wall"; the mocks' Main and WallHome boards;
`themi/modules/wall.py`; `themi_home/web/flight_wall_pages.py`; `wall/_flight.html`;
`wall/_view_weather.html` (a view opened from the wall); `wall.css`'s tokens and
`tests/unit/test_wall_look.py`.
- `tools/make_land_dots.py` makes `static/santa-land.json` from Natural Earth's 110m land (public
  domain): dots about 2.25 degrees apart, run-length coded, a few KB. The tool takes a file
  already downloaded; the made file is committed, and its source noted beside it.
- `static/santa-globe.js`, a plain script: the globe turned to where he is, dots lit east of him
  and dim west of him, his way so far in red and the rest dashed, home, and the sleigh. It draws
  two paths, not a circle per dot, and redraws only when the minute or the slider moves.
- The card (`WallPart` "santa", `on_phone`): December 24 from the wall's morning to its bedtime,
  where he is, the next stop and "Our house, around 11:45". Deviation from the mock: it sits
  with the other modules' cards, not in a slot of its own.
- The tracker, `GET /wall/view/santa`: the big globe, the slider over the whole night, the last
  three stops, Now, and Themi in the hat. The server gives the route once and the page works out
  each moment from it, by the same sums as `where`. Untouched for two minutes, it's back at now.
- The hat is a part of `chameleon.svg`'s kind, shown here only. `tools/draw_icons.py`'s icon
  doesn't change.
- The tracker's colours are tokens in both looks; text keeps 4.5:1. Motion is off under
  `prefers-reduced-motion`.
**Energy:** none. No new stream or kind.
Tests: the card on the 23rd, 24th and 25th, and after bedtime; no wall, no travel; light and
dark; a frame, a landscape frame and a phone; the page's sums against `where` for a table of
times; the slider keeps its label and works by keyboard; the away screen covers it. A scenario:
the card, a tap, the tracker, back.

### SN3 · Santa: the grown-ups' side: jobs, waiting, "he's been"
Status: [ ]
Depends on: SN1
Read first: the plan's "The grown-ups' side"; the mocks' ChatEve board; `themi_home/wall_talk.py`
(`lines`, `_put_away`) and how BO3 marks a turn `aside`; `themi/channels/kinds.py`;
`themi/channels/buttons.py`; `themi/autonomy/stage.py`; how a tool's change is undone.
- Migrations: `santa_nights` and `santa_jobs`, both `HOUSEHOLD`. A job's words never reach a log.
- Tools, for adults only: add a job, take or give one, mark it done, list them (from December 1 to
  25), hold him, send him on, and say he's been. Each change goes through the trust tiers under
  the module's own `actions`, and can be undone.
- Holding: `where` circles the last stop before home. Sent on, he takes 20 minutes, and the later
  stops move by the same amount. The card and the tracker follow.
- "Wait for a grown-up's word" (on): from the arrival time he circles until he's sent on. Off, he
  arrives and has been by the clock.
- 7 pm on the 24th: one `santa_side` message to each grown-up with the open jobs and a button to
  take each; none when there are no jobs. A job one takes goes from the other's buttons.
- At the arrival time with no word yet: one `santa_word` message each, "He's nearly here. Shall he
  come?", Send him on and Not yet. Never repeated. Once he's sent on, the reply has He's been.
- Off the wall: `santa_side` and `santa_word` messages, and both sides of a turn that used a job
  or waiting tool, are left out of the talk sheet at once. Said at the wall itself, the answer
  goes to their chat and the sheet says "I've answered in your chat."
- Jobs are never tasks, and are never on the wall, in a column, in the last call or in the
  children's registry.
**Energy:** nothing said, nobody's, pushes nothing, no switch. `santa_side` teaches receptivity;
`santa_word` is `neither`, at once and silent (no answer at midnight means they're asleep).
A person would notice nothing.
Tests: jobs taken from each side; hold before and after the arrival; not yet, then sent on; two
grown-ups answering at once; undo of each; an arrival after midnight; a restart while he's held;
no job words in the logs, the talk sheet, `/wall` or any part of it; a child can't use the tools.
A scenario: the mock's evening from start to finish. Eval cases for each tool.

### SN4 · Santa: the night line and Christmas morning
Status: [ ]
Depends on: SN2, SN3
Read first: the plan's "On the wall"; the mocks' WallNight and WallMorning boards;
`wall/_night.html` and F96's and F105's Notes (as little as will do at night);
`themi_home/web/baby_wall_pages.py` (`at_night`); `themi_home/trip_wall.py` (a layer).
- The night line (`at_night`): on December 24 after the wall's bedtime, one sentence and a red dot
  between the nearest stops, in the night's greys. Once he's been, it goes. It never lights the
  screen more than the night's own words do.
- The morning (`WallPart.layer`, `alerts=True`): on December 25, from the first touch, only when
  he's been: "He's been.", around when, "It's 5:52. The grown-ups are up around 7.", See where he
  went and Close. It goes when closed, or an hour after the grown-ups' time. If he was held, it
  says so ("after a while circling Denver").
- No word from a grown-up: no morning view, and no Santa on the wall at all that day.
- The mock's A calm story and Wake somebody are left out (the plan says why).
- The scene is drawn for the page, with tokens for its colours, and is the same in light and dark.
**Energy:** none. No new stream or kind.
Tests: the line before and after bedtime, with a bedtime after midnight, and on the 23rd and
25th; the morning with and without the word, with waiting off, closed on one frame and gone on
the other; an alert over it; no "sleep", "bed" or "good" in any of its words. A scenario: a night
with the word, and one without.

### SN5 · Santa: presents off the wall
Status: [ ]
Depends on: SN1
Read first: the plan's "Keeping presents off the wall"; `themi_google/parcel_words.py`;
`parcel_alerts` in `themi_home/wall_alerts.py`; `_deliveries` and `note` in
`themi_home/wall_view.py`; `themi_home/wall_talk.py`; PD4's and FD2's Notes.
- `Deliveries` gains one question the wall asks: may it name the shop? Yes, unless something
  registered says no. Santa registers its answer; the parcels code knows nothing of Santa.
- "Keep presents off the wall" (on) on `SantaHousehold`: no, from December 1 to 25 in the family's
  time.
- While it's no: the note says "A parcel is due today."; the doorstep alert has no title, its rows
  are "Parcel 1" and "Parcel 2" with their times, and Not there's card is "Parcel · not at the
  door"; the "why this note" line and a parcel's `aria-label`s don't name it either.
- Themi's parcel messages are left out of the wall's talk sheet then.
- Food and groceries keep their names. Telegram, the morning message and the website don't change.
**Energy:** none. No new stream or kind.
Tests: every sentence in `parcel_words` that the wall uses, each day around both ends; one parcel,
two, a problem, one to sign for, one not there; food at the door; Santa off or not installed
(the golden wall unchanged). One test draws every part of the wall with a parcel in each state and
finds no shop's name in the HTML. A scenario: a toy shop's parcel on December 10, on the wall and
in chat.

### SN6 · Santa: each child's choice, and "is he real?"
Status: [ ]
Depends on: SN3, KS3, KS9
Read first: the plan's "Each child, and the question"; the mocks' ChatAsked and Settings boards;
`themi_home/school_talk.py` (`HerTalk.intents`); `themi_home/school_privacy.py`; `Children.keeps`
and `guardians` in `themi_home/children.py`; KM4's Notes (what may be said to a child).
- Migration: `santa_children` (`HOUSEHOLD`): the choice (coming, in on it, not for us; coming to
  start), who made it, when her guardians were last told. Set on the module's page under her
  name, or in chat, by a guardian only.
- `HerTalk` intents, by plain matching, no model: where Santa is (the same words as SN1's, or
  nothing for "not for us"), and whether he's real, or whether it's her parents, in a list of ways
  a child asks it. The answer to the second is fixed: "Good question, and one for ... . I'll let
  them know you asked."
- One `santa_side` message to each guardian: her words, that Themi said neither yes nor no, and
  the three choices as buttons. Asked again within a week: the same answer, and no new message.
- "In on it" lets a guardian put her name on a job. She isn't messaged and gets no list; the wall
  answers her as before.
- `Children.keeps`: "how your family does Christmas". From 13 her privacy page shows the choice.
- The fixed text uses her pronouns through `child.spoken(...)`.
**Energy:** nothing said; a child's question is never evidence about anyone. `santa_side` is SN3's.
Tests: a table of ways to ask, and near misses ("is Santa in Nuuk?" is about where he is); each
choice; one guardian and two; a second question in the week and one after it; her words only in
that message, never in the logs, a journal or a report; the registry before and after 13; no
school module. A scenario: she asks at the wall, a guardian picks "in on it", and she's put on the
cookie. An eval case for the tool that sets the choice.

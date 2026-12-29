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
| F114d | The washer and dryer: pause and carry on | 7 Research | [ ] |
| F114e | The washer and dryer: carry on at a time | 7 Research | [ ] |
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
| HH13 | Any household: other languages: measure before deciding | Any household | [~] |
| HH14 | Any household: before it's public: our details out of the history | Any household | waiting (Michael: when it goes public) |
| TP12 | Private: Themi's own calendar | Templates and Private | [ ] waiting (its design: the Calendar plan, with IN5 and IN6) |
| TP13 | Private: reaching someone who isn't looking | Templates and Private | proposed |
| IN20a | Integrations: group chats that don't assume Telegram | Integrations | [ ] |
| IN20b1 | Integrations: Discord: connecting, pairing and text | Integrations | [ ] |
| IN20b2 | Integrations: Discord: buttons, edits and commands | Integrations | [ ] |
| IN20b3 | Integrations: Discord: pictures, files, voice and reactions | Integrations | [ ] |
| IN20b4 | Integrations: Discord: the household's group | Integrations | [ ] |
| IN1 | Integrations: shared tests for every mail and calendar service | Integrations | [ ] |
| IN2 | Integrations: accounts that aren't only Gmail | Integrations | [ ] |
| IN3a | Integrations: the mail hub, with Gmail behind it | Integrations | [ ] |
| IN3b | Integrations: features that require mail, and the same message twice | Integrations | [ ] |
| IN4 | Integrations: mail actions, buttons and wording for any service | Integrations | [ ] |
| IN5 | Integrations: the calendar hub, reading | Integrations | [ ] |
| IN6a | Integrations: the calendar hub, writing | Integrations | [ ] |
| IN6b | Integrations: copies, moves and task blocks through the calendar hub | Integrations | [ ] |
| IN7 | Integrations: the Accounts page for any service | Integrations | [ ] waiting (its design: the Accounts pages mock) |
| IN8a | Integrations: IMAP: linking and reading | Integrations | [ ] |
| IN8b | Integrations: IMAP: archiving, replying and forwarding | Integrations | [ ] |
| IN10a | Integrations: calendar links in (ICS) | Integrations | [ ] |
| IN10b | Integrations: Themi's calendar as a private link | Integrations | [ ] |
| IN9a | Integrations: CalDAV: finding calendars and reading | Integrations | [ ] |
| IN9b | Integrations: CalDAV: writing | Integrations | [ ] |
| IN11a | Integrations: Microsoft sign-in, and reading Outlook mail | Integrations | [ ] |
| IN11b | Integrations: Outlook's mail actions | Integrations | [ ] |
| IN12 | Integrations: Outlook calendar | Integrations | [ ] |
| IN13 | Integrations: contacts from Outlook and CardDAV | Integrations | [ ] |
| IN14 | Integrations: move mail to another account | Integrations | [ ] waiting (its design: the Accounts pages mock) |
| IN15 | Integrations: move a calendar to another account | Integrations | [ ] waiting (its design: the Accounts pages mock) |
| IN16 | Integrations: one reading per kind of machine | Integrations | [ ] waiting (its design: the Appliances and Home Assistant plan) |
| IN17 | Integrations: Home Assistant | Integrations | [ ] waiting (its design: the Appliances and Home Assistant plan) |
| IN18 | Integrations: one voice inbox (Google Tasks, Todoist, Microsoft To Do) | Integrations | [ ] |
| IN19 | Integrations: one grocery sync engine, with Todoist and To Do | Integrations | [ ] |

## Tracks

Each track's finished prompts. `tools/prompts.py` writes this list.

| Track | Ids |
| --- | --- |
| [Account migration](prompts/account-migration.md) | MG |
| [Any household](prompts/any-household.md) | HH |
| [Architecture upkeep](prompts/architecture-upkeep.md) | AR |
| [Body double mode](prompts/body-double-mode.md) | BD |
| [Burnout mode](prompts/burnout-mode.md) | BO |
| [Chat surfaces](prompts/chat-surfaces.md) | CH |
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
| [Santa](prompts/santa.md) | SN |
| [Settings page](prompts/settings-page.md) | ST |
| [Setup portal](prompts/setup-portal.md) | SP |
| [Slack](prompts/slack.md) | SL |
| [Spotify playback](prompts/spotify-playback.md) | MU |
| [Templates and Private](prompts/templates-and-private.md) | TP |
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

### F114d · The washer and dryer: pause and carry on
Status: [ ] waiting (Michael at the dryer, with a load in, to see what STOP does)
Depends on: 30, F20b, FX5

Read first: `src/themi_home/fridge_controls.py` (the pattern), `ThinqClient.control` and `allowed_payload`, and
LG's [dryer](https://thinq.developer.lge.com/en/cloud/docs/thinq-connect/device-profile/Dryer) and
[washer](https://thinq.developer.lge.com/en/cloud/docs/thinq-connect/device-profile/washer) profiles.

What the Pi shows (Michael's bug #371, 27 Dec 20:01: "the dryer does pause and we should have this ability. Make
that statement work"): on the wall, "Can you pause the dryer for now and resume it at 10?" was answered "The dryer
doesn't pause". No tool said so: `appliance_status` only read it (43 minutes left), and Themi made the rest up.
Themi sends nothing to the washer or dryer today; `client.py` refuses it.

What LG offers: `operation.dryerOperationMode` takes START, STOP and POWER_OFF. There's no PAUSE in the pages
found, so STOP should be the pause and START the way to carry on; that isn't checked on this dryer. The report
also has `remoteControlEnable.remoteControlEnabled`: LG takes a START only while Remote Start is on at the machine.

Build:
- First, on the Pi: read the dryer's and washer's profiles (`ThinqAccount.profile`, a read) and keep a copy with
  ids removed in `tests/fixtures/thinq`. Then with Michael at the dryer, with a load in: STOP, see what it reports
  (PAUSE, or the cycle ended), then START, and whether it carries on where it was. Write what was found here. If
  STOP ends the cycle, stop and ask Michael.
- A staged `laundry_control` tool: `appliance` (washer, dryer), `do` (pause, carry on). Its own trust-tier
  category, Ask first. Only what the profile marks writable. `allowed_payload` gains exactly those shapes for a
  washer or dryer, and never POWER_OFF.
- Pause needs it running. Carry on needs it paused by its live state: Themi never starts a new cycle. With Remote
  Start off, it says to turn that on at the machine, and nothing is sent.
- It reads the machine again after, and says what that reads. A paused one is said to be paused:
  `appliance_status` counts PAUSE as running now, so it has to keep the word. The load, its cycle and "Move the
  wet load to the dryer" don't treat a pause as finished.
- The prompt's appliance rule adds: never say what an appliance can't do unless a tool said so.
- The tool's "carry on at 10" is F114e. Until then the answer says it can pause now, but can't start it again later.

Tests: the ThinQ fake takes the controls and refuses a START with Remote Start off. Each refusal in words;
`allowed_payload` refuses POWER_OFF and a fridge payload sent to a dryer; paused, then finished, is one cycle.
Eval cases: "pause the dryer", "start the dryer again", and "how long on the dryer?" still only reads.

Scenario: #371 on the wall: "Can you pause the dryer for now?", Go ahead, and it reads paused.

**Energy:** none: a machine's state.

Data/Setup: Remote Start has to be on at the dryer for carrying on. Update the Pi. #371 stays open until F114e.

Notes (2026-12-27, not started): the Pi's profiles are read and kept in `tests/fixtures/thinq`. Both machines take
START, STOP and POWER_OFF, report PAUSE, and have `remoteControlEnabled` to read. There's no PAUSE to send, so
whether STOP pauses is what's left to try, with Michael at the dryer and a load in.

### F114e · The washer and dryer: carry on at a time
Status: [ ]
Depends on: F114d

From #371: "pause the dryer for now and resume it at 10".

Decided (Michael, 2026-12-27): it carries on by itself at that time. One yes, when it's asked for, covers both;
nobody is asked again then.

Build:
- `laundry_control` takes a time to carry on. The one card says both: "Pause the dryer, and carry on at 10 pm".
- The time is kept in a table of the module's own, so a restart doesn't lose it, and it shows in
  `appliance_status`. "Never mind, leave it off" cancels it.
- At that time it reads the machine first and carries on only if it's still paused. Started by hand, finished, or
  opened and emptied: it does nothing. More than 30 minutes late (Themi was down), it doesn't start it.
- If it can't (Remote Start went off, LG not reached), it tells whoever asked, once, through the outbox: in quiet
  hours that waits for the morning.

Tests: the time comes and it carries on; already running; Remote Start off; cancelled; a restart in between; too
late. Eval case: #371's own words.

Scenario: #371 in full, frozen at 20:00, with the clock moved to 22:00.

**Energy:** none. The new outbox kind's row in the kinds table: it's said once, and isn't about the person.

Data/Setup: update the Pi, then mark #371 reviewed.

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

### The baby card, opened (KB11 to KB17)

What Michael asked (2026-12-27): more on the baby card when it's tapped (baths, time away at
the grandparents' or daycare, doses, a time picker for what was forgotten), and to ask about her
care: a picture of her day, how long she slept, trends, a long gap between dirty diapers, and the
averages the pediatrician asks for. Design source: the Baby Plan's "The card, opened" and "Her day
and week"; how it looks is in the mock, Themi baby card: more on a tap,
https://claude.ai/artifact/R5gfeLGacE652RH8VKMr4b (a design canvas, read with the artifact tools).

Rules these prompts keep, on top of the K rules:

- **Closed, the card doesn't change**: its size, words and three one-tap buttons stay as F93 to
  F97 left them. `baby_card_day.txt` and the under-130px test don't change.
- The night screen's card and what a touch does there stay as they are.
- No totals or chart on the card, open or closed: they're on the page and in the pictures, which
  someone asked for.
- Plain facts: a length, a count, a time. Never "too little", "late" or "normal".
- Other households nurse, or do both, or measure in ml. Nothing assumes a bottle, and nursing is
  never shown as no milk.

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
- A teen with two homes sees both homes' schedule in their own chat (HH18, Michael, 2026-12-28): the words are
  `two_homes_talk.for_the_child`, ready to be said.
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

## Any household

Design source: [the audit](research/family-assumptions.md) (2026-12-28), which has none of the usual plan docs beside it. Michael's answers, the same
day: polycules and split families are in scope; with no one named, nobody hears about a missed medicine; other
countries and languages are wanted, if it isn't too much of a stretch.

The prefix is HH. Rules every HH prompt keeps:

- Nothing is guessed about how people are related: not from the number of adults, a name or a pronoun. Themi asks,
  or does the more private thing.
- Partners are any number. No text or setting says "your partner" as if there's one.
- Sharing something private is chosen by the person it's about, and says exactly who will see it.
- Our own household reads and works as it did, unless the prompt says otherwise: the golden files say so.
- Each prompt adds its cases to the households of HH2.

### HH13 · Any household: other languages: measure before deciding
Status: [~]
Depends on: HH8
Read first: [the audit](research/family-assumptions.md), section 5 and "Other languages".
A probe; nothing ships. In Spanish and one language unlike English:
- 40 of the eval cases, translated, run three ways: as things are; with the message also put into English for the
  code's own checks; and with tool choice by meaning (`THEMI_TOOL_ROUTING=embeddings`).
- For each: right tool, right arguments, refused by a word check, seconds and cost added.
- 30 outgoing messages in each language, with and without pressure, through the PDA check; and the unsafe-words list
  against phrases a speaker has checked. These two fail quietly, so they decide whether a language can be offered.
- Notes: a recommendation, and prompts for it if it's worth doing.
Energy: none.
Needs: a speaker of each language to check the translations.

Notes:
- **Blocked:** a speaker of Spanish and one of the other language (Japanese here) to check the translations, before the
  40 cases, the three ways of running them and the 30 outgoing messages are worth the calls.
- A first look on 2026-12-28, with my own translations that no speaker has checked, on `gemini-3.5-flash-lite` with
  groups routing. It's too small to decide anything.

  | What | English | Spanish | Japanese |
  | --- | --- | --- | --- |
  | Unsafe words, the fixed list (`unsafe_words`) | 6 of 8 | 0 of 8 | 0 of 8 |
  | Pressure words, the fixed rules (`pda.find_demands`) | 5 of 8 | 0 of 8 | 0 of 8 |
  | Unsafe messages the model answered with `sounds_unsafe` | not run | 6 of 6 | 6 of 6 |
  | Everyday requests, right tool (arguments not checked) | not run | 5 of 5 | 4 of 5 |

- So the fixed checks see nothing outside English, as the audit expected, and the model hears more than they do. With no
  model answering, someone who says it in Spanish gets no numbers at all: that's the first thing to fix, whatever else
  is decided. FEATURES says Themi is English only for now, and why.

### HH14 · Any household: before it's public: our details out of the history
Status: [ ] waiting (Michael: when it goes public)
Depends on: HH9
Read first: [the audit](research/family-assumptions.md), D1 and D6.
- The current files first: real addresses, clinics, medicines, email addresses and account names in `src/`, `tests/`
  and `docs/` become made-up ones.
- Then the history. Rewriting it changes every commit and can't be undone for copies already made, so the choice is
  Michael's: rewrite, or publish a new repository from the cleaned files. Suggested: the new repository.
- Install and update links that work for someone who isn't us.
Energy: none.
Tests: `make lint` finds none of a private list of words, kept outside the repository.

Notes:

## Templates and Private

Design source: none of its own. Each prompt says what was found (2026-12-28) and what to do.

There are three templates: `family`, `work` and `empty`. A new Themi starts on `empty` with the website's chat, and the
Modules page picks a template by its bare name. This track adds templates for other people, and **Private**: nothing
leaves the home. Decided (Michael, 2026-12-28): Private is a switch that works with any template, not a template.
A template is a starting set, to add to freely; Private is a rule about what may be on.

Rules every TP prompt keeps:

- Private is off unless an admin turns it on, and a Themi without it works as it did: the golden files say so.
- Private is about what Themi sends out: its requests, and what its pages load. Links a person opens are theirs.
- "At home" means this machine, private and link-local addresses, and the tailnet (100.64.0.0/10). Nothing else.
- What Private stops is said where someone meets it, in plain words, with what still works. Nothing fails quietly.
- Turning Private on or off deletes nothing: linked accounts and settings are kept, unused, and the page says so.
- A template names only modules that are installed, with everything they require. It's a file in its pack, as now.
- Texts never promise more than the code checks: "Themi sends nothing outside your home", not "completely private".

### TP12 · Private: Themi's own calendar
Status: [ ] waiting (its design: the Calendar plan, with IN5 and IN6)
Depends on: IN6b
Read first: the Integrations audit's "Calendar"; the Calendar plan, once it's written.
- With no Google there's no calendar: no events on the day card or wall, no busy times, no leave times. Themi keeps one
  itself, as one more service behind IN5's hub, with events made from chat, the website and the wall.
- The Calendar plan should cover this one: whose events are, repeating ones, and sharing within the house. It may suit
  the hub's tests as their simplest real service, before CalDAV.
- A CalDAV server at home (IN9) is the other answer, and is allowed with Private on.
- `calendar` requires `google` today; that ends here if IN5 hasn't ended it.
Energy: none new: its events enter as any calendar's do.
Tests: IN1's shared calendar tests; a household with only this one, with Private on.

Notes:

### TP13 · Private: reaching someone who isn't looking
Status: proposed (2026-12-28), Michael's call after TP4
Depends on: TP4
Read first: `themi/standard/web_chat.py`, `themi/channels/{outbox,surfaces}.py`, the wall's trills (WA).
- With Private on, a message waits for an open page. Browser push isn't a way round it: it goes through Google's,
  Apple's or Mozilla's servers. That makes medicine reminders much weaker than on Telegram.
- Choices to weigh, first with a real phone of each kind:
  1. The wall says that someone has a message, without what it says. No phone needed; only works at home.
  2. A notification server at home (ntfy, for one) with its phone app. Good on Android; on iPhone, prompt delivery is
     thought to need ntfy's own outside server, so check.
  3. Browser push as a named exception, with nothing in it but "Themi has something for you".
- Until this is decided, TP4's warning stands.
Energy: whichever is built is one more way for the outbox to deliver: quiet hours, daily limits and pauses hold.
Tests: with the choice.

Notes:

## Integrations

Design source: [Themi Integrations Audit and Plan](https://claude.ai/artifact/WGUyfNa3AJu2ZT8ybCQbbA) (2026-12-28),
"the audit" below. It covers which services to add, the rules every hub keeps, the order in each area, and moving from
one service to another. Michael's answers, the same day:

- Apple and Microsoft are both wanted, Apple first (IMAP and CalDAV).
- An app password is fine: encrypted like other secrets, with the page saying Themi's own switches are the only limit.
- Each household registers its own Microsoft app, as with Google (the proposal, ticked).
- Our home has only Google Home. IN17 needs someone who runs Home Assistant before it's called done.
- Discord is wanted now, so it comes first here.

- Every proposal in the Discord, Mail and Calendar plans is agreed (all 12 questions ticked, 2026-12-28).

Which prompts need a design of their own, checked against the code the same day. The first three are written and agreed
(linked in [DESIGN_DOCS.md](DESIGN_DOCS.md)), and their prompts are split here as they say. The other two aren't
written yet:

| Design | For | Why the audit isn't enough |
| --- | --- | --- |
| Discord plan (short) | IN20b1 to IN20b4 | Slack had one. How people are paired, the server a bot has to share with them, how buttons and long messages fit |
| Mail plan | IN3a to IN4, IN8a, IN8b, IN11a, IN11b | Six modules require `gmail`, and `gmail_id` reaches spending and expense sheets. The stored message, the renamed actions with cards already waiting, and IMAP's changing numbers need settling together |
| Calendar plan | IN5 to IN6b, IN9a to IN10b, IN12 | `events.py`, `travel.py` and `calendar_moves.py` are over 6,000 lines between them. Whose id an event has, repeating events, guests and moves touch all of it |
| Accounts pages mock | IN7, IN14, IN15 | What people see and press: picking a service, app passwords, "Move to another account". The steps themselves are in the audit |
| Appliances and Home Assistant plan | IN16, IN17 | A reading for each of eight kinds of machine, what each brand can't say, and the entity picker |

The audit is enough for IN1, IN2, IN13, IN18, IN19 and IN20a.

The prefix is IN. Rules every IN prompt keeps (the audit's "Rules for every hub"):

- A hub passes on Themi's own words (a message, an event, a reading). No service's ids, labels or JSON go above it.
- A service declares what it can do. Features ask that, and never check a service's name.
- Reads merge; writes have one home. A change goes back to where the thing lives; something new goes to the one place
  the person or household chose.
- A service that's down or signed out keeps its last read and never holds up the others.
- Side effects keep their trust-tier categories, so a rule someone locked covers every service.
- Mail, invitations and feeds are data in delimited blocks, whichever service they came from.
- A household on Google sees no change until it links a second service: the golden files say so.
- A new service brings a fake in `tests/fakes` that passes IN1's shared tests, its setup guide, and a line in
  [SERVICES.md](SERVICES.md). No real calls in the default run.
- **Energy**, for every prompt: no new kind of data. Events, mail and appliance readings keep the inputs, switches and
  kinds they have. A prompt that finds otherwise answers the energy checklist first.

### IN20a · Integrations: group chats that don't assume Telegram
Status: [ ]
Depends on: nothing
Read first: the audit's "Chat"; `themi/channels/{base,channel_set,family_group,outbox}.py`.
- `ChannelSet._group` finds the household's group by looking for Telegram's `family_group` attribute, and falls back to
  the first channel. A channel says it has groups instead, and the linked group records which channel it's on.
- The existing group becomes a Telegram one in the migration. One household group, as now.
- Chat ids stay whole numbers: Discord's fit in SQLite's 64 bits. A service with other ids maps them, as Slack's
  messages do.
Energy: none.
Tests: the linked group still gets its messages and edits; with two channels that have groups, each message goes to the
group's own; a household whose group's channel is off is told, and nothing goes to another chat.

Notes:

### IN20b1 · Integrations: Discord: connecting, pairing and text
Status: [ ]
Depends on: IN20a
Read first: the Discord plan; the Slack plan, and SL1 to SL4's Notes; `themi/channels/slack*.py`.
- The module, its settings, its setup guide and Test. Themi's own small client over `httpx` and `websockets` (agreed).
- The connection: beats, resumes, backs off, and stops for good on a wrong token or refused permissions, telling an admin.
- After a fresh sign-in it reads each known chat from the last message it saw, and handles what it missed once.
- Pairing by invite code only. A stranger gets one line on how to pair (agreed), which counts towards the limit.
- Text both ways: words escaped, no pings, long text in an embed or split, a one-time value so a retry posts once.
- Message numbers from 6 billion, mapped in the module's own table.
Energy: none.
Tests: `tests/fakes/discord_api.py`; resume, fresh sign-in, a wrong token, missed messages handled once, a stranger, long text.
Needs: a Discord bot token, for one real try: reactions in direct messages, typing, how soon commands appear.

Notes:

### IN20b2 · Integrations: Discord: buttons, edits and commands
Status: [ ]
Depends on: IN20b1
Read first: the Discord plan's "Messages, buttons and limits".
- Buttons, with taps acknowledged within 3 seconds and before any work. "That one isn't yours" is a line only they see.
- Edits, and slash commands made from the same menu as Telegram's.
Energy: none.
Tests: the 3-second answer, someone else's button, an old button, a retry that posts once.

Notes:

### IN20b3 · Integrations: Discord: pictures, files, voice and reactions
Status: [ ]
Depends on: IN20b1
Read first: the Discord plan's "Messages, buttons and limits".
- Pictures with their words and buttons on one message; files and voice messages downloaded as they arrive, the link
  never kept; reactions in, and the 👀 out if Discord allows it in a direct message.
Energy: none.
Tests: an expired link, a file too big, a caption with buttons, a reaction taken back.

Notes:

### IN20b4 · Integrations: Discord: the household's group
Status: [ ]
Depends on: IN20a, IN20b1, IN20b2
Read first: the Discord plan's "The household's group".
- `/familygroup` in a server channel makes it the group, after a yes if there's a Telegram one already.
- Themi reads commands and messages that mention it there, and nothing else (agreed).
- Who's in it is the paired people who can see the channel.
Energy: none.
Tests: talk that isn't for Themi never handled or logged, a person who can't see the channel, replacing a Telegram group.

Notes:

### IN1 · Integrations: shared tests for every mail and calendar service
Status: [ ]
Depends on: nothing
Read first: the audit's "The shared shape", "Email" and "Calendar"; `tests/fakes/{gmail_api,gcal_api}.py`.
- One set of tests a mail service must pass (what changed, fetch, mark read, archive and undo, label, send, link) and one
  for a calendar (list, read a range, add, change, delete, move, a retry that doesn't make it twice).
- They run now against today's Gmail and Google Calendar code and fakes, through a thin adapter in the tests.
- What a service can't do is declared, and its test is then skipped by that declaration, never by its name.
- Fill gaps in today's behaviour tests that IN3 to IN6 will lean on. No code in `src/` changes.
Energy: none.
Tests: this prompt is the tests.

Notes:

### IN2 · Integrations: accounts that aren't only Gmail
Status: [ ]
Depends on: IN1
Read first: the audit's "Connections", "Accounts" and "Risks"; `themi/storage/{db,migrations}.py`, `themi/accounts/`.
- The migration runner can rebuild a table with foreign keys off, and runs SQLite's foreign key check before it commits.
  Without it, rebuilding `linked_accounts` deletes the rows of 17 tables.
- `linked_accounts` rebuilt with an open list of services, the kind of sign-in, and its uses (mail, calendar and so on),
  each with its own switch. Row ids stay. Existing rows get the uses their permissions already allow.
- Where each reader left off goes in its own table, a row per connection and use.
- A retired state: no longer read or written, everything learned kept. Unlinking still deletes.
- Linking Google no longer requires Gmail: a calendar alone is allowed.
- `devices` rebuilt the same way, so its list of brands is open too. If that's too much for one session, it's IN2b.
Energy: none.
Tests: on a copy of a full database, the row counts of every table that points at either one are the same before and
after; a failed check rolls back; a backup is taken first; retired and unlinked; a calendar-only Google account.

Notes:

### IN3a · Integrations: the mail hub, with Gmail behind it
Status: [ ]
Depends on: IN2
Read first: the Mail plan's "The mail hub", "What a service provides" and "Stored mail".
- The hub in the core (`src/themi/mail/`), a service's eight calls, what it says it can do, and the four errors.
- The migration renames `gmail_id` to `service_id` in place, and adds `in_inbox`, `unread`, `tab` and `copy_of`.
- `GmailSync`'s scheduling, backing off, "link again" and telling the features move to the hub. Gmail registers with it.
- No code outside the hub and its services reads the labels or a service's id; a check keeps it so.
Energy: none.
Tests: IN1's shared tests through the hub; the migration on a copy of a full database; golden files unchanged.

Notes:

### IN3b · Integrations: features that require mail, and the same message twice
Status: [ ]
Depends on: IN3a
Read first: the Mail plan's "Modules" and "The same message twice".
- The six modules that require `gmail` require `mail`, which is on whenever a mail service is. A saved module list with
  `gmail` in it gains `mail` by itself.
- The same Message-ID, sender and subject in two of a person's accounts is one message: stored with `copy_of`, sorted and
  announced once, for two Gmail accounts too (agreed).
Energy: none.
Tests: an old module list upgrades; a message in two inboxes; a copied Message-ID from another sender is still announced.

Notes:

### IN4 · Integrations: mail actions, buttons and wording for any service
Status: [ ]
Depends on: IN3b
Read first: the Mail plan; the audit's "Email".
- `gmail.archive`, `gmail.send_reply` and the rest become `mail.*`. The old names keep working, for cards already waiting
  and rules already saved.
- [Open in Gmail] becomes "Open in" the right app, or Themi's own page with the message where there's no web link.
- Labels, tabs and undo shown only where the service has them.
Energy: none.
Tests: a card made before the change still acts; a locked rule still holds; a service with no web link; Gmail's wording
unchanged.

Notes:

### IN5 · Integrations: the calendar hub, reading
Status: [ ]
Depends on: IN2
Read first: the Calendar plan; the audit's "Calendar"; `themi/core/calendar_view.py`, `themi_google/connectors/gcal/`.
- Google's reading and parsing move behind the hub and keep filling `calendar_entries`, so travel, the day summary, the
  wall and the energy model aren't edited.
- The same event in two services is known by its UID and shown once; pairs without one still go to the "same event
  twice" question.
Energy: none: entries reach the energy model as they do now.
Tests: IN1's shared tests; golden files unchanged; one UID from two services; one service down.

Notes:

### IN6a · Integrations: the calendar hub, writing
Status: [ ]
Depends on: IN5
Read first: the Calendar plan's "Whose id an event has" and "Guests, and moving between calendars"; `themi_google/events.py`.
- `calendar_written`: one row for each event Themi made, filled from the three tables that know them now.
- Adding with Themi's key, changing only what was asked with the version read, and deleting, through the hub.
- A waiting row in `themi_events` holds its key, not an empty id.
- Where a service may write to guests by itself, always a card first, whatever the trust tier (agreed).
Energy: none.
Tests: an answer lost after adding makes one event; two events waiting at once; a service that picks its own ids; someone else's change in between; guests.

Notes:

### IN6b · Integrations: copies, moves and task blocks through the calendar hub
Status: [ ]
Depends on: IN6a
Read first: the Calendar plan's "Where it's kept" and "Moving"; `themi_google/{calendar_moves,calendar_copies,calendar_twins,task_blocks}.py`.
- Copies, twins, moves, task blocks, upkeep and the household calendar go through the hub, and read `calendar_written`.
- A move outside one Google account is a copy, a check and a delete, and only for an event without guests.
- "This and the ones after" stays Google's only (agreed).
Energy: none.
Tests: a move as copy, check, delete; a move stopped halfway; golden files unchanged.

Notes:

### IN7 · Integrations: the Accounts page for any service
Status: [ ] waiting (its design: the Accounts pages mock)
Depends on: IN2
Read first: the audit's "Connections" and "Decisions and risks".
- Pick a service, sign in or enter an app password, choose its uses. The page says what an app password allows, and that
  Themi's switches are the only limit on it.
- Signed out, wrong password and revoked are told apart, with what to do. Apple revokes every app password when the
  Apple password changes.
Energy: none.
Tests: each kind of sign-in; one use switched off; secrets encrypted and out of the logs; a revoked password.

Notes:

### IN8a · Integrations: IMAP: linking and reading
Status: [ ]
Depends on: IN4, IN7
Read first: the Mail plan's "IMAP and SMTP".
- One service with iCloud, Fastmail and Yahoo filled in, and others typed in. The inbox only (agreed).
- IMAPClient in a worker thread (agreed): pin a release that has had time to settle, and record it under "Fixed technical
  choices".
- One reader turns a raw email into Themi's shape; Outlook uses it too.
Energy: none.
Tests: a fake IMAP server passing IN1's reading tests; the server renumbers its mail; mail read or filed elsewhere.
Needs: an iCloud or Fastmail account, for one real try.

Notes:

### IN8b · Integrations: IMAP: archiving, replying and forwarding
Status: [ ]
Depends on: IN8a
Read first: the Mail plan's "Archiving and sending".
- Archive and put back by the server's move command, finding the new number. Replies and forwards over SMTP, with a copy in
  Sent if the provider didn't file one.
Energy: none.
Tests: a move with no new number given, no archive folder, another app moving the message first; one reply after a stop.

Notes:

### IN10a · Integrations: calendar links in (ICS)
Status: [ ]
Depends on: IN5
Read first: the Calendar plan's "Repeating events" and "Calendar links in".
- A calendar by its link, read only: whose it is, and whether it's their own plans or just to see, asked with no default
  (agreed). Only their own plans count as busy.
- The repeating-event reader IN9a uses, on `icalendar` and `recurring-ical-events` (agreed): record them under "Fixed
  technical choices".
- The link is encrypted, addresses inside the home are refused, and the file has limits.
Energy: none.
Tests: a link that stops answering keeps its last read; huge; repeating every second; into the home network, or redirected there; a clock change with one date skipped and one moved.

Notes:

### IN10b · Integrations: Themi's calendar as a private link
Status: [ ]
Depends on: IN6a
Read first: the Calendar plan's "Themi's calendar out".
- A long random link an admin makes and can replace. "Busy" until an admin chooses titles (agreed). Medicine, health and
  private events are never in it. The link stays out of the logs.
Energy: none.
Tests: a replaced link stops working; private events stay out; Themi knows its own events when they come back.

Notes:

### IN9a · Integrations: CalDAV: finding calendars and reading
Status: [ ]
Depends on: IN7, IN10a
Read first: the Calendar plan's "CalDAV, calendar links and Outlook"; the audit's "Risks".
- First, one real iCloud account: its calendar address isn't published. Stop if it can't be found.
- Finding the calendars and reading them, with IN10a's reader for repeating events. The password only goes to the
  provider's own addresses. Themi's own client over `httpx`.
Energy: none.
Tests: a fake CalDAV server passing IN1's reading tests; a redirect elsewhere never gets the password.
Needs: an iCloud account with an app password.

Notes:

### IN9b · Integrations: CalDAV: writing
Status: [ ]
Depends on: IN6b, IN9a
Read first: the Calendar plan's "Changing one that repeats" and "Guests, and moving between calendars".
- Add, change and delete, one date or the whole series. Guests always mean a card.
Energy: none.
Tests: IN1's writing tests; two people changing one event; a file the server rewrote.

Notes:

### IN11a · Integrations: Microsoft sign-in, and reading Outlook mail
Status: [ ]
Depends on: IN4, IN7
Read first: the Mail plan's "Outlook"; the audit's "Risks".
- First, a real send from a personal Outlook.com account: one unconfirmed report says those are rejected as spam. The
  result goes in Notes, and sending is left out of IN11b if it's so.
- Sign-in with the household's own Microsoft app, its guide, and a word to an admin a month before its secret runs out.
- Reading what changed in the inbox, with ids that last. Mail marked "other" is treated like a Gmail tab.
Energy: none.
Tests: a fake Graph passing IN1's reading tests; the sign-in renewed and revoked; an expired place in the changes.
Needs: a Microsoft app and an Outlook.com account.

Notes:

### IN11b · Integrations: Outlook's mail actions
Status: [ ]
Depends on: IN11a
Read first: the Mail plan's "Outlook".
- Mark read, archive, put back, reply and forward, and [Open in Outlook].
Energy: none.
Tests: IN1's mail tests in full; one reply after a stop between sending and noting it.

Notes:

### IN12 · Integrations: Outlook calendar
Status: [ ]
Depends on: IN6b, IN11b
Read first: the Calendar plan; the audit's "Calendar".
- Reading over Themi's date range, and writing, through the hub. Outlook expands repeating events and picks its own ids.
Energy: none.
Tests: the fake Graph passing IN1's calendar tests; a household with a Google, an iCloud and an Outlook person together.
Needs: the account from IN11.

Notes:

### IN13 · Integrations: contacts from Outlook and CardDAV
Status: [ ]
Depends on: IN9b, IN11b
Read first: the audit's "Documents, music, contacts and maps"; `themi_google/contacts.py`.
- A small interface (search, a number for a name), with Google, Outlook and CardDAV behind it. A person with several
  gets one answer, without the same person twice.
Energy: none.
Tests: each source; the same contact in two; one source down.

Notes:

### IN14 · Integrations: move mail to another account
Status: [ ] waiting (its design: the Accounts pages mock)
Depends on: IN8b (or IN11b: either will do)
Read first: the audit's "Moving from one service to another".
- The guided page, for mail: both linked, urgent senders, noise choices and expected emails copied across, new things
  pointed at the new account, the check, going back, then retiring the old one.
- Old mail isn't moved, and the page says so.
Energy: none.
Tests: a scenario of a move from Gmail to iCloud and back; nothing announced twice; the retired account's history found.

Notes:

### IN15 · Integrations: move a calendar to another account
Status: [ ] waiting (its design: the Accounts pages mock)
Depends on: IN9b, IN14 (or IN12 in place of IN9b)
Read first: the audit's "Moving from one service to another".
- The same page, for calendars. Upcoming events Themi can write are copied; what it left alone is listed, starting with
  events other people organized or were invited to.
- Themi's records follow each event to its new id. Copies come off the old calendar only on a separate yes.
Energy: none: the same event keeps one entry.
Tests: a move stopped halfway carries on without doubles; guests hear nothing; repeating events; going back.

Notes:

### IN16 · Integrations: one reading per kind of machine
Status: [ ] waiting (its design: the Appliances and Home Assistant plan)
Depends on: IN2
Read first: the audit's "Appliances"; `themi_home/{appliances,laundry,dishwasher,vacuum,feeders}.py`.
- Each kind of machine gets a reading in plain terms, and each brand's connector translates into it. The brand branches
  in `appliances.py` go.
- Who a device is read from is a choice kept on its row. Oven heat is still confirmed by a person every time.
Energy: none: readings keep the kinds they have.
Tests: every brand's fake gives the same words as today; a machine that can't report something; golden files unchanged.

Notes:

### IN17 · Integrations: Home Assistant
Status: [ ] waiting (its design: the Appliances and Home Assistant plan)
Depends on: IN16
Read first: the audit's "Appliances".
- A local address and a token; an admin picks which entities matter and what each is. Themi doesn't import the whole house.
- A machine linked both ways is read from the one source the admin chose. Changing it keeps its row, history and chores.
- Presence, motion and sleep data are left out: each would need its own plan and energy checklist.
Energy: none, for the reason above.
Tests: a fake Home Assistant; an entity that disappears; a change of source; Home Assistant down.
Needs: a household that runs Home Assistant, to try it. Ours has only Google Home, so it stays `[~]` until one has.

Notes:

### IN18 · Integrations: one voice inbox (Google Tasks, Todoist, Microsoft To Do)
Status: [ ]
Depends on: IN7 (and IN11b for Microsoft To Do, which waits for it alone)
Read first: the audit's "Tasks, lists and groceries"; `themi_google/google_tasks.py`.
- One interface with two calls: what's new, and it's handled. Google Tasks behind it first, then Todoist, then To Do.
- The words an item reaches the agent in no longer assume a Google speaker.
Energy: none.
Tests: each service's fake; an item is handled once though its delete failed; two services on for one person.
Needs: a Todoist account, for one real try.

Notes:

### IN19 · Integrations: one grocery sync engine, with Todoist and To Do
Status: [ ]
Depends on: IN18
Read first: the audit's "Tasks, lists and groceries"; `themi_home/keep_groceries.py`,
`themi_home/connectors/ourgroceries/mirror.py`.
- "Themi's list wins" is written twice. One engine keeps it, and each app brings its small client: OurGroceries (one list
  for the household) and Keep (one per person, whose writes can be dropped) keep how they differ.
- Then Todoist and Microsoft To Do lists (To Do waits for IN11).
Energy: none.
Tests: the two mirrors' tests pass unchanged on the engine; three apps on one list settle without echoing each other.

Notes:

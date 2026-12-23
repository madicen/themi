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
| DC14 | Day card: each calendar in its person's colour | Day card | [ ] |
| DC15 | Day card: the key, tinted labels and the leave chip | Day card | [ ] |
| WS1 | Website pages: the shared pieces | Website pages | [ ] |
| WS2 | Website pages: Home | Website pages | [ ] |
| WS3 | Website pages: Tasks | Website pages | [ ] |
| WS4 | Website pages: Lists | Website pages | [ ] |
| WS5 | Website pages: Week | Website pages | [ ] |
| WS6 | Website pages: Chat | Website pages | [ ] |
| WS7 | Website pages: Talks | Website pages | [ ] |
| WS8 | Website pages: My AI | Website pages | [ ] |
| WS9 | Website pages: Accounts | Website pages | [ ] |
| WS10 | Website pages: Trust tiers | Website pages | [ ] |
| WS11 | Website pages: Family and Children | Website pages | [ ] |
| WS12 | Website pages: Rules and memory | Website pages | [ ] |
| WS13 | Website pages: Running on empty | Website pages | [ ] |
| WS14 | Website pages: Maintenance | Website pages | [ ] |
| WS15 | Website pages: Spending and Takeout | Website pages | [ ] |
| WS16 | Website pages: Safeway | Website pages | [ ] |
| WS17 | Website pages: Trips | Website pages | [ ] |
| WS18 | Website pages: Guides | Website pages | [ ] |
| WS19 | Website pages: Emails to archive | Website pages | [ ] |
| WS20 | Website pages: Usage and Development | Website pages | [ ] |
| WS21 | Website pages: the README, the guides and pictures | Website pages | [ ] |
| FL1 | Flights: the module, AirLabs and following a flight | Flights | [ ] |
| FL2 | Flights: the watcher | Flights | [ ] |
| FL3 | Flights: timing a pickup | Flights | [ ] |
| FL4 | Flights: the pickup on the wall | Flights | [ ] |
| FL5 | Flights: finding flights in email and the calendar | Flights | [ ] |
| FL6 | Flights: departures and drop-offs | Flights | [ ] |
| FL7 | Flights: Trips | Flights | [ ] |
| FL8 | Flights: learning the times | Flights | [ ] |
| FL9 | Flights: adsb.lol for the last half-hour | Flights | [ ] |
| FL10 | Flights: FlightAware as a source | Flights | deferred |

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
- 22 Dec: Michael has done a real fill and checkout, and does another on 23 Dec. What the Pi recorded:
  the last fill job is 31 Oct (job 2, before SG5 to SG9 on 9 Dec), `safeway_checkouts` and `safeway_picks`
  are empty, and the helper (token 3) was last seen 10 Dec. So none of the checks above is on record yet.
  For the 23 Dec run: start the fill from Themi (the list, so a job is made), reload the 0.4.0 extension
  first, and afterwards check that `safeway_jobs` has the job, `safeway_checkouts` the snapshot, and
  record the checkout page's address in NOTES.md.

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

## Day card

On 2026-12-22 Michael chose version A of the morning picture in the interactive mock, Themi
website: the rest of the pages, and the morning picture
(https://claude.ai/artifact/P6HQFSZhMiNsSpwSgLJvGU, a design canvas, read with the artifact
tools; its "morning" page). It is the design source for DC14 and DC15, with the Day Card Plan
for everything the mock doesn't change.

What's wrong today: every family event's title ends "(on the … calendar)", Michael's end
"(Michael)", so long titles are cut off and the same words are read over and over; and there are
only two colours, blue for yours and the family's alike and purple for the partner's.

Agreed with Michael while it was drawn:

- Each event takes its calendar's colour, the same as the wall's columns: a person's calendar
  their colour (Erin green, Michael rose in the demo), one read by more than one person the
  family's purple with the wall's house mark. One person keeps one colour on everyone's picture.
- The colours are the household's wall colours, so changing someone's colour (on Wall frames,
  and on Family after WS11) changes the picture too.
- A small key under "Your calendar" replaces the names in the titles. Titles are drawn bare.
- The morning message's text keeps naming the calendar where text is all there is.
- Version B (a lane for each calendar) was not chosen.

### DC14 · Day card: each calendar in its person's colour
Status: [ ]
Depends on: DC13
Read first: the mock's "For building it" note; `day_card.py` (`THEMES`, `events()`, `Kind`);
`day_summary.py` around `_shared_calendars()` and `whose`; `themi_home/wall_columns.py`
(`TONES`, `DEFAULT_TONES`, `WallColumns.layout`); `wall.css`'s `.tone-*`; `core/services.py`.
- The household's colours as a core service: whose colour is whose (a person, and Together),
  with each tone's light and dark colour for pictures. The Home module fills it from
  `WallColumns`; without Home it's the wall's defaults by the household's order, so the picture
  looks the same as before any choice. The core never reads `wall_columns`.
- An event on the card knows its calendar's owner, or that it's shared (read by more than one
  person). `day_summary` passes that instead of writing it into the title for the picture; the
  message's text keeps its words.
- `THEMES` gets the tones (p0 to p6, family) in light and dark, from `wall.css`, and an event
  is drawn in its tone. Held time stays dashed grey; the travel lead-in takes its event's tone.
- Golden files change: the busy cards (titles lose their suffixes, the colours change). Say so
  in the commit.
Energy: none. The same events, coloured by whose they are; no new data stream or outbox kind.
Tests: a family event and a partner's event with bare titles and their tones; a chosen colour on
Wall frames reaches the picture; no Home module (`test_absent_modules`) gives the default
colours; dark; the message's text still names the calendar; no energy and no red (the existing
test).

### DC15 · Day card: the key, tinted labels and the leave chip
Status: [ ]
Depends on: DC14
Read first: the mock's DayCard and DayCardDark boards and the version A note; `day_card.py`'s
layout; `tests/pictures/readme.py`.
- A key under "Your calendar": a swatch and name for each calendar on today's card (the house
  mark for the family's). Only the calendars with something on today. The all-day row carries
  the house mark too.
- Labels sit on a light tint of their tone, and the time is written in the tone.
- The drive before an event is a striped lead-in; "leave 1:20" is a chip in the wall's
  out-the-door colour (#a8380a on #fbe6dc light, the wall's dark ones in dark).
- The weather panel is tinted for the weather (rain #E3EDF8; the rest from the Weather plan's
  kinds), dark too. The meters footer stays as it is.
- The layout room the mock took: the weather panel shorter, so the key fits without crowding
  the timeline. Nothing runs off the card with six events and a long title.
- `docs/images/day-card.png` and `-dark.png` again (`make pictures ONLY=day-card`). Look at
  them against the mock before committing.
Energy: none. Drawing only.
Tests: the key lists only today's calendars, in the wall's order; a day of only your own events
has a key of one (or none: as the mock has it); labels' tint and time colour; the leave chip;
rain's tint; goldens updated (said in the commit); the docs' pictures check.

## Website pages

On 2026-12-22 Michael asked for the pages not yet reworked to be brought up to Recipes, Modules
and Settings: a pass on how each looks and one on how easy it is to use. The interactive mock,
Themi website: the rest of the pages, and the morning picture
(https://claude.ai/artifact/P6HQFSZhMiNsSpwSgLJvGU, a design canvas, read with the artifact
tools), is the design source for the WS prompts. Each page's board has a teal "UI pass" note and
an orange "QoL pass" note under it: the prompt's bullets are those notes, and the board shows
the rest. The look is the Recipes and Modules pages' (`themi.css`, `module_group.html`,
`home/recipes.css`): cards with 14px corners, tiles, pills at least 44px tall.

Agreed with Michael while it was drawn:

- One person has one colour everywhere: the wall, the morning picture (DC14), Home's Today,
  Accounts' calendars, Family. It is picked on Family (WS11) as well as on Wall frames.
- The week page gets no colour scale: colouring Themi's words by how good they are would be an
  energy score in disguise. Only quiet hours and busy times are greyed, a first guess dashed.
- "Was due" is amber with its date, never red.
- A tick or a move has Undo in a toast rather than a confirm first.
- Each page works on a phone at 390px (the mock's phone boards), and in dark.

Every WS prompt: look at the page in a browser, wide and phone, light and dark, against its
board; old addresses and forms keep working, or go to the new ones; signed out and not an admin
as they were; a module's page whose module is off isn't reached (`test_absent_modules`). Tests
that asserted the old markup are changed to assert the new, and the commit says which.

### WS1 · Website pages: the shared pieces
Status: [ ]
Depends on: RC12, MP14
Read first: the mock's Home, Tasks and Tiers boards; `base.html`, `_page.html`, `_row.html`,
`_tile.html`; `themi.css`.
- A page head: the title, one line under it, and the page's main action on the right.
- A segmented control (one choice of a few, a link or a radio each, no script needed), used for
  group-by and filters.
- A round tick for done, and an Undo toast after it (and after a move or a switch): the change
  is made at once, and Undo puts it back. Without script, the page reloads with the toast.
- A find box that filters the list in place, and works without script as a search.
- Chips (status, count, "Was due"), a banner (with up to two actions), and a fold for "Recently"
  and the like, each a small template or class.
- The pieces go in `themi.css` and small templates, each used by the pages after this one.
Energy: none. Pieces of pages.
Tests: each piece on a test page; Undo puts a tick back, twice is harmless, and an old Undo
doesn't undo something newer; the find box without script; keyboard reach and labels; 390px.

### WS2 · Website pages: Home
Status: [ ]
Depends on: WS1, DC14
Read first: the mock's Home and PhoneHome boards; `dashboard.html` and `dashboard/`; the
dashboard's route; `Waiting` and `Panel` in `modules/web.py`.
- UI: a greeting with the date and one line on the day (what wants a yes, what's on your list,
  the weather), instead of "Hi Erin". Two columns: what needs you on the left, what's happening
  on the right. Today is a list in each calendar's colour (DC14's service), with a link to the
  morning picture. Waiting-on-you cards have an icon in their module's colour and the words
  Themi would send.
- QoL: one box at the top adds a task or asks Themi (to chat, as a message would). Answer
  Themi's questions on the card (Send it / Change it / Not now), and the card says what
  happened. Round ticks with Undo. Groceries: add from Home, see what's on it, fill the Safeway
  cart (when Safeway is on). Around the house rows carry their action (Washer: "Emptied it").
  Recently folds away.
- The greeting's line never shows an energy score or a word ranked by energy.
Energy: none. The box sends what a chat message would; answers go through the trust tiers as the
buttons in Telegram do. No new data stream or outbox kind.
Tests: the line on the day (nothing waiting, a list, no weather module); a question answered on
the card goes through `autonomy.stage`; the box makes a task or a chat message; ticks with Undo;
Groceries without Safeway; Today's colours; a scenario: Erin opens Home and says yes to one.

### WS3 · Website pages: Tasks
Status: [ ]
Depends on: WS1
Read first: the mock's Tasks and PhoneTasks boards; `tasks.html`, `_task_row.html`,
`_task_done.html`; the tasks routes.
- UI: grouped by when (Was due, Today, This week, Later, No date) with counts. Group-by is a
  segmented control. "Was due" is an amber chip with the date. A shared task shows the other
  person's initial, not a sentence.
- QoL: add from the top, and Themi says the date it heard ("Due Fri 25 Dec") before Add. Tick
  with Undo. A task opens in place: its steps to tick, its history, and put it off (Tomorrow,
  Next week, a day). Mine / Shared filter. What you added for someone else folds away at the
  bottom.
Energy: none. The same tasks; putting one off is what Telegram's "later" does. No new stream.
Tests: each group with its count; the date heard, and none; a step ticked; put off to each
choice; the filter; the fold; Undo; a scenario: a task added from the page with a date.

### WS4 · Website pages: Lists
Status: [ ]
Depends on: WS1
Read first: the mock's Lists and PhoneLists boards; `lists.html` and its routes.
- UI: lists down the side, the open list beside them (on a phone, one then the other with
  "‹ All lists"). Each list card says what's left and whether it's just yours or on the wall.
  Groceries are grouped by where they usually come from.
- QoL: the add box at the top of the open list. A tick moves an item into a folded "Ticked"
  with Undo, and "Clear the ticked ones". Each item says why it's there ("for Lasagna", "from
  your tasks"). Fill the Safeway cart from the list (when Safeway is on). Someday items are one
  quiet line.
Energy: none.
Tests: the side and the open list, and the phone's two steps; why an item is there; ticked,
Undo, cleared; groceries by where from; without Safeway.

### WS5 · Website pages: Week
Status: [ ]
Depends on: WS1
Read first: the mock's Week board; `week.html`; `energy/week.py` (`WEEK_WORDS`); the week's
feedback route.
- UI: a grid, days across and morning, afternoon, evening down, each cell in Themi's own words.
  No colour scale; only quiet hours and busy times greyed, a first guess dashed. Good moments
  are chips.
- QoL: tap a cell to answer "Usually better / Usually harder / That's right" there; the cell
  changes to what you said. "What it notices" links to its Settings row.
- Nothing on the page is a number or a colour ranked by energy.
Energy: none new. The answers are the feedback the row's buttons give today, by the same route.
Tests: the grid's words; no score and no ramp (a test like the day card's); an answer changes
the cell and is recorded as before; quiet and busy greyed; the first guess dashed; 390px.

### WS6 · Website pages: Chat
Status: [ ]
Depends on: WS1
Read first: the mock's Chat and PhoneChat boards; `chat.html`, `_chat_log.html`; the website
chat prompts' notes (WC).
- UI: bubbles, days marked, Themi's buttons inside its message, a rounded composer that stays at
  the bottom. Thumbs and Reply quietly under each of Themi's messages.
- QoL: suggestions above the composer (What's on tomorrow?, Add to groceries…, Think something
  through). Enter sends, Shift and Enter for a new line, said under the box. Reply from any
  message, with "Don't reply" to cancel. Search the chat. "Themi is writing…" after you send.
Energy: none. The same chat.
Tests: Reply and its cancel; the search; the suggestions fill the box, not send; Enter and
Shift-Enter in a real Chrome; buttons inside a message still act.

### WS7 · Website pages: Talks
Status: [ ]
Depends on: WS1
Read first: the mock's Talks board; `talks.html`; the CV prompts' notes on talk records.
- UI: each talk a card: topic, when, where it stands in one line, a status chip (Going on,
  Paused, Done). Open: Options (the chosen one marked), what's Settled and the Next steps, side
  by side.
- QoL: filter by status. Next steps are tickable. "Pick it up in chat" and "Mark it done" on the
  card. "Think something through" starts one without knowing /think.
Energy: none.
Tests: the filter; a next step ticked and kept; picking it up opens chat on that talk; done;
starting one from the page.

### WS8 · Website pages: My AI
Status: [ ]
Depends on: WS1
Read first: the mock's My AI board; `ai.html`, `_test_result.html`; `ai/settings.py`.
- UI: AI services are cards with their status (Working, Not reachable) and the key's last
  letters. Where each job goes is a table: job, first choice, if that fails, grouped by kind.
- QoL: "Test it" on each says how fast it answered, or that it didn't. A banner names jobs with
  nothing set, and fixes them in one press. Adding a service is one tile; picture limits are one
  line with Change.
- Keys are never shown beyond their last letters, nor logged.
Energy: none.
Tests: the test's time and its failure (fakes, no network); the banner and its fix; a key's last
letters only; the table's groups.

### WS9 · Website pages: Accounts
Status: [ ]
Depends on: WS1, DC14
Read first: the mock's Accounts board; `accounts.html`, `accounts/`, the Google module's
`accounts/google.html`; `AccountsSection`.
- UI: a summary line at the top ("everything's connected except the fridge"). Each Google
  account is a card; its calendars, expected emails and the cookbook are three tiles inside it.
  Household connections are a grid of tiles with their status.
- QoL: a broken link says so, with "Link it again" right there. Calendars Themi reads open in
  place, each with on/off and its colour (DC14's), with a link to Family to change it. Watching
  the inbox is a tick; time-sensitive senders are one line.
Energy: none.
Tests: the summary line with nothing broken, one, several; a broken link's button; a calendar
turned off and on; the colour shown is the wall's; without the Google module.

### WS10 · Website pages: Trust tiers
Status: [ ]
Depends on: WS1
Read first: the mock's Tiers and PhoneTiers boards; `tiers.html`; `autonomy/`.
- UI: each kind of action is a row with a two-way switch (Asks first / Automatic, or "Automatic
  for me" for your own things); what always asks has a lock. A paused one is a banner at the
  top with the reason.
- QoL: switch without opening the row, with Undo. Filter: All, Automatic, Asks first, Paused;
  and find. "Make it automatic again" on the paused banner.
- A switch is the same change the page makes today, kept by the trust tiers' own methods.
Energy: none.
Tests: a switch and its Undo; a locked one can't be switched; the filter and find; the banner and
its button; not an admin as before.

### WS11 · Website pages: Family and Children
Status: [ ]
Depends on: WS1, DC14
Read first: the mock's Family, PhoneFamily and Children boards; `family.html`, `children.html`;
`themi_home/web/wall_frame_pages.py`; the Children Master Plan's "Rules every children's plan
keeps".
- Family UI: people are cards with an avatar in their colour and chips (Admin, On Telegram, Not
  on Telegram yet). Children link to their page. The household's name, time zone and address at
  the bottom.
- Family QoL: the invite code big, with Copy and how long it lasts. Pick each person's colour
  here, through DC14's service (the same choice as Wall frames; not shown without Home). Time
  zone as a place name.
- Children UI: the child's card: avatar, age, pronouns, guardians and her stage as a chip. Her
  pages (routines, daycare, stories, milestones) are tiles.
- Children QoL: "On her own" and the next stage said plainly (nothing turns on by itself).
  Pronouns and name changed in place. Guardians and removing her fold away together.
- Words about a child come from `spoken(child)`, never a fixed "she".
Energy: none.
Tests: a colour picked on Family shows on Wall frames and the picture; the invite's Copy and
lifetime; the time zone's place name round trip; a child with he/him and they/them; the stage
words; without Home.

### WS12 · Website pages: Rules and memory
Status: [ ]
Depends on: WS1
Read first: the mock's Rules board; `knowledge.html`; the rules, memory, places and journal
routes.
- UI: Rules, Memory, Places and Journal as tabs with counts, instead of one long page. A draft
  from chat is a banner with Lock it in / Set it aside.
- QoL: pin and unpin a memory in one press. Find works across the tab; the journal's search says
  what to try. Places say parking minutes and how early in one line.
Energy: none.
Tests: each tab and its count; old anchors go to their tab; the draft banner's two actions; pin;
find in each tab; a place's line (PW's numbers).

### WS13 · Website pages: Running on empty
Status: [ ]
Depends on: WS1
Read first: the mock's Empty board; `running_on_empty.html`; the burnout prompts' notes (BO).
- UI: the plan as four cards: Still comes to you, Goes to the partner, A shorter version, Can
  wait, each with its colour and count. One line on top sums up a burnout day.
- QoL: "Move" on any item sends it to another card in one tap, with Undo. Add something to any
  card. What comes to you when the partner is running on empty is right below.
- The partner's name and pronouns through `spoken`. Medicine and dated things stay where BO put
  them (they can't be moved to Can wait).
Energy: none. The plan as kept today.
Tests: a move and its Undo; what can't be moved; adding to a card; the summing-up line; the
partner's side.

### WS14 · Website pages: Maintenance
Status: [ ]
Depends on: WS1
Read first: the mock's Upkeep and PhoneUpkeep boards; `maintenance.html` (Home module).
- UI: grouped by Due now, Coming up, Later this year. Who looks after it is an avatar; the
  months it's done in are a small strip of 12.
- QoL: "Done today" on the row for what's due, without opening it. Open: steps, the last times
  with their notes, a note for next time, Not this week, Change it.
Energy: none.
Tests: the groups at a frozen date; Done today with Undo; a note for next time kept and shown
next time; Not this week.

### WS15 · Website pages: Spending and Takeout
Status: [ ]
Depends on: WS1
Read first: the mock's Spending, PhoneSpending and Takeout boards; `spending.html`,
`takeout.html`; the expense sheets prompts' notes (EX).
- Spending UI: a month switcher, then two tiles: takeout against its budget (with a bar), and
  your business total. What was spent is a table.
- Spending QoL: "For work" is a tick on your own rows. Filter: All, Food, For work, Mine. A
  missing receipt is a banner with Add it / It had none. Download as CSV on the tile.
- Takeout UI: what's left this month at the top. Favourites are cards with what to order and
  roughly what it comes to.
- Takeout QoL: each says whether it fits what's left. Open on DoorDash and Copy the order side by
  side. When it's offered is three plain fields.
- Only your own rows can be ticked for work.
Energy: none.
Tests: the month switch; the for-work tick on yours and not on another's; the filter; the
receipt banner; the CSV; a favourite that fits and one that doesn't.

### WS16 · Website pages: Safeway
Status: [ ]
Depends on: WS1
Read first: the mock's Safeway board; `safeway.html`; the SG prompts' notes.
- UI: the helper's state as one row: where it's connected, when it last checked in, its last
  fill. What the cart buys and own search words as tabs.
- QoL: find an item. Always this one / Not this one / Search for something else on the open
  row. Merging is "The same thing as…" on the item, not two blank boxes at the bottom.
Energy: none.
Tests: the state row (never checked in, checked in, a fill); each choice on a row kept as
today's forms keep it; merging from the item; find.

### WS17 · Website pages: Trips
Status: [ ]
Depends on: WS1
Read first: the mock's Trips board; `trip_setup.html`; the trips prompts' notes (VA).
- UI: the next trip is a banner with when getting ready starts. House jobs are columns by day
  before leaving, each job a card with who, any condition, and whether it ticks itself.
- QoL: packing is each person's list side by side. The pet sitter tab has the wall's checklist
  and "will it last?" with Add it to groceries.
Energy: none.
Tests: no trip, one trip; the jobs by day; packing per person; "will it last?" adds to groceries.

### WS18 · Website pages: Guides
Status: [ ]
Depends on: WS1
Read first: the mock's Guides board; `guides.html` (core and Home); `modules/guides.py`.
- UI: guides down the side, the open one beside it. A chart guide is drawn as a table, not
  monospaced text.
- QoL: Ask Themi about it, and Edit. It says where it was read from and which line was hard to
  read. Find a guide.
Energy: none.
Tests: a chart guide as a table; the hard line shown; Ask opens chat about that guide; find.

### WS19 · Website pages: Emails to archive
Status: [ ]
Depends on: WS1
Read first: the mock's Noise and PhoneNoise boards; `email_noise.html` (Google module).
- UI: grouped by sender with counts; each email a row with when it came.
- QoL: tick a whole sender at once. "Always archive from …" on the sender. The bar at the bottom
  stays in reach and says what it will do (Archive all 8, or the 3 ticked), with Undo.
- Archiving goes through the trust tiers as it does today; "Always archive" is the rule the
  module keeps for it, asked through the tiers like any new standing rule.
Energy: none.
Tests: a sender ticked; the bar's words for all and for some; Undo; "always archive" kept and
used next time; the Gmail fake only.

### WS20 · Website pages: Usage and Development
Status: [ ]
Depends on: WS1
Read first: the mock's Usage and Dev boards; `usage.html`, `dev.html`; the UC prompts' notes.
- Usage UI: four tiles on top (closest to its limit, needs a look, AI calls, busiest day). Each
  group is a table with bars for today and the month against the limit; amber past 80%.
- Usage QoL: filter: All, Getting close, Needs a look; find. Press a limit to set the
  household's own, in place. Slow background jobs fold away.
- Development UI: the server card says what's running and what's out, with Update and Restart
  as buttons. Reply times are tiles; the slowest are rows with a bar split into model, tools and
  sending.
- Development QoL: Update asks once in place instead of behind a fold. Open a slow reply to see
  its steps. Tools and thumbs-downs are two short cards.
Energy: none.
Tests: the tiles; amber at 80% and not 79%; a limit set in place; Update's ask; a slow reply's
steps; admins only.

### WS21 · Website pages: the README, the guides and pictures
Status: [ ]
Depends on: WS2, WS3, WS4, WS5, WS6, WS7, WS8, WS9, WS10, WS11, WS12, WS13, WS14, WS15,
WS16, WS17, WS18, WS19, WS20
Read first: the README; `docs/FEATURES.md`; the module guides under `setup/`;
`tests/pictures/readme.py`.
- `docs/FEATURES.md`, the README and the module guides say what the pages are now.
- `docs/images/phone-home.png` and `week.png` again, light and dark, and a picture of Home
  wide (`make pictures`). Look at them before committing.
- Look at every page once more, wide and phone, light and dark, against the mock.
Energy: none. Docs.
Tests: the docs' pictures check.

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

### FL1 · Flights: the module, AirLabs and following a flight
Status: [ ]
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
- Setup: `AIRLABS_API_KEY` is in Michael's local `.env` from the probe (2026-12-22); the
  household key belongs on the Flights page.

### FL2 · Flights: the watcher
Status: [ ]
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

### FL3 · Flights: timing a pickup
Status: [ ]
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
- The wording in the plan's "When Themi speaks" is approved with Michael before this is [x].

### FL4 · Flights: the pickup on the wall
Status: [ ]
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

### FL5 · Flights: finding flights in email and the calendar
Status: [ ]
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

### FL6 · Flights: departures and drop-offs
Status: [ ]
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
- The wording is approved with Michael before this is [x].

### FL7 · Flights: Trips
Status: [ ]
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

### FL8 · Flights: learning the times
Status: [ ]
Depends on: FL3, FL6
Read first: the plan's "Learning".
- Gate to curb per traveller and airport (from Got her), taxi in per airport, security and the
  walk to the gate per airport, terminal and lane; the median of the last five; a said time
  wins ("SFO security is more like 20 minutes").
- The Flights page shows each with where it came from.
**Energy:** none.
Tests: the median; a said time wins; one odd day doesn't swing it.

### FL9 · Flights: adsb.lol for the last half-hour
Status: [ ]
Depends on: FL3
Read first: the plan's "Flight data"; adsb.lol's API docs (not yet read: check the callsign
and hex lookups and the limits first, and stop if they differ from the plan).
- Optional, on the Flights page: in the last 30 minutes, the plane's position every 2 minutes
  by `hex` from AirLabs; landed, taxiing and stopped at the gate; "landed" confirmed on the
  ground; attribution for ODbL.
**Energy:** none.
Tests: the phases from recorded positions; the limit per day; off means AirLabs every 5.

### FL10 · Flights: FlightAware as a source (deferred)
Status: deferred
Depends on: FL2
Read first: the plan's "Flight data" and "Decisions for Michael".
- FlightAware AeroAPI behind `FlightSource` (a card on file): gate and runway times apart,
  `baggage_claim`, and the incoming plane's warning; the counter against the $5 a month.

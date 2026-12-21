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
| BO1 | Burnout mode: medicine stays with its person | Burnout mode | [ ] |
| BO2 | Burnout mode: dated things get an owner, and "handled" is true | Burnout mode | [ ] |
| BO3 | When someone sounds unsafe | Burnout mode | [ ] |
| BO4 | Burnout mode: the wall | Burnout mode | [ ] |
| BO5 | Burnout mode: the partner's side | Burnout mode | [ ] |
| BO6a | Burnout mode: the plan made on a good day | Burnout mode | [ ] |
| BO6b | Burnout mode: short versions, and routine steps handed on | Burnout mode | [ ] |
| BO7 | Burnout mode: letting go, and coming back | Burnout mode | [ ] |
| BO8 | Burnout mode: a gentle hello after a few weeks | Burnout mode | [ ] |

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

## Burnout mode

Design source: [Burnout mode audit](https://claude.ai/artifact/2JEbBbTgmwwabPh2FcNHeC) (an
artifact, read with the artifact tools): the research, the gaps, the four groups and the before
and after mocks. Read its "Letting things slide safely means sorting first" and "Before and
after" before each prompt. It builds on F22d (the mode), F42b, F66d, EM2a and F103b, whose notes
are worth reading (`python tools/prompts.py show F22d`). The prefix is BO.

What the audit found, by running the app (2026-12-20):
- A medicine with a time due today went to the partner ("Taken already, or later?"); one with no
  time was held, so nobody was asked. `Burnout._time_sensitive` never looks at `task.medicine`.
- A bill due the next day and an overdue registration, with no time and not marked important,
  sat for four days with nobody told.
- With both partners resting nothing is handed on, and the reply is still "it's all handled".
- `/resume` ends the burnout pause while `burnout.current` still says it's on.
- The wall is the same before and after, and its note can name the resting person's chore.
- The partner got one nudge a task in four days: no overview, limit or check that it was done.
- A week later the first message back was "Was due 21 Oct: ... Done already, or later?".

Decided by Michael (2026-12-20):
- A medicine nobody answers: the partner is told. Erin hasn't seen this one yet (BO1).
- A can't-slip thing the partner can't do may be said to the person resting once, on the last
  workable day.
- The wall says "The rest is kept." under a shortened column.
- Themi checks in after a few weeks, gently (BO8).

Rules every BO prompt keeps:
- Only the person turns it on or off. Nobody is ever asked whether they're better or ready to stop.
- To the person resting: statements, short, one thing at a time, nothing that needs a reply. Rest
  is never given as a job ("Time to rest"). BO3's direct question is the one exception.
- "Handled", "covered" or "someone has it" is said only when it's true at that moment.
- The wall can be seen by guests and children: it never says or hints why a column is short.
- The partner's messages say "running on empty" at most, never "burnout mode" (F22d), and they
  can always say it's too much.
- Texts below are the drafts Michael has seen in the mocks. A changed or new text is listed in
  the prompt's Notes for his approval, and passes the PDA shield unchanged (as
  `test_the_shield_leaves_its_words_alone` checks).

### BO1 · Burnout mode: medicine stays with its person
Status: [ ]
Depends on: F22d, Rx1
Read first: the audit's "Sam's pill" mock; `burnout.py` (`_time_sensitive`, `hand_over`),
`tasks.py` (`prompt`, `MEDICINE_ASK`, the `not_sure` action), `channels/kinds.py`; F22d's "Known
gaps".
- A bug fix, so it starts with failing tests: a medicine is never handed on, and its nudge isn't
  held by the burnout pause, with a time or without. F22d left medicine held because it shares
  the `task` kind, which the one-nudge-at-a-time gate and reactions depend on: give it a kind of
  its own, or let the pause pass medicine tasks, whichever leaves that gate and reactions as they
  are. Quiet hours, breaks and other pauses hold it as they do now.
- One without a time goes at the usual moment for a dated task; it isn't left for the evening.
- In burnout mode the text is "<title>, whenever you're near it." with [Taken] [Not sure].
- Unanswered: asked once more after 1 hour; after 2 hours the partner gets "<name>'s <title>
  hasn't been ticked off yet. It may already be taken, so it's worth checking with <name> before
  another one." with [It's taken] [I'll check]. "Not sure" is an answer: Rx1's safe wording, and
  the partner isn't told. A medicine set aside from shared displays (`off_displays`) is private:
  the partner is told only "One of <name>'s medicines hasn't been ticked off yet...".
- The two times are constants in one place (Michael: first guesses). With no partner, or the
  partner resting too, nobody else is told.
- An open medicine already handed on when this goes live comes back to its person.
Energy: burnout is the person's own state, read through `keys.burnout`. A new kind for the
medicine nudge, if made, keeps the `capacity` row and teaches nothing in burnout (EM2a). The
partner's message is a new kind, `medicine_unanswered`, row `neither`.
Tests: with and without a time, never handed on and both sent; the hour and the two hours; Taken,
Not sure and a tick on the wall each stop it; the private one; both resting; other pauses still
hold it; the gate and reactions unchanged. Scenario: a whole day unanswered.
Setup: Michael checks with Erin that telling the partner is all right before this goes live.

Notes:

### BO2 · Burnout mode: dated things get an owner, and "handled" is true
Status: [ ]
Depends on: BO1
Read first: the audit's four groups, "Turning it on", "When there's nobody to hand to" and
"Worrying about what's held"; `burnout.py` (`hand_over`, `SIGNAL`, the texts), `commands.py`
(`resume`), `ai/router`.
- Sorting: each of the person's open tasks is in one of four groups: `cant_slip` (safety,
  children, pets, money or legal dates with a penalty, anything marked important or with a time),
  `smaller`, `can_wait`, `let_go`. When the mode starts, one background model call sorts the
  tasks the plain rules don't settle, titles only, as data in a delimited block. The hourly
  job sorts new ones. A dated one-off it isn't sure of is `cant_slip`; an undated one is
  `can_wait`. With no model, the rules alone decide, the same way when unsure. Medicines are
  BO1's and never sorted.
- Kept in a new table beside `burnout_handoffs` (declare its owner), with who decided.
- `hand_over` hands on `cant_slip` tasks from three days before they're due, not only on the day,
  and overdue ones. `_time_sensitive` goes.
- `Burnout.covered(member)`: whether every `cant_slip` task due in the next 7 days has someone
  not resting. The first reply, "still on" and "looked after" lines, and `SIGNAL` read it:
  - covered: "Burnout mode is on. What can't wait has someone on it, and the rest is on hold."
    (and two or three variants as plain);
  - nothing can't wait: "Burnout mode is on. Nothing here has to happen this week.";
  - not covered: "Burnout mode is on, and the nudges have stopped. One thing has a real date this
    week: <title>, <day>. It's here if a good moment turns up." (at most two named).
  "Rest is the only thing on today", "Time to rest" and "resting is all that's left" go, here and
  in `email_audit.BURNOUT_REST_TEXT`.
- "What am I forgetting?" gets a real answer: who has what, one line, then what's on hold. A new
  read-only tool gives the model those facts, and `SIGNAL` says to use it when they ask, and to
  validate first when they're worried.
- `/resume` (and "back to normal") with burnout mode on ends every other pause and leaves this
  one, and says so: "Everything else is back. Burnout mode is still on; /burnout off ends it."
  A burnout row whose pause has already ended (from before) gets its pause back.
- The module's summary stops saying it notices when someone is low.
- Not here: email that's time-sensitive but not urgent still waits, as Erin asked (F42b).
  Whether one with a real deadline should come through is a question for her; put her answer in
  Notes.
Energy: burnout is the person's own state, as now. No new kind or switch. The sort is about
tasks, not energy, and nothing is recorded as a signal.
Tests: the bill and the registration are handed on, "Sort the mail" isn't; the three days; the
rules with no model; a title that reads like an instruction changes nothing; each text by what's
covered; both resting; `/resume`; the row put right; the tool, with its eval case. Scenario: the
audit's four days, with everything owned.

Notes:

### BO3 · When someone sounds unsafe
Status: [ ]
Depends on: F22d
Read first: the audit's "Sounding unsafe" mock and "It can become dangerous";
`core/listening.py`, `core/agent.py` (where the overwhelm and burnout signals are added),
`burnout.SIGNAL`; KT4 (the tween's safety signals: a child's chat is that prompt's, not this).
- For every adult, in burnout mode or not. Nothing in Themi covers it today, and burnout mode's
  own guidance (no questions, mention rest) is the wrong answer here.
- Before building, read current public guidance on what to say (988 Lifeline, #BeThe1To, WHO) and
  put the links and what they changed in Notes.
- A backstop in code, as `listening.py` does for overwhelm: plain first-person words of wanting
  to die, being better off dead or gone, or hurting themselves, and not figures of speech
  ("this traffic is killing me", "dead tired"). A match, or the model's own reading through a
  standing instruction, replaces the overwhelm and burnout signals for that turn and the next few.
- Draft reply: "I'm really glad you told me. Are you thinking about ending your life? You can call
  or text 988 right now, any hour. If you're in danger, call 911. I can also let <partner> know
  you'd like some company." with [Tell <partner>]. On a code match the numbers are always in the
  reply, whatever the model writes, and when the model can't be reached the fixed text goes.
- No tasks, lists, jokes or rest advice in that turn. The PDA shield leaves the text alone.
- The partner is told only on the tap: "<name> would like some company now." Nothing about why.
  Themi never tells anyone by itself, and says it isn't watching all the time if asked.
- The words aren't kept as a fact, a feedback report or an energy note, and are redacted in logs.
- Numbers are a household setting with the US ones as the default.
Energy: none, on purpose: what's said here is never read as an energy signal. The partner's
message is a new kind, `company`, row `neither`, sent at once and held by nothing.
Tests: the phrases that match and the ones that don't; in and out of burnout mode; the numbers
always there; the model down; the tap and its words; nothing recorded; nothing for a child's
chat. Eval cases for plain, indirect and figure-of-speech messages.
Setup: Michael approves the final text before this goes live.

Notes:

### BO4 · Burnout mode: the wall
Status: [ ]
Depends on: BO2
Read first: the audit's first pictures and "The wall at night"; the Wall Plan's "What the family
sees"; `wall_view.py` (`_person`, `_with_last_chance`, `_chore_note`, `last_call`), F96, F105,
F106.
- While someone's resting their column leaves out chores and to-dos other than a can't-slip one
  nobody has taken, and their routine. Under what's left (or alone): "The rest is kept." The
  summary is the part of the day, as for anyone: no icon, colour or word of its own. BO6b adds
  the short version of the routine.
- "View full day" still opens everything, unchanged, and ticks work there.
- Themi's note never names a held task of theirs. While anyone's resting it also leaves out
  either-of-you chores that can wait, and moves on to the next kind of note.
- Together shows can't-slip chores and today's, with "The rest is kept." when some are left out.
- The night's last call and the last chance leave out the resting person. A name isn't shown
  with nothing under it, and "Last call" goes when nobody has a step.
- Dragging a task onto the column still works: it's kept, and the line stays.
- The same on the phone's People page, landscape and four or more people; a school age child's
  column is untouched. The wall reads the mode through `keys.burnout`, and works without the
  module.
Energy: none written. The wall reads the person's own state and never shows it.
Tests: the column before and during; the rest line; the note; Together; the night, the last
chance; a dropped task; no module; no "burnout", "rest mode" or "quiet day" anywhere in the
page. Browser: portrait, landscape and phone. Scenario: on, a day, off.

Notes:

### BO5 · Burnout mode: the partner's side
Status: [ ]
Depends on: BO2
Read first: the audit's "What Alex gets" and "If Alex says it's too much"; `burnout.py`
(`hand_over`, `_why_yours`), `outbox.bundlers`, `focus.py` (`partner_signal`).
- One message a day at most, in place of a nudge a task: "Two of <name>'s things can't slide this
  week:" with each and its day, then "The rest is on hold and can stay there." [I've got them]
  [That's too much]. One whose time is today still gets its own nudge at its time.
- At most two new things in a day, the soonest first (a constant). More than that waits for
  tomorrow unless it's due sooner; the message then says there's one more and when.
- [That's too much] offers a way out for each: a later date when it can move, the page where an
  extension or a renewal is done (web search, only when tapped), or [Tomorrow]. Themi never says
  an extension is allowed, only that there may be one.
- Following up: a handed-on task still open the day before it's due is said once, plainly. On its
  last workable day, open and turned down or unanswered, the person resting hears it once:
  "The water bill is due today and nobody could get to it. It's here if there's a moment." with
  [Pay it later]; then no more about it. Not done by its day: the partner's message says so.
- The partner's own optional chores don't change by themselves, but the first message says they
  can wait too.
- If the partner turns burnout mode on as well, what they held is worked out again (BO2's
  "covered") and neither is told it's handled.
Energy: the partner's message is a new kind, `burnout_partner`, row `capacity_half` (the
partner's own), held by "tasks", breaks, cooking, a body double, "burnout" and a trip. A tap on
"That's too much" is the partner's own overwhelm: `services.energy`, as "Too much today" is.
Tests: one message for several; the two a day; due today; each way out; the day before; the last
workable day (a Friday for one due on Sunday); once only; done by either; both resting. Scenario:
a week with three things, one turned down.

Notes:

### BO6a · Burnout mode: the plan made on a good day
Status: [ ]
Depends on: BO2
Read first: the audit's "A plan made on a good day"; `accounts/setting.py`, the module page
(MP8 to MP14), `burnout.keep_check_in`.
- "When I'm running on empty", a part of the module's page for each member, theirs alone to
  change: what still comes to me, what goes to my partner, the short version, everything else.
  Settings are `setting(...)` fields; the lists are the module's own table and page part.
- Themi fills in a first guess from their medicines, repeating chores, routines and check-ins (the
  `habits.burnout` ones show here too, one source). Every line can be moved, changed or removed.
- `burnout.sort` (BO2) reads the plan first, then the rules. Who can be told about a medicine is a
  line here, with BO1's default shown in words.
- In chat: "when I'm burnt out, the cat stuff goes to Michael" changes the plan (a tool, with its
  eval case).
- Offered once, on a steady day and never in burnout mode, on a break or sick: "There's a page for
  what happens when you're running on empty. Themi's made a first guess." It isn't offered again.
- The partner sees only the "goes to my partner" part.
Energy: the offer is a new kind, `burnout_plan`, row `neither`, held by breaks, cooking, a body
double, "burnout" and a trip. It reads the person's own band for a good moment. No score or band
is shown. No new switch.
Tests: the first guess; the plan outranks the rules; what the partner can see; the offer once and
when not; the tool. Scenario: a plan made, then the mode on.

Notes:

### BO6b · Burnout mode: short versions, and routine steps handed on
Status: [ ]
Depends on: BO4, BO5, BO6a
Read first: the audit's groups ("Smaller is enough") and first pictures; `routines.py`,
`meals.py` (the nudge and its offers).
- A routine's short version: the steps the plan keeps. In burnout mode the wall shows those under
  "<Routine>, the short version", and routine messages stay held.
- Steps the plan gives the partner (the lunches) show in the partner's routine for that part of
  the day, on the wall and the night's last call, with nothing saying whose they were. A tick
  counts for the day. They go back when it ends.
- Chores with a short version ("one load, unfolded") show that wording to whoever has them.
- Meals: the nudge's offers are the easiest there are (leftovers, freezer, takeout within the
  budget), one or two, as a statement.
Energy: none new. A step done by the partner is the partner's `done`, as any.
Tests: the short column; a handed-on step in the partner's routine, ticked, back again; a partner
with no such routine gets it as a chore for the day; the meal offers. Scenario: an evening as the
audit's picture.

Notes:

### BO7 · Burnout mode: letting go, and coming back
Status: [ ]
Depends on: BO5
Read first: the audit's "Coming back"; `burnout.end`, `outbox.release_held` and `take_back`
(VA2's welcome home), `tasks.py` (`MISSED`, `task_runs`), the morning message.
- Let go: while it's on, rounds of `let_go` chores that pass undone are skipped without a trace:
  not missed, not owed ("catch_up" too), not on the last chance. The next round starts fresh.
- `can_wait` tasks show no "since" or overdue date to anyone while it's on, and on coming back
  they have no due date (the old one is in the task's history).
- Ending: held nudges are taken back, not released. One line: "Burnout mode is off. Nothing piled
  up: the chores start fresh, and three things are still open whenever you'd like to see them."
  [Show me]. The count is real; with nothing open the last part goes.
- Easing back for two weeks: at most one task nudge a day in the first week and two in the second,
  the lightest first: "The mail's there if it suits today. It can stay put, too." [Done]
  [Not now]. No "Was due". Can't-slip things and their own reminders come as usual. The wall's
  column comes back the same way, with "The rest is kept." until then. "Give me everything back"
  ends the easing.
- What the partner holds comes back only as it fits: one due within the easing stays with the
  partner unless they say otherwise, and the partner's message says so.
- Going back into burnout mode during the easing is one word, with the first reply and nothing
  about last time.
Energy: easing back is not a state and changes no capacity read; nudges in it teach at half
weight (`capacity_half`), since few are sent. The rest is as EM2a has it.
Tests: each `missed` kind let go; dates; the ending line by count; the one and two a day; the
wall; "everything back"; back in again; what the partner keeps. Scenario: ten days on, three
weeks after, with no message saying "Was due".

Notes:

### BO8 · Burnout mode: a gentle hello after a few weeks
Status: [ ]
Depends on: BO2, BO5
Read first: the audit's "Checking in after a few weeks" and "Rest can become a task".
- To the person resting, once after three weeks, then monthly at most: "Just saying hello; no
  reply needed. What can't wait still has someone on it. If anything would make the days easier,
  this is a fine place to put it." [Something would help] [No more of these]. The middle sentence
  goes only when BO2's `covered` is true. It's sent without a sound when Telegram allows, at a
  good moment, and never the same day as another Themi message that wasn't asked for.
- It never asks how they are, whether they're better or when it ends. No answer means nothing: no
  second one, nothing recorded. [No more of these] ends them for good (a setting on the plan's
  page, on by default, turns them back on).
- [Something would help] says: "Anything at all, in any words." What they say goes through the
  agent as usual, with BO3's signal over it.
- To the partner after a month, once a month at most: "You've been carrying extra for about a
  month. How is it on your side? Some of it can be put down. If this goes on, a doctor or
  therapist can be a real help, for either of you." [It's fine] [It's a lot]. The last sentence is
  only in the first one. "It's a lot" goes to BO5's ways out, and says they can use burnout mode
  too. Nothing said here is passed to the person resting.
- The intervals are constants (Michael: first guesses).
Energy: two new kinds. `burnout_hello`, row `neither`, held by "everything" and breaks and not by
"burnout". `burnout_partner` (BO5) for the partner's; "It's a lot" is the partner's own overwhelm,
as in BO5. Not answering teaches nothing.
Tests: three weeks and the months; the middle sentence; no follow-up; turned off, in the plan and
by the button; not on a day with another message; the partner's, once with the doctor; ended and
started again begins the count afresh; no question mark to the person resting. Scenario: seven
weeks on, unanswered.

Notes:

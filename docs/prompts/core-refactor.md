# Core refactor: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| CR1 | Core refactor: the module contract, loader and golden files | Core refactor | [x] 2026-11-07 |
| CR2a | Core refactor: standard modules onto the contract | Core refactor | [x] 2026-11-07 |
| CR2b | Core refactor: home features onto the contract | Core refactor | [x] 2026-11-07 |
| CR2c | Core refactor: connectors as modules, and the app built by a loop | Core refactor | [x] 2026-11-07 |
| CR3 | Core refactor: a typed service registry | Core refactor | [x] 2026-11-07 |
| CR4 | Core refactor: website pages from modules | Core refactor | [x] 2026-11-07 |
| CR5 | Core refactor: themi.toml, templates and module settings | Core refactor | split, [x] 2026-11-07 |
| CR5a | Core refactor: themi.toml, templates, and modules found and built from settings | Core refactor | [x] 2026-11-07 |
| CR5b | Core refactor: a settings model per module | Core refactor | [x] 2026-11-07 |
| CR6 | Core refactor: migration tracks per module | Core refactor | [x] 2026-11-07 |
| CR7a | Core refactor: per-member module preferences | Core refactor | [x] 2026-11-07 |
| CR7b | Core refactor: the rest of the feature settings, and the settings page | Core refactor | split, [x] 2026-11-07 |
| CR7b1 | Core refactor: the other per-member feature settings as preferences | Core refactor | [x] 2026-11-07 |
| CR7c | Core refactor: household settings per module, and the old columns dropped | Core refactor | [x] 2026-11-07 |
| CR7d | Core refactor: the settings page in sections from the modules | Core refactor | [x] 2026-11-07 |
| CR8 | Core refactor: the prompt and tool groups from parts | Core refactor | split, [x] 2026-11-07 |
| CR8a | Core refactor: the system prompt from template and module parts | Core refactor | [x] 2026-11-07 |
| CR8b | Core refactor: tool groups from modules | Core refactor | [x] 2026-11-07 |
| CR9 | Core refactor: workspaces and template roles | Core refactor | [x] 2026-11-07 |
| CR10 | Core refactor: workspace packages | Core refactor | split |
| CR10a | Core refactor: the standard modules stop importing home code | Core refactor | [x] 2026-11-07 |
| CR10b | Core refactor: workspace packages (after CR12) | Core refactor | split, [x] 2026-11-07 (CR10b3 deferred) |
| CR10b1 | Core refactor: a Google pack the standard modules don't import | Core refactor | [x] 2026-11-07 |
| CR10b2 | Core refactor: the module code out of the core folder, into its packs | Core refactor | [x] 2026-11-07 |
| CR11 | Core refactor: the setup wizard | Core refactor | [x] 2026-11-07 |
| CR12 | Core refactor: the work template | Core refactor | [x] 2026-11-07 |
| CR16 | Round two: the simulator with any module setup | Core refactor | [x] 2026-11-08 |
| CR17a | Round two: the dashboard and Accounts page in module sections | Core refactor | [x] 2026-11-08 |
| CR17b | Round two: each pack's own page templates and static files | Core refactor | [x] 2026-11-08 |
| CR18a | Round two: Google permissions asked per module | Core refactor | [x] 2026-11-08 |
| CR18b | Round two: Gmail and Calendar split into base and feature modules | Core refactor | [x] 2026-11-08 |
| CR19 | Round two: module kinds, AI providers and capabilities as modules, setup by kind | Core refactor | [x] 2026-11-08 |
| CR20a | Round two: a channel seam, and channel identities for members | Core refactor | split |
| CR20a1 | Round two: the Channel protocol | Core refactor | [x] 2026-11-08 |
| CR20a2 | Round two: channel identities for members | Core refactor | [x] 2026-11-08 |
| CR20b | Round two: Telegram as a channel module, and a website chat channel | Core refactor | [x] 2026-11-08 |
| CR20c | Gate: Discord and Slack channels | Core refactor | split: Slack is SL1 to SL6; Discord deferred |
| CR21a | Round two: the chore chart as its own household module | Core refactor | [x] 2026-11-08 |
| CR21b | Round two: a mirror seam for lists, tasks and routines | Core refactor | [x] 2026-11-08 |
| CR21c | Round two: Cozyla as its own package that only syncs | Core refactor | [x] 2026-11-08 |
| CR21d | Round two: drop the columns the modules copied out | Core refactor | [x] 2026-11-08 |

### CR1 · Core refactor: the module contract, loader and golden files
Status: [x] 2026-11-07
Depends on: none
Read first: the refactor doc, all of it; `src/themi/app.py`; `src/themi/core/services.py`;
`src/themi/core/tools.py` (the registry and `TOOL_GROUPS`).
- Golden files first, before any wiring changes: a `tools/golden.py` that builds the app
  from the scenario harness's fakes (no network) and writes the four files above, a
  `make golden` target, and `tests/unit/test_golden.py` comparing a fresh build with them.
  Commit them on their own, so later diffs show against today's behaviour.
- `themi.modules`: `Module` (the protocol in the doc), `ModuleContext`, `SetupStep` (a
  plain dataclass for now: key, prompt, secret flag, help URL), and `ModuleError` for a
  missing requirement, a cycle or a duplicate name, each with a message that names the
  modules involved.
- `ModuleContext` wraps `Services` for now. It exposes the core services and registration
  methods: `tool`, `command`, `event_command`, `button`, `reaction`, `text_handler`,
  `awaiting_source`, `open_item_source`, `periodic(name, every, run)`, `executor`. Each one
  forwards to what `install()` methods do today, so modules and old features can coexist.
- `themi.modules.loader.load(modules, ctx)`: orders by `requires` (stable, so ties keep the
  given order, which keeps today's install order), checks `optional` names without failing,
  installs each once, and returns the periodic jobs. Discovery from entry points comes in
  CR5; in CR1 the list is passed in.
- `build_app` keeps its signature. It builds the core (store, router, outbox, services,
  approvals, rules), then calls the loader with a list of modules, then the remaining
  hand-wired features as today. Move only `Breaks`, `Reactions` and `WrongReplies` into
  modules here, as the worked example for CR2.
- `tools/check_layers.py`, run by `make lint`: no file under core paths (`themi.accounts`,
  `themi.ai`, `themi.autonomy`, `themi.channels`, `themi.storage`, `themi.modules`,
  `themi.clock`, `themi.scheduler`) imports `themi.core.*` features or `themi.connectors.*`.
  The account store's import of `body_double_music` is the one known breach: list it in an
  allowlist inside the script, with "removed in CR3".
Tests: loader ordering, missing requirement, cycle, duplicate, optional absent; the three
moved modules; the layer check catches a planted import (a fixture tree, not the real code);
golden files unchanged.

Notes:
- Golden files live in `tests/golden/`, checked by `tests/scenarios/test_golden.py` (a
  scenario test, not a unit test: it needs every connector's fake fixture). `make golden`
  rewrites them. Besides the four in the plan there's `handlers.json`: the Telegram command
  menu in order, button prefixes, executors, and every hook list (reactions, text
  handlers, awaiting and open-item sources) by handler name in run order, because their
  order changes what people see and what the model's context lists.
- `system_prompt.txt` is `build_system()` with no rules or facts, which is all the prompt
  is today. CR8 must switch the golden test to the composed prompt and keep the file.
- `Module` is a base class with class attributes (not a Protocol), in `themi.modules`.
  `PeriodicTask` moved there too; `themi.app` re-exports it.
- `ModuleContext.load(...)` can be called more than once, and a later call may require
  modules installed earlier. `build_app` calls it at each moved feature's old position, so
  the install order (and so the menu and hook order) stays exactly as before. CR2c ends
  with a single call over the whole list; the loader's stable ordering keeps the order.
- `ModuleContext` already has `provide`/`get`/`maybe` (needed by CR2's modules to hand
  each other objects). CR3 still moves the feature slots off `Services`.
- The scheduler is now created before the core's approvals, so modules can have it.
- `tools/check_layers.py` runs in `make lint`. KNOWN breaches: the account store's
  `body_double_music` import (CR3) and `settings.py`'s connector configs (CR5). A KNOWN
  entry that disappears fails the check, so the list only shrinks.
- `tests/fakes/modules.py` has `bare_services(store)`: the core services alone, for
  installing one module in a unit test.
- Baseline on macOS: 8 tests in `tests/integration/test_deploy_scripts.py` fail because the
  deploy scripts use GNU `sed -i` (they target the Pi). Pre-existing, not touched here.

### CR2a · Core refactor: standard modules onto the contract
Status: [x] 2026-11-07
Depends on: CR1
Read first: the refactor doc's Target architecture; CR1's notes; `src/themi/app.py`.
- Turn each always-on, non-household feature in `build_app` into a module with `requires`
  set from what its constructor takes: tasks (TaskBoard), follow_ups, reminders,
  business_hours, day_summary, focus, taking, guides, lists, which_list, burnout,
  conversation_mode, checkin_reviews, habits, routines, journal, memory and rules (rules is
  core, memory a module), feedback, commands, liaison, web_search.
- Their periodic jobs move into their modules through `ctx.periodic`, with the same names
  and intervals (`jobs.json` stays identical).
- Each module class lives next to its feature (`themi/core/tasks.py` gets `TasksModule`), not
  in a new tree; files move in CR10.
- `build_app` passes the module list in today's order. Features that still need hand wiring
  stay below the loader call until CR2b.
Tests: golden files identical; one unit test per module that it installs alone with fakes
for what it requires; full suite green.

Notes:
- 21 modules, each class at the end of its feature's file: tasks, follow_ups, reminders,
  business_hours, day_summary, focus, taking, guides, lists, which_list, burnout,
  conversation_mode, checkin_reviews, habits, routines, journal, memory, feedback,
  commands, liaison, web_search. Each provides its main object and adds its own jobs.
- `build_app` provides the energy model and the rulebook to the context (`ctx.provide`):
  they're core until a later prompt makes energy a module.
- Load calls sit at the features' old positions, so EmailAudit (gmail, CR2c) still
  installs between follow_ups and reminders; that's why tasks loads in two calls.
- `which_list` lists `lists` as optional (it reads `services.lists` when there).
- `focus` and `memory` import DaySummary and Rulebook inside `install`: at the top of
  the file they'd be import cycles.
- The home features still wired by hand get what they need with `ctx.get(TaskBoard)`,
  `ctx.get(Lists)` and `ctx.get(Routines)`.
- `as_job` (in `themi.modules`) wraps a quick synchronous job; `build_app`'s `_async`
  stays until CR2c.
- `tests/unit/test_standard_modules.py` installs each module alone on `bare_services`.

### CR2b · Core refactor: home features onto the contract
Status: [x] 2026-11-07
Depends on: CR2a
Read first: CR2a's notes; `src/themi/app.py`.
- Modules for groceries, safeway, buying, spending, pantry, meals, calls, recipes,
  cookbook_save, recipe_groceries, recipe_ideas, cooking, cooking_timers, body_double,
  guided steps, step pictures, mode chooser, music offers, maintenance, appliances.
- Modules that need the scheduler get it from the context (`ctx.scheduler`), created once by
  the core before the loader runs.
- Where today's code checks `services.gmail is not None`, the module lists `gmail` as
  optional and asks `ctx.maybe(...)`. Behaviour stays the same.
Tests: as CR2a.

Notes:
- 21 home modules: groceries, safeway, buying, spending, pantry, meals, calls, recipes,
  cookbook_save, recipe_groceries, recipe_ideas, cooking, cooking_timers, body_double,
  guided_steps, step_pictures, mode_chooser, music_offers, web_recipes, maintenance,
  appliances. Spotify's `Music` stays hand-wired for CR2c (it's the connector's).
- Modules that need a connector's object take it in their constructor:
  `RecipesModule(google_config)`, `WebRecipesModule(page_reader)`. Recipes and maintenance
  still read `services.google` and `services.calendar` at install, with `google` and
  `calendar` as optional modules; CR2c makes those modules and CR3 moves the slots.
- Cross-feature classes are imported inside `install` where the file didn't already import
  them at runtime (import cycles otherwise).
- `module_context(store)` in `tests/fakes/modules.py`: `bare_services` plus what the core
  provides (energy model, rulebook). `tests/unit/test_home_modules.py` uses it.

### CR2c · Core refactor: connectors as modules, and the app built by a loop
Status: [x] 2026-11-07
Depends on: CR2b
Read first: CR2b's notes; `src/themi/app.py`; `src/themi/settings.py`.
- Modules for google (accounts and OAuth), gmail (with triage, email_forward, senders,
  expected, noise digest, email audit, receipts into the pantry), calendar (sync, busy,
  task calendar, events, twins, copies, task blocks), google_tasks, travel, spotify and
  music, ourgroceries, keep, cozyla (todos, chores, routines, routines wall), home_connect
  (dishwasher), thinq (laundry), roborock (vacuum), tuya (feeders), catgenie (litter box),
  backup, server control.
- A module whose connector isn't configured is simply not in the list. For now
  `build_app`'s keyword arguments decide the list; CR5 moves that into config.
- `build_app` ends as: build the core, choose the modules, `load`, return `App`. The
  periodic list comes only from modules.
Tests: golden files identical; a test that the family module list with every connector
configured builds; a test that each connector module left out still builds.

Notes:
- `build_app` builds the core, then `ctx.load(*modules)` once. `family_modules(...)` in
  `themi/app.py` returns the family's list from the connector options, in install order;
  `build_app(modules=...)` takes another list (tests now, CR5's templates next).
- The Google modules (`google`, `gmail`, `calendar`) are in `themi/core/google_modules.py`;
  the other connector modules (`email_audit`, `google_tasks`, `travel`, `spotify`,
  `ourgroceries`, `keep`, `cozyla_todos`, `cozyla_chores`, `home_connect`, `thinq`,
  `roborock`, `tuya`, `catgenie`) are in `themi/core/connector_modules.py`. CR10 splits them
  into the connectors package.
- Deviation: server control and backups stay in the core part of `build_app`, not modules:
  `themi.updates` and `themi.backup` are core in the layer check and every template needs
  them. Their jobs go through `ctx.periodic` like everyone else's.
- The agent is created before the modules and provided (`ctx.get(Agent)`): its constructor
  reads nothing, and `google_tasks` needs it. The approvals UI is provided too (the noise
  digest needs it).
- `pantry.receipts` moved into the pantry module (with `gmail` optional): it's added when
  triage is there, as before.
- All jobs now come from `ctx.jobs`; `App.periodic` is that list.
- `tests/scenarios/test_module_lists.py` builds the app with each connector module left out
  (and what requires it).

### CR3 · Core refactor: a typed service registry
Status: [x] 2026-11-07
Depends on: CR2c
Read first: CR2c's notes; `src/themi/core/services.py`.
- `ctx.provide(obj)` registers a module's public object by type; `ctx.get(Type)` returns
  it or raises `ModuleError` naming who asked; `ctx.maybe(Type)` returns it or None.
  `Services` gets the same `get` and `maybe`, so tool handlers (which see `Services`) use
  them too.
- Replace every optional feature slot on `Services` (about 60) with registry lookups, and
  delete the slots. Core fields (store, router, outbox, tools, autonomy, energy, the
  handler lists and dicts) stay.
- Remove the account store's import of `body_double_music`: whatever it needs comes in
  through a hook the body-double module installs. Empty the layer check's allowlist.
Tests: golden files identical; registry unit tests; full suite green. pyright clean with no
new ignores.

Notes:
- `Services` mixes in `themi.modules.registry.Registry`: `provide(key, obj)` (None takes it
  away), `get(key)` (raises `ModuleError`), `maybe(key)`, `provided()`. Objects are filed
  under their class's name; a key is the class itself or a `Key("ClassName")`.
- Deviation, for import cycles: looking features up by class would have added about 65
  import cycles between features. So `themi/core/keys.py` holds a `Key` per former slot,
  named as the slot was (`keys.triage`, `keys.taskboard`), importing the classes only for
  type checking. Code reads `services.maybe(keys.triage)`; modules can still use classes
  (`ctx.get(TaskBoard)`). keys.py is feature code: CR10 splits it by pack.
- All 64 optional feature slots are gone from `Services`. The ones kept as fields are core:
  `group_router`, `task_namer`, `rulebook`, `outcomes`.
- A codemod rewrote 764 uses in 189 files: reads became `maybe(keys.x)`, writes became
  `provide(keys.x, ...)`. Where the old code had checked the slot for None first (pyright
  showed each), the read became `get(keys.x)`: same behaviour, since it was never None there.
- `ModuleContext.provide/get/maybe` use the same registry; the context still refuses two
  modules providing different objects of one class.
- The agent's context no longer names features: `Services.calendar_source`,
  `lands_source` and `facts_source` are hooks the calendar, reactions and memory modules
  fill in (CR8 may fold these into prompt fragments).
- The account store no longer imports the body-double code: `AccountStore.setting_checks`
  holds a module's own check of a setting; the body_double module registers the sound check.
  The layer check's KNOWN list now has only CR5's entries.
- Tests: the registry, and that every key finds its object in the full family app.

### CR4 · Core refactor: website pages from modules
Status: [x] 2026-11-07
Depends on: CR3
Read first: CR3's notes; `src/themi/web/site.py`; `src/themi/web/kit.py`; the templates'
menu.
- `ctx.web(router_factory, menu=...)`: a module contributes a router built from the `Kit`,
  and optional menu entries (label, path, order, who sees it).
- `install_site` keeps the core routes (login, dashboard, settings, admin, connections,
  AI, dev) and adds each loaded module's routers. Recipes, tasks, lists, week, spending,
  maintenance, safeway, email, google, guides, knowledge and session pages move to their
  modules.
- The menu is built from the entries, in today's order for the family template.
- The dashboard's feature panels (groceries bought, approvals) stay as they are; note in
  Notes which ones should become module panels later.
Tests: `routes.json` identical; a page from a module left out returns 404; the menu
matches today's for the family.

Notes:
- `ctx.web(routes, *menu)` adds a module's router factory and `MenuEntry`s
  (`themi.modules.web`) to `services.web_pages`. `install_site` includes the core shell's
  routers, then each loaded module's.
- Core shell pages: login, dashboard, settings, More (`core_routes`), admin (/family,
  /tiers), connections, AI, dev, and the accounts page (`google_pages`). Deviation: the
  accounts page stays core even though Google is a module: it's also where household
  connections live, so a family without Google still needs it.
- Module pages: memory (/knowledge), guides, recipes, tasks (/tasks and /week), lists,
  spending, maintenance, safeway, gmail (/email/noise), body_double (/session).
- The More page and bar come from `Menu` (`themi/web/site.py`), built from `CORE_MENU` and
  the modules' entries; empty groups are left out, and the default bar is the "Main"
  group's pages. Bar icons moved to `themi/web/icons.py` so modules can name theirs.
- Test changed: `test_every_page_renders_in_the_new_shell` no longer opens /email/noise
  (that scenario has no Gmail, so the page is now a 404, which it now checks);
  `test_noise_digest.py` still renders it with Gmail.
- Follow-up: the dashboard and settings pages in `site.py` still read features through
  keys (taskboard, groceries, pantry, noise, appliances, body_double, music, conversation,
  google, home_connect). They work when a module is absent (each is a `maybe`), but should
  become module panels in a later prompt.
- `tests/scenarios/test_menu.py`: the family's menu matches the old one exactly, and a
  module left out takes its page (404) and menu entry with it.

### CR5 · Core refactor: themi.toml, templates and module settings
Status: split into CR5a [~] and CR5b [ ] (2026-11-07)
Depends on: CR4
Read first: the refactor doc's Configuration section; `src/themi/settings.py`; CR4's notes.
- Discovery: modules are found through the `themi.modules` entry point group in
  `pyproject.toml` (one entry per module).
- `themi.config`: reads `themi.toml` (path from `THEMI_CONFIG`, default `/data/themi.toml`,
  then `./themi.toml`). Missing file: the family template, with every connector module
  whose env settings are present, exactly as `build_app`'s arguments decide today.
- Templates are TOML files shipped as package data: `templates/family.toml` (module list,
  default settings, persona key, roles). `modules` in `themi.toml` adds `+name` or removes
  `-name` from the template's list.
- Each module's `settings` is a pydantic model read from `[modules.<name>]` and from env
  variables with its prefix; secret fields only from env. Move every connector's fields out
  of the flat `Settings` into its module. Keep every existing env variable name working: a
  module may declare the old names as aliases.
- `Settings` keeps only core fields (db path, secret key, public URL, Telegram, log level,
  HTTP, tool routing, conversation mode).
- `themi config show` prints the resolved template, modules and non-secret settings.
Tests: no file gives today's family build (golden files identical); a file that removes a
module; an unknown module named in the file stops startup with a plain message; a
module's env alias; secrets never read from TOML.

### CR5a · Core refactor: themi.toml, templates, and modules found and built from settings
Status: [x] 2026-11-07
Depends on: CR4
Read first: CR5 above; the refactor doc's Configuration section; `build_runtime` in
`src/themi/cli.py`.
- Discovery through the `themi.modules` entry point group (one entry per module class).
- `themi.config`: reads `themi.toml` (`THEMI_CONFIG`, else `/data/themi.toml`, else
  `./themi.toml`); no file means the family template. `template`, `modules` (`+name` /
  `-name`), `[workspace]` (kept for CR9), `[module.<name>]` sections (kept for CR5b).
- Templates as package data: `themi/templates/family.toml`, its module list in install
  order, the same as `family_modules()` with every connector.
- Each module builds itself from the app's `Settings` (`Module.build`), or says it isn't
  set up (None). A template's module that isn't set up is left out, with whatever requires
  it; one named in `themi.toml` that isn't set up, or isn't known, stops startup with a
  plain message.
- `build_runtime` resolves the modules from the config (unless `make dev` passes fakes).
  With no file the module list is the one today's `build_runtime` options give.
- `themi config show`: the template, the resolved modules, and the module sections.
Tests: no file gives today's module list for several environments; removing and adding a
module; an unknown module; a module named but not set up; the template matches
`family_modules()`.

Notes:
- `themi.config`: `config_path`, `load_config`/`parse_config`, `load_template`,
  `available_modules` (the `themi.modules` entry points in pyproject.toml, 61 of them) and
  `resolve_modules(config, settings)`.
- Deviation from the plan's example: a module's settings section is `[module.<name>]`,
  not `[modules.<name>]`: TOML can't make `modules` both the `+name`/`-name` list and a
  table. The refactor doc's example is corrected.
- `Module.build(setup)` (a classmethod) builds a module from a `ModuleSetup` (the app's
  `Settings`, its section, and objects shared between modules: both Cozyla modules get one
  client, as before), or returns None when it isn't set up.
- Resolving: a template module not set up is dropped quietly, with what requires it; one
  the file adds (`+name`) must be known, set up and have its requirements; a module the
  file removes mustn't be required by another (the error names who needs it).
- `build_runtime` resolves modules from the config; `make dev` still passes its fakes as
  `build_app` options (the family list). With no themi.toml the list is exactly what
  `build_runtime` gave before, checked for six environments in `tests/unit/test_config.py`.
- `themi/templates/family.toml` must stay equal to `family_modules()` with every connector
  (tested); `family_modules()` remains for the scenario harness.
- `themi config show` prints the config's path, the template, the modules that load, the
  ones left out, and each `[module.*]` section.
- Setup the user may need: after pulling, run `make install` again so the entry points
  are registered (an editable install reads them from its metadata).

### CR5b · Core refactor: a settings model per module
Status: [x] 2026-11-07
Depends on: CR5a
Read first: CR5 above; CR5a's notes.
- Each module's `settings` is a pydantic model read from `[module.<name>]` and from env
  variables (today's names kept as aliases); secret fields only from env. Move every
  connector's fields out of the flat `Settings` into its module, with its validation
  messages ("set both or neither").
- `Settings` keeps only core fields. Its connector imports go, and with them the layer
  check's last KNOWN entries.
- `themi config show` adds each module's non-secret settings.
Tests: today's env variables still configure each connector; secrets never read from TOML;
each validation message; golden files identical.

Notes:
- `themi.modules.settings`: `ModuleSettings` (a pydantic base), `env_field(VAR, default,
  secret=)`, `read_settings(model, env, section, module)`, `plain_values`, and
  `SettingsProblem` (lines for the person). Precedence: the environment (with .env), then
  the module's `[module.<name>]` section, then the default. A secret in themi.toml, or a key
  the model doesn't have, is refused.
- The connector settings models are in `themi/core/connector_settings.py` (Google,
  OurGroceries, Cozyla, Travel, Search, Spotify, Home Connect, ThinQ), with the old variable
  names, defaults and messages. Modules declare `settings = ...` and read it in `build`
  through `setup.read(Model)`; recipes and google_tasks read Google's
  (`setup.read(GoogleSettings, "google")`). Each model is read once per resolve.
- `Settings` keeps only core fields, plus `environment` (every variable as read, never in
  its repr) for the modules. It no longer imports any connector; the layer check's KNOWN
  list is empty.
- Connector settings are now checked when modules are resolved (`themi run`, `themi config
  show`), not by every command: `themi invite` no longer stops on a half-set Google pair.
- A `[module.<name>]` section must name a known module that has settings.
- `build_runtime`'s `make dev` path passes the fakes only; it no longer reads connector
  settings (it never needed them: the fakes replace every one).
- Tests moved: the four "off until both are set" tests went from `test_settings.py` to
  `test_module_settings.py`, checking the same values and messages.

### CR6 · Core refactor: migration tracks per module
Status: [x] 2026-11-07
Depends on: CR5
Read first: `src/themi/storage/migrations.py`; CR5's notes.
- `schema_version` gains a `track` column (migration: existing rows become track `core`).
  The 144 existing migrations stay the `core` track, frozen. No more files are added there
  except for core tables.
- A module's `migrations` folder is its own track, numbered from 0001. The runner applies
  core first, then each loaded module's track in load order, each step in its own
  transaction as today.
- A module turned off keeps its tables; turned on again, its track resumes.
- Write the rule into this file's Fixed technical choices: new feature tables go in their
  module's track.
Tests: an existing database upgrades with no change; a fresh database; a module track
applied, resumed and left alone when the module is off; two modules both numbering 0001.

Notes:
- `schema_version` has a `track` column, key (track, version). Deviation: the change is
  made by the runner (`_ensure_version_table`), not a numbered migration, because the
  runner owns that table; a pre-CR6 database's rows all become track `core`, untouched
  otherwise (tested on a database built the old way).
- `apply(db, migrations, track="core")`, `current_version(db, track)`, and
  `apply_track(db, module_name, migrations)`. `Module.migrations` is a package name
  ("themi_work.schema") or a `Path`. `ModuleContext.load` applies a module's track just
  before installing it, so tracks run after the core's, in load order.
- No module has a track yet: every existing table stays in the frozen core track.
- `backup.snapshots.inspect` reads the core track's version, and still reads a snapshot
  from before CR6.
- Test changed: `test_newer_database_is_refused` names the columns in its insert (the
  table has a track column first now).
- The rule is in Fixed technical choices.

### CR7a · Core refactor: per-member module preferences
Status: [x] 2026-11-07
Depends on: CR6
Read first: `src/themi/accounts/models.py`; `src/themi/accounts/store.py`; the settings
page (`web/site.py`, `settings_page`); CR6's notes.
- Migration (core track): `member_preferences` (member id, module, key, JSON value,
  updated_at), primary key (member, module, key).
- `ctx.preferences(member)` returns the module's `preferences` model filled from the table
  with defaults for missing keys; `save` writes only changed keys.
- Move the body-double fields (sprint work and break minutes, sound, volume, break extend
  minutes) and the chart fields (chart limit, chart counts shared) off `Member` into the
  body_double and cozyla modules' preferences. A data migration copies today's values. The
  member table's columns stay until CR7b, unused.
Tests: defaults, saved values, the data copy from an existing database, settings page
unchanged for the family (a snapshot of its form fields).

Notes:
- `themi.accounts.preferences.Preferences`: a module's per-member model (`module` names
  it; defaults and checks on the model). `AccountStore.preferences(member_id, Model)` and
  `save_preferences(actor, member_id, Model, **changes)` (only the member or SYSTEM, as
  with `update_settings`; None leaves a value; a check's words come back as InvalidValue).
  `ModuleContext.preferences(member, Model)` reads them too.
- Core migration 0145 makes `member_preferences` (member, module, key, JSON value) and
  copies every member's current values. The `members` columns stay, unused, for CR7b.
- Moved: `BodyDoublePreferences` (sprint work and break minutes, sound, volume) in
  body_double; `BreaksPreferences` (break extend minutes) in breaks; `ChartPreferences`
  (chart limit, shared chores count) in chore_chart, owned by the cozyla_chores module.
  The prompt named the break extension a body-double field; it belongs to breaks.
- `Member` and `update_settings` no longer have those seven fields. The account store's
  `setting_checks` hook from CR3 is gone: the sound check is on the model now.
- The settings page shows a module's rows only when it's loaded
  (`services.preference_models`), and saves each loaded module's preferences from the
  form (`from_form`). Behaviour change: without the Cozyla wall, the chore chart rows
  aren't shown (they did nothing). With every module loaded the form's fields are exactly
  as before (checked against the CR6 commit; `tests/scenarios/test_settings_form.py`).
- Known edge: the page saves preferences, then the member settings; a bad member setting
  after good preferences leaves the preferences saved (each is checked before it's written).
- Tests changed: chart, sound, sprint and break tests set and read these through
  `save_preferences`/`preferences`; two website tests that check the chart's fields now
  use `fake_cozyla`.

### CR7b · Core refactor: the rest of the feature settings, and the settings page
Status: split into CR7b1, CR7c and CR7d (2026-11-07)
Depends on: CR7a
Read first: CR7a's notes.
- Move the remaining feature fields from `Member` (focus count, day budget, done praise,
  listen first, check-in reviews, calendar details and the others that belong to one
  module) and from `Family` (takeout budget, staples, laundry hours, task owners where
  feature-specific) into module preferences or module settings. Keep on `Member` only what
  core uses: identity, role, Telegram, quiet hours, daily limit, PDA, phrasing, busy times,
  tracking, kind costs, AI tier.
- The settings page renders a section per loaded module from its preferences model (field
  titles and descriptions from the model). The family's page keeps today's order.
- A migration drops the moved columns once their values are copied.
Tests: as CR7a; golden files identical.

### CR7b1 · Core refactor: the other per-member feature settings as preferences
Status: [x] 2026-11-07
Depends on: CR7a
Read first: CR7b above; CR7a's notes.
- Move these `Member` fields into their modules' preferences, with a data migration and
  their old messages: focus (`focus_count`, `day_budget`), tasks (`done_praise`),
  checkin_reviews (`checkin_reviews`), calendar (`calendar_details`, `calendar_twins`,
  `setup_note`), day_summary (`morning_summary`, `morning_summary_empty`), travel
  (`getting_ready_minutes`, `leave_heads_up`), gmail (`noise_emails`), conversation_mode
  (`conversation_mode`), lists (`list_style`).
- Stay on `Member` as core: identity, role, Telegram, quiet hours, daily limit, PDA,
  phrasing and its notes, busy times, tracking, kind costs, `listen_first` (the agent's own
  behaviour), `day_ends` (the day boundary `localtime` and the prompt use), `menu_bar`.
- The settings page keeps its rows, each shown when its module is loaded.
Tests: as CR7a; golden files identical; the family's settings form as before.

Notes:
- Nine more models, each declared by its module: `FocusPreferences` (focus),
  `TasksPreferences` (tasks; in `core/praise.py`, to avoid an import cycle with tasks),
  `CheckinReviewsPreferences`, `CalendarPreferences` (in
  `connectors/gcal/preferences.py`, a leaf file: busy times, travel, day summaries and
  events all read it), `DaySummaryPreferences`, `TravelPreferences`, `NoisePreferences`
  (gmail), `ConversationPreferences`, `ListsPreferences`. Core migration 0146 copies the
  values; the `members` columns stay, unused, until CR7c.
- `Member` keeps the core fields listed in the prompt, plus `listen_first` and
  `day_ends`.
- The store saves preferences as `model_dump(mode="json")`, so a time is "07:15:00";
  the morning summary's check reads that form back.
- `Preferences.on_form(services, member)` says which fields the settings page shows that
  member (None: all). Conversation mode shows its switch only where it's offered, so the
  form doesn't switch it off for anyone else (before, the page passed None for it).
- The settings page guards each input by its module: without Google there's no calendar
  or email section (they did nothing); with every module loaded the form is exactly as
  before (`test_settings_form.py`).
- Tests changed: 38 places set or read these through preferences; two website tests now
  use the Gmail and Calendar fakes so those rows are there.

### CR7c · Core refactor: household settings per module, and the old columns dropped
Status: [x] 2026-11-07
Depends on: CR7b1
- A household-level counterpart of preferences (`household_settings`: module, key, JSON
  value), with the store's read and save. Move the `Family` fields that belong to one
  module: spending (`takeout_budget_cents`), pantry (`staples`), burnout
  (`handover_cost`), thinq (`laundry_fresh_hours`, `laundry_rinse_minutes`), tasks
  (`task_owners`, where it's feature-specific). Data migration and old messages.
- A migration drops the `members` and `family` columns moved in CR7a, CR7b1 and here.
Tests: as CR7a; an existing database keeps every value.

Notes:
- `themi.accounts.household.HouseholdSettings` and `AccountStore.household(Model)`,
  `save_household(actor, Model, **changes)` (admins only), and `set_household_value(module,
  key, value)` for first-run setup (it can't import a module). Core migration 0147 makes
  `household_settings` and copies the family's values; 0148 drops the moved `members`
  (21) and `family` (4) columns. `Module.household` declares a module's model;
  `services.household_models` lists the loaded ones.
- Moved: `SpendingSettings` (takeout budget), `PantrySettings` (staples),
  `LaundrySettings` (fresh hours, rewash minutes; the thinq module's).
- Deviation: `task_owners` and `handover_cost` stay on `Family`: the energy model's task
  matching reads them, and energy is still core. They move when energy becomes a module.
- `create_family(name, timezone)` no longer takes a budget or staples; `themi init` still
  asks for the budget and saves it with `set_household_value`.
- The family page shows the budget and staples only when spending and pantry are loaded;
  the accounts page's laundry form reads `household.settings.thinq`.
- Tests changed: the seeded family saves its budget and staples as household settings;
  tests that set or read those, or the laundry times, use the household calls; the CM1a
  migration test stops before 0148 (it read a column 0148 drops); the preference migration
  tests build their old family without the seeded settings.

### CR7d · Core refactor: the settings page in sections from the modules
Status: [x] 2026-11-07
Depends on: CR7c
- Each module with preferences contributes its section of the settings page (a template
  fragment and its form handling) through `ModuleContext`; the page assembles them in
  today's order. Deviation from CR7b's "rendered from the model": the family's page keeps
  its exact words and layout, so each section is the module's own fragment, not generated.
- The core sections (quiet hours, messages, phrasing and the rest) stay in the page.
Tests: the family's form fields and section order as before; a module left out takes its
section with it.

Notes:
- The settings form is one partial per section in `web/templates/settings/`. The page
  includes them in order: the core's (`CORE_SETTINGS` in `site.py`: quiet hours 10,
  message limit 20, calendars 60, phrasing 80, gentle phrasing 90, what Themi notices 100)
  and the modules' through `ctx.settings_section(template, order)`: breaks 30, body double
  40, the chore chart 50 (cozyla_chores), email 70 (gmail).
- Saving was already generic (CR7a's `from_form` over each loaded module's model).
- The calendars and phrasing sections stay core: each mixes several modules' inputs (the
  calendar's, the day summary's, travel's and lists'; check-in reviews', praise's, focus's,
  conversation mode's), each guarded by its module. Splitting them would change the page;
  a later pack that wants its own section adds one with `settings_section`.
- Templates still live in the site's folder; CR10 gives packs their own template folders.
- Tests: the full family's sections keep their order; a module left out takes its section.

### CR8 · Core refactor: the prompt and tool groups from parts
Status: split into CR8a and CR8b (2026-11-07)
Depends on: CR7b
Read first: `src/themi/core/prompts.py`; `GROUPS` and `TOOL_GROUPS` in
`src/themi/core/tools.py`; `src/themi/core/routing.py`; CR7b's notes.
- The template names a persona: the opening lines ("You are Themi, a household assistant
  for one family...") become `persona/family.txt` in the template's package.
- `ctx.prompt(section, text)`: modules contribute rule lines to named sections ("How you
  speak", "How you act", ...). Move each household-specific rule to the module it belongs
  to (appliances, medicines to tasks, nicknames and partners to liaison, and so on).
- `ctx.tool_group(name, description, pattern)` and the group named on each tool replace the
  central `GROUPS` and `TOOL_GROUPS` tables.
- The family's composed prompt must be byte-identical to `system_prompt.txt`. Order
  fragments explicitly to get there; don't change words.
- `make router-eval` must score the same as before; record both numbers in Notes.
Tests: golden files identical; a module left out drops its rules and groups; the
router eval.

### CR8a · Core refactor: the system prompt from template and module parts
Status: [x] 2026-11-07
Depends on: CR7d
Read first: CR8 above; `src/themi/core/prompts.py`.
- The prompt's opening lines (persona) come from the template. Each rule line is a
  fragment with a key, its section ("How you speak", "How you act"), its place, and its
  owner: the core, or the module whose feature it's about. A template can replace a
  fragment's words by its key (CR12's work template needs that).
- The family's composed prompt is byte-identical to `system_prompt.txt`; the golden test
  reads the composed prompt from the app.
Tests: golden files identical; a module left out drops its lines; an override by key.

Notes:
- `themi.modules.prompt`: `PromptFragment(key, section, order, text)` and
  `compose_system(persona, fragments, overrides)`. `Services.system_text()` composes the
  template's persona (`themi/templates/family.toml`), the core's rules
  (`core/prompts.py` `CORE_RULES`, 15) and the loaded modules' (`ctx.prompt(...)`: tasks 7,
  liaison 4, memory 2, the chore chart 2, appliances, calendar, travel, spending, lists and
  follow_ups 1 each). `STABLE_SYSTEM` is gone; `build_system(..., base=...)` takes the
  composed text.
- The fragments were cut from the old text by a script that checked recomposing them gave
  it back byte for byte; the golden test now reads the app's composed prompt, unchanged.
- A template's `[prompt]` table rewords a fragment by its key ("" leaves it out): CR12 needs
  it for the core rules that use household words ("Some of the family experience direct
  requests as stressful", the washer example).
- Behaviour change: an app without a module no longer tells the model about that module's
  tools (no Google: no calendar rule; no wall: no chore chart rules).
- `make router-eval`: 138/156 (88%), the same as before CR1 (checked against the commit
  before the refactor started).
- Tests changed: tests that read "the family's prompt" use `tests/fakes/prompt.py`'s
  `FAMILY_SYSTEM` (the golden file); the hello test compares with its app's own prompt.

### CR8b · Core refactor: tool groups from modules
Status: [x] 2026-11-07
Depends on: CR8a
- `ctx.tool_group(name, description, pattern)` and the group named with each tool replace
  the central `GROUPS` and `TOOL_GROUPS`; the router and registry read the registered ones.
- `tools.json` stays identical and `make router-eval` scores the same (record both).
Tests: golden files identical; a module left out drops its group; the router eval.

Notes:
- `ToolGroup(name, description, words, examples, tools, order)` in `core/tools.py`; the
  registry has `add_group`, `groups()`, `group_names()`, `group_of(tool)`,
  `choose_groups(texts)`, `examples()` and `more_tools_for(groups)`. `GROUPS`,
  `TOOL_GROUPS`, `GROUP_EXAMPLES` and `choose_groups()` are gone.
- The groups' data is in `core/groups.py` (feature side, like keys.py: CR10 splits it by
  pack), checked equal to the old tables when it was generated. A module lists the groups
  its tools are in (`Module.tool_groups`); the loader adds them before installing it.
  Several modules may add one group (the wall's to-dos and chores, the routines). The
  settings group is the core's (`tools.SETTINGS`), added by `build_app`; breaks, burnout
  and commands add it too.
- `more_tools` is built per call from the loaded groups, so an app offers only its own;
  its registered spec has no enum (what a call is checked against). For the full family
  its spec is unchanged (`tools.json`), and every tool is in the same group (the golden test
  now asks the app's registry).
- The embedding router takes its examples as a callable (the registry's), read after the
  modules have added their groups. `recent_groups` takes `group_of`. Reviewing old replies
  (`wrong_replies.decide`) uses the whole catalog, as those replies were offered then.
- `make router-eval`: 138/156 (88%), as before the refactor.
- Behaviour change: an app without a module isn't offered its group (no Gmail: no email
  group in `more_tools`); "all" routing sends the loaded groups.
- Tests changed: tests and evals that read the old tables use `tests/fakes/groups.py`
  (rebuilt from the catalog); unit registries get `with_every_group`; two scenarios compare
  with their app's loaded groups.

### CR9 · Core refactor: workspaces and template roles
Status: [x] 2026-11-07
Depends on: CR8
Read first: the refactor doc's Tutoring section (for what roles must later support);
`src/themi/accounts/`; CR8's notes.
- `Family` becomes `Workspace` (name, timezone, template). Migration renames the table or
  adds a view; choose the smaller change and say which in Notes.
- Roles come from the template: each has a name, whether it's an admin, and which modules'
  tools it may use. The family template defines today's roles with today's permissions.
  The agent offers a member only the tools their role allows.
- `get_family()` stays as a thin alias for the family template so its 79 callers can move
  over in this prompt or later ones. List the callers that still use it in Notes.
- No global database handle anywhere: everything reaches the database through the
  workspace's store. Add a test that two apps on two database files in one process don't
  see each other's data, as groundwork for CR15.
Tests: role permissions, two workspaces in one process, golden files identical.

Notes:
- `Workspace` (name, timezone, template, and the energy model's task owners and hand-over
  cost); `Family = Workspace`. Migration 0149 adds `family.template` (default "family").
  The smaller change was kept: the table is still `family`, so no query changed.
  `store.get_workspace()`; `get_family()` stays as its alias, and `create_family` takes a
  template.
- `get_family()` callers not moved (75 calls; most read the timezone): cli, gcal sync and
  busy, cozyla chores/todos/routines, dishwasher, body_double, noise_digest, journal,
  tasks, conversation_mode, habits, travel, sidecar, cooking and its timers, maintenance,
  litter_box, events, feedback, appliances, chore_chart, liaison, day_summary, feeders,
  reminders, vacuum, connector_modules, laundry, expected, calendar, breaks, task_blocks,
  recipe_ideas, agent, routines, calendar_copies, web_search, business_hours, commands,
  spending, calls, focus, pantry, energy (model, matching, outcomes), web kit,
  connection/admin/task pages, accounts store and setup, outbox.
- Template roles: `[roles.<name>]` with `admin` and `modules` (`config.RoleSpec`). The
  family's are admin and member, both with every module. `Services.role_modules`,
  `allowed_modules(member)` and `may_use(member, tool)`; the agent sends a member only
  their role's modules' tools (and the core's), and `ToolRegistry.run` refuses one that
  isn't theirs. The registry records which module registered each tool (`module_of`).
- Not yet: `Member.role` is still the `Role` enum (admin, member), and `is_admin` reads it,
  not the template's `admin` flag. Tutoring's roles (parent, student, tutor) need `Role`
  widened to the template's names: CR13 decides them, CR14 builds them.
- No global database handle: `test_workspaces.py` runs two apps on two database files in
  one process, and neither sees the other's tasks.
- Tests changed: the old-schema helpers insert the family row with the old columns.

### CR10 · Core refactor: workspace packages
Status: split into CR10a and CR10b (2026-11-07)
Depends on: CR9
Read first: the refactor doc's Repository layout; `pyproject.toml`; `Dockerfile`; the CI
workflow; `Makefile`; CR9's notes.
- Split into `packages/themi-core`, `packages/themi-connectors`, `packages/themi-home`,
  `packages/themi-work` (empty pack and template stub), `packages/themi-tutoring` (empty).
  Keep the import package `themi` for core and standard modules; packs use `themi_home`,
  `themi_work`, `themi_tutoring`; connectors `themi_connectors`, with today's extras.
- Move files with `jj` so history follows. Tests move with their package; shared fakes stay
  in `tests/fakes`.
- `make install` installs every package in editable mode; `make test-all`, `make lint` and
  `make cov` cover them all; the layer check also stops packs importing each other.
- Dockerfile: build arguments `PACKS` (default `home`) and `EXTRAS` (today's default). The
  family image's contents match today's. `tools/smoke_container.sh` passes.
Tests: full suite green from the new layout; the container smoke test.

### CR10a · Core refactor: the standard modules stop importing home code
Status: [x] 2026-11-07
Depends on: CR9
Why first: measured on 2026-11-07, standard modules (lists, routines, reminders, reactions,
senders, task_blocks, which_list, feedback) import home code at runtime, mostly small text
helpers in groceries. Moving files into packages before untangling that would only move
the tangle across package lines.
- A pack map (`tools/check_packs.py`, run by `make lint`): the home pack's files (groceries,
  pantry, recipes and cooking, the body double, devices, the wall, Safeway, spending,
  maintenance, liaison) and a rule that no other file imports them at runtime (type-only
  imports are allowed until CR10b splits `keys.py`). The composition root is exempt.
- Move the text helpers to a standard file; invert routines and the wall's routines; the
  feedback snapshot finds the chore chart's settings without importing it; split the
  home modules out of `connector_modules.py`.
Tests: the pack check catches a planted import; golden files identical.

Notes:
- `tools/check_packs.py` (in `make lint`): the home pack is the household files in
  `themi.core` (groceries, pantry, recipes and cooking, body double, appliances and devices,
  the wall and chore chart, Safeway, spending, maintenance, liaison, which_list,
  home_modules) and their pages (grocery, maintenance, recipe, Safeway, session,
  spending). Nothing else imports them at runtime; type-only imports are allowed (keys.py),
  and `themi.app` and `themi.cli` are exempt.
- Untangled: the shared text helpers (`and_list`, `item_name`, `asks_to_add`,
  `picture_asks_to_add`, `refuse_spending`) are in `core/wording.py` (groceries still
  re-exports the ones it uses); the routines' texts and checks live in `routines.py` and the
  wall's routines import them; the feedback snapshot finds the chore chart's settings by
  module name; `/groceries/add` moved from the lists page to `web/grocery_pages.py`, the
  groceries module's page.
- `core/home_modules.py` holds the home connector modules (Spotify, OurGroceries, Keep,
  Cozyla, Home Connect, ThinQ, Roborock, Tuya, CatGenie); `connector_modules.py` keeps the
  email audit, Google Tasks and travel. Entry points moved with them (run `make install`).
- A settings section can bring values and a save step
  (`ctx.settings_section(..., values=, save=)`); the body double's per-job modes use it, so
  the settings page no longer imports the body double.
- Judgement call recorded: which_list and liaison are home (which list an item goes on;
  notes between partners); routines, focus, burnout and the rest stay standard.
- Not checked yet: standard modules use the connectors' code (tasks uses calendar events);
  work has the connectors, so that's left for CR10b's split.
- Golden files identical.

### CR10b · Core refactor: workspace packages
Status: split into CR10b1, CR10b2 and CR10b3 (2026-11-07, un-deferred at Michael's ask)
Depends on: CR12 (moved after it on 2026-11-07: the work template runs from one package, and
the physical split is the riskiest move left; CR10a leaves it a matter of moving files)
Read first: CR10 above; CR10a's notes.

Notes (2026-11-07, deferred during the auto run, a judgement call to confirm):
- Not started. Two things still tie the packs together, so moving files now would give
  packages that all depend on each other: (1) standard modules use connector code at
  runtime (tasks imports calendar events, which import the Google Calendar connector);
  (2) `core/keys.py` and `core/groups.py` name home types and groups for type checking.
- Before the move: give the standard modules' calendar use a seam (the calendar module
  provides what tasks needs), extend `tools/check_packs.py` to a connectors pack, and split
  keys and groups by pack. Then the move is mechanical (a codemod over imports, as CR3's).
- Nothing in the work template or tutoring's design needs it: an instance's modules come
  from themi.toml, and the image can keep holding every pack.

### CR10b1 · Core refactor: a Google pack the standard modules don't import
Status: [x] 2026-11-07
Depends on: CR12
- The Google pack: Gmail and its email features, Calendar and events, Google Tasks, travel
  heads-ups, and the Google connectors. `tools/check_packs.py` checks it too: the core and
  standard modules import neither pack at runtime; the Google pack doesn't import home.
- Seams: the matching helpers (`title_matches`, `near_twin`, `words_in_common`) move to
  `core/wording.py`; a calendar's neutral shapes (`Entry`, `event_line`) and
  `CalendarPreferences` move to `core/calendar_view.py`; the feedback snapshot finds the
  calendar's, email's and travel's settings by module; connector settings split by pack.
- "Every known group" comes from the installed modules' `tool_groups`, not one catalog, so
  each pack's groups can live with it. `keys.py` stays core: its keys are names with
  type-only imports.
Tests: the pack check, with planted imports; golden files identical.

Notes:
- `tools/check_packs.py` now knows three packs: core (with the standard modules), Google
  and home. Core imports neither at runtime; Google doesn't import home; home may use Google
  (the cookbook). Type-only imports are allowed; `themi.app`, `themi.cli` and the two
  Accounts pages (`google_pages`, `connection_pages`) are exempt until those pages get
  sections per pack.
- Seams: `title_matches`, `near_twin`, `words_in_common` and `name_key` live in
  `core/wording.py` (events, tasks, routines, burnout and which_task use them there);
  `core/calendar_view.py` holds `Entry`, `event_line` and `CalendarPreferences` (the
  calendar connector imports them); the feedback snapshot reads email's and travel's
  settings by module name.
- Settings by pack: `connector_settings.py` (search, and the shared checks),
  `google_settings.py` (Google, travel), `home_settings.py` (OurGroceries, Cozyla, Spotify,
  Home Connect, ThinQ). Groups by pack: `groups.py` keeps the ones standard modules use
  (schedules, calendar, web, lists, wall), `google_groups.py` has email, `home_groups.py`
  the other eight. The wall group stays core because the routines module's tools are in it;
  its description still names the Cozyla wall.
- `config.all_groups()` and `any_group_of(tool)` gather every group from the installed
  modules (reviewing old replies, and the test tables); the single catalog is gone.
- Travel heads-ups are the Google pack's (they need calendar events).

### CR10b2 · Core refactor: the module code out of the core folder, into its packs
Status: [x] 2026-11-07
Depends on: CR10b1
- `src/themi/core` keeps the core (agent, services, tools, prompts, rules, approvals,
  routing, naming, keys, wording...); the standard modules move to `src/themi/standard`;
  the Google pack to `src/themi_google`, the home pack to `src/themi_home` (their features,
  connectors, website pages and templates). One distribution still: the image holds every
  pack, and themi.toml picks.
- Templates are found through a `themi.templates` entry point group, so each pack ships its
  own (family with home, work with the core).
- A codemod moves the imports (src, tests, tools, entry points); the checks follow.
Tests: everything, golden files identical.

Notes:
- Layout: `src/themi/core` keeps the core (agent, services, tools, prompts, rules,
  approvals, routing, naming, keys, groups, wording, calendar_view, the shared settings);
  `src/themi/standard` has the 30 standard modules; `src/themi_google` the Google pack
  (features, `connectors/`, `web/email_pages.py`); `src/themi_home` the home pack (features,
  `connectors/`, `web/` pages, `templates/family.toml`). Core connectors (search, travel's
  TomTom client) stay in `themi.connectors`.
- One distribution still: setuptools finds the three top-level packages; `make install`,
  the Dockerfile and CI need no change. A clean install was checked to hold every package,
  template, page template and migration, and all 61 modules' entry points.
- Templates are found through the `themi.templates` entry points (name -> package):
  family is the home pack's, work and empty the core's. `config.template_packages()`.
- A codemod moved 112 files and rewrote 316 (imports, entry points, module-path strings);
  `from themi.core import a, b` lines were split by where each name went.
- The checks follow the packages: `check_packs.py` reads a file's pack from its top-level
  package; `check_layers.py` counts `themi.standard`, `themi_google` and `themi_home` as
  outside the core; `check_clock.py` scans every package. Coverage measures all three.
- The website's page templates and static files are still in `themi/web/templates` and
  `static`, home and Google pages' ones too: a pack bringing its own template folder is a
  follow-up for CR10b3.
- Setup the user may need: `make install` again (new packages and entry points). `make dev`
  snapshots saved before this name the old connector modules; if one won't load, `make
  dev-reset`.
- `make router-eval`: 138/156, unchanged; golden files identical.

### CR11 · Core refactor: the setup wizard
Status: [x] 2026-11-07
Depends on: CR10a
Read first: the refactor doc's Configuration section; `src/themi/cli.py` (`init`);
CR10's notes.
- `themi setup [--dir PATH]`: pick a template or none; toggle modules, adding requirements
  with a line saying why; for each module run its `setup` steps (secret answers hidden);
  run each module's `check(settings)` (a new optional module method) against the real
  service; write `themi.toml` and `.env` (mode 600, never overwriting without asking);
  finish with the website links still to do (Google linking, Spotify and the like).
- `themi setup --check` reruns the checks against existing files.
- Give every connector module its setup steps and check. Checks go through the same clients
  as the module, so tests run them against fakes.
- The wizard's prompts read like Themi's: plain, no pressure.
Tests: a scripted run for the family template and for an empty template (input fed in,
files compared); a failing check; `--check`; secrets never written to `themi.toml`.

Notes:
- `themi setup [--dir PATH]` (`themi/setup_wizard.py`): the Telegram token (hidden), a new
  secret key, the public address; a template or `empty` (new: no modules, a plain persona);
  modules to leave out and to add, with what they need added and said; each module's
  questions; then `themi.toml` (plain answers, `[module.<name>]`) and `.env` (secrets,
  mode 600), never replacing a file without a yes. It ends by trying each module and
  listing what's left on the website. `themi setup --check` tries an existing setup again.
- Questions come from the settings models: `env_field(..., ask=, help=)`, read by
  `questions(model)`. A model shared by two modules (the wall's) is asked once and its
  plain answers go to both modules' sections.
- `Module.check()` (async, on the built module, through its own client): OurGroceries reads
  the list, the wall runs `themi cozyla check`'s read, web search searches once, travel
  geocodes a test address. Others have nothing to try without a person signing in: they say
  what's left instead (`Module.website`): Google, the cookbook, Spotify, Home Connect,
  ThinQ, Roborock, the feeders, the litter box, Keep.
- Tests: scripted family and empty runs, a failing check (with `--check`), keeping a file,
  the wall asked once; each check against its fake.

### CR12 · Core refactor: the work template
Status: [x] 2026-11-07
Depends on: CR11
Read first: CR11's notes.
- `themi_work/templates/work.toml`: one member as admin; modules tasks, reminders,
  follow_ups, focus, day_summary, business_hours, lists, memory, journal, feedback,
  commands, web_search, google, gmail, calendar, google_tasks.
- A work persona (`persona/work.txt`): Themi as a work assistant for one person. The
  phrasing shield and energy model stay on, with the member's defaults set plain.
- No household words in anything the work template sends: a test greps the composed prompt
  and tool descriptions for a list of household words (washer, pantry, partner, chore,
  family).
- A scenario: boot the work template from a `themi.toml`, pair Michael, add a task with a
  due time, get its reminder, mark it done.
- DEPLOY.md: running a second instance next to the family one (its own data volume, bot
  token and port).
Tests: the scenario; the household-words test; the setup wizard's work run.

Notes:
- `themi/templates/work.toml` (in the core package for now; CR10b moves it to the work
  pack): memory, journal, google, gmail, lists, tasks, follow_ups, email_audit, reminders,
  business_hours, day_summary, focus, calendar, web_search, reactions, wrong_replies,
  commands, feedback, google_tasks; a work persona; admin and member roles with every
  module. The phrasing shield and energy model stay on; members default to plain phrasing.
- Templates can now reword tools as well as rules: `[tools.<name>]` (`description`, and
  `fields` for argument descriptions) and `[groups.<name>] description`
  (`ToolRegistry.reword`). Only what's sent changes; calls are checked against the real
  specs. The work template rewords 4 rules, the schedules group and 15 tools that talked
  about a family, partners, chores or the family calendar.
- Not reworded yet: `build_system`'s header over locked rules ("Locked household rules
  (they apply to everyone in the family)") shows once a work rule is locked; a small
  follow-up (it takes the template's word for the rules' scope).
- `docs/DEPLOY.md` section 12: a second Themi next to the family's (own folder, bot,
  secret key, port, volume, Funnel port).
- `Scenario(..., modules=, template=)` runs another template's app; `test_work_template.py`
  boots work from a themi.toml, pairs Michael, adds a task with a due time, gets its nudge
  and marks it done; checks no household word is sent to the model (prompt and every tool
  and argument description); and runs the wizard for work.

### Round two (2026-11-08)

From Michael's asks after the first run: run the simulator with other module setups; a
website built from the modules; finer Google modules; modules grouped by kind with setup
asking by kind (channels, AI providers, capabilities); Cozyla as its own module. The design
is the refactor doc's "Round two" section. CR13 to CR15c (tutoring) still wait for its spec,
so "run the core refactor track" goes on from CR16.

### CR16 · Round two: the simulator with any module setup
Status: [x] 2026-11-08
Depends on: CR12
- `make dev TEMPLATE=work MODULES=-safeway,+travel`, or `make dev CONFIG=path/to/themi.toml`.
  The fakes stand in for the chosen connector modules (as `make dev` does today); a module
  not chosen isn't loaded, whatever fakes exist.
- Modules are chosen as `themi run` chooses them (`resolve_modules`), with each module built
  from the fakes instead of from settings: `resolve_modules` takes the instances to use.
- Each setup keeps its own dev data (`data/dev` for the family, `data/dev-<name>` otherwise)
  and its workspace is made from its template. The simulator page says which setup it is.
Tests: resolving with given instances; the dev runner builds a work setup with the fakes
(no network); `make dev` with no options is as before.

Notes:
- `make dev TEMPLATE=work`, `make dev MODULES="-safeway,+travel"` (the family's, changed) or
  `make dev CONFIG=path/to/themi.toml`; `python -m tools.dev --template/--modules/--config`.
  `make dev` with none is exactly as before (data/dev, the family's list).
- `resolve_modules(..., given=)` takes modules built already: the dev runner builds the
  family's on the fakes (`family_modules(**fakes)`) and resolves the chosen setup from
  them, so requirements and leaving-out work as in `themi run`. `build_runtime(...,
  config=)` passes the setup through; `App.modules` is what was loaded.
- Each setup keeps its own data: `data/dev-work`, `data/dev-family_minus_safeway...`,
  `data/dev-<the toml's name>`; its workspace gets its template; `make dev-reset` deletes
  them all. The banner names the setup and how many modules it has.
- Checked by running `python -m tools.dev --template work` for real: 19 modules, both
  Google fakes linked.
- Small follow-up: the banner's "Fakes:" line lists every fake that started (the wall,
  OurGroceries, Keep), even when the setup doesn't load their modules.

### CR17a · Round two: the dashboard and Accounts page in module sections
Status: [x] 2026-11-08
Depends on: CR16
- `ctx.dashboard_panel(template, order, values=)` and `ctx.accounts_section(template,
  order, values=, routes=)`, like CR7d's settings sections. Today's panels and the Accounts
  page's connections (Google accounts, the cookbook, each device) move into their modules.
- The pack check's exemptions for `google_pages` and `connection_pages` go.
Tests: the family's dashboard and Accounts page show the same sections in the same order;
a module left out takes its section with it.

Notes (2026-11-08):
- `ctx.dashboard_panel`, `ctx.accounts_section` (with `household=True` for the rows under
  "Household connections") and `ctx.waiting_link` (a line in "Waiting on you" standing for
  some actions: the noise digest's emails). A section whose `values` gives None isn't shown.
- Dashboard: the core keeps alerts, "Waiting on you" and "Recently"; tasks (20), around the
  house (30, appliances) and the grocery list (40, groceries) are panels under
  `templates/dashboard/`. "Got it" (`/groceries/{id}/bought`) moved to the groceries pages.
- Accounts: `themi/web/accounts_page.py` is the core page. `google_pages` moved to
  `themi_google/web/` (the google module registers it with its section); the family
  calendar row is the calendar module's; `connection_pages` became
  `themi_home/web/device_pages.py`, one row and router per device module, and Spotify's.
  Safeway's pointer line is the safeway module's. Templates are under `templates/accounts/`.
- Without the google module, the commands module shows "Linking Gmail isn't set up on this
  server yet" on Accounts (what `/link gmail` says), so the old test keeps passing.
- The cookbook line stays inside each Google account's row (it's per account), read
  through `keys.recipes`; a per-row hook wasn't worth it.
- Deviation: with the tasks or groceries module left out, their panel goes; before, an
  empty "On your list" and "Grocery list" showed.
- The pack check has no exemptions left but `themi.app` and `themi.cli`. Golden files are
  unchanged. Tests: `tests/scenarios/test_module_sections.py`.
- Still core: the CSP's form targets read Google, Home Connect and Spotify through keys
  (a follow-up could make it a module hook). Pack templates still live in the core's
  template folder: CR17b.

### CR17b · Round two: each pack's own page templates and static files
Status: [x] 2026-11-08
Depends on: CR17a
- A module's pages render templates from its own package (`ctx.web(..., templates=)`): the
  site's loader searches the core's folder, then each loaded pack's. Static files likewise,
  under `/static/<pack>/`. The home and Google pages' templates move to their packs.
Tests: every page renders; package data includes each pack's templates.

Notes (2026-11-08):
- Deviation: no `templates=` argument. A loaded module from a pack brings the pack's `web`
  folder on its own (`ModuleContext` finds it next to the package; `services.web_folders`
  by short name, "home" and "google"). A third pack works the same way with no wiring.
- The site's Jinja loader searches the core's templates, then each loaded pack's. A test
  checks no template name is in two places (the core's would hide the pack's).
- Static files: one `/static` mount (`PackStatic` in site.py) serves the core's files and
  `/static/<pack>/...` from the pack's `web/static`, so the golden routes didn't change.
  `asset("home/kitchen.js")` and `inline_svg("home/chameleon/...")` take the pack's name.
- Moved: the Google pack's Accounts rows, calendars, the noise digest page and the email
  settings; the home pack's device rows, recipes, kitchen, cookbook, Safeway, spending,
  upkeep, the session page, two settings sections and two dashboard panels; the session
  page's script, sounds and chameleon, and the kitchen and cookbook scripts.
- Tests changed for moved wiring: test_session_page (the sounds are under
  /static/home/audio/), test_session_page_assets (the folder). The capacity-words check
  now reads every pack's templates, in subfolders too (it read only the core's top level).
  New: tests/scenarios/test_pack_pages.py (every GET page renders with every fake on;
  a pack's static files and the path check), and package data per pack.

### CR18a · Round two: Google permissions asked per module
Status: [x] 2026-11-08
Depends on: CR17a
- Each Google module declares the scopes it needs (`google_scopes`); linking asks for the
  loaded modules' scopes only. An account linked before a module was added shows "Link
  again for <what>" on Accounts (the cookbook's pattern, RC1a).
Tests: the work template asks for Gmail, Calendar and Tasks scopes and not Drive; adding the
cookbook asks for Drive on the next link.

Notes (2026-11-08):
- `ScopeNeed(what, scopes, missing)` in the Google connector. A module declares
  `google_scopes = (ScopeNeed(...),)`: gmail (Gmail), calendar (the calendar's three),
  google_tasks (Tasks), recipes (Drive, for the cookbook). The google module reads them
  from the installed modules (`ctx.modules`, new) when someone links.
- `GoogleAccounts.link_url(member, redirect)` asks for "openid email" plus the loaded
  modules' scopes, in the old order, so the family's request is unchanged. A
  `GoogleAccounts` built without modules (unit tests) still asks for everything.
- Gmail must be granted only when the gmail module is loaded.
- Accounts: each linked account lists what it doesn't allow yet, in the module's words
  (the Tasks and Drive sentences are the old ones), with a "Link again for <what>" button.
  The "Google Tasks: Themi takes what you add by voice" line shows only with google_tasks.
- Tests: tests/scenarios/test_google_scopes.py.

### CR18b · Round two: Gmail and Calendar split into base and feature modules
Status: [x] 2026-11-08
Depends on: CR18a
- `gmail` keeps the sync and its tools; triage, forwarding, urgent senders, expected emails
  and the noise digest become modules requiring it. `calendar` keeps the sync and events;
  busy times, task blocks, twins and copies become modules requiring it.
- The family and work templates list them all; golden files identical.
Tests: each feature module installs alone on its base; a base with no features works.

Notes (2026-11-08):
- Gmail: `gmail` (the sync, its executors, `gmail.poll`) plus `email_triage`,
  `email_forwarding`, `urgent_senders`, `expected_emails` and `noise_digest`. Expected
  emails and the noise digest require triage too: they see mail through its verdicts.
  The email tools come with the features that use them (the base registers none).
- Calendar: `calendar` (the sync, events, tasks on the family calendar) plus
  `calendar_busy` (busy times, and what the agent sees of today), `calendar_twins` and
  `calendar_copies` (both require busy times: they run when calendars are read) and
  `task_blocks` (busy times optional).
- The noise preference stays stored under "gmail" (no data moves); its settings section
  and the dashboard's noise link are the noise digest's.
- The family and work templates and `family_modules` list every feature in the old
  install order, so the golden files are identical.
- test_module_lists changed for moved wiring: its map of each module's jobs and what
  needs what. New there: each feature installs alone on its base; the bases alone work.

### CR19 · Round two: module kinds, AI providers and capabilities as modules, setup by kind
Status: [x] 2026-11-08
Depends on: CR18b
- `Module.kind`: channel, ai, capability, connector or feature. Each AI provider (Claude,
  Gemini, OpenAI-compatible, Cloudflare) becomes a module registering its adapter; a Themi
  needs at least one. Capabilities: voice notes (transcription), pictures (reading photos),
  image generation (with its own provider key; without it, picture-making tools and step
  pictures aren't offered).
- `themi setup` asks by kind, in order: how you'll talk to Themi (channels), which AI
  providers, which capabilities, then services and features.
Tests: a template without image generation offers no picture tools; setup's order; golden
files identical for the family (every provider and capability on).

Notes (2026-11-08):
- `Module.kind` (`themi.modules.KINDS`): every module has one. Connectors are those that
  bring an outside service (Google, Gmail, Calendar, Google Tasks, travel, web search, the
  wall, the devices, Spotify, the grocery mirrors); the rest are features.
- AI providers (`themi/standard/ai_providers.py`): `claude`, `gemini`,
  `openai_compatible` (Ollama, LM Studio, others) and `cloudflare` (pictures only). Each
  registers its adapter builder with `ctx.ai_adapter`. The router builds a backend only
  with a loaded module's builder; other kinds fail as a permanent error, so the chain
  falls through. The AI page offers only loaded kinds. The adapters stay in `themi.ai`
  (the architecture rule); the router hands them out (`builders_for`).
- At least one provider: `resolve_modules` refuses a config with none. The empty
  template now holds `gemini`. The wizard keeps gemini when every provider is left out.
- Capabilities (`themi/standard/capabilities.py`, names in `themi/core/capabilities.py`):
  - `voice_notes` and `pictures`: without them a voice note or a picture gets a plain
    word that typing works. Reading a recipe from a picture is offered only with
    `pictures`.
  - `image_generation`: `step_pictures` requires it, so its tools go without it. The AI
    page hides the voice-note and picture-model jobs when their capability isn't loaded.
- Deviation: image generation's "own provider key" is the picture-model backend each
  member already chooses on the AI page (per-member keys through the router, a rule the
  code keeps). There's no new household-wide key.
- `themi setup` asks by kind, in order: channels (none yet, so skipped until CR20b), AI
  providers, capabilities, then services and features. Each step has its own wording.
- The family and work templates list the providers and capabilities. Work has no
  cloudflare or image_generation. Golden files identical.
- Tests changed for the new rules: test_home_modules (step pictures need image
  generation), test_dev_setups (its given modules include an AI provider). New:
  tests/scenarios/test_module_kinds.py.

### CR20a · Round two: a channel seam, and channel identities for members
Status: split into CR20a1 and CR20a2 (2026-11-08)
Depends on: CR19
- A `Channel` protocol in core (receive events, send and edit texts with buttons, typing,
  pictures, groups) that the outbox and agent use instead of `TelegramChannel`.
- `member_identities` (member, channel, external id) in place of `members.telegram_user_id`,
  with a migration and the store's lookups by channel.
- Split it in two if it doesn't fit a session (it touches about 50 files).
Tests: everything still runs over Telegram; golden files identical.

### CR20a1 · Round two: the Channel protocol
Status: [x] 2026-11-08
Depends on: CR19
- `themi.channels.base.Channel`: start, stop, run, receive (its `handler`), send and edit
  texts with buttons, pictures, reactions, typing, the command menu. The app, runtime,
  agent, inbound handlers and outbox name it instead of `TelegramChannel`.
Tests: everything still runs over Telegram; golden files identical; a fake channel that
isn't Telegram satisfies the protocol and carries a reply.

Notes (2026-11-08):
- `themi/channels/base.py`: `Channel` (runtime-checkable): `handler`, `last_poll_at`,
  start, stop, run, send_text, edit_text, typing, publish_commands. Pictures and reactions
  are their own small protocols, since the outbox already looks for them with `getattr`.
- The app, the agent and inbound handlers name `Channel`. Only the composition root
  (`themi.cli`) builds a `TelegramChannel`.
- Telegram-only parts stay Telegram's: the Mini App sign-in checks for `web_app_user`,
  and the family group lives on the Telegram channel. CR20b moves the channel into a
  module.
- Tests: tests/integration/test_channel_seam.py (Telegram is a Channel; a made-up
  channel carries a message in and the reply out). Golden files identical.

### CR20a2 · Round two: channel identities for members
Status: [x] 2026-11-08
Depends on: CR20a1
- `member_identities` (member, channel, external id) in place of `members.telegram_user_id`,
  with a migration that copies them, and the store's lookups by channel. `Member` keeps a
  `telegram_user_id` read from it, so the code that reads it doesn't change yet.
Tests: the migration copies; lookups by channel; pairing writes an identity; golden files
identical.

Notes (2026-11-08):
- Migration 0150: `member_identities (member_id, channel, external_id)`, one per member
  per channel and one member per identity, copied from `members.telegram_user_id`.
- Deviation: the old column stays, emptied and unread. SQLite can't drop a UNIQUE column
  without rebuilding `members`, and every table cascades from it.
- The store reads a member with their Telegram id from the identities. New:
  `member_by_identity`, `identity`, `identities`, `set_identity`. Pairing writes an
  identity; `member_by_telegram` is a lookup by channel.
- `Member.telegram_user_id` is still how code asks "can Themi reach them". CR20b, with a
  second channel, is where that becomes "on any channel".
- Tests changed for moved wiring: test_dev_prod_copy (ids are in member_identities, and
  `make dev-prod`'s copy pairs them there), and the old-schema helper in
  test_member_preferences (raw member rows: today's store needs the new table). New:
  tests/unit/test_member_identities.py. Golden files identical.

### CR20b · Round two: Telegram as a channel module, and a website chat channel
Status: [x] 2026-11-08
Depends on: CR20a
- Telegram's channel becomes the `telegram` module (kind channel). A `web_chat` module adds
  a chat page on the website, for someone who uses only the site; it renders buttons as
  buttons.
Tests: a scenario over the web channel alone; a member on both channels.

Notes (2026-11-08):
- `ChannelSet` (`themi/channels/channel_set.py`) is the app's channel: every loaded
  channel as one. It notes which channel each person last wrote from and sends there,
  otherwise to the first channel they're on, otherwise to the first channel. Edits go
  the same way. Group sends (`chat_id`) go to the channel with the family group.
- `telegram` (kind channel, `themi/standard/telegram.py`) holds the bot token setting, so
  `themi setup` asks for it in the channel step, not with the core's. The runner still
  builds Telegram's channel (it knows the simulator's address), only when the setup has
  the module. The app adds it before modules install.
- `web_chat` (kind channel, `themi/standard/web_chat.py`, its own migration track) adds
  `/chat`. Opening the page gives the member a "web_chat" identity. What they write goes
  to the agent; Themi's messages are kept with their buttons, shown as buttons; a tap is
  a button event like Telegram's. Mini App buttons aren't shown there.
- `Member.channels` and `Member.reachable` (on any channel) replace "has a Telegram id"
  wherever a feature asks whether Themi can write to someone. The Telegram-only
  checks stay: pairing, the family group, the Family page's "On Telegram".
- Not in the family or work templates. Add it with `+web_chat`, or in `themi setup`.
- Tests changed for moved wiring: test_architecture (the channel set hands on the
  outbox's sends), test_channel_seam (the app's channel is the set), my CR19 setup-order
  test (a channel step now). New: tests/scenarios/test_web_chat.py. Golden identical.

### CR20c · Gate: Discord and Slack channels
Status: split (2026-11-08): Michael chose Slack first, for the work Themi (SL1 to SL6, in
the Slack section at the end). Discord is deferred.
Depends on: CR20b
Gate: needs a Discord bot and a Slack app to test against, and Michael's call on which
first.

**Blocked:** (2026-11-08) needs a Discord bot and a Slack app to test against, and
Michael's call on which comes first. The seam is ready: a channel module implements
`themi.channels.base.Channel` and calls `ctx.channel(name, channel)`; members get an
identity per channel (`store.set_identity`). CR21 doesn't depend on this, so the run
went on to it.

### CR21a · Round two: the chore chart as its own household module
Status: [x] 2026-11-08
Depends on: CR16
- The chore chart (limits per person, which chores are up, "a different one") becomes a
  `chore_chart` module in the home pack, independent of any display: its table holds which
  tasks are on the chart, in place of `tasks.on_chart`; the website shows the chart.
  `tasks.off_wall` becomes a generic "keep off shared displays" flag.
- `cozyla_chores` requires `chore_chart` and only shows it on the wall.
Tests: the chart works with no wall; the family's golden files identical.

Notes (2026-11-08):
- `chore_chart` (home pack, `themi_home/chore_chart.py`) owns the chart. That covers the
  queue, limits, "a different one", `put_task_on_chore_chart`, the chart's settings
  section and a "Chore chart" dashboard panel (the chores up for them now).
- Its own track (`chore_chart_schema`) has `chart_tasks`, copied from `tasks.on_chart`.
  That column stays, unread, since the core's migrations run before a module's.
  `Task.on_chart` and `TaskBoard.put_on_chart` are gone; ask the chart (`has`,
  `on_chart`, `put_on`, `take_off`).
- With no display, the chart brings chores up itself when a hold is checked, at most
  every 5 minutes, so no new job is needed. A display that syncs it (the wall) sets
  `display_refreshes` and keeps its own timing, so the wall behaves exactly as before.
- `tasks.off_wall` is `off_displays` (core migration 0151 renames it).
- `cozyla_chores` requires `chore_chart` and only shows it on the wall. The chart's
  preferences stay stored under "cozyla_chores" (no data moves).
- The chart's tool texts still say "the Cozyla wall's chore chart" (golden files
  identical); CR21b/CR21c is where the words lose the wall.
- Tests changed for moved wiring:
  - test_chore_chart and test_cozyla_chores: putting a one-off on the chart is the
    chart's now.
  - test_email_audit: the column's new name.
  - test_settings_form: the chart's section comes with chore_chart, not the wall.
  - New: tests/scenarios/test_chore_chart_module.py. Golden identical.

### CR21b · Round two: a mirror seam for lists, tasks and routines
Status: [x] 2026-11-08
Depends on: CR21a
- A `mirrors` seam in core: a display or app that keeps a list, a task list or a routine in
  step registers itself (its item limit, its ticks coming back, its "ticked there" praise).
  `lists.cozyla_list_id` and the list items' wall columns move to the mirror's own tables;
  `routines.mark_on_wall` and `praise.from_wall` become mirror events.
- No standard module names Cozyla or the wall afterwards (a check).
Tests: lists, tasks and routines with no mirror; the wall's sync as before.

Notes (2026-11-08):
- `themi/modules/mirrors.py` (kernel level, by the layer rule): a `Mirror` (name, where
  people see it, item limit) and `services.mirrors`. Lists ask `keeping_list` and tell
  `items_leaving`, `lists_leaving`, `items_reset`. `ctx.mirror` registers one.
- Renamed hooks: `TaskBoard.display_notes` (was wall_notes), `complete(ticked_on=...)`
  (was `wall=True`), `put_on_displays` (was put_on_wall). Praise is
  `praise.ticked_there(..., where)`, reading the place back from the queued text, so
  "Ticked off on the wall: ..." reads exactly as before.
- The wall's own tables, each in its module's track; the old columns stay, unread:
  - `cozyla_todos`: `wall_lists`, `wall_list_items` (was lists.cozyla_list_id, wall_name,
    list_items.cozyla_todo_id, wall_title, wall_done).
  - `cozyla_chores`: `wall_seen_ticks` (was routine_ticks.on_wall_at; cascades from the
    tick).
  The list sync selects them under new names, so the old columns can't shadow them.
- Wording: the standard modules' docstrings say "a display". Two routine tools lost
  their wall sentence, and the family template rewords them back exactly, so golden files
  are identical. The routine group is `groups.ROUTINES`, an alias of WALL ("wall" stays
  its name in the golden files). The tracking label says "a display's routines" (on the
  settings page too), a small wording change the family will see.
- The check: test_architecture's `test_no_standard_module_names_cozyla_or_the_wall`.
- Tests changed for moved wiring:
  - test_wall_lists: a list's wall id is in the wall's table.
  - test_lists and test_faster_replies: they fake a list on the wall with a mirror, not
    the column.
  - New: tests/scenarios/test_mirrors.py.

### CR21c · Round two: Cozyla as its own package that only syncs
Status: [x] 2026-11-08
Depends on: CR21b
- `themi_cozyla`: the Cozyla connector and its modules (to-dos, lists, the chart's and
  routines' display), its settings, pages and templates. It may use home; home doesn't use
  it (the pack check). The family template lists its modules.
Tests: the family with and without Cozyla; golden files identical with it.

Notes (2026-11-08):
- `src/themi_cozyla` holds:
  - the connector (`themi_cozyla.connector`, was `themi_home.connectors.cozyla`);
  - `cozyla_todos`, `cozyla_lists`, `cozyla_chores`, `cozyla_routines`, `routines_wall`;
  - both schema tracks;
  - the modules (`cozyla_modules.py`) and `CozylaSettings` (`settings.py`).
- Module names and entry points keep their names (`cozyla_todos`, `cozyla_chores`). The
  family template lists them as before.
- Home doesn't use it any more. The dishwasher and vacuum catch `MirrorError`
  (themi.modules.mirrors), which `CozylaError` now is. The chart asks
  `themi.standard.repeat.fixed_days`, which the wall's schedule uses too.
- The pack check knows a third pack: Cozyla may use home and Google; nothing uses it.
  `themi.app` and `themi.cli` still wire it, as the composition root.
- The snapshot fakes may rebuild `themi_cozyla.connector` dataclasses.
- Tests changed for moved wiring (import paths): test_module_settings, test_config,
  test_prompt_parts, test_module_checks, and the path rewrite across the Cozyla tests.
  New: tests/scenarios/test_cozyla_pack.py, plus a pack-check case. Golden identical.
- Follow-up: CR10b3 (a distribution per pack) would make this a separate install.

### CR21d · Round two: drop the columns the modules copied out
Status: [x] 2026-11-08
Depends on: CR21c
- Each module drops the old core columns its own `0001` copied, in a `0002` in its own
  track, so the drop always comes after the copy (core migrations run before a module's,
  so a core migration could drop them first on a Themi that jumps several releases):
  `chore_chart` drops `tasks.on_chart`; `cozyla_todos` drops `lists.cozyla_list_id`,
  `lists.wall_name`, `list_items.cozyla_todo_id`, `wall_title` and `wall_done`;
  `cozyla_chores` drops `routine_ticks.on_wall_at`.
- Without the module, its columns stay (empty, or meaningless there).
- `members.telegram_user_id` stays: it's UNIQUE, so dropping it means rebuilding
  `members` with foreign keys off, which the migration runner can't do yet.
Tests: an old database upgraded straight to the newest keeps every value in the new
tables and loses the old columns; a module not loaded leaves its columns.

Notes (2026-11-08):
- Three `0002` migrations: `chore_chart_schema/0002_drop_tasks_on_chart.sql`,
  `cozyla_todos_schema/0002_drop_list_columns.sql`,
  `cozyla_chores_schema/0002_drop_on_wall_at.sql`. No index, view or trigger used them.
- A module that drops a core table's column is unusual. It's the owner of that data,
  and its own track is the one place the drop is sure to come after the copy.
- Follow-up, not scheduled: `members.telegram_user_id` (empty, unread). Dropping it needs
  a runner that can rebuild a table outside a transaction with foreign keys off, then
  check them; try it on `make dev-prod`'s copy first.
- Test changed for moved wiring: test_cozyla_todos replays old migration 0043, whose SQL
  reads `tasks.on_chart`; it now reads chart_tasks in its place. New:
  tests/unit/test_dropped_columns.py. Golden identical.

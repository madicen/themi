# Modules page: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| MP1 | Modules page: groups in the manifest | Modules page | [x] 2026-11-19 |
| MP2 | Modules page: turning many on and off | Modules page | [x] 2026-11-19 |
| MP3 | Modules page: one module's sheet | Modules page | [x] 2026-11-19 |
| MP4 | Modules page: what each module owns | Modules page | [x] 2026-11-19 |
| MP5 | Modules page: every setting on the module's page | Modules page | [x] 2026-11-19 |
| MP6 | Modules page: the list, quicker to use | Modules page | [x] 2026-11-19 |
| MP7 | Modules page: a module's page, quicker to use | Modules page | [x] 2026-11-19 |
| MP8 | Modules page: a colour for each group, an icon for each module | Modules page | [x] 2026-12-17 |
| MP9 | More and Settings in the group colours | Modules page | [x] 2026-12-17 |
| MP10 | Modules page: Yours, where it opens | Modules page | [x] 2026-12-17 |
| MP11 | Modules page: Browse, and a page for each group | Modules page | [x] 2026-12-17 |
| MP12 | Modules page: a module's page as a listing | Modules page | [x] 2026-12-17 |
| MP13 | Modules page: sample chats, core and Google | Modules page | [x] 2026-12-17 |
| MP14 | Modules page: sample chats, home; the README and pictures | Modules page | [x] 2026-12-17 |

The Modules page as a marketplace, and its colours on More and Settings. From Michael
(2026-12-17), after the Settings and More pages were redone: "Let's do something similar to the
Modules page. Let's try to structure it more like a marketplace." He settled the look on a mock
the same day: it opens on Yours, sample chats stay, all 17 colours stay, and every row on
Settings and on Yours has an icon.

Design source: the [Themi Modules Page Rework Plan](https://claude.ai/artifact/Ja9RuEn7ce5CUnM6WQqE7W),
its section "The page as a marketplace", which wins over the plan's earlier sections. The look is
in the mock, [Themi Modules page as a marketplace](https://claude.ai/artifact/DsRoshGr26fN644GTFDuhk):
read `project/Main.dc.html` with the artifact tools (every screen is made from the same file). Its
script holds the icons (`GI` for groups, `MI` for modules, `CI` for the core's settings rows) and
nine sample chats (`TALK`). Its "part way there" household is made up. What a mock draws with
inline styles and a script, Themi does with classes, links and forms.

Rules MP8 to MP14 keep, besides the ones MP1 to MP7 kept (in
[prompts/modules-page.md](prompts/modules-page.md)):

- No inline styles: the site's Content-Security-Policy refuses them. A colour is a class.
- Nothing pushes: no "recommended", "popular" or "you're missing". What a person sees doesn't
  depend on anything Themi has noticed about them.
- A colour never says something on its own: the icon and the words beside it say it too.
- Every page works at 390px wide with nothing running off the side, in light and dark. Look at
  each in Chrome before calling it done.
- `/modules`, `/modules/<name>`, its `#server`, `#household`, `#yours`, `#accounts`, `#roles` and
  `#works-with`, `/modules#changes`, `?show=` and `?only_on=1` are linked from elsewhere and
  saved by people: each still leads to the same thing.
- A test that looked at the old layout may change; the commit says which and why.



Design source: the [Themi Modules Page Rework Plan](https://claude.ai/artifact/Ja9RuEn7ce5CUnM6WQqE7W).
Read it with the Claude Docs tools, like the other plans. Michael asked for it on 2026-11-19
and answered its open questions the same day: admins set only their own preferences from a
module's page; "Who can use it" is editable and lands in themi.toml after the restart; the
groups are a starting set, to be renamed after MP1 if they read wrong; Meal ideas stays
under Groceries and pantry, a guest in Cooking.

The Modules page (SP4, SP5) shown by group instead of by kind, groups turned on in one go,
and every setting a module has reachable from its own page. Rules every MP prompt keeps:

- Admins only, as the Modules page is now. Nothing the family sees in chat changes.
- `Module.kind` stays: it still drives loading and the AI-provider rule. Groups only place
  modules on the page.
- Core never names a pack's module or group: packs declare their own groups, found the way
  `available_modules()` finds modules.
- Server settings, module switches and roles wait in the draft for a restart; household and
  personal settings save at once, through the same code Family and Settings use. Each Save
  button says which.
- Test and restart keep going through the trust tiers as `server_control`. Secrets are still
  never shown.
- Every form works without JavaScript; htmx only makes it quicker.

### MP1 · Modules page: groups in the manifest
Status: [x] 2026-11-19
Depends on: none
Read first: the plan's "Groups"; `themi/modules/base.py` (`Module`, `KINDS`);
`themi/config.py` (`available_modules`); `themi/web/modules_page.py`; `modules.html`.
- `ModuleGroup(id, title, summary, order, starter=None)` in `themi.modules`. The core declares
  Talking to Themi, AI, Voice and pictures, Tasks, Your day, Services, Behind the scenes and
  Other; `themi_home` and `themi_google` declare theirs (Body doubling, Cooking, Groceries and
  pantry, Money, Home and devices; Email, Calendar).
- `Module.group: ClassVar[str]` and `also_in: ClassVar[tuple[str, ...]]` (guest listings).
  Every shipped module gets the group in the plan's table (Lists under Tasks; Meal ideas
  under Groceries and pantry, a guest in Cooking; the Oven under Home and devices, a guest
  in Cooking).
- A group's starter set: its `starter` names, or, when None, every module in it with no
  `needs_accounts` and not a device connector.
- The list page shows groups in order, leads first and add-ons indented beneath what they
  require (within the group), guests greyed with "Listed under …". Behind the scenes starts
  folded (`<details>`).
Tests: every shipped module names a declared group; an undeclared group lands in Other;
group order; indentation follows `requires`; a guest shows in both places; page golden by
group.

Notes:
- `themi/modules/groups.py`: `ModuleGroup(id, title, summary, order, starter, folded)`, the
  core's groups, and `group_of`, `known_groups`, `members`, `guests`, `starter`, `tree`.
  Packs declare theirs in `themi_home/groups.py` and `themi_google/groups.py`; Cozyla's two
  modules use the home pack's Home and devices.
- A module points at the group object (`group = COOKING`), not an id string, so an
  undeclared group can't happen; a module with no group is in Other, and a test fails for
  any shipped module that is. Two different groups with one id raise `ModuleError`.
- Chore chart wasn't in the plan's table: it's under Tasks.
- `starter`: the group's own list, or every member with no `needs_accounts`. Cooking names
  all eight (Family cookbook links a Google account, so the default would drop it).
- `tree`: a module goes under the requirement in its group that's furthest down; at each
  level, ones with add-ons come first, then by title. Depth is shown up to 3
  (`data-depth`), less indented on a phone.
- No page golden exists for HTML, so the page is checked by a scenario instead
  (`test_add_ons_are_indented_and_guests_listed_in_both_groups`).
- `test_modules_page.py`: `card_of`'s regex takes attributes after the card's id (the
  indent), and the kind-order test now checks group order. `KIND_HEADINGS` is gone.
- Search and "Only what's in use" work as before, within groups; matching group names is
  MP6.

### MP2 · Modules page: turning many on and off
Status: [x] 2026-11-19
Depends on: MP1
Read first: the plan's "Turning things on and off"; `themi/modules/planning.py` (`turn_on`,
`turn_off`, `apply`); `themi/modules/store.py` (`Draft`); `module_confirm.html`.
- `Planner.turn_on_many(names)` and `turn_off_many(names)`, one `Change` each. The draft
  records why each module came on (`asked`, or `needed by <name>`); template modules count
  as asked.
- The review sheet (`/modules/group/<id>/switch`): the group's modules as checkboxes (starter
  set ticked, devices and paid services unticked, ones already on fixed), "Also needed" from
  other groups (not untickable while something ticked needs them), each row's badge-to-be,
  and a button with the count ("Turn on 7").
- Turning off: "No longer needed", the modules on only because the one turned off required
  them and that nothing else on needs, offered ticked. A group's "Turn off the group…". The
  last AI provider is shown as kept, with the reason.
- One draft log entry and one Undo per sheet ("Turned on Cooking: 7 modules").
Tests: planner closure; unticking a module drops the requirements only it needed; the last
AI provider kept; "no longer needed" leaves what something else needs; one Undo reverts the
sheet. A scenario: an admin turns on Cooking, restarts, and the modules are on.

Notes:
- `Planner.turn_on_many` / `turn_off_many`; `turn_on` / `turn_off` are the one-name case.
  `Change` gains `why` (each turned on: `asked` or `needed by <name>`), `spare` (no longer
  needed) and `kept` (the last AI provider, with the reason). Of several AI providers going,
  the first in the list stays. Asking for a module that's already on makes it `asked`.
- Reasons: `Draft.reasons` while waiting, then `module_reasons` (migration 0173) once
  applied (`Portal._keep_reasons`); the planner reads both (`Planner.reasons`). Template
  modules have none and count as asked. A draft whose only change is a reason is dropped
  like an empty one (nothing to restart for), so making an on module "asked" without any
  switch isn't kept.
- One review sheet for everything, `module_sheet.html` (replaces `module_confirm.html`):
  picks (`pick_<name>`), what's needed or going with them, offers (`<field>_<name>`, here
  `spare`; MP3 adds its own), and what stays on. The form posts plain fields, since
  `kit.checked` reads the form as a dict.
- Group routes: `GET /modules/group/<id>?to=on|off` (the sheet) and `POST
  /modules/group/<id>/switch`. The list's group headers show "N of M on" and Turn on the
  group… / the rest… / Turn off the group….
- The button says "Turn on what's ticked", not a count: the count would go stale as boxes
  are ticked without a script. MP6 can add one.
- Undo: each switch logs the draft's switches before it (`Draft.note(..., before)`), and
  "Undo the last change" (`POST /modules/undo-last`) puts back only the latest one. "Undo
  them" is now "Undo them all".
- Golden: `routes.json` gained the three routes.

### MP3 · Modules page: one module's sheet
Status: [x] 2026-11-19
Depends on: MP2
Read first: the plan's "Turning on one module".
- The single-module confirm page gains "It does more with" (`optional`) and "Add-ons"
  (modules in the same group that require it), unticked, through the MP2 sheet.
- When nothing is pulled in and nothing is offered, the switch goes straight into the draft
  with no sheet, as today.
Tests: Body double offers Guided steps, Session modes and Music for tasks; ticking one adds
it; a module with nothing to offer skips the sheet.

Notes:
- Add-ons are the modules shown directly under it on the list (`parent_in_group`), not
  every module in the group that requires it: Step pictures requires Body double too, but
  sits under Guided steps, so it isn't offered with Body double (as the plan's example
  has it).
- Offers are `add_<name>` on the sheet ("Builds on it", "It does more with it"); ticked
  ones go into one `turn_on_many` with the module, so each counts as asked. Nothing that's
  on already or coming on with it is offered.
- Turning a module on now shows the sheet whenever there's something to offer, even with
  nothing pulled in (Tasks offers Pictures in chat).

### MP4 · Modules page: what each module owns
Status: [x] 2026-11-19
Depends on: none
Read first: the plan's "How the page finds them"; `themi/modules/context.py`
(`settings_section`, the Accounts sections, web pages); `themi/modules/web.py`.
- The module context records the owning module on each settings section (CR7d), Accounts
  section and menu entry it registers. `services.owned_by(name)` returns them.
- Household and preference models are already class attributes; `owned_by` doesn't need
  them, but the page reads them from the class so they show while the module is off.
Tests: each registration carries its module; a module that's off owns nothing yet; a failed
install leaves nothing behind (the `_Snapshot`).

Notes:
- `services.owned`: a flat list of `(module, item)` (a list, so `_Snapshot` takes a failed
  install's back like the rest), filled by `ModuleContext._own` from `settings_section`,
  `accounts_section` and `web`'s menu entries. Core's own registrations (no module
  installing) aren't recorded.
- `services.owned_by(name)` gives an `OwnedBy(settings, accounts, menu)`. A Settings
  section is now a `SettingsSection(order, template, values, save)` there, so MP5 can show
  and save it on the module's page; `services.settings_sections` and its savers are
  unchanged for the Settings page.

### MP5 · Modules page: every setting on the module's page
Status: [x] 2026-11-19
Depends on: MP4
Read first: the plan's "Every setting on the module's own page"; `module.html`;
`themi/web/admin_pages.py` (Family) and `themi/web/site.py` (Settings, `from_form`);
`themi/web/accounts_page.py`.
- The module page, in setup order: Server settings (as today), For the household
  (`Module.household`, saved through the Family page's code), Your settings
  (`Module.preferences`, the admin's own, saved through the Settings page's code, with "Each
  person sets theirs on Settings, under <title>" linking to a per-module anchor added to the
  Settings page), Accounts (who has linked what, a Link button returning here), Its pages
  (the module's menu entries with their hints, or "Shown once it's on"), Who can use it.
- Who can use it: a checkbox per role from themi.toml; `Draft` gains `roles` (role ->
  module -> on), counted and undone like the rest, and written to themi.toml on restart
  (SP6). A role with `"*"` shows ticked and unchangeable, with the reason.
- Household and personal forms show while the module is off, with "Saved now; used once it's
  on." Modules set up in chat say so in one line, from their guide.
Tests: the takeout budget saved on Spending's page shows on Family; a preference saved there
shows on Settings and only for the admin who saved it; a role ticked joins the draft and
lands in themi.toml after restart; secrets still never shown; a member who isn't an admin
gets nothing.

Notes:
- `themi/web/model_forms.py` draws a household or preferences model field by field (bool,
  whole number, `*_cents` as dollars, decimal, time, lines, `Literal` choice, text; label
  from the field's `title` or name) and parses it back. The Settings and Family pages keep
  their hand-written forms: theirs mix several modules and save everything at once, so a
  module's page can't post to them. Both sides save through `store.save_household` /
  `store.save_preferences`, so the checks are the same.
- New routes: `POST /modules/<name>/household`, `/preferences` (the admin's own, fields
  from `on_form`) and `/roles`. Golden: `routes.json` gained the three.
- `Preferences.settings_anchor` names the Settings page's row each model is on
  (`breaks`, `calendars`, `phrasing`...); the link under "Your settings" goes there. No
  new anchors were added to the Settings page: its rows had ids already.
- Who can use it: themi.toml gained `[roles.<name>] modules = [...]`
  (`InstanceConfig.roles`, `with_roles` applied in `cli.py`). A role with `"*"` is
  unticked as `["*", "-name"]`, which `RoleSpec.allowed(installed)` reads as every loaded
  module but those; the app passes the modules it's given. `Draft.roles` holds a role's
  whole list while waiting (counted, undone with the last change); `Planner.roles`,
  `may_use`, `let_use`. Only roles that differ from the template's are written.
- Accounts: the existing "links ... on Accounts" line plus a Link button to that page. It
  doesn't come back to the module's page afterwards: the linking flows (Google's OAuth and
  the device rows) have no return address yet. A follow-up if it's missed.
- Settings set up in chat: the module's `website` line shows under "Nothing to fill in
  here", rather than words taken from its guide (guides are long setup notes).
- Its pages: the module's own menu entries, while it's on. Nothing is said for an off
  module, since what pages it would have isn't known until it installs.

### MP6 · Modules page: the list, quicker to use
Status: [x] 2026-11-19
Depends on: MP1, MP3
Read first: the plan's "Other improvements", "The list page".
- A Needs attention strip (couldn't start, needs settings, needs an account), each linking to
  the part of the module's page that fixes it.
- Group headers with counts ("5 of 8 on · 1 needs settings"); groups fold, open state kept
  per browser (storage access in try/catch, open by default).
- Filter chips (All, On, Off, Needs attention) replacing the checkbox; search as you type,
  matching group names too and opening folded groups with a match; `/` focuses it.
- A switch on each card (htmx; a plain form post without it) that opens the sheet when
  requirements or add-ons are involved. Cards show "Needs <title>" and the cost line.
- A sticky bar for waiting changes ("3 changes waiting · Review · Restart") on every admin
  page, replacing the draft card at the top.
Tests: each filter; the strip's links; the switch with and without htmx headers; the bar on
another admin page.

Notes:
- Filters are `?show=all|on|off|attention` (chips as links); `?only_on=1` still works as
  `show=on`. On and Off go by the card's badge, as the old checkbox did.
- Search: the server matches a group's title too (all of that group shows). As you type,
  `static/modules.js` hides cards and groups in the page without a request; Enter does the
  same, and without the script the form still submits. `/` focuses the search.
- Folded groups are remembered in localStorage (in try/catch), except while searching or
  filtering, when every group with a match opens.
- Card switches are plain form posts with `back=list`, which redirect to
  `/modules#module-<name>`. Not htmx: the switch often needs the review sheet, which is
  a full page, and a full-page redirect to the card's anchor was simpler and as quick.
  So there's no htmx-header test.
- "Needs …" on an off card lists its requirements that are off (by title); the cost line
  shows when the module has one.
- The changes bar on every admin page is sticky and has Review (`/modules#changes`) and
  Restart. The draft card stays on the Modules page as the place Review leads to.
- The script isn't tested (no browser tests here); the page is tested without it.

### MP7 · Modules page: a module's page, quicker to use
Status: [x] 2026-11-19
Depends on: MP5
Read first: the plan's "A module's page" and "Elsewhere".
- Breadcrumb ("Modules › Cooking › Cooking timers") and the group's other modules in a side
  list.
- A setup checklist while it isn't fully working (turned on, settings filled, tested,
  restarted, account linked), ticked from state the page already has.
- Test shown only when the module overrides `check()`, with the last result and when it ran.
- Works with as a small tree (needs above, builds on it below), each with its badge and
  switch. An unsaved-changes warning. The guide folds under the settings on a phone.
- Messages that say a module isn't set up link admins to its page. Changing template shows a
  group-by-group comparison in the review sheet.
- The module guides and the Setup Portal Plan's Modules page section point at the new
  layout.
Tests: checklist steps tick from state; no Test button without `check()`; the last test
result shown; a "not set up" message links to the module for an admin and not for a member.

Notes:
- Breadcrumb (Modules › group › title) replaces "All modules"; "Also in <group>" lists the
  group's modules as the list shows them, this one marked.
- Setup checklist, shown while the module is in the list and a step is left: Turned on,
  Settings filled in (when it has settings), Tested (when it has a check; done when the
  last test "worked"), Running (restarted since the last change), and its account linked
  (when it needs one).
- Test shows only when the module overrides `check()`. The last result comes from the
  audit (`Portal.last_test`, the "tested <title>: ..." row).
- Works with: needs above the module, what needs it below (indented), with a Turn on
  button on each one that's off (by the draft's list, not the start report). It posts
  `back=<this module>` and comes back to `#works-with`, through the review sheet too.
- `kit.not_set_up(url, words, module)`: the same flash, plus a "Set it up" link to the
  module for admins only. The 21 "isn't set up" redirects in the web pages use it.
- The template switch's page gains a group-by-group table of what goes and comes.
- `static/modules.js` also warns before leaving with unsaved settings (forms marked
  `data-watch`) and folds the guide (now a `<details>`) on a phone.
- README says how the page is laid out. Follow-up: the Setup Portal Plan's Modules page
  section should point at the Modules Page Rework Plan. This session couldn't open that
  doc, so it isn't done.
- Not looked at in a browser, only through the page tests.

### MP8 · Modules page: a colour for each group, an icon for each module
Status: [x] 2026-12-17
Depends on: MP7
Read first: the plan's "Colours and icons"; `themi/modules/groups.py`; `themi/modules/icons.py`;
`themi/modules/base.py` (`Module`); `themi_home/groups.py`; `themi_google/groups.py`.
- `ModuleGroup` gains `tint` and `icon`. `Tint` is a `Literal` of the plan's 17 colour names,
  declared by the core; a pack's group picks one by name. `OTHER` is stone, like Services.
- `Module.icon: ClassVar[str]`, an SVG path from `themi.modules.icons` or, for a pack's own
  drawing, beside its groups. Every shipped module gets one. `icon_of(cls)` falls back to the
  group's, for a module from outside.
- Take the paths from the mock. These still share one inside their group there and need one
  each: Taking tasks on and Passing notes; Task parts and Lists; Habits and Routines;
  OurGroceries and Which list; Gmail and Email triage; Appliances, Dishwasher and LG ThinQ;
  Cozyla's two.
- `themi.css`: a `.tile` (36px; `.tile.big` 48px) and one `.tint-<name>` each, light and dark, by
  the plan's recipe, from two variables a class. `.tint-own` is the light wash of the accent.
- A `tile(icon, tint)` macro, in `_tile.html`, `aria-hidden` like the other icons.
- Nothing a person sees changes yet.
Energy: none. How a page looks; no new data stream or outbox kind.
Tests: every shipped group has a tint and an icon, and no two share a tint (Other aside); every
shipped module has an icon, and no two in a group share one; each tint has a rule in light and in
dark, with the icon at least 3:1 against its tile; a module with no icon gets its group's.

Notes:
- `Tint`, `ModuleGroup.tint` and `.icon`, `icon_of(cls)` in `themi/modules/groups.py`; `Module.icon`
  in `base.py`; the drawings in `themi/modules/icons.py`, named for their shape, since packs share
  them. `OWN_TINT` is "own".
- A module says `icon = icons.X` after its `group =`; the children's stages after their title.
- The modules that shared an icon in their group each have their own now. Guides and
  Conversation mode kept icons that were there already.
- `tests/unit/test_module_looks.py` works out each tile's contrast from the stylesheet itself.
- Nothing on a page uses `_tile.html` until MP9.

### MP9 · More and Settings in the group colours
Status: [x] 2026-12-17
Depends on: MP8
Read first: the plan's "More and Settings"; `more.html`; `settings.html`; `_row.html`;
`themi/web/setting_rows.py` (`Row`, `CoreRow`); `themi/web/core_rows.py`; `themi/modules/web.py`
(`MenuEntry`); `Menu` in `themi/web/site.py`.
- More: each entry's icon goes on a tile. Its tint is its module's group's; a core entry is
  `own`, unless it names a group (`MenuEntry.group`: My AI names AI). Entries keep their own
  icons, which the menu bar uses too, so a few differ from the mock's. The bar's stay uncoloured,
  as do those in "Your menu bar".
- Settings, Mine and Household: `row()` takes an optional icon and tint, and shows no gap without
  them, so the other pages that use it don't change. A module's row has its module's icon and its
  group's tint. With several modules on a row, it's the one whose row it is, not the first to add
  a field to it.
- `CoreRow` gains `icon` (the mock's `CI`), and its tint is `own`, even when a module's setting
  joins it.
- Settings, Server: each module's own icon and tint.
- The search (`find.js`) still finds rows and entries.
Energy: none. How two pages look; no new data stream or outbox kind.
Tests: Recipes on More and The cook screen on Settings have Cooking's tint; My AI has AI's; Quiet
hours and Family are `own`; every row on all three tabs has an icon, with every module on; a row
on another page (Usage) is unchanged.

Notes:
- `menu_tint(href)` beside `menu_icon`; `ctx.web` fills a `MenuEntry`'s `group` with its module's.
  "Taken off your bar" on More has its pages' own colours too.
- `SettingsPage.owners` says whose each row is. Before, a row took its title and its line from
  whichever module put a setting on it first, which only looked right because of load order.
- `CoreRow.icon` is required; `Card` (the Modules page's) has `icon` and `tint`, for MP10.
- `row()` draws no tile without an icon, so Usage and the rest are as they were.
- Looked at in Chrome: More, Mine, Household and Server, at 1000 and 390px, light and dark.

### MP10 · Modules page: Yours, where it opens
Status: [x] 2026-12-17
Depends on: MP8
Read first: the plan's "Yours"; `themi/web/modules_page.py` (`modules_page`, `group_sections`,
`ATTENTION`, `SHOWS`); `modules.html`; `modules.js`; `base.html`.
- `/modules` is Yours and `/modules/browse` is Browse, as two tabs, with search on both. The
  route for browse goes before `/modules/{name}`, and a test keeps a module from taking the
  name. Until MP11, Browse is today's list with its filters.
- `base.html` gets a way for a page to be wide (68rem); the Modules pages use it, the rest stay
  44rem.
- Yours, in order: the start report's warnings and "Go back to the last working setup…", as now;
  what couldn't start, or isn't in this install, with its reason; "Almost working" (needs
  settings or an account), each with its one step as a link to the part of its page that fixes
  it; the waiting changes (`#changes`); each group with something on; "5 more to look at"; the
  template; changes lately.
- A group: its tile, title and count (to its part of Browse until MP11 gives it a page), then its
  modules in two columns, one on a phone, each a link with icon, title and summary. A chip only
  when it isn't simply on. Past seven, the first six show and the rest are in a `<details>`
  ("Show 7 more"), so it needs no script.
- Search finds modules on either side, by name, summary, other words and group, as it does now.
  The page filters as you type; Enter asks the server, which lists matches from both.
- `?show=on` and `?only_on=1` show Yours, `?show=attention` shows Yours at what needs a step, and
  `?show=off` and `?show=all` go to Browse.
Energy: none. A settings page; no new data stream or outbox kind.
Tests: a module that's on is on Yours and one that's off isn't; one that couldn't start shows why;
one that needs an account has its step and link; a group of 13 shows six and then the rest; a
group with nothing on isn't there; each old address; search finds one that's off; a new Themi
with almost nothing on leads to Browse; only for admins; nothing runs off the side at 390px
(`tests/integration`, in Chrome).

Notes:
- Built with MP11 in one commit: keeping the old list alive in between meant writing Browse twice.
- `_modules.html` has what the pages share (`top`, `mine`, `step_row`, `module_card`,
  `found_list`). `data-module` on each is what `modules.js` filters by (`Card.words`: name,
  summary, other words, group).
- `AccountNeed` gained `step` ("Link it", "Choose it", "Set it") and `asks` (what it takes).
- A module that couldn't start is said once on the page: `StartReport.warnings(besides=...)`.
- Yours has what's running, about to be or trying to, as the old "On" filter did. A module the
  template asks for that's off because something it needs isn't on is on its group's page only.
- `?show=all` goes to Browse too. `{% block main %}` on a page's template makes it wide.
- Typing filters the page it's on; a line under the box says Enter looks through every module.
- On a phone a long household's Yours is long: the first six of each group, as settled.

### MP11 · Modules page: Browse, and a page for each group
Status: [x] 2026-12-17
Depends on: MP10
Read first: the plan's "Browse" and "A group's page"; `themi/modules/groups.py` (`tree`, `guests`,
`starter`); `offers` and `group_sheet` in `modules_page.py`.
- `themi/modules/shelves.py`: which modules go on each shelf, from the manifests and what's on
  or coming on, and nothing else.
  - "Ready when you are": off, everything it requires on, no `needs_accounts`, no required
    setting, not paid by use, and not in AI or Behind the scenes. At most four: each group's
    starter modules first, in the page's order of groups, no more than two from a group.
  - "If you have one of these": off, everything it requires on, and an account or a required
    setting. At most four, Home and devices first. The core can't name that group, so
    `ModuleGroup` says it (`devices=True`).
  - A required setting is one the module can't start without. Not every field with no default is:
    check each module that has one, and say it on the field if it can't be told.
- Browse: the shelves, then a tile for each group (icon, title, summary, count). A shelf with
  nothing isn't there. This replaces the long list and its filter chips.
- `GET /modules/group/<id>` with no `to` is the group's page; with `to=on` or `to=off` it's the
  review sheet, as now. Two tests ask for the sheet without it: they now say `to=on`.
- The group's page: its tile, title, summary and count, "Turn on the group…" or "Turn on the
  other 4…" and "Turn off the group…"; each module others in the group build on, then "Adds to
  <title>" with all of its add-ons under it; "On their own"; "From other groups, useful here too".
  An add-on of an add-on says so ("Builds on Cooking along"). An off card says what comes on with
  it and its cost. A card's switch comes back to the card.
- `/modules#group-<id>` was the group's place on the list: what linked there links to its page,
  and an address someone saved still opens Modules.
Energy: none. A settings page; no new data stream or outbox kind. The shelves read manifests,
never anything about a person.
Tests: the shelves as a table of cases (requirement off, account needed, paid by use, AI,
nothing left); an empty shelf isn't shown; the words the rules above forbid aren't on the page;
Cooking's page has the cookbook first, its add-ons under it and the oven as a guest; `to=on` and
`to=off` still give the sheet; the switch comes back to its card; nothing runs off the side at
390px.

Notes:
- `themi/modules/shelves.py`: `ready`, `if_you_have`, `to_set_up`, `comes_with`.
- `env_field(required=...)`: by default, a field the page asks for with no value of its own.
  Parcels' four keys, Slack's user token and the lookups a day say they aren't. A test builds
  each module with nothing set to check it. Slack, Telegram, Travel and Web search can be built
  without their keys, but do nothing, so they count as needing them.
- A switch's `back` is `browse`, `group:<id>` or `find:<words>`; "Leave it as it is" on the
  review sheet goes back there too. From a shelf it goes to Browse, where its card is gone.
- "Turn on the other…" shows with two or more off; a last one has its own switch.
- A card doesn't say both "Builds on" and "Comes with" for the same module.
- Changed tests: those that read the old list now read Yours, or the group's page
  (`test_modules_page.py`, `test_modules_groups.py`, `test_modules_editing.py`, `test_keep.py`).
- Looked at in Chrome at 1180 and 390px, light and dark: everything on, half on, nearly nothing on.

### MP12 · Modules page: a module's page as a listing
Status: [x] 2026-12-17
Depends on: MP11
Read first: the plan's "A module's page" and "What stays"; `module.html`; `module_sheet.html`;
`show_module`, `own_parts` and `page_helps` in `modules_page.py`; the pending bar in `base.html`.
- The top: the big tile, title, badge, summary and the switch. The breadcrumb's group goes to the
  group's page.
- "What it's like": `Module.sample: ClassVar[tuple[Said, ...]]`, a `Said(words, me=False)` a line,
  drawn as chat bubbles and labelled an example. Two to four lines, beside the module's `summary`.
  Said through `| spoken` like the summary. A module without one leaves the part out.
- The nine in the mock (`TALK`) are drafts: Cooking along, Family cookbook, Robot vacuum, Parcels,
  Grams for recipes, Pet feeders, Recipes from the web, Weather, Leftovers. Check each against
  what that module really says and does, and change it where it doesn't.
- "Good to know": cost, setup and what it builds on. "More in <group>" replaces "Also in".
- Everything on the page now stays, with its anchors: setup steps, problems, usage link, server,
  household and personal settings, accounts, pages, roles, Works with, what Themi can do with it,
  the guide, Test, the unsaved-changes warning. The settings come straight after the sample when
  it's on, and after the guide's "To get it going" steps when it's off.
- The review sheet gets a tile on each row. Its wording and its forms don't change.
- The changes bar: on the Modules pages it's at the bottom, above the phone's menu bar, with what's
  waiting by name (two, then "and 3 more"), Undo (the last change), Review and Restart. Other
  pages keep the one at the top.
Energy: none. A settings page; no new data stream or outbox kind.
Tests: a module with a sample shows it and one without has no heading for it; each sample is two
to four lines and has no energy score; every form on the page still saves; each anchor is there;
the bar names what waits, and Undo takes back the last change only; one bar on a page, never two;
nothing runs off the side at 390px.

Notes:
- The page: big tile, title, summary, badge and switch; "What it's like"; then settings (on), or
  "To get it going" and the guide and then settings (off); "Good to know" and "More in <group>"
  (six, then "All 8 in Cooking") beside it, under it on a phone.
- `Said` and `Module.sample` (`themi.modules`). The nine drafts were checked against each module's
  own messages and tools, and most changed: the vacuum's, feeder's, parcels', weather's and
  leftovers' lines are the ones Themi sends. Cooking along starts from its card and "Gathering
  first", not "That one has some prep first".
- Samples are checked by the PDA shield itself (`find_demands`), and for pronouns, energy words,
  links, emails and tracking numbers (`tests/unit/test_module_samples.py`).
- The bar for changes waiting is at the bottom of every Modules page but `/modules/restart`; other
  pages keep the one at the top. Undo goes back to the page it was pressed on.
- `test_breadcrumb_and_the_groups_others` changed: "Also in" is "More in Cooking", which leaves
  out the module itself.

### MP13 · Modules page: sample chats, core and Google
Status: [x] 2026-12-17
Depends on: MP12
Read first: the plan's "A module's page"; `docs/FEATURES.md`; the Conversation Mode Plan's plain
reply style; each module's own words (its tools, messages and tests).
- A `sample` for each module in `themi`, `themi_google` and `themi_cozyla` that someone talks
  with or hears from. Not for one that only connects something (Google accounts, the AI
  backends, Telegram): those go in a list in the test, each with its reason.
- Each shows the one thing that module is for, in words Themi really uses: read the module and
  its tests first, and show nothing it can't do. Made-up names, as the README's pictures have
  (the repo is public). No real address, carrier number or email.
- Themi's lines are plain and unhurried: an offer is a choice, never a nudge to do better. Nothing
  about how tired someone is beyond words the person used first.
Energy: none. Fixed example text; no new data stream or outbox kind.
Tests: every module of the three packages has a sample or a listed reason, and none has both; the
MP12 checks run over all of them.

Notes:
- 36 samples here, 45 with MP12's. 19 modules have none, each with its reason in `WITHOUT`
  (`tests/unit/test_module_samples.py`): AI backends, chats, account links and the ones that work
  quietly (emoji, reactions, busy times, calendar copies, the Cozyla wall).
- Most of Themi's lines are the modules' own message texts; where the model writes the reply
  (journal, web search, contacts, lists), the line says only what its tool can tell.
- `themi.standard.tasks` has a `Said` of its own, so a sample's line is `SampleLine` there.

### MP14 · Modules page: sample chats, home; the README and pictures
Status: [x] 2026-12-17
Depends on: MP13
Read first: as MP13; the Children Master Plan's "Rules every children's plan keeps";
`tests/pictures/readme.py`; the README's "Pick what it does"; `docs/INSTALL.md`'s "Turn on what you
want".
- A `sample` for each `themi_home` module, by MP13's rules. The children's modules follow the
  children's rules: nothing that compares or grades, and a child's words only where that stage has
  a chat of their own. A child in a sample is "the kids" or a made-up name with no pronoun.
- The README's "Pick what it does" was written before the marketplace and has no picture. Say what
  the page is now (Yours and Browse, a sample chat on each module's page), keep it as short, and
  add two pictures, light and dark: Browse, and a module's page (Cooking along).
- `make pictures`: those two, and `modules-page.png` for the install guide from the new page. The
  demo family has nearly everything on, so Browse is taken with some modules off. Look at each,
  and at the words around it, before committing.
- `docs/INSTALL.md`, `docs/FEATURES.md` and the module guides: what they say about the Modules page
  matches it (the install guide says "every module by group, each with an on/off switch").
Energy: none. Fixed example text and docs; no new data stream or outbox kind.
Tests: MP13's check covers every shipped module; every picture the README and the guides name is
there.

Notes:
- 35 samples here: 80 in all, and 23 modules with none, each with its reason in `WITHOUT`
  (`tests/unit/test_module_samples.py`). The wall and the stages' own module (`children`) are
  among them.
- The children's: Wren, a made-up name with no pronoun, or none; a child's own words only in
  School age and Tween, which have the wall chat. A test keeps points, streaks and "behind" out.
- `make pictures ONLY=modules` takes `modules-page.png`, `modules-browse*.png` and
  `module-cooking*.png`, with about 30 modules off.
- `tests/unit/test_docs_pictures.py`: every picture the docs name is there, and none is unused.
- The module guides say nothing about how the Modules page is laid out, so none changed.

# Settings page: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| ST1 | Settings page: every setting described once, on Settings and on its module's page | Settings page | [x] 2026-12-15 |
| ST2 | Settings page: fewer headings | Settings page | [x] 2026-12-15 |
| ST3 | More page: headings from the modules, every page on it | Settings page | [x] 2026-12-16 |
| ST4 | The pages on More: grouped lists, settings drawn from their models | Settings page | [x] 2026-12-16 |

On 2026-12-15 Michael asked for the Settings page to be looked at again: its sections dated
from CR7d, and newer modules' settings were only on the Modules page. Every setting should be
on its module's page and in a sensible place on Settings. No design doc; the design is here.

### ST1 · Settings page: every setting described once, on Settings and on its module's page
Status: [x] 2026-12-15
Depends on: MP5, CR7d
- A setting's words (label, hint, choices, unit, range, the row it's on) go on its model, with
  `themi.accounts.setting.setting`. The Settings page and the module's own page are both drawn
  from `Module.preferences` and `Module.household`, so a module registers nothing more and a
  setting can't be on one and not the other.
- Settings has three tabs: Mine (everyone), Household and Server (admins). Rows are under the
  Modules page's groups, after the core's own ("You and Themi").
- Bug: any save on Settings turned off Maps link, Fridge in my morning message and Fridge
  alerts: they weren't on the form, and a checkbox that isn't there read as unticked.
Tests: the bug; a page open since before an update; every setting of every module on both
pages, with a title, and each choice one the model takes; a refused save changes nothing;
admins only; the script in a real Chrome.
Energy: none. A settings page; no new data stream or outbox kind.
Notes:
- Adding a setting: a `setting(...)` field on the module's model. `row="day-summary"` puts it
  on another row while that row is there (the fridge's line in the morning message); else it's
  on its model's own row (`row`, `row_title`, `row_intro`, `row_order`, and `said()` for the
  line while it's closed). `tests/scenarios/test_settings_page.py` fails one with no title.
- `ctx.settings_section(template, values=, save=)` is only for what a model can't describe
  (the body double's mode for each kind of job, skipped senders). It lost its `order`, and is
  on the module's page too now. `Preferences.settings_anchor` is gone (the link is worked out).
- `web/setting_rows.py` makes the rows and saves them; `web/core_rows.py` has the core's. The
  form's `shown` field lists what it had, and only that is saved. A save is all or nothing.
- One Save for the page, as W4 chose. Household inputs carry their module's name
  (`children_baby.allergies`), since the children's stages share names.
- Settings of a module that's off are only on its own page. Who can use a module stays there
  too.
- Moved: the takeout budget and staples from Family to Settings, Household; focus and the
  check-in review out of How Themi says things; the cook screen out of Body double; lists out
  of the calendars' section. The laundry times on Accounts and the dinner window on Takeout
  are still there as well.
- On a page for the first time: gas brands, Maps link, the task grouping, the session sound
  and volume, Spotify's order.
- Not done: values the bug already turned off stay off. Each person can check the three.

### ST2 · Settings page: fewer headings
Status: [x] 2026-12-15
Depends on: ST1
- Five of Mine's headings had one row. Groups with little to set share a heading: Your day
  (with Body doubling), Kitchen (Cooking, Groceries, Fridge), Email, calendar and trips, and
  Home, money and services. The Modules page keeps its own groups.
- The Server tab is one list by title. "Where food is kept" says "6 places".
Tests: no heading has one row with every module on; the order; the places line.
Energy: none. A settings page; no new data stream or outbox kind.
Notes: `ModuleGroup.heading` (a `SettingsHeading`; None: the group's own title), and
`row_heading` on a model whose row belongs elsewhere (the wall's, under Home). A household
with few modules on can still have a heading with one row: headings are fixed, so rows don't
move when a module is turned on or off.

### ST3 · More page: headings from the modules, every page on it
Status: [x] 2026-12-16
Depends on: ST2
On 2026-12-16 Michael asked for the same for everything in the More tab.
- A page is placed as a setting is: by its module's group (`ModuleGroup.pages_heading`), or the
  `heading` its `MenuEntry` names. The old fixed groups (You, Accounts, Household, Admin) are
  gone: Household had ten unrelated pages.
- The headings: You and Themi; Kitchen; Home and family; Settings and accounts; Running Themi
  (admins).
- Takeout, Children (a guardian's) and Emails to archive weren't on More; they are now.
- Each page has an icon, and there's a search. The Pin button on every row went into one
  closed row, "Your menu bar".
Tests: a page that's neither on More nor listed with where it's opened from fails
(`tests/scenarios/test_more_page.py`); every entry has a heading and an icon; no heading has one
page; the search in a real Chrome.
Energy: none. No new data stream or outbox kind.
Notes: `SettingsHeading` is `PageHeading` now. `MenuEntry` takes `order` and `icon` where the
group was. `static/find.js` is the search for any page: `find_box` in `_page.html`, and a
`data-group` on each part.

### ST4 · The pages on More: grouped lists, settings drawn from their models
Status: [x] 2026-12-16
Depends on: ST3
- What Themi does alone: 43 rows in one list are under the Settings headings, from a new
  `Module.actions` (the trust-tier categories a module asks under). Those of modules that are
  off are last, closed.
- Usage by kind of service, the ones used this month first, with today's number on the row.
  My AI: the backends first, then the jobs under three headings, with shorter names.
- Rules & memory, Trips: chips to each part; search on Rules & memory, Safeway, Usage.
- A page links the settings that shape it at its foot (`page_settings`; `settings_of` on its
  `MenuEntry` adds other modules'). Settings shown on a page (takeout's dinner window, the
  laundry times, trips' days and sitter hours, vegan recipes first) are drawn from the model
  and saved by Settings (`household_part` and `setting_form`), not forms of their own.
- "Look for vegan recipes first" was only on the Recipes page. It's a household setting now
  (`WebRecipesSettings`), so it's on Settings and the module's page too.
- Bug: Settings took a sitter's day that ends before it starts; only the Trips page checked.
Tests: every category is declared by a module and no other name is; each link at a page's foot
opens a row; a setting changed on its page changes only that one; saving goes back only to
Themi's own pages; both migrations.
Energy: none. No new data stream or outbox kind.
Notes:
- Vegan first is an admin's to change now, as household settings are; anyone could before. A
  household that had it off keeps it off (`web_recipes_schema/0001`). `recipe_books.diet` is no
  longer read.
- Sitter hours saved the wrong way round go back to 8 am to 8 pm (`trips_schema/0005`).
- `vendor_call` is a category nothing asks under yet; it's declared by Calls.

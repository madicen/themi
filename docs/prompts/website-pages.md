# Website pages: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| WS1 | Website pages: the shared pieces | Website pages | [x] 2026-12-22 |
| WS2 | Website pages: Home | Website pages | [x] 2026-12-22 |
| WS3 | Website pages: Tasks | Website pages | [x] 2026-12-22 |
| WS4 | Website pages: Lists | Website pages | [x] 2026-12-22 |
| WS5 | Website pages: Week | Website pages | [x] 2026-12-22 |
| WS6 | Website pages: Chat | Website pages | [x] 2026-12-22 |
| WS7 | Website pages: Talks | Website pages | [x] 2026-12-22 |
| WS8 | Website pages: My AI | Website pages | [x] 2026-12-22 |
| WS9 | Website pages: Accounts | Website pages | [x] |
| WS10 | Website pages: Trust tiers | Website pages | [x] |
| WS11 | Website pages: Family and Children | Website pages | [x] |
| WS12 | Website pages: Rules and memory | Website pages | [x] |
| WS13 | Website pages: Running on empty | Website pages | [x] |
| WS14 | Website pages: Maintenance | Website pages | [x] |
| WS15 | Website pages: Spending and Takeout | Website pages | [x] |
| WS16 | Website pages: Safeway | Website pages | [x] |
| WS17 | Website pages: Trips | Website pages | [x] |
| WS18 | Website pages: Guides | Website pages | [x] |
| WS19 | Website pages: Emails to archive | Website pages | [x] |
| WS20 | Website pages: Usage and Development | Website pages | [x] |
| WS21 | Website pages: the README, the guides and pictures | Website pages | [x] |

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
Status: [x] 2026-12-22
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

Notes:
- Undo is a form the toast carries (`kit.Undo`: a same-site path and its fields, in a cookie
  beside the flash). Done's Undo posts `/tasks/{id}/undo` with a mark (`TaskBoard.done_mark`: the
  chore's run, or the one-off's completed time); a mark that's no longer the newest change says
  "... has changed since, so it stays as it is." and changes nothing, so twice is harmless.
- Undo takes back the energy signal Done left (`EnergyLabeler.forget_last`: the newest of that
  kind for that task, within the hour).
- The pieces are macros in `_page.html` (page_head, segmented, tick, undo_toast, search_box,
  banner) and a WS1 block in `themi.css` with the wall's tones as `--p0..--p6`, `--family` and
  `.tone-*`. Undo after a move or a switch is there for the pages that come later to use.

### WS2 · Website pages: Home
Status: [x] 2026-12-22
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

Notes:
- `themi.web.home_page` makes Home's values: the greeting, today's rows in their calendar's
  tone (from the day card's events, with leave times, and a key when two or more calendars), the
  weather, and the action tiles. A panel says which column it goes in (`Panel.side`); tasks is
  on the left.
- The quick box posts to chat, so it's shown only when web chat is on. "Change it" on an action
  opens chat with the words filled in (`/chat?say=`).
- "Fill the Safeway cart" on the groceries panel goes through `autonomy.stage(requested=True)`
  (`POST /safeway/fill`, `safeway.cart_proposal` pulled out of the chat tool).
- Follow-up: the mock's "Emptied it" on a finished washer isn't built: it needs an appliance
  state Themi doesn't keep yet.
- Changed tests: test_pantry's "Got cat food" (the chip's label) and test_website's greeting.

### WS3 · Website pages: Tasks
Status: [x] 2026-12-22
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

Notes:
- By when is five groups now (Was due, Today, This week to Sunday, Later, No date): F32a's
  `test_task_grouping` cases were rewritten to them. "Overdue" is gone from the row; "Was due
  <date>" is its one amber chip.
- A task on both lists shows the other grown-ups' initials in their tone, with "on X's list
  too" for screen readers (`row(who=...)`); test_task_rows_site's two checks moved to these.
- Add from the top: `/tasks/heard` says the date it hears (`places.day_named`), `/tasks/add`
  makes it hers, due that day, with the day taken off the title and the kind guessed from the
  first word (call, text, else errand).
- Steps tick on the website (`tasks.steps_done`, migration 0223; cleared at a chore's next round
  and when the steps change). Chat doesn't read them yet.
- Put off is `snooze(until=...)` at the member's morning-message time (else 8:00) on tomorrow,
  next Monday or a day they pick; for a shared task it's put off for them alone, as in chat.

### WS4 · Website pages: Lists
Status: [x] 2026-12-22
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

Notes:
- The lists are cards down the side, the open one beside them. On a phone, `/lists` shows the
  cards and `/lists?open=` the list on its own with "‹ All lists" (`chosen`, CSS only). Only
  the open list's items are on the page now: test_lists, test_things_to_buy, test_someday_buys
  and test_pantry open the list they read.
- Why a grocery is there: `grocery_list.reason` (migration 0224, core schema like the table's
  other changes), set by the staged add's `why`: a recipe idea's "for <recipe>", the pantry's
  "running low", cooking's "might be out". Without one, "added by X" when it wasn't you. Named
  lists' items have no source yet, so they say nothing (follow-up if "from your tasks" is wanted).
- A tick on a named list goes into a folded "Ticked" with Undo (`/lists/{id}/items/{id}/back`)
  and "Clear the ticked ones". A grocery that's got leaves the list as before; its Undo puts
  it back through `/groceries/add`, as if typed (the pantry's "plenty" stays).
- Groceries are grouped by `buying.store_of`, "Anywhere" last; one group when nothing has a
  home. Someday items are one quiet fold, "Someday: a, b", each still saying whose.
- "Fill the Safeway cart" asks `GroceryList.cart_fill()`, so the core page doesn't import Safeway.
- WS1's round tick is `button.round-tick` now; `button.tick` stays the list rows' tick.
- Fixed in passing: "On the wall" read `nl.wall_id`, which never existed; it's the list's mirror.

### WS5 · Website pages: Week
Status: [x] 2026-12-22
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

Notes:
- A grid: days across (short names wide, full on a phone, where each day is a row of three),
  the parts of the day down. Every cell looks the same whatever its words; only quiet and busy
  cells are greyed (no answers there), and a first guess is dashed (with "(a first guess)" for
  screen readers) and explained in a key under the grid.
- A cell opens in place with "Usually better / Usually harder / That's right", posted to
  `/week/correct` as before, back to `/week#<weekday>-<part>`. "That's right" is
  `correct(better=None)`: the level stays, and the hours count as learned, so it isn't a first
  guess any more. Energy: no new stream; the same feedback row, the same route.
- Good moments are chips. "What it notices" links to Settings' tracking row.
- Seen while looking: the Week's "Settings for this page" footer lists "How Themi says things,
  Tasks page", which belong to other pages. Not changed here.

### WS6 · Website pages: Chat
Status: [x] 2026-12-22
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

Notes:
- Bubbles with a day marker ("Today", "Yesterday", "Mon 21 Dec": `web_chat.day_marks`), Themi's
  buttons inside its bubble, thumbs and Reply quiet under each message until hovered. The
  composer is one rounded box at the bottom that grows as you write.
- Suggestions are links (`/chat?say=...`), so they fill the box and never send; with script
  they fill it in place. "Enter sends · Shift and Enter for a new line" is under the box (not on
  touch screens). "Themi is writing…" shows as soon as you send (it was "typing";
  test_web_chat_live's words changed with it).
- Search is `GET /chat?q=`: up to 20 messages with the words (`WebChatChannel.search`, `%` and
  `_` taken literally), newest first, linked to the message when it's on the page.
- Reply and "Don't reply" were there (WC1); "Don't reply" is words now, not ✕.
- `tests/fixtures/chrome.py`: `serving(app)` pulled out of `page_in_chrome`, and
  `site_in_chrome(app, member, path)` opens a website page signed in by cookie (no Telegram),
  for the Enter / Shift-Enter test. The look tool (`tests/pictures/look.py`) can show /chat.

### WS7 · Website pages: Talks
Status: [x] 2026-12-22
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

Notes:
- A card per talk: topic, when it started, where it stands in a line (`talk_pages.standing`:
  the summary when done, else what was chosen and how many next steps are left), and a chip.
  Open: Options (the chosen one marked), Settled and Next steps side by side (stacked on a
  phone), the summary when there is one.
- Filter by status with counts (`?show=open|paused|done`).
- A next step ticks on the page (`Talks.tick_step`, the card button's toggle, now public), kept
  on the talk, and the card in chat is edited to match. One already done can't be ticked.
- "Pick it up in chat" (`Talks.pick_up`) makes it the talk going on and Themi says where it
  was, as /think does; with the website chat on it goes to /chat. "Mark it done"
  (`Talks.mark_done`) ends that talk with its summary (finish takes the talk now), leaving
  the one going on alone.
- "Think something through" starts one through the same path as /think and a topic.

### WS8 · Website pages: My AI
Status: [x] 2026-12-22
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

Notes:
- Services are cards: name, kind and model, a status chip (Working, Not reachable, Not tested
  yet) and "Key ending …abcd". The status is the service's last "Test it" (kept on the router,
  `AIRouter.tested`, so a restart forgets it) or its circuit breaker being open. The key's
  last four letters come from `Backend.key_end`, and only for a key longer than eight; the
  rest of the key is never rendered or logged.
- "Test it" (`POST /ai/backends/{id}/test`, `AIRouter.test_backend`) tries that service with
  its own model and says how long it took, by `themi.clock`.
- The banner names the jobs with nothing set, and "Set them up" (`POST /ai/fill`,
  `AISettingsStore.fill_unset`) gives each a service: Gemini's with the job's model when
  there's one, else the conversation's first choice. A job that needs a model of its own
  (voice notes, embedding, pictures) is named, not guessed.
- The jobs are a table per heading: job, first choice, if that fails, Change. Picture limits are
  one line each with Change. Adding a service is one tile.
- Changed tests: test_admin_pages' chain check reads the table's cells, and its form helper
  finds the edit form under the card's Change.

### WS9 · Website pages: Accounts
Status: [x] 2026-12-22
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
Notes: `AccountsSection.problems` (and `ctx.accounts_section(problems=...)`) names what's
broken for the summary line: Google's disabled accounts by address, the household rows' devices
by name ("the fridge"), the family calendar only when it's broken for a reason not already named
(not before any account is linked, nor when it's the viewer's own broken account). Only a
leading "the" is capitalized, never an address. Calendars open in place through
`/accounts/{id}/calendars/inline` (htmx, on the tile's first open; the full page stays as the
no-JS way) and `POST /accounts/{id}/calendars/toggle`. Turning off the only calendar leaves the
main one read (that's what "none chosen" means). Tests: tests/scenarios/test_accounts_page.py;
golden routes updated.

### WS10 · Website pages: Trust tiers
Status: [x] 2026-12-22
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
Notes: The switch is the row's actions (two buttons, the one it's in marked), so it works without opening the row; the panel keeps the longer words. The state for a filter is `admin_pages.tier_state` (locked, paused, automatic, asks, as the viewer sees it: a personal one is paused only for those it's automatic for). ?show= is kept through a switch and its Undo. Paused banners only show "Make it automatic again" to admins (resume is the admins'). Changed tests: test_admin_pages's personal-category card now reads the whole row (the switch moved out of the panel), and its resume test looks for "Make it automatic again". Tests: tests/scenarios/test_tiers_page.py.

### WS11 · Website pages: Family and Children
Status: [x] 2026-12-22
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
Notes: Colours are one form (#colours, POST /family/colours) for each person and Together, through Colours.choose (the Wall frames choice); shown only when Colours.can_choose(); a tone that isn't one is ignored. The invite is shown on the page the add or New invite code returns (no longer in the flash cookie), big, with a Copy button (Clipboard API; hidden without it) and "until Thursday at 9 am (24 hours)" in the household's time. Time zone: `themi.web.zones` (place_of, zone_of, places for a datalist); a zone key typed in still works. Children: `store.rename_child` (guardians only, same name checks as adding) and POST /family/children/{id}/name; `Children.next_stage` for the plain "Next:" line; her pages are tiles. A child's colour is the default (children aren't wall columns yet). Changed tests: test_admin_pages's invite test reads the POST's page; test_little and test_school look for the tile link. Tests: tests/scenarios/test_family_page.py; golden routes updated.

### WS12 · Website pages: Rules and memory
Status: [x] 2026-12-22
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
Notes: All four tabs are in the page, one shown (?tab=, rules by default, the journal when there's a ?q=); a small script opens the tab an old anchor (#places, #fact-3) is in, and every change now goes back to its tab by name (/knowledge?tab=places#place-N). Drafts are banners on every tab ("Set it aside"). Pin is a pressed button on the row's actions. The journal's count is of its recent entries (journal.recent's limit), not every entry. The place line is address, parking minutes ("(a guess)" for the map's) and how early. No new routes. Changed test: test_one_place_a_name's redirect now names the tab. Tests: tests/scenarios/test_knowledge_page.py.

### WS13 · Website pages: Running on empty
Status: [x] 2026-12-22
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
Notes: Cards are the four parts, renamed (Still comes to you, Goes to <partner>, A shorter version, Can wait), each with a colour (p0, family, p3, p6) and a count (the me card counts the medicines row and the check-ins that still come; Can wait the held check-ins). `Plan.move` keeps a line's words and its short version, so Undo back to the shorter card brings the short back; POST /running-on-empty/{id}/move. A medicine (`burnout_plan.MEDICINE`) can't go to Can wait by Move, the row's form, add or chat (`Plan.add`/`change` refuse it); the Medicines row and the check-ins have no Move. The partner's side is right under the cards, in their pronouns. Tests: tests/scenarios/test_running_on_empty_page.py; golden routes updated.

### WS14 · Website pages: Maintenance
Status: [x] 2026-12-22
Depends on: WS1
Read first: the mock's Upkeep and PhoneUpkeep boards; `maintenance.html` (Home module).
- UI: grouped by Due now, Coming up, Later this year. Who looks after it is an avatar; the
  months it's done in are a small strip of 12.
- QoL: "Done today" on the row for what's due, without opening it. Open: steps, the last times
  with their notes, a note for next time, Not this week, Change it.
Energy: none.
Tests: the groups at a frozen date; Done today with Undo; a note for next time kept and shown
next time; Not this week.
Notes: Groups are Due now (due or offered), Coming up (within 30 days), Later this year, and a fourth, Next year, for what's due after this year (the prompt's three left those out). `Maintenance.unlog` (Undo of Done today: removes that run if it's today's; an offer it completed stays done), `put_off` (Not this week: cancels an open offer, which puts it off a week as before, else sets skip_until), `last_note` ("From last time", shown when the item opens). Done today on the row (only for Due now) goes back to the list closed. The owner's avatar is in their colour (DC14). Routes /maintenance/{id}/undone and /later. Tests: tests/scenarios/test_maintenance_page.py; golden routes updated.

### WS15 · Website pages: Spending and Takeout
Status: [x] 2026-12-22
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
Notes: Month switcher is a seg (← month →, no future months). Tiles: takeout against the budget (a <progress>: the site's CSP allows no inline styles) and your work total with the CSV link. The table's For work tick (POST /spending/{id}/business, Undo) is only on your own rows; the route refuses another's even where Spending._editable would let an admin. Filter ?show=all|food|work|mine. A missing receipt is one of your work expenses this month with no receipt email and not marked `No receipt` (`Spending.missing_receipts`); It had none (`had_no_receipt`, POST /spending/{id}/no-receipt) writes that on the entry's note. Follow-up: "Add it" opens the entry's sheet; a receipt can't yet be attached on the site (only by email). Takeout: what's left on top, favourites as cards saying whether they fit what's left (no chip without a budget), Open on DoorDash and Copy the order (Clipboard API); the three When-it's-offered fields stay the setting form. Changed test: test_spending's business total is read from its tile. Tests: tests/scenarios/test_spending_page.py; golden routes updated.

### WS16 · Website pages: Safeway
Status: [x] 2026-12-22
Depends on: WS1
Read first: the mock's Safeway board; `safeway.html`; the SG prompts' notes.
- UI: the helper's state as one row: where it's connected, when it last checked in, its last
  fill. What the cart buys and own search words as tabs.
- QoL: find an item. Always this one / Not this one / Search for something else on the open
  row. Merging is "The same thing as…" on the item, not two blank boxes at the bottom.
Energy: none.
Tests: the state row (never checked in, checked in, a fill); each choice on a row kept as
today's forms keep it; merging from the item; find.
Notes: The state row: each helper's Connected by and when, Last checked in (or Hasn't checked in yet), Disconnect, and the last fill (`SafewayCart.last_fill`: when, added of how many). A helper keeps no browser name, so "where it's connected" is who connected it. Tabs ?tab=buys|words, both in the page, with one find box. The open row of an item has Always this one / Not this one / Search for something else (the same /safeway/products/search form, now allowed for an item the cart buys but hasn't remembered) and The same thing as (a select of the other items, posting the same merge). The two blank merge boxes are gone; the merge route still takes any name. No new routes. Tests: tests/scenarios/test_safeway_page.py.

### WS17 · Website pages: Trips
Status: [x] 2026-12-22
Depends on: WS1
Read first: the mock's Trips board; `trip_setup.html`; the trips prompts' notes (VA).
- UI: the next trip is a banner with when getting ready starts. House jobs are columns by day
  before leaving, each job a card with who, any condition, and whether it ticks itself.
- QoL: packing is each person's list side by side. The pet sitter tab has the wall's checklist
  and "will it last?" with Add it to groceries.
Energy: none.
Tests: no trip, one trip; the jobs by day; packing per person; "will it last?" adds to groceries.
Notes: Added a trip_supplies key (keys.py) so the page can ask TripSupplies. Packing shows a column per person going on the next trip, or everyone in the household when no trip is planned. Will it last? is measured against the next trip's end, or a week ahead when there's no trip. Add it to groceries stages a grocery item (GROCERY_WORDS give the item's name) through the trust tiers, at POST /trips/setup/supplies/groceries. Golden routes updated. Tests: tests/scenarios/test_trips_page.py.

### WS18 · Website pages: Guides
Status: [x] 2026-12-22
Depends on: WS1
Read first: the mock's Guides board; `guides.html` (core and Home); `modules/guides.py`.
- UI: guides down the side, the open one beside it. A chart guide is drawn as a table, not
  monospaced text.
- QoL: Ask Themi about it, and Edit. It says where it was read from and which line was hard to
  read. Find a guide.
Energy: none.
Tests: a chart guide as a table; the hard line shown; Ask opens chat about that guide; find.
Notes: Migration 0225 adds guides.unclear. The picture reader now returns the lines it couldn't make out for sure (READ_SCHEMA has 'unclear'), kept only when they are lines of the copy. Editing a guide clears them. The reply after a photo names them. The page reuses the Lists side layout (?open=ID; on a phone the open one shows alone). A chart is any run of 2+ rows with the same number of | or tab-separated cells; the first row is the head. Ask Themi about it links to the website's chat with the box started, when web_chat is on; otherwise it says what to ask in their chat. Edit at POST /guides/{id}/edit refuses a name another guide has. Find a guide shows past 3 guides and matches a guide's text too (find.js now also filters [data-find-item]). Golden routes updated. Tests: tests/scenarios/test_guides_page.py.

### WS19 · Website pages: Emails to archive
Status: [x] 2026-12-22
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
Notes: Noise digest now has its own migrations (themi_google/noise_schema): category email_archive_sender (tier 1, max 2) and a member-owned noise_senders table (check_tables ALSO lists noise_digest). Always archive from is staged requested=True, as calendar_move is, so a press is their yes unless the tier holds it. It also archives that sender's waiting ones. run() archives waiting noise from those senders before the message is made, even for members not reachable. Undo stages email_keep / gmail.unarchive for each one archived. A rule can be taken away under Always archived (Ask me again). With nothing ticked, the bar's Archive means all. noise.js ticks a sender and words the bar. Without JS, the sender's box is sent and the server expands it. Changed test: test_noise_digest::test_the_website_page (the page groups by sender now). Golden routes updated. No screenshot: the demo household has no Gmail. Tests: tests/scenarios/test_noise_page.py.

### WS20 · Website pages: Usage and Development
Status: [x] 2026-12-22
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
Notes: Usage: four tiles (closest to its limit by the nearer of today's and the month's share; limits to check; AI calls = today's requests of AI services; the busiest day for those in the last 30). Each group is a table with <progress> bars for today and the month (amber from 80%, the CLOSE constant). Filter is ?show=close|look. The limit is a <details> in its row. The usage picture and the slow jobs fold away. Development: Update and Restart are buttons that post ask=1 and come back as /dev?ask=update with a Yes in place. A post without ask still asks the server, so old clients and tests work. The server chip says what's out only when the runner said what's newest. Reply medians are tiles. The slowest replies are <details> rows with an SVG bar split into model, tools and sending (attributes, not styles, so CSP holds), opening to their steps. Tools and Marked wrong are two cards. Changed test: test_group_colours::test_a_row_elsewhere_has_no_icon now reads /trips/setup, since Usage's meters are a table. Tests: tests/scenarios/test_usage_dev_pages.py.

### WS21 · Website pages: the README, the guides and pictures
Status: [x] 2026-12-22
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

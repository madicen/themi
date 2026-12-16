# Expense sheets: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| EX1a | Expense sheets: the data model, with X1 moved onto it | Expense sheets | [x] 2026-11-11 |
| EX1b | Expense sheets: making and filling them in, in chat and on the website | Expense sheets | [x] 2026-11-11 |
| EX2a | Expense sheets: filling in from receipts, calendars and chat | Expense sheets | [x] 2026-11-11 |
| EX2b | Expense sheets: when Themi asks | Expense sheets | [x] 2026-11-11 |
| EX3 | Expense sheets: CSV export with an audit trail | Expense sheets | [x] 2026-11-11 |
| EX4a | Google Sheets connector | Expense sheets | [x] 2026-11-11 |
| EX4b | Expense sheets: keeping Google Sheets in step | Expense sheets | [x] 2026-11-11 |

From the spec "Themi Intelligent Expense Tracking Engine: Data Ingestion, Verification
Lineage, & Google Sheets / CSV Sync" (a one-page PDF shared in chat 2026-11-06; not in the
repo). Its idea: the family makes expense sheets when they want them (dining out, business
travel, a project's budget), each with its own fields. Themi fills them in from receipts,
calendar events and chat, and keeps, for every value, where it came from and how sure it is.
It asks as little as it can, and copies each sheet to Google Sheets and to CSV.

The spec's data model, in short:
- A sheet: title, mode (`personal`, `business` or `custom`), its Google Sheet, its fields,
  which fields are critical, whether a missing critical field is asked about, and whether
  CSV export is on.
- An entry: one value per field. Each value has a status (`verified`, `unverified` or
  `user_estimate`), a confidence (0 to 1) and its lineage: the source type
  (`direct_user_input`, `email_receipt`, `calendar_event`, `chat_context`, `user_estimate`),
  a reference (a Gmail thread, an event), the evidence and a time. Unknown is `null`, never
  made up.
- When to ask:

  | Sheet | Missing field | What the search found | What Themi does |
  |---|---|---|---|
  | Personal | Amount (critical) | A receipt that matches | Fills it in quietly as unverified |
  | Personal | Amount (critical) | Nothing | Asks the person for the amount |
  | Personal | Vendor or category | Nothing | Leaves it empty, doesn't ask |
  | Business | Any field | Little or nothing | Saves the question for a review |

Agreed changes to the spec (2026-11-06), because the plan's rules win:
- **One record.** X1's `spending` already holds what was spent (chat and takeout receipts,
  business marked, a business CSV). Its rows move into the new model as two built-in
  sheets: the household's "Takeout & eating out" and each person's "Business". `Spending`
  (`log_spending`, the takeout budget, prompt 35's `month(kind="takeout")`) is rebuilt on
  top of them, so nothing reads money from two places.
- **Themi's database is the truth;** Google Sheets is a copy Themi writes. The spec's
  `sheets_agent` is a connector, `themi.connectors.gsheets`. Each row carries a hidden entry
  id, so an update finds its row and never adds a second one.
- **Scope:** `drive.file` (only files Themi creates), not the full spreadsheets scope. Themi
  makes each sheet's spreadsheet itself. Adding a scope means each person links their Google
  account again once.
- **Writing to a Google Sheet is a side effect**, so it goes through the trust tiers: a new
  category, "expense sheet sync", each person's own, starting at Tier 1. When a sheet is
  made, Themi offers the rule: "Keep this sheet up to date on its own?" It spends no money
  and sends nothing as the person, so it may become automatic. Filling in Themi's own
  record is a plain action, as X1's receipts already are.
- **Confidence is set by code, not by the model.** Amount, date and vendor all matching a
  receipt: 0.95. A vendor and date matching a calendar event: lower. A model's own "95%" is
  never used. A value the model reads from text must come with a quote, and the quote must
  be found word for word in that text, or the value is stored as `null`. That's how "never
  made up" is kept.
- **Only the person verifies.** Tapping [Looks right], or the website. Themi's fills stay
  `unverified`.
- **Asking goes through the outbox**, timed by energy, worded as an offer with [Skip].
  - Personal, critical: asked only after a wait (24 hours by default), because receipts
    often come hours after the meal.
  - Business: saved for a batched review, never sent on a B1 break (a break is rest).
- **Colour alone isn't enough.** The Google Sheet also has a status column in words, and a
  cell note with the source and confidence. Confidence is about the data, so it may be
  shown; energy never is.
- **External text is data.** Receipts, emails and calendar titles go into delimited blocks.
  Calendars give only title, place and times, as the plan allows.
- `SheetFieldDefinition` isn't defined in the spec. Here a field is an id, a label, a type
  (`money`, `date`, `text`, `choice` with its choices, `number`), and whether it's critical.
  Built-in fields: amount, date, vendor, category, note; business sheets add purpose and
  who was there.
- **A spreadsheet holds several sheets, as tabs** (Erin's idea #167, 2026-11-06: "the
  business spreadsheet might have tabs for expenses, income, and mileage"). A *book* is one
  spreadsheet, with a title and an owner. Each sheet belongs to one book and is one tab in
  its Google Sheet and one CSV file. A new sheet goes in a new book of its own unless they
  say which ("add a mileage tab to the business spreadsheet"). The built-in Business sheet
  is the first tab of each person's "Business" book. Income and mileage are custom sheets,
  with their own fields (a mileage sheet: date, miles as a `number`, from, to, purpose).
  They aren't spending, so nothing on them counts toward a spending total or the takeout
  budget.
- **Left out for now:** photographed receipts (reading amounts from a Telegram photo needs a
  model that reads images), and budgets per sheet beyond the existing takeout budget.

Open decisions (defaults used until Michael says otherwise):
- The business "review session" is a weekly message on a day the person picks (default
  Friday afternoon), plus a "Needs filling in" list on the Spending page.
- Edits made directly in the Google Sheet aren't read back: Themi rewrites its own columns
  and leaves columns people add alone.
- Each entry is on one sheet. "For work" goes to Business; otherwise each sheet's keywords
  decide, then a cheap model call, and the person can move it ("that's travel").
- The spec's author isn't recorded here yet.

### EX1a · Expense sheets: the data model, with X1 moved onto it
Status: [x] 2026-11-11
Depends on: X1
Read first: this section's intro; X1's notes; the plan's Integrations ("Receipts and
spending") and Module behaviour D (the takeout budget).
Start by adding a short "Expense sheets" part to the plan's Integrations and Module
behaviour, from this section's intro (Michael checks the wording before it's written to
the doc).
- Migration: `expense_books` (title, owner member or NULL for the household,
  `google_spreadsheet_id` NULL, created_at, archived_at; idea #167), `expense_sheets`
  (book, title, mode, owner member or NULL for the household,
  `prompt_on_missing_critical`, `csv_enabled`, keywords, `google_tab_id` NULL, position
  in its book, counts as spending (default yes), built-in kind NULL / `takeout` /
  `business`, created_at, archived_at),
  `expense_fields` (sheet, key, label, type, choices JSON, critical, position),
  `expense_entries` (sheet, member, created_at, removed_at) and `expense_values` (entry,
  field, value as JSON or NULL, status, confidence or NULL, source type, source reference,
  evidence, recorded_at). One value row per entry and field; changes replace it.
- Move each `spending` row: takeout and eating out into the household sheet (kind becomes
  its category), business ones into that person's Business sheet. The receipt email
  becomes the lineage (`email_receipt`, its Gmail id); chat rows are
  `direct_user_input`. Keep `spending` as a read-only view for one release, then drop it.
- The two built-in sheets each get a book of their own ("Takeout & eating out";
  "Business" per person).
- `themi.core.expenses`: `Expenses` with books, sheets, fields, entries and values, and `Value`
  (value, status, confidence, lineage). Money stays integer cents.
- `Spending` keeps its methods and tools, now built on `Expenses`.
Tests: every X1 test passes unchanged; unit tests for the migration on a copy with chat,
email and business rows; values keep their lineage.

Notes (2026-11-11):
- The plan's wording isn't in the doc yet: writing to it was refused in this session (the
  doc tools needed a permission). The proposed lines are in the session report for Michael
  to check and add (Integrations: "Expense sheets"; Module behaviour D: "Expense sheets").
- Deviation, from the core refactor: the code lives in the home pack, not the core.
  `themi_home.expenses` (not `themi.core.expenses`); the tables are the spending module's own
  migration track (`src/themi_home/spending_schema/0001_expense_sheets.sql`), not a core
  migration. `keys.expenses` finds it.
- Each spend became an entry with the same id, so "spend 3" still names it. Entries carry
  `origin` (chat, email, website) and `email_id` (the receipt attached, unique), so X1's "one
  receipt is one meal" stays as it was. Said in chat: `verified`, 1.0, `direct_user_input`.
  From a receipt: `unverified`, 0.95, `email_receipt`, the Gmail id as the reference.
- Business or not is which sheet it's on: `mark_business` moves the entry between the
  household's sheet and its owner's Business sheet. Values whose field the other sheet lacks
  stay behind (`Expenses.move`). X1's "other" kind is a category on the household sheet.
- `spending` is a read-only view now (dropped from the spending track; X1's 0060 is left as
  it was). A later release drops the view.
- `Expenses.change_listeners` hear (entry, sheet) for every change, and both sheets on a
  move: EX4b's sync queue listens there.
- Setup: restart (applies the spending track's 0001).

### EX1b · Expense sheets: making and filling them in, in chat and on the website
Status: [x] 2026-11-11
Depends on: EX1a, W1
Read first: BD1b (the proposed-steps pattern); X1's notes (the Spending page); this
section's intro.
- Making a sheet: "start a sheet for business travel", "track what we spend on the kitchen
  project". One structured call (a new AI task `expense_sheet_fields`, its own route on the
  AI page) proposes the mode, the fields and the critical ones. Shown first:
  "Here's the sheet: ..." [Make it] [Change it]; "Change it" takes their words.
- A sheet in a book they name is a new tab there: "add a mileage tab to the business
  spreadsheet", "the business spreadsheet should have expenses, income and mileage" (three
  tabs proposed together, one card). Tabs can be renamed, reordered and archived. Archiving
  a book's last tab archives the book.
- Adding to one: "$84 at Merit for the Henderson lunch", "about $40 on paint, pretty sure".
  Said values are `direct_user_input`; an estimate is `user_estimate`, with the confidence
  they said ("pretty sure" is 0.8, "maybe" 0.5; a % they say is used as is).
- Verifying: [Looks right] on Themi's message about a fill, "the Merit one is right", or a
  tick on the website, sets `verified` for the entry's values.
- Tools: `make_expense_sheet` (with an optional book), `add_expense`, `verify_expense`, `move_expense`,
  `expense_summary` (in X1's "spending" tool group).
- Website: Spending shows a sheet at a time (a picker of books, then their tabs), each value with its status as a
  word and a small mark, the source as a link (Gmail, the calendar event), and a field
  editor for the sheet's owner. Business sheets are their owner's only, as in X1.
Tests: unit tests for fields, estimates, verification and permissions, and for books and
tabs (a mileage tab not counted as spending); scenarios: making a "Business travel" sheet
in chat and adding to it, an estimate later verified, a business book with expenses, income
and mileage tabs (idea #167). Evals: field
proposals for ten sheet requests; "pretty sure" and "maybe" read as estimates.

Notes (2026-11-11):
- `themi_home.expense_sheets.ExpenseSheets` (`keys.expense_sheets`), installed by the
  spending module. Proposals are kept in `expense_proposals` (spending track 0002); the card
  ends the turn (`ctx.cards`), and the text after [Change it] is taken by its text handler
  for six hours. A business proposal is always the person's own; "shared" (we, our) makes it
  the household's.
- The AI task `expense_sheet_fields` needed core migration 0164 (the routes table checks task
  names); everyone starts with their quick-jobs chain, as BD1b.
- Confidence for an estimate comes from their words in code (`SURE_WORDS`: "pretty sure" 0.8,
  "maybe" 0.5, "90% sure" 0.9, "about"/"around" 0.7). An amount said with such words is an
  estimate even when the model didn't flag it. A field with no value given is left out.
- A said amount with no date is dated today, as X1's spends are (said now).
- Routing with no sheet named (`ExpenseSheets.route`): "for work"/business/client words go
  to Business; else the sheet with the longest keyword match (theirs first); else the tool
  asks which sheet (the turn's model is the "cheap model call").
- Extra tool: `change_expense_sheet` (rename, move, put away a tab), since tabs can be
  renamed, reordered and archived from chat too. All in X1's "spending" group.
- Who checks: whoever the entry is for, or the sheet's owner. [Looks right] is the `expense`
  button (`action: verify`); EX2a/EX2b put it on their messages, and `entry_actions` lets them
  add their own actions.
- Website: Spending lists the books and their tabs; `/spending/sheets/<id>` shows a sheet a
  month at a time with each value's status as a word and mark (✓ ◐ ≈ ○), its source (Gmail,
  the calendar event, as links) and how sure, a "Looks right" tick, a form to add one, and
  for the owner (an admin for the household's) the field editor and the sheet's settings.
- Setup: restart (core 0164, spending track 0002).

### EX2a · Expense sheets: filling in from receipts, calendars and chat
Status: [x] 2026-11-11
Depends on: EX1b, 23, 25, K1
Read first: 23's notes (`ReceiptFound`); the pantry's receipt reader (`total_cents`);
K1's notes (what Themi keeps from calendars); this section's intro (confidence by code,
quotes checked).
- A receipt (the pantry already reads it) is matched to open entries: same amount and
  date within two days and the same vendor (normalised: "DoorDash - Merit" is Merit).
  A match fills the missing values quietly: `unverified`, confidence 0.95, lineage
  `email_receipt` with the Gmail id and the line quoted. No message.
- A receipt with no entry yet becomes an entry on the sheet its routing picks (open
  decisions), as X1's takeout receipts do now.
- A calendar event at a restaurant or with "lunch", "dinner" or a client's name, on the
  day of an entry with no vendor, fills the vendor and business purpose at 0.6
  (`calendar_event`, the event id). An event alone never makes an entry.
- From chat: what was said around a spend (in the same conversation) can fill a field,
  `chat_context`, 0.7.
- Every value a model reads comes with a quote. Code checks the quote is in the source
  text; if not, the value is `null` and the miss is logged (never shown).
- Confidence comes from a table in code (`themi.core.expense_matching`), pure functions,
  easy to tune.
Tests: unit tests for the matcher (amounts, dates, vendor names), the quote check
(a made-up value becomes null), the confidence table; scenarios: a lunch said in chat then
its receipt filling the amount quietly, a receipt for a meal never mentioned. Evals:
receipts from the fixture set, every filled value quoted.

Notes (2026-11-11):
- Deviation, from the core refactor: `themi_home.expense_matching` (not
  `themi.core.expense_matching`) and `themi_home.expense_fill.ExpenseFill`
  (`keys.expense_fill`), in the spending module.
- Receipts: the pantry now hands every takeout, shopping and grocery receipt to
  `ExpenseFill.receipt` (X1's `Spending.from_receipt` goes through it too). A match needs the
  date within two days and each of amount and vendor the entry has to agree; the receipt's
  own text naming the entry's place counts ("Your order from Thai Place" from DoorDash). It
  fills only empty values; what the person said stays. No match: a takeout receipt makes an
  entry on the household's sheet; others only on a custom sheet whose keywords it has.
- The quote check for receipts is code's own: the total is kept only when the receipt has it
  written (`amount_line`, the line kept as the evidence), the vendor only when it's named
  (else nothing). A total that isn't written but whose line prices all are is their sum
  (X1's fallback). The receipt reader's schema didn't change.
- Test changed: X1's scenario `test_a_takeout_receipt_counts_once` sent a second receipt
  whose email said $25.50 while the scripted model read $31.00. That's the made-up value
  EX2a drops, so the email now says $31.00 (its input only; every assertion is the same).
- Calendars: `expenses.fill` (every 10 minutes) looks at entries of the last three days with
  no vendor (or no purpose, on a business sheet) and the person's `calendar_entries` that
  day. An event fits when it's a meal (lunch, dinner, coffee...) or names a client already on
  their sheets (client / who was there). Exactly one place that day, or nothing. The
  reference is "calendar|event", a link on the website.
- Chat: an entry said in chat is read once, five minutes or more after it was made, with
  their messages from half an hour either side (`STRUCTURED_MISC`, in a data block). A value
  is kept only when its quote is in the chat and the value is in its quote. Misses are
  logged, never shown.
- No new messages: fills are quiet. Spending track 0003 adds
  `expense_entries.context_checked_at`. Eval cases: `tests/evals/receipt_cases.json`.
- Setup: restart (spending track 0003).

### EX2b · Expense sheets: when Themi asks
Status: [x] 2026-11-11
Depends on: EX2a
Read first: the plan's Module behaviour A (PDA) and B (timing); B1's notes (breaks); this
section's intro (the table).
- Personal sheet, a critical field still empty 24 hours after the entry (the wait is a
  setting): one message through the outbox at a good time: "What did dinner at Merit come
  to?" [Skip]. A typed amount fills it (`direct_user_input`). Skip leaves it empty and
  never asks again about that entry.
- Personal, not critical: stays empty, no message.
- `prompt_on_missing_critical` off: never asks for that sheet.
- Business: missing values wait for the person's review: one message on their chosen day
  (migration: `members.expense_review_day`, `members.expense_review_time`, default Friday
  15:00), listing the entries that need something, a button each, [Later] for the lot.
  Never during a break, burnout mode or a body-double session; it waits until after.
- The Spending page shows a "Needs filling in" list at any time.
- A receipt arriving before the question goes out cancels it (`Outbox.cancel`).
Tests: unit tests per row of the spec's table with a frozen clock, the cancel, Skip;
scenarios: a dinner asked about the next day, a business week's review, a receipt landing
in time so nothing is asked. Evals: the questions read as offers, no "you need to".

Notes (2026-11-11):
- `themi_home.expense_asks.ExpenseAsks` (`keys.expense_asks`), job `expenses.ask` every 15
  minutes. What was asked is in `expense_asks` (spending track 0004).
- Deviation, from the core refactor: the settings are the spending module's preferences
  (`SpendingPreferences`: `expense_ask_after_hours` 24, `expense_review_day` friday,
  `expense_review_time` 15:00), not `members` columns; My settings → "Expense sheets".
- Personal and custom sheets: the oldest entry of theirs (two weeks back at most) with a key
  field empty after the wait is asked about, once, NORMAL priority (the receptivity picks the
  moment), one question open at a time. Business sheets never get these. A typed answer is
  taken when it's a Reply to the question, or a bare amount for an amount question ("$84.20",
  "it was 84 with the tip"); "about 40" is their estimate. [Skip] marks the entry skipped for
  good, and it leaves the "Needs filling in" list too.
- Takeback: a receipt that fills the field cancels a queued question (`Outbox.cancel`, via
  `ExpenseFill.receipt_listeners`); the outbox's refresher for kind `expense` drops one
  whose field was filled another way just before it goes.
- The review: kind `expense_review`, once per ISO week, from their day and time on. Kinds
  `expense` and `expense_review` are in the break, body double, cooking and burnout pauses,
  so both wait until after (a break is rest). A tap uses a message's whole set of buttons,
  so a tapped entry's question comes as a reply and the review is edited to the rest of its
  buttons and [Later] (`ExpenseSheets.entry_actions` may return new buttons).
- Tests changed for additions: the settings form's field list and section order gain
  EX2b's (the file lists each prompt's additions), the home modules' Spending case gains
  `expenses.ask`, the key count 70.
- Setup: restart (spending track 0004).

### EX3 · Expense sheets: CSV export with an audit trail
Status: [x] 2026-11-11
Depends on: EX1b
Read first: X1's notes (`business.csv`).
- `/expenses/<sheet id>.csv?from=YYYY-MM-DD&to=YYYY-MM-DD` (default this month): one row
  per entry, the sheet's fields, then for each a status and confidence column, then the
  source type and a source link (Gmail, calendar). Only for people who can see the sheet;
  only when `csv_enabled`.
- `/spending/business.csv` keeps working, now from the Business sheet.
- In chat, "send me the travel sheet for October" sends the file in Telegram: the outbox
  gains `send_document` (fake in `tests/fakes/telegram_api.py`).
Tests: unit tests for the columns, permissions, the date range, CSV quoting (vendor names
with commas); a scenario of the file sent in chat.

Notes (2026-11-11):
- `themi_home.expense_export`. Columns: `expense` (its number, for the audit trail), the
  fields, then each field's status (the website's words: Checked, Filled in by Themi, Your
  estimate, Missing for an empty key field) and confidence (0.95), then `source` (the
  entry's source types, in field order) and `source link` (each link, space between).
  Money as 84.20, dates as YYYY-MM-DD.
- `from` and `to` are both kept; `from` alone is that month; neither is this month. A sheet
  that isn't theirs, or with CSV off, is a 404 (as if it weren't there); a bad range a 400.
  The sheet page's "Download this month as CSV" links to it.
- Chat: `send_expense_sheet` (sheet, month) in the spending group. `Outbox.send_document`
  (and the Telegram channel's and the channel set's), sent now as a reply with its caption
  shielded, like BD4b's pictures; the file is the turn's answer (`ctx.cards`). The fake
  Telegram API answers `sendDocument` and keeps an upload's name, and a document's text.
- `/spending/business.csv` is X1's, unchanged, now read from the Business sheet (a test
  says so).
- No migration.

### EX4a · Google Sheets connector
Status: [x] 2026-11-11
Depends on: EX1a, 21, 11
Read first: the plan's Integrations and Trust tiers; 21's notes (linking and scopes); this
section's intro.
- `drive.file` added to the link scopes (unless RC1a already added it, for the cookbook). Accounts shows "Link again for expense sheets"
  on an account without it; nothing else changes for those accounts. DEPLOY.md: add the
  scope in the Google Cloud console and turn on the Sheets API.
- `themi.connectors.gsheets`: create a spreadsheet, add, rename, reorder and delete its tabs
  (`addSheet`, `updateSheetProperties`, `deleteSheet`), write a header, add rows, update rows
  found by the hidden id column, set background colours and cell notes, in batched
  requests. Retries and backoff as the Gmail client.
- The trust category "expense sheet sync" (a person's own, Tier 1 to start, may become
  automatic). At Tier 1 a sync is one approval per sheet per day, not per row.
- `tests/fakes/gsheets_api.py`: a fake Sheets API holding cells, colours and notes.
Tests: unit tests for the client against the fake, scope checks, the trust category;
live smoke test (opt-in, `tests/live`).

Notes (2026-11-11):
- Deviation, from the core refactor: `themi_google.connectors.gsheets` (the Google pack's
  connectors), not `themi.connectors.gsheets`. `SheetsClient`: `create`, `tabs`, `batch`,
  `add_tab`, `ids` (column A), `upsert` (header, rows by their hidden id, rows taken out, in
  one batch); request builders for the rest (`update_sheet`, `delete_sheet`...). Retries as
  the Gmail client's: a 401 refreshes once; 429/503 raise `SheetsRateLimited` with Google's
  wait and the caller backs off (EX4b's queue). 403/404 are `SheetsNotFound` (gone, or not
  Themi's under drive.file).
- RC1a had added `drive.file` already. A new module, `expense_sync` (a connector, needs
  spending, Google optional; its own track: 0001 adds the category), declares
  `ScopeNeed("expense sheets", drive.file)`, so an account without it reads "Link again for
  the cookbook and expense sheets"; nothing else changes for it. It sits after `recipes` in
  the family template so that wording keeps the cookbook first. `GOOGLE_SHEETS_URL`
  overrides the endpoint (fakes only).
- Trust category `expense_sheet_sync` ("Keep your expense sheets up to date in Google
  Sheets"): each person's own, Tier 1, may become automatic. The one-approval-a-day rule is
  EX4b's queue.
- Fake: `tests/fakes/gsheets_api.py` (`fake_gsheets`), cells with values, notes and
  colours, hidden columns, tab order, drive.file by owner. The fake Telegram API also keeps an
  upload's name now (EX3).
- Tests changed for the new module, as for takeout before it: the planner's "removed with
  spending" and the menu's "left out with spending" add `expense_sync`; "without the
  cookbook Drive isn't asked" leaves `expense_sync` out too (it needs Drive as well).
- README "Google Cloud setup" steps 2 and 13 (the Sheets API, and what linking again means),
  and a line in DEPLOY.md. Live: `test_a_spreadsheet_round_trip` with `THEMI_LIVE_SHEETS=1`.
- Setup (Michael): turn on the Google Sheets API in the family's Cloud project; restart.

### EX4b · Expense sheets: keeping Google Sheets in step
Status: [x] 2026-11-11
Depends on: EX4a, EX1b
Read first: EX4a's notes; this section's intro.
- When a book is made (or "put this in Google Sheets" for one that already exists),
  Themi asks which linked Google account, makes the spreadsheet there with a tab per sheet,
  and offers the rule ("Keep this spreadsheet up to date on its own?" [Yes, always] [Ask
  me]). A sheet added to a book that's in Google Sheets is a new tab there, under the same
  rule.
- A sync queue (`expense_sync`: entry, sheet, wanted at, attempts, done at), filled when an
  entry or value changes and drained by a job every few minutes through the trust tiers.
  Failures retry with backoff; after a day of failures the owner hears once, in words.
- In the sheet: the fields, a Status column ("Checked", "Filled in by Themi", "Your
  estimate", "Missing"), the colour for each value's status, and a note on each value
  with its source, its confidence as a %, and the link. Verifying in Themi updates the
  database first, then the cells.
- A spreadsheet deleted in Google: the book forgets it and says so once; it can be made
  again. A tab deleted there is made again at the next sync, since Themi's database is the
  truth (archive the sheet in Themi to drop it).
Tests: unit tests for the queue, the cell formatting per status, an update not adding a
second row, a new sheet becoming a tab; scenarios: a receipt fill reaching the spreadsheet, a verify turning the cells
from amber to green, a deleted spreadsheet.

Notes (2026-11-11):
- All in `themi_home.expense_sync` (`ExpenseSync`, `keys.expense_sync`), the `expense_sync`
  module; its track's 0002 adds `expense_book_links` (who, which account, a day of failures
  said) and the queue `expense_sync` (entry, sheet, wanted at, attempts, done at; entry 0
  is the sheet itself: its tab and header).
- Offering: a book made in chat asks "Put Kitchen project in Google Sheets? Which account
  should it live in?" with a button per account that allows Drive, and [Not now]; only when
  Google is set up and they have such an account (no nagging otherwise). For one that
  exists: the tool `put_in_google_sheets`. Picking the account is their yes for making it
  (`stage(..., requested=True)`, executor `expense_sheet_create`): the spreadsheet, a tab
  per sheet, everything written. Then, unless it's automatic for them already, "Keep this
  spreadsheet up to date on its own?" [Yes, always] (a locked personal rule,
  `Rulebook.grant_automatic`) [Ask me]. A household book's copy lives in the account of the
  person who asked, under their own trust category.
- The queue is filled from `Expenses.change_listeners` (only for books in Google Sheets),
  one waiting row per entry; drained by `expense_sync.drain` every 5 minutes. Automatic:
  written now. Asking: one action per sheet ("Update Kitchen project in Google Sheets (2
  changes)", executor `expense_sheet_sync`, payload sheet and day); while it's open nothing
  more is asked; once it's done, the rest of that day's changes are written without asking;
  declined or lapsed, not asked again that day.
- Failures back off 1, 5, 15 minutes, 1 and 6 hours (longer when Google says so). A day of
  failures: one message with the reason in plain words; a sync that works clears it.
- Cells: hidden column A (the entry id), the fields, Status. Money as a number (84.2), a
  date as written. Each value's background: green checked, amber filled in by Themi, blue
  their estimate, red an empty key field ("Missing" in the cell). Each note: "Filled in by
  Themi, from a receipt email. 95% sure. <link>." The Status column is the least sure value.
- Deleted in Google: the book forgets the spreadsheet and the owner hears once; changes
  aren't queued after; `put_in_google_sheets` makes a new one with everything. A tab deleted
  there is made again with every row; renamed or moved in Themi, it follows; archived in
  Themi, its tab is deleted (unless it's the only one). `archive_sheet` now tells the
  change listeners.
- No account question for a book's new tab: it joins the spreadsheet at the next drain.
- Setup: restart (expense_sync track 0001-0002). Each person who wants it links a Google
  account with Drive allowed (most have it for the cookbook).

# Integrations: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| IN20a | Integrations: group chats that don't assume Telegram | Integrations | [x] 2026-12-28 |
| IN20b1 | Integrations: Discord: connecting, pairing and text | Integrations | [x] 2026-12-28 |
| IN20b2 | Integrations: Discord: buttons, edits and commands | Integrations | [x] 2026-12-28 |
| IN20b3 | Integrations: Discord: pictures, files, voice and reactions | Integrations | [x] 2026-12-28 |
| IN20b4 | Integrations: Discord: the household's group | Integrations | [x] 2026-12-28 |
| IN1 | Integrations: shared tests for every mail and calendar service | Integrations | [x] 2026-12-28 |
| IN2 | Integrations: accounts that aren't only Gmail | Integrations | [x] 2026-12-28 |
| IN3a | Integrations: the mail hub, with Gmail behind it | Integrations | [x] 2026-12-29 |
| IN3b | Integrations: features that require mail, and the same message twice | Integrations | [x] 2026-12-29 |
| IN4 | Integrations: mail actions, buttons and wording for any service | Integrations | [x] 2026-12-29 |
| IN5 | Integrations: the calendar hub, reading | Integrations | [x] 2026-12-29 |
| IN6a | Integrations: the calendar hub, writing | Integrations | [x] 2026-12-29 |
| IN6b | Integrations: copies, moves and task blocks through the calendar hub | Integrations | [x] 2026-12-29 |
| IN10a | Integrations: calendar links in (ICS) | Integrations | [x] 2026-12-29 |
| IN10b | Integrations: Themi's calendar as a private link | Integrations | [x] 2026-12-29 |
| IN7 | Integrations: the Accounts page for any service | Integrations | [x] 2026-12-29 |
| IN8a | Integrations: IMAP: linking and reading | Integrations | [x] 2026-12-29 |
| IN8b | Integrations: IMAP: archiving, replying and forwarding | Integrations | [x] 2026-12-29 |
| IN8c | Integrations: IMAP: any other mail service, its servers typed in | Integrations | [x] 2026-12-29 |
| IN9a | Integrations: CalDAV: finding calendars and reading | Integrations | [x] 2026-12-29 |
| IN9b | Integrations: CalDAV: writing | Integrations | [x] 2026-12-29 |
| IN9c | Integrations: events from chat, copies and moves in a household without Google | Integrations | [x] 2026-12-29 |
| IN9d | Integrations: a whole series moved to another service | Integrations | [x] 2026-12-29 |
| IN11a | Integrations: Microsoft sign-in, and reading Outlook mail | Integrations | [x] 2026-12-29 |
| IN11b | Integrations: Outlook's mail actions | Integrations | [x] 2026-12-29 |
| IN12 | Integrations: Outlook calendar | Integrations | [x] 2026-12-29 |
| IN13 | Integrations: contacts from Outlook and CardDAV | Integrations | [x] 2026-12-29 |
| IN14 | Integrations: move mail to another account | Integrations | [x] 2026-12-29 |
| IN15 | Integrations: move a calendar to another account | Integrations | [x] 2026-12-29 |
| IN16a | Integrations: one reading per kind of machine: washer, dryer and dishwasher | Integrations | [x] 2026-12-29 |
| IN16b | Integrations: one reading per kind of machine: vacuum, feeder and litter box | Integrations | [x] 2026-12-29 |
| IN16c | Integrations: choosing which service a machine is read from | Integrations | [x] 2026-12-29 |
| IN19 | Integrations: one grocery sync engine, with Todoist and To Do | Integrations | [x] 2026-12-29 |

### IN20a · Integrations: group chats that don't assume Telegram
Status: [x] 2026-12-28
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
- The group's row says which channel it's on (core migration 0234); the group already there is Telegram's.
- A channel that can have the group says so with `group_setup`, how an admin sets one up there, which `/familygroup` in
  someone's own chat now uses. With no such channel it says questions come to each person's own chat.
- `ChannelSet` sends to a group only when it's the linked one, on the channel it was linked on. A question waiting for a
  group that was unlinked or replaced since fails instead of going to the old chat.
- A group on a channel that's off: `/familygroup` says so, and questions go to each person on their own.
- Shielding uses the people in the group, on any channel (`shared_reader`).

### IN20b1 · Integrations: Discord: connecting, pairing and text
Status: [x] 2026-12-28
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
- `channels/discord.py` (the channel), `discord_api.py` (web requests), `discord_gateway.py` (the connection), `discord_words.py`
  (escaping, splitting, embeds), `standard/discord.py` (the module, with its own two tables).
- **Not tried against the real Discord.** Everything ran against `tests/fakes/discord_api.py`, written from Discord's docs.
  The real try is still to do: reactions in direct messages, typing, how soon commands appear.
- Setup, by Michael: a bot token, by the guide on the module's page (`standard/setup/discord.md`). No privileged intents.
- A new entry point: run `pip install -e .` once in an existing checkout.

### IN20b2 · Integrations: Discord: buttons, edits and commands
Status: [x] 2026-12-28
Depends on: IN20b1
Read first: the Discord plan's "Messages, buttons and limits".
- Buttons, with taps acknowledged within 3 seconds and before any work. "That one isn't yours" is a line only they see.
- Edits, and slash commands made from the same menu as Telegram's.
Energy: none.
Tests: the 3-second answer, someone else's button, an old button, a retry that posts once.

Notes:
- A tap is acknowledged as it arrives, before it joins the queue of work. Commands come from the menu Telegram's come from.
- How soon new commands appear in a real server is part of IN20b1's real try.

### IN20b3 · Integrations: Discord: pictures, files, voice and reactions
Status: [x] 2026-12-28
Depends on: IN20b1
Read first: the Discord plan's "Messages, buttons and limits".
- Pictures with their words and buttons on one message; files and voice messages downloaded as they arrive, the link
  never kept; reactions in, and the 👀 out if Discord allows it in a direct message.
Energy: none.
Tests: an expired link, a file too big, a caption with buttons, a reaction taken back.

Notes:
- Files are downloaded when their message is handled; only Themi's own copy is kept, never the link.
- Whether Discord lets a bot react in a direct message is part of IN20b1's real try. If it refuses, nothing else fails.

### IN20b4 · Integrations: Discord: the household's group
Status: [x] 2026-12-28
Depends on: IN20a, IN20b1, IN20b2
Read first: the Discord plan's "The household's group".
- `/familygroup` in a server channel makes it the group, after a yes if there's a Telegram one already.
- Themi reads commands and messages that mention it there, and nothing else (agreed).
- Who's in it is the paired people who can see the channel.
Energy: none.
Tests: talk that isn't for Themi never handled or logged, a person who can't see the channel, replacing a Telegram group.

Notes:
- `channels/discord_group.py` works out who can see a channel from the server's roles and the channel's own permissions.
- The bot asks for no message content permission, so Discord itself holds back talk that isn't for Themi.

### IN1 · Integrations: shared tests for every mail and calendar service
Status: [x] 2026-12-28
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
- `tests/fixtures/{mail,calendar}_service.py` say what a service does, with today's Gmail and Google Calendar behind each;
  `tests/integration/test_{mail,calendar}_services.py` are the tests. A new service adds its class to `SERVICES` there.
- Services that let Themi choose an event's id take the key as the id. IN6a changes `add` when that's no longer so.
- Left for IN6a: someone else changing an event between Themi reading and writing it. Google's client doesn't check today.

### IN2 · Integrations: accounts that aren't only Gmail
Status: [x] 2026-12-28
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
- Migration `0235_connections.sql` does accounts and devices together, so there's no IN2b. The uses and where each reader left off
  are one table, `account_uses`: `account.used_for("calendar")` is the question to ask, not `enabled` and the scopes.
- A migration with the line `-- themi: rebuild` runs with foreign keys off, checks them before it commits, and first copies the
  database beside itself (`themi.db.before-core-0235`). The copy stays until someone deletes it.
- The service is `google` now, not `gmail`. Unticking Gmail while linking leaves the calendar linked; unticking everything
  still links nothing.
- Left for the accounts pages (IN7): a person's own switch for each use, and a button to retire an account. The methods are
  there (`switch_account_use`, `retire_account`). Left for IN14: a retired account's upcoming events stay in what's kept.

### IN3a · Integrations: the mail hub, with Gmail behind it
Status: [x] 2026-12-29
Depends on: IN2
Read first: the Mail plan's "The mail hub", "What a service provides" and "Stored mail".
- The hub in the core (`src/themi/mail/`), a service's eight calls, what it says it can do, and the four errors.
- The migration renames `gmail_id` to `service_id` in place, and adds `in_inbox`, `unread`, `tab` and `copy_of`.
- `GmailSync`'s scheduling, backing off, "link again" and telling the features move to the hub. Gmail registers with it.
- No code outside the hub and its services reads the labels or a service's id; a check keeps it so.
Energy: none.
Tests: IN1's shared tests through the hub; the migration on a copy of a full database; golden files unchanged.

Notes:
- The hub is `src/themi/mail/`: `MailHub` (was `GmailSync`), `service.py` (what a service answers, `Can`, the four errors), `message.py` (one message, and the text and parcel-number reading every service needs), `tracking.py` (moved from `themi_google`), `emails.py` and `actions.py`. Gmail is `connectors/gmail/service.py`.
- Migration 0236. Tabs are stored by name (`updates`), and `linked_accounts.gmail_tabs` became `tabs` to match. `labels` is as the service gave it when the mail came, and is no longer kept up to date: nothing above Gmail reads it.
- `spending_schema/0001` reads the renamed column, because a new Themi runs the core's migrations first.
- Archiving, putting back and marking read now update the stored email at once, not at the next sync.
- The poll job is still `gmail.poll`: each service's module has its own, so one that's slow shows by name.
- An expense's source is still the message's id at its service (`Emails.reference`). A row number would point at someone else's email after a move to another household. IMAP's id changes when mail is archived: IN8b has to follow it.
- `tools/check_mail.py` is in `make lint`. Not run on a copy of the real database.

### IN3b · Integrations: features that require mail, and the same message twice
Status: [x] 2026-12-29
Depends on: IN3a
Read first: the Mail plan's "Modules" and "The same message twice".
- The six modules that require `gmail` require `mail`, which is on whenever a mail service is. A saved module list with
  `gmail` in it gains `mail` by itself.
- The same Message-ID, sender and subject in two of a person's accounts is one message: stored with `copy_of`, sorted and
  announced once, for two Gmail accounts too (agreed).
Energy: none.
Tests: an old module list upgrades; a message in two inboxes; a copied Message-ID from another sender is still announced.

Notes:
- `Module.provides` names the hub a service is for; `themi/modules/hubs.py` does the rest. A hub is never in a template, themi.toml or on the Modules page: it's added when a service of it is on, so an old list needs no change. IN5's calendars can use the same.
- Turning triage on with no mail service on turns on the first there is (Gmail, today the only one). The choice the plan asks for comes with the second service, in IN8a.
- Copies: `copy_of` is set, sorting is skipped and no listener hears. A copy dealt with by hand counts for the message.
- Found on the way: an email expected in the second inbox would have been called late, because only the first copy is heard. The overdue check looks at copies.
- An "always urgent" sender is still set per inbox, and the first copy's inbox decides.

### IN4 · Integrations: mail actions, buttons and wording for any service
Status: [x] 2026-12-29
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
- Each action is registered as `mail.*` and `gmail.*`; new cards use `mail.*`. `handlers.json` gained the six names and `routes.json` the page; no words changed for Gmail.
- Sending once differs from the plan: the Message-ID is random, noted in `email_sends` before the message goes, and used again by a retry. One made from the action's key could repeat after a restore or in another household's Themi, and mail apps hide a second message with the same id.
- To check with a real account: that Gmail keeps the Message-ID it's given. If it doesn't, a retry after a stop sends again, as before.
- [Read it] opens `/email/read/<id>`, signed in, its owner only. It has no "put back" for a server that can't move mail: IN8b says when to leave archiving out.
- Tool descriptions and /link still say Gmail, the only kind there is. IN7 and IN8a change them with the second.

### IN5 · Integrations: the calendar hub, reading
Status: [x] 2026-12-29
Depends on: IN2
Read first: the Calendar plan; the audit's "Calendar"; `themi/core/calendar_view.py`, `themi_google/connectors/gcal/`.
- Google's reading and parsing move behind the hub and keep filling `calendar_entries`, so travel, the day summary, the
  wall and the energy model aren't edited.
- The same event in two services is known by its UID and shown once; pairs without one still go to the "same event
  twice" question.
Energy: none: entries reach the energy model as they do now.
Tests: IN1's shared tests; golden files unchanged; one UID from two services; one service down.

Notes:
- The hub is `src/themi/calendars/`: `service.py` (what a service answers), `event.py` (one event, and the rules for a call, all day and busy that every service shares), `hub.py` and `reader.py` (was `CalendarBusy`). Google is `connectors/gcal/service.py`.
- The hub is a module, `calendars`, on whenever a calendar service is, as mail's is. `calendar_busy` requires it instead of Google Calendar, and moved to `themi/standard/calendar_modules.py`; the Calendar group moved to the core with it.
- Migration 0237. `calendar_entries` gains three columns, not the plan's two: `uid`, `occurs` (which date), and `second`, set on an event that's shown from another service. Several features read the table with their own SQL, and one column is simpler for them than working it out again. Busy time leaves those out, so it counts once.
- "The calendar they chose for new events" is the account's main calendar for now: nobody can choose another until there's a second service.
- An event read as declined still counts as there, so "deleted in Google" isn't said of one of Themi's.
- For IN6a: `Events` still takes the first account with calendars for "mine", whichever service it's at.
- Found on the way: the Safeway module used email triage without naming it, so the order modules loaded in could lose its orders.

### IN6a · Integrations: the calendar hub, writing
Status: [x] 2026-12-29
Depends on: IN5
Read first: the Calendar plan's "Whose id an event has" and "Guests, and moving between calendars"; `themi_google/events.py`.
- `calendar_written`: one row for each event Themi made, filled from the three tables that know them now.
- Adding with Themi's key, changing only what was asked with the version read, and deleting, through the hub.
- A waiting row in `themi_events` holds its key, not an empty id.
- Where a service may write to guests by itself, always a card first, whatever the trust tier (agreed).
Energy: none.
Tests: an answer lost after adding makes one event; two events waiting at once; a service that picks its own ids; someone else's change in between; guests.

Notes:
- The `calendar_written` table is in the calendars module's own migrations (`src/themi/calendars/schema/`), not the core's.
- Every service answers to `MAIN` ("primary") for the person's own calendar.
- A change sends the version read (Google's `If-Match`). When someone else changed the event in between, Themi reads it again and tries once more. This was only tried on the fake, never on a real account.
- `themi_google/event_guests.py`: at a service that writes to guests by itself, a change or deletion always waits for a card that says who gets an email.
- For IN9b and IN12: a new service that writes only has to pass `tests/integration/test_calendar_services.py`.

### IN6b · Integrations: copies, moves and task blocks through the calendar hub
Status: [x] 2026-12-29
Depends on: IN6a
Read first: the Calendar plan's "Where it's kept" and "Moving"; `themi_google/{calendar_moves,calendar_copies,calendar_twins,task_blocks}.py`.
- Copies, twins, moves, task blocks, upkeep and the household calendar go through the hub, and read `calendar_written`.
- A move outside one Google account is a copy, a check and a delete, and only for an event without guests.
- "This and the ones after" stays Google's only (agreed).
Energy: none.
Tests: a move as copy, check, delete; a move stopped halfway; golden files unchanged.

Notes:
- The household's calendar is `themi.calendars.household` (`keys.household_calendar`), at any service that lets Themi write; its row on Accounts moved to the calendars module. Where a service can't make a calendar, Themi asks for one of that name.
- `FollowedEvents` (tasks, upkeep) moved to `themi.calendars.followed`. Copies, unmerging and followed events are written as `Draft`s; the copies' hashes are as they were, so none are written again.
- `hub.put`: an event of the person's own put back or moved, which gets no `calendar_written` row.
- Between two Google accounts a move is as before, guests and whole series included. To or from another service: no guests, and only one date of a repeating event (deviation: the plan lets the whole series go too; it's in IN9b now, the first other service that writes).
- If the delete fails and Themi can't tell whether the event is still there, both stay: better two than none.
- Not tried on a real account.

### IN10a · Integrations: calendar links in (ICS)
Status: [x] 2026-12-29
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
- `themi/calendars/links.py` is a calendar service of the hub (`calendar_link`), read only. Files are read by `themi/calendars/ics.py`, in a process of its own with 60 seconds and a memory limit; IN9a uses the same reader. `themi/public.py` fetches any link a person gives: it refuses addresses at home, also after a redirect, and connects to the address it checked.
- Every calendar service now answers `plans(account)`: False for one just to see, which gives no busy time and none of Themi's own heads-ups.
- A child's calendar is on the guardian's account, with the child's name before each title. Its message kind (`calendar_link`, when a link has failed for a day) teaches the energy model nothing.
- A link's calendar id is `link-<account>`, never `primary`: the wall hides calendars by id alone, which IN9a has to mind too.
- Links aren't in `tests/integration/test_calendar_services.py`, which checks services that write; `tests/scenarios/test_calendar_links.py` covers them.
- Each checkout needs `pip install -e .` once, for the module's entry point and the two libraries.

### IN10b · Integrations: Themi's calendar as a private link
Status: [x] 2026-12-29
Depends on: IN6a
Read first: the Calendar plan's "Themi's calendar out".
- A long random link an admin makes and can replace. "Busy" until an admin chooses titles (agreed). Medicine, health and
  private events are never in it. The link stays out of the logs.
Energy: none.
Tests: a replaced link stops working; private events stay out; Themi knows its own events when they come back.

Notes:
- `themi/calendars/out.py`, a row for admins on Accounts (Calendar as a link), and `/calendar-link/<secret>.ics`, which needs no sign-in. The secret is kept encrypted, so an admin can look at it again to put it on a second phone, and `themi.logs` masks it.
- Titles only, never places or notes, as the plan says titles or "Busy". Turning the link off and making another starts at "Busy" again; replacing it keeps what was chosen.
- Left out: events their service calls private (`Event.private`, new, also kept in `calendar_entries`), and ones whose title, place or notes have medicine or health words. A feature can leave out more (`CalendarOut.leave_out`): tasks marked as a medicine do. A copy is judged by the event it was made from, and stays out when that can't be looked at. IN9a and IN12 have to fill in `private` for their services.
- It reads the service at most every 15 minutes, a week back and a year ahead, and shows its last read while the service is down.
- Its events have ids of this household's own (`CalendarHub.out_uid`), so the reader leaves them out when they come back through another calendar. That relies on the other service keeping the ids, which wasn't tried with a real account.
- It needs Themi to be reachable by whoever reads it. Not tried yet with a real calendar app.

### IN7 · Integrations: the Accounts page for any service
Status: [x] 2026-12-29
Depends on: IN2
Read first: the audit's "Connections" and "Decisions and risks".
- Pick a service, sign in or enter an app password, choose its uses. The page says what an app password allows, and that
  Themi's switches are the only limit on it.
- Signed out, wrong password and revoked are told apart, with what to do. Apple revokes every app password when the
  Apple password changes.
Energy: none.
Tests: each kind of sign-in; one use switched off; secrets encrypted and out of the logs; a revoked password.

Notes:
- `themi/accounts/connections.py`: a module says `connections.offer(ICLOUD, "mail", try_it)`; two modules offering one service make one account
  with both uses. iCloud, Fastmail and Yahoo are described there, and none of them shows until a module offers it, so a
  household with only Google sees no "Add an account" yet: IN8a brings it.
- A new account starts with every use off, and nothing is read until its owner has said what for. A use a later module adds
  (IN9a's calendars on an account linked for mail) shows on the same page, off.
- Google's card links to the same page, for a switch for its calendar. Switching a calendar off deletes what was read from it.
- Migration 0238: `linked_accounts.lost_at` and `account_uses.failing_since`. "Not answering" shows after an hour, for
  mail and calendars; nobody is messaged about it.
- Fixed on the way: when the calendar's read was the first to find a Google link refused, its owner was never told.
- Golden `routes.json`: the new pages.
- Left for IN8a: "Another service", with its server names typed in; urgent senders and expected emails on a card that isn't
  Google's (their routes take any account). Fastmail's app password can be limited to mail: say so in its steps.
- Left for IN9a: choosing calendars on a card that isn't Google's (`/accounts/ID/calendars` still asks for Google's scope).
- Left for IN11a: an oauth service without `own_section` gets the same card and "Sign in again"; removing one has to cancel
  its access there. Left for IN14: retiring an account, which is the end of a move.

### IN8a · Integrations: IMAP: linking and reading
Status: [x] 2026-12-29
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
- `themi/mail/imap.py` (one service object per company), `themi/mail/raw.py` (a raw email into Themi's shape, for Outlook too) and
  the module `imap_mail`. It's off in every template: with it on, the email features come on for a household that has no mail,
  which would change its prompt. An admin turns it on under Modules, and then "Add an account" shows.
- The place to carry on from holds the inbox's newest 500, read or not, and their numbers: that's how mail dealt with elsewhere
  is told. A message found again under another number (renumbered, or put back in their own app) keeps its row and isn't news.
- One connection serves a whole poll and is closed after it. iCloud is signed in to with the part before the @, then the whole
  address; the one that works is kept.
- `IMAPClient>=4.3,<5`: run `pip install -e .` once. 5.0.0 came out the day before.
- **Not tried on a real account yet.** To check on one: iCloud's sign-in name, the archive folder, and what lands in Sent.
- Typed-in servers are split off as IN8c. Time-sensitive senders are on the account's Change page; expected emails for these
  accounts are set in chat only.
- After a renumbering, mail older than a week keeps its old number and can't be opened or forwarded.

### IN8b · Integrations: IMAP: archiving, replying and forwarding
Status: [x] 2026-12-29
Depends on: IN8a
Read first: the Mail plan's "Archiving and sending".
- Archive and put back by the server's move command, finding the new number. Replies and forwards over SMTP, with a copy in
  Sent if the provider didn't file one.
Energy: none.
Tests: a move with no new number given, no archive folder, another app moving the message first; one reply after a stop.

Notes:
- Built with IN8a. No MOVE at the server: copy, mark, and clear out that one message (UIDPLUS). Neither: it isn't touched.
- A copy goes in Sent only if the service hasn't put one there by the time Themi looks. A service that files it later would show two.
- One gap stays: if Themi stops after the service took a reply and before its copy is in Sent, a retry sends it again.

### IN8c · Integrations: IMAP: any other mail service, its servers typed in
Status: [x] 2026-12-29
Depends on: IN8b
Read first: the Mail plan's "IMAP and SMTP"; the Accounts pages mock's "Another mail or calendar service".
- Split from IN8a. The address, the app password, and the reading and sending servers, kept with the account.
- Encrypted connections only. An address inside the home network needs an admin's yes.
- A server that can't move one message without touching others: no archive button for that account.
Energy: none.
Tests: typed-in servers; one at home, by an admin and by someone else; a name that leads home; no archive button.

Notes:
- `linked_accounts.servers` (migration 0239) keeps what was typed; `Service.asks` in `accounts/connections.py` says what to ask, and a `Try` gives back what to keep. IN9 can use both for a calendar address.
- Both servers are tried before anything's saved. Each connection goes to the address that was checked, so a name can't lead home the second time.
- The admin's yes is a list of names, Mail servers at home, in Settings (`HomeMailSettings`).
- `MailHub.can_archive` is asked before archiving is offered. It's learned at sign-in, so a server that changes is noticed at the next new password.
- Signs in with the whole address only. The server needs a certificate Themi trusts, which many at home don't have.
- Not tried on a real server.

### IN9a · Integrations: CalDAV: finding calendars and reading
Status: [x] 2026-12-29
Depends on: IN7, IN10a
Read first: the Calendar plan's "CalDAV, calendar links and Outlook"; the audit's "Risks".
- First, one real iCloud account: its calendar address isn't published. Stop if it can't be found.
- Finding the calendars and reading them, with IN10a's reader for repeating events. The password only goes to the
  provider's own addresses. Themi's own client over `httpx`.
Energy: none.
Tests: a fake CalDAV server passing IN1's reading tests; a redirect elsewhere never gets the password.
Needs: an iCloud account with an app password.

Notes:
- Built with IN9b, for Fastmail and any server someone types in. iCloud is split off as IN9e, as it needs a real account.
- `themi/calendars/caldav.py`: the service, and a client over `themi.public`, which checks each address. The password goes only to the service's own host names, encrypted.
- `ics.py` reads a file for each event too (`read_files_apart`, `find_apart`), in a process of its own. An event's id is its file's name, and `#` and the date for one of a series.
- Another calendar service is an entry of its own on Add an account (deviation: the mock has one for mail and calendars), as the two often have different addresses and passwords.
- An app password may open only mail or only calendars: the account then has the uses it opens, and a use turned on later is tried first.
- Which calendars are read is chosen on the account's own Change page. Google's keeps its own.
- Fixed on the way: an event on a calendar link that didn't repeat had a date all the same, so it was never known as the same event at Google.
- Not tried on a real account.

### IN9b · Integrations: CalDAV: writing
Status: [x] 2026-12-29
Depends on: IN6b, IN9a
Read first: the Calendar plan's "Changing one that repeats" and "Guests, and moving between calendars".
- Add, change and delete, one date or the whole series. Guests always mean a card.
- Moving a whole series between services: IN6b moves only one date of it, because skipped and
  changed dates have to be carried in a service's own form.
Energy: none.
Tests: IN1's writing tests; two people changing one event; a file the server rewrote.

Notes:
- `themi/calendars/ics_write.py` changes a file and keeps what it doesn't name. New times are written in UTC, changed ones in the file's own zone.
- A whole series' times aren't changed when it has dates of its own (skipped, changed, a last date) or would land on another weekday: it says no. Nothing in Themi asks for that yet.
- Split off: IN9c (events from chat without Google) and IN9d (a whole series moved between services).
- Themi makes a calendar where the server lets it.

### IN9c · Integrations: events from chat, copies and moves in a household without Google
Status: [x] 2026-12-29
Depends on: IN9b
Read first: the Calendar plan's "The hub" and "Prompts"; IN3b's Notes, which did this for mail.
- Split from IN9b. The Google Calendar module holds both the connection and what's done with calendars (events from chat,
  tasks with dates, twins, copies, moves, task blocks), so none of it is there without Google set up.
- The connection becomes a module of its own, and the features need a calendar service, never a certain one.
- A household on Google sees no change, and a saved list of modules gains the new one at the next start.
Energy: none.
Tests: golden files unchanged on Google; an event added, changed and removed by chat with only Fastmail.

Notes:
- `google_calendar` (Google Calendar) is the connection; `calendar` (now called Calendar events) and its features need
  only the calendar hub. A module says `writes = ("calendars",)` when a service that only reads (`reads_only`, calendar
  links) isn't enough for it, so a household with just a link still has no events from chat.
- A saved list: `Module.split_from` and `with_split` (`modules/hubs.py`). A list that doesn't name `google_calendar` has
  it as it has `calendar`, when Google is on; the Modules page names it when it differs. The file isn't rewritten.
- On the Modules page a Google household sees one more module, and the old one under its new name. Nothing else changes.
- `pip install -e .` once per checkout, for the new entry point. Whole series between calendars are IN9d.

### IN9d · Integrations: a whole series moved to another service
Status: [x] 2026-12-29
Depends on: IN9b
Read first: the Calendar plan's "Moving"; `themi_google/calendar_moves.py`.
- Split from IN9b (and IN6b before it). Between services only one date of a repeating event moves today. The whole series
  has to carry its rule, its skipped dates and its changed ones, in Themi's own shape.
- Only without guests, as a copy, a check and a delete.
Energy: none.
Tests: a series with one date skipped and one changed, both ways between Google and CalDAV; a move stopped halfway.

Notes:
- `themi.calendars.series.Series`: the first date, the rule, dates added, skipped and changed. A service with `Can.series`
  reads one (`series`), makes one (`add_series`) and names one date of it (`date_id`): `SeriesCalendars`. IN12 can add
  Outlook's; until then only one date moves there.
- Refused rather than moved wrong: guests on any date, two rules, a time zone of the file's own, a change meant for every
  later date. The copy is read back and compared before the original goes.
- On the wall, a move to another service asks "Just this one" or "All of them" (the dates gone by move too). "This one
  and every one after" is still only within Google, as the plan says.
- Put back with Undo, a series has a new id at its service. Colours and reminders don't cross, as for one event.
- Not tried on real Google or Fastmail accounts.

### IN11a · Integrations: Microsoft sign-in, and reading Outlook mail
Status: [x] 2026-12-29
Depends on: IN4, IN7
Read first: the Mail plan's "Outlook"; the audit's "Risks".
- Sign-in with the household's own Microsoft app, its guide, and a word to an admin a month before its secret runs out.
- Reading what changed in the inbox, with ids that last. Mail marked "other" is treated like a Gmail tab.
Energy: none.
Tests: a fake Graph passing IN1's reading tests; the sign-in renewed and revoked; an expired place in the changes.

Notes:
- A pack of its own, `themi_microsoft`: modules `microsoft` (sign-in, the household's app) and `outlook_mail`. The state of a sign-in in flight moved to the core (`themi.accounts.sign_ins`), shared with Google's.
- Built against a fake Graph written from Microsoft's docs. The try with a real account is at the start of IN11c now, which waits for it.
- A change comes as the message again with nothing to say it isn't new, so recent mail is told as new and the hub leaves out what it has.
- Not known: whether Focused Inbox is on (Microsoft can't be asked), so "other" always counts as set aside. Microsoft has no way to give back one account's access: removing it says where to.
- Setup: `pip install -e .` once per checkout; an Azure account to register the app.

### IN11b · Integrations: Outlook's mail actions
Status: [x] 2026-12-29
Depends on: IN11a
Read first: the Mail plan's "Outlook".
- Mark read, archive, put back, and [Open in Outlook].
Energy: none.
Tests: IN1's mail tests, but for sending.

Notes:
- [Open in Outlook] needs Microsoft's own link, kept with the email (core migration 0240, `emails.web_link`).
- Archiving leaves a message its owner has already filed, and putting back one that's in the inbox.
- Replies and forwards split off as IN11c. Until then `Can.sends` is False: no reply card is offered, and forwarding says it can't.

### IN12 · Integrations: Outlook calendar
Status: [x] 2026-12-29
Depends on: IN6b, IN11a
Read first: the Calendar plan; the audit's "Calendar".
- Reading over Themi's date range, and writing, through the hub. Outlook expands repeating events and picks its own ids.
Energy: none.
Tests: the fake Graph passing IN1's calendar tests; a household with a Google, an iCloud and an Outlook person together.
Needs: the account from IN11.

Notes:
The `outlook_calendar` module (`themi_microsoft.outlook_calendar`), on the sign-in IN11a made: reads and writes, makes calendars, but doesn't read or make a whole series (`Can.series` is off), so those aren't offered for a move there. Someone who added their Outlook account before this module was on sees "Not allowed yet" on Accounts, with a button to sign in again. Not tried on a real account: check there that an invitation's iCalUId matches Google's, that the hidden property comes with `calendarView`, that If-Match is kept to, and what a repeated `transactionId` answers (Microsoft's pages don't say; the code copes with each). The scenario uses Fastmail for the CalDAV person, as iCloud waits for IN9e. Guests of an Outlook event always hear of a change, so those ask first.

### IN13 · Integrations: contacts from Outlook and CardDAV
Status: [x] 2026-12-29
Depends on: IN9b, IN11b
Read first: the audit's "Documents, music, contacts and maps"; `themi_google/contacts.py`.
- A small interface (search, a number for a name), with Google, Outlook and CardDAV behind it. A person with several
  gets one answer, without the same person twice.
Energy: none.
Tests: each source; the same contact in two; one source down.

Notes:
`themi.contacts`: the hub (`Contacts`), CardDAV and vCards; `contacts` (the module that looks someone up) now needs a source: `google_contacts` (split from it, so a saved list keeps Google's), `carddav` (Fastmail, and beside the calendars of any other service; it needs `caldav`) or `outlook_contacts`. Google keeps its Read my contacts switch; elsewhere it's a tick on Accounts, which starts off. The same person in two accounts is one when the full name matches, or a number or address does and one name is part of the other; two in one account stay two. When a source is down, the others answer, Themi says someone may be missing, and a reminder names no number. Microsoft's pages don't say contacts can be searched by name, so Outlook's are read whole when asked and kept in memory for five minutes. All of a person's Google accounts are searched now, not only the first. iCloud's contacts wait with IN9e. `tools.json`'s golden changed: the tool's words no longer say Google. Not tried on a real Fastmail or Outlook account. `pip install -e .` once per checkout.

### IN14 · Integrations: move mail to another account
Status: [x] 2026-12-29
Depends on: IN8b (or IN11c: either will do)
Read first: the audit's "Moving from one service to another".
- The guided page, for mail: both linked, urgent senders, noise choices and expected emails copied across, new things
  pointed at the new account, the check, going back, then retiring the old one.
- Old mail isn't moved, and the page says so.
Energy: none.
Tests: a scenario of a move from Gmail to iCloud and back; nothing announced twice; the retired account's history found.

Notes:
- `themi.accounts.moving` (`AccountMoves`, table `account_moves`): each feature that keeps something for an account hands in a
  `Carrier` (count, carry, put back). Mail's: time-sensitive senders, noise senders, expected emails (moved, not copied), the
  audit's answers about senders. `together(account)` is every account in one line of moves, for looking back.
- The page is `web/move_pages.py`; IN15 adds "calendar" to its `MOVES` and hands in its own carriers.
- Finishing carries anything the old account was given meanwhile, switches mail off there, and retires it only when nothing else
  is used. A Google account usually still has its calendar and Tasks, so the last page says so and offers to stop those too
  (not in the mock).
- Removing the new account while moving goes back first, so what came along isn't deleted with it.
- A time-sensitive sender taken off the new inbox while moving comes back at the end if the old one still has it.
- Tried against the fakes only: no move between two real accounts yet.

### IN15 · Integrations: move a calendar to another account
Status: [x] 2026-12-29
Depends on: IN9b, IN14 (or IN12 in place of IN9b)
Read first: the audit's "Moving from one service to another".
- The same page, for calendars. Upcoming events Themi can write are copied; what it left alone is listed, starting with
  events other people organized or were invited to.
- Themi's records follow each event to its new id. Copies come off the old calendar only on a separate yes.
Energy: none: the same event keeps one entry.
Tests: a move stopped halfway carries on without doubles; guests hear nothing; repeating events; going back.

Notes:
- `themi.calendars.carry` (`CalendarCarry`, table `calendar_carried`, category `calendar_carry`): the `Carrier` for calendars, with an
  hourly job and one that runs straight after a press. What's kept about an event follows it by `hub.followers`; what's kept about
  a whole calendar by `calendar_followers`.
- Copies keep in step with the old calendar until Finish. Events with guests stay, and Themi stops seeing them after Finish unless
  they're on the new one too. Someone else's calendars stay, and the page names them.
- When the family calendar moves, the others need the new one shared with them: the page says so.
- Repeating events can't be copied to Outlook yet: they're listed as left.
- Undo after taking the copies off makes the events again from the copies: reminders and colours aren't kept.
- The old account isn't retired until the copied events' question is answered.
- Tried against the fakes only: no move between two real accounts yet.

### IN16a · Integrations: one reading per kind of machine: washer, dryer and dishwasher
Status: [x] 2026-12-29
Depends on: IN2
Read first: the Appliances and Home Assistant plan's "What a machine reports"; `themi_home/{appliances,laundry,dishwasher}.py`.
- `themi_home/machines.py` hands out a reading in plain terms: a state, what the source can report, and "can't tell" as
  its own answer. LG ThinQ and Home Connect fill it in; `laundry.py` and `dishwasher.py` listen to it.
- The connector reports states; the new code compares them and says once what began and what ended.
- The oven and the fridge keep their own code (agreed).
Energy: none: readings keep the kinds they have.
Tests: every brand's fake gives the same words, chores and messages as today; a machine that can't report something; no golden file changes.

Notes:
- `themi_home.machines`: a brand's connector is a `Source` (`read`, `reports`) and hands `Machines.heard` a `CycleReading`; the features
  `listen` for a `CycleEvent` (`began`, `ended`). Machines keeps the runs (`appliance_cycles`) for every brand. `machines_of(services)`
  makes the one instance for whichever module is on.
- Home Connect's reading moved out of `dishwasher.py` to `HomeConnectWatcher` (`keys.home_connect_watcher`). `device_states` keeps the
  brand's own word, which Accounts shows; `machines.plain` says what it means.
- One thing people may notice: a dishwasher that's paused and started again is one run now. Before, it was a second run, and asked
  to check things off again.
- A machine already running when it's first read: the dishwasher counts it as started, a washer or dryer as the starting point, as before.

### IN16b · Integrations: one reading per kind of machine: vacuum, feeder and litter box
Status: [x] 2026-12-29
Depends on: IN16a
Read first: the Appliances and Home Assistant plan's "What a machine reports" and "Risks"; `themi_home/{vacuum,feeders,appliances}.py`.
- Roborock, Tuya and CatGenie behind the readings. The vacuum's chores move without a change to their rules or words.
- The brand branches in `appliances.py` go; for the oven and the fridge they become one question to the module that owns it.
Energy: none: readings keep the kinds they have.
Tests: as IN16a, for these three; a source that can't see a problem never closes its chore; no golden file changes.

Notes:
- The readings are in `themi_home.machine_readings`. A `NeedsReading` (vacuum, feeder, litter box) has the problems shown and `sees`, the kinds its
  source can report: `Machines.needs` keeps a problem outside `sees` as it was.
- What each last showed (`vacuum_states`, `feeder_states`, `litter_states`) is written by `DeviceLog` alone now.
- The brands' own errors are `CantRead`s. A vacuum is worked through `machines.vacuum(device)` (`VacuumSource`: read, resolve, send home, start),
  which IN17b fills in. Feeding, and the litter box's cleans, settings and code words, stay with their direct links.
- The oven and the fridge answer through an `Owner` (`oven_status.py`, `fridge_status.py`), so `appliances.py` names no brand.
- No words, chores or golden files changed.

### IN16c · Integrations: choosing which service a machine is read from
Status: [x] 2026-12-29
Depends on: IN16b
Read first: the Appliances and Home Assistant plan's "One machine, one source".
- `device_sources`: one row for each way a machine can be read. `devices` keeps the chosen one's provider and id.
- An admin says whether a newly linked machine is one they already have (never guessed from a name), sees what each source
  can report, and chooses. The other stays linked and unread, so going back is one tap.
Energy: none.
Tests: the source changes in the middle of a wash (one wash, one chore); a problem the new source can't see stays open; going back.

Notes:
a new machine is asked about only when the household has one of the same kind from another service; "Not used" machines are asked about once they're said to be something. The row is on Accounts only while there's something to ask or choose, with "It's a different machine" to take back a yes. Unlinking the service a machine is read from goes to the other one instead of forgetting the machine. A person closing a chore the current service can't see also forgets the problem, so it can be raised again after going back. Golden: four new addresses.

### IN19 · Integrations: one grocery sync engine, with Todoist and To Do
Status: [x] 2026-12-29
Depends on: IN18
Read first: the audit's "Tasks, lists and groceries"; `themi_home/keep_groceries.py`,
`themi_home/connectors/ourgroceries/mirror.py`.
- "Themi's list wins" is written twice. One engine keeps it, and each app brings its small client: OurGroceries (one list
  for the household) and Keep (one per person, whose writes can be dropped) keep how they differ.
- Then Todoist and Microsoft To Do lists (To Do needs IN11a).
Energy: none.
Tests: the two mirrors' tests pass unchanged on the engine; three apps on one list settle without echoing each other.

Notes:
`themi_home.grocery_sync` decides what "Themi's list wins" means, once; each app has a `Book` (where its links are kept, and how it differs). OurGroceries and Keep keep their own tables and their tests passed unchanged. Two small changes to OurGroceries: a second copy of an item there no longer stops a sync, and one bought here just before someone adds it there again is needed again. Todoist and To Do lists come through `themi.list_apps`, a small hub in the core, since the Microsoft pack and the home pack may not import each other: **Groceries** is one more tick under an account on Accounts, off to begin with, and keeps a list with that name (made if there is none). It's in the grocery list's own module, so there is no new one to turn on. Bringing an item back adds it again, as with Keep. A list that's deleted there is made again; the items on it aren't taken as removed. An Outlook account added before this asks for one more sign-in. `jobs.json` gained `groceries.apps`. Not tried on a real account: for Todoist, check that ticked-off tasks come back from `/tasks/completed/by_completion_date` (its docs disagree on whether under `items` or `results`; both are read); for To Do, that a completed task can still be asked for by its id.

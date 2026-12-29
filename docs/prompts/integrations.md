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

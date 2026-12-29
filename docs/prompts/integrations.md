# Integrations: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| IN20a | Integrations: group chats that don't assume Telegram | Integrations | [x] 2026-12-28 |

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

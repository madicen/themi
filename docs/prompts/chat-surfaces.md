# Chat surfaces: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| CH1 | Chat surfaces: every message knows its surface, and one memory | Chat surfaces | [x] 2026-12-27 |
| CH2 | Chat surfaces: an answer comes back where it was asked | Chat surfaces | [x] 2026-12-27 |

### CH1 · Chat surfaces: every message knows its surface, and one memory
Status: [x] 2026-12-27
Depends on: WC1, F59g, F103g
Read first: `themi/channels/channel_set.py`, `base.py`, `messages.py`, `buttons.py`;
`Outbox._deliver_now`, `edit`, `react` and `settle` (`themi/channels/outbox.py`);
`themi/standard/web_chat.py`; `Agent._history` and `_asked_since` (`themi/core/agent.py`);
`ApprovalsUI._action_for_message` (`themi/core/approvals.py`); `themi/energy/outcomes.py`.
- A migration adds `surface` (the channel's name) to `outbox`, `message_log`, `prompt_outcomes`
  and `callback_tokens`. Old rows: "slack" or "web_chat" for someone on that channel alone,
  else "telegram". `telegram_message_id` keeps its name; it's that surface's own number.
- `InboundEvent` says which surface it came from. A channel's send says which surface it went
  to, and the outbox keeps it with the number.
- An edit, a reaction, `settle` and a picture's caption go to the surface the message is on,
  wherever the person has written since. The channel set's "as long as the person hasn't moved
  channels" goes.
- Looking a message up by its number also takes its surface: replies, reactions, `/bug` as a
  reply, wrong replies, choice cards, prompt outcomes. `_asked_since` compares by the log's own
  order, not by the numbers of two surfaces.
- The website's chat writes `message_log` as Telegram and Slack do: what they wrote, Themi's
  messages, edits, taps and reactions. Its buttons go through `store_tokens`, so a choice card
  sent there is found too.
- `_history` then has the website's conversation, and the last few messages from every surface
  in the order they were said. It still leaves out this event's own lines and "aside".
- Check what else reads the log (the journal, feedback, cooking, body double, expense fill,
  Santa's `at_the_wall`): a website message now counts there as a Telegram one does.
**Energy:** a message on the website already counts as one from them (`observe_inbound`); its
outcomes are now found by surface and number. No new kind or switch.
Tests: start with the failing ones: on the website a second message has the first in the
model's request; with only the website on, the Talk sheet shows the exchange. A Telegram and a
website message with the same number: a ✅ on one approves only its own card; an edit reaches
Telegram after they've moved to the website. The migration's old rows.

Notes: a message's number says its surface, instead of a `surface` column on every
table: Slack, the website and the wall each have a band of numbers of their own
(`themi.channels.surfaces`), so nothing shares a number and the 40 or so callers that edit by
number need no change. Only `outbox` has `surface`. The website's old messages are renumbered
into its band by its migration. The website's chat is now `PageChat`
(`themi.channels.page_chat`), which the wall uses too.

### CH2 · Chat surfaces: an answer comes back where it was asked
Status: [x] 2026-12-27
Depends on: CH1
Read first: `ChannelSet.channel_for` and `last_used`; `replies_to_group` (how a group's answer
finds its way back) in `themi/channels/family_group.py`; `Outbox.send` and `_deliver_now`;
`Agent.take_in`; `themi/accounts/setting.py`.
- While an event is handled, what's sent to that person as a reply (`Priority.REPLY`: the answer,
  its cards, the slow notice, typing) goes to the event's surface. It's carried with the
  handling, as `replies_to_group` is, into the tasks it starts, not kept in one `last_used` for
  the person: two surfaces used at once each get their own answers. The outbox row keeps the
  surface, so a retry goes there too.
- What Themi starts itself (nudges, the morning message, cards from email) goes to the person's
  own surface: a setting, "Where Themi writes to you first", of the surfaces they're on. The
  default is one that reaches a phone (Telegram, then Slack), then the website, then the wall.
  Writing on another surface no longer moves the nudges there.
- A surface turned off or left: what's queued for it goes to their own surface. On none: it
  stays queued and /health says so, instead of failing over and over.
- A message on the website or the wall counts as seen once it's been shown there. The Chat entry
  on the website has a count of those not seen yet.
**Energy:** receptivity. A nudge on the website or the wall isn't "ignored" before it's been
seen: its time to respond starts then, and one never seen teaches nothing. Same kinds-table
rows, no new switch.
Tests: asked on the website with Telegram on, the answer and its card are only on the website;
Telegram and the website at the same moment each get their own; a nudge goes to Telegram after a
website chat; the setting moves it; Telegram turned off with messages queued; a nudge not seen on
the website teaches nothing. Slack's scenarios unchanged. Existing tests that expect nudges to
follow the last channel change; the commit says which.

Notes: `Services`' callers don't change: `surfaces.answering` says who is being answered
and where, in every task that starts from it. "Where Themi writes to you first" shows in
Settings for someone on two surfaces or more. A message for someone on no surface waits a day,
tried every 5 minutes, and `/health` counts them as `waiting_for_a_chat`.

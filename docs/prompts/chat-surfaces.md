# Chat surfaces: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| CH1 | Chat surfaces: every message knows its surface, and one memory | Chat surfaces | [x] 2026-12-27 |
| CH2 | Chat surfaces: an answer comes back where it was asked | Chat surfaces | [x] 2026-12-27 |
| CH3 | Chat surfaces: the wall is a chat of its own | Chat surfaces | [x] 2026-12-27 |
| CH4 | Chat surfaces: a card can be answered on any surface | Chat surfaces | [x] 2026-12-27 |
| CH5 | Chat surfaces: the website does all that Telegram does | Chat surfaces | [x] 2026-12-27 |
| CH6 | Chat surfaces: the wall does all that Telegram does | Chat surfaces | [x] 2026-12-27 |
| CH7 | Chat surfaces: each one alone, and all together | Chat surfaces | [x] 2026-12-27 |

From Michael, 2026-12-27: an event added by voice at the wall sent its card to Telegram, so he
had to find his phone to approve it. "Even with Telegram enabled the wall and website should
work as their own chat. They should all be surfaces capable of full Themi interaction,
regardless of which other surfaces are enabled." The track has no plan doc of its own: this
section is the design source, with the Wall Plan's "A screen guests can see" for the wall.

A surface is somewhere a person talks with Themi: Telegram, Slack, the website's chat
(`/chat`) and the wall's Talk sheet. The prefix is CH.

What the code does today (read and tried on 2026-12-27):

- A wall message goes to the agent without going through a channel, so its answer and cards go
  to Telegram, or to whichever channel the person last wrote from. The Talk sheet is a copy
  read from `message_log`.
- Only Telegram and Slack write `message_log`. The website's chat doesn't, so with only the
  website on, the Talk sheet stays empty; and `Agent._history` reads the same table, so on
  the website Themi doesn't have what was said before.
- Someone on no channel (Telegram off, `/chat` never opened) is dropped by
  `wall_talk.typed`/`said` with no word, under "Themi answers here and in Telegram."
- "yes" typed at the wall does approve the one waiting card (`Agent._fast_path`). Nothing on
  the wall says so.
- `outbox.telegram_message_id` holds any channel's number for a message. Telegram's and the
  website's numbers can be the same, and an edit goes to the channel last written from, not
  the one the message is on.

Rules every CH prompt keeps:

- Each surface works fully with every other one off, and the same way with them on. No feature
  asks whether Telegram is on. What only one can do (Telegram's family group and Mini App) has
  its equal elsewhere, or isn't offered there.
- An answer goes where the question was asked, and only there. Something Themi starts itself
  goes to one surface, the person's own (CH2), never to all of them.
- One Themi, one memory: what was said on any surface is in the conversation the agent reads.
  Each surface shows its own thread.
- An open card is the action, not the message: it can be answered on any surface that may show
  it, once, and every copy then shows the result.
- The wall is a screen guests can see. What someone asks at the wall is answered there. What
  Themi starts itself shows there only as a quiet count, never its words, until that person
  opens Talk. Sensitive approvals (CH4) are never answered there.
- Nothing said is dropped without a word on the surface where it was said.
- Every message still goes through the outbox, and every action through the trust tiers.
  Quiet hours, pauses and daily limits count a person once, not once a surface.
- A child's talk at the wall (KS3, KT1) keeps its own path and never reaches the agent; KT4
  has her own chat. What a module keeps off the wall (`wall_parts`' `left_out`: Santa) stays off.
- The core never names the wall: it's a channel the home pack's `wall` module adds.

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

### CH3 · Chat surfaces: the wall is a chat of its own
Status: [x] 2026-12-27
Depends on: CH2
Read first: `themi_home/wall.py`, `wall_talk.py`, `web/wall_talk_pages.py`, `wall/_view_talk.html`
and `_talk_lines.html`; `WebChatChannel` (the pattern); the Wall Plan's "A screen guests can see";
the rules in [prompts/wall.md](prompts/wall.md).
- The `wall` module adds a channel, "wall", with its messages in a table of its own (declared
  in its `ownership`, as `web_chat_messages` is). Talk hands events in through it, so the answer
  comes back to the sheet by CH2's rule.
- Choosing your name in "Who's this?" puts you on it, as opening `/chat` does for the website.
  An adult on no other surface can then use all of Themi from the wall.
- The sheet shows the wall's own thread today: words, edits, "Working it out…". Asked at the wall,
  nothing goes to Telegram as well.
- Something Themi started for someone whose own surface is the wall: their chip in "Who's this?"
  and the Talk button have a count, with no words and no kind. Opening Talk as them shows it. One
  that isn't for a shared screen says only "Something's waiting for you on the website."
- If a message can't be taken (no AI set up, voice off, the channel failing), the sheet says so in
  one line.
- "Themi answers here and in Telegram." becomes "Themi answers here."
**Energy:** none new: a message at the wall is one from them, as now (`observe_inbound`), and
CH2's "seen" covers nudges shown here.
Tests: start with the failing one: Telegram off and `/chat` never opened, "hello" at the wall is
answered on the sheet. With Telegram on, an answer to the wall isn't in Telegram. A nudge for
someone on the wall only is a count without its words on `/wall`, and shows in their Talk. A
child's talk still never reaches the agent; Santa's lines stay off. A scenario on the wall alone.

Notes: the wall's channel is `WallChat` (`themi_home/wall_talk.py`), a `PageChat` marked
`shared`. `MessageKind(private=True)` says which kinds Themi starts aren't for a shared screen
(email, habits, burnout, talks, notes passed on, expenses, usage; a kind nobody declares too):
the wall then says only that something is waiting, and the message goes to their phone or the
website. An answer Santa's side or a parcel's shop keeps off the wall goes to their chat, as
its line says. A child's talk is as it was.

### CH4 · Chat surfaces: a card can be answered on any surface
Status: [x] 2026-12-27
Depends on: CH3
Read first: `themi/core/approvals.py`, `approval_groups.py`, `choice_cards.py`;
`Autonomy.open_for`; `Agent._fast_path`; `Module.actions` (`themi/modules/base.py`);
`_action_card.html`; F59g's and F103g's Notes.
- This changes F59g and F103g, which left approval cards to Telegram (Michael, 2026-12-27).
- An approval card made at the wall has [Go ahead] [Not now] under its line in Talk (and [Not
  ever], [Try again] or [Leave it] where the card has them), at least 64 px high on a frame. A tap
  is that person's, through `ApprovalsUI`, and the audit says it was from the wall.
- Cards waiting from another surface are in a fold at the top of Talk and of `/chat`: "2 waiting
  on you". They're drawn from the open actions, not sent again.
- Answered anywhere, every copy shows the result and loses its buttons; a second tap says it's
  already taken care of. A group of cards from one email (F26b) stays one card.
- Each action category says whether it may be answered on a shared screen, beside its module's
  `actions`. Yes: everyday things (calendar events, lists, groceries, tasks and routines, music,
  the vacuum, the litter box, the pet feeder, the oven and fridge, recipes). No: anything that
  sends or changes email, spends money or calls someone (`safeway_cart`, `doordash_order`,
  `vendor_call`), `server_control`, `expense_sheet_sync`, `slack_status`, `santa_side`, step-up
  plans and habits (`chore_step_up`, `habit_trial`: the wall never shows them), and a card made
  from someone's email. A category that doesn't say is a no, and a unit test fails for it.
- The same rule holds for words: "yes" at the wall never approves a no. The sheet says "That one's
  for your phone or the website." and doesn't name it. A bare "yes" counts only what the wall may
  show, so a hidden card never makes it ask which one.
**Energy:** none: another place to answer the same cards. No new kind.
Tests: start with the failing one: an event asked for at the wall is approved on the sheet, with
no Telegram. A card from Telegram answered at the wall is edited in Telegram, and the other way
round; two taps at once run it once; an email reply isn't on the wall, and "yes" there doesn't
send it; every category says; someone else's name in Talk can't answer their card.
Scenario: Michael says "the plumber's coming Thursday morning" at the wall, taps Go ahead, and the
event is on the calendar; his phone gets nothing.

Notes: a module says it for each of its `actions`, in `on_shared_screens` or
`own_screen_only`. `school_event`, `daycare` and the two parcel reminders are a no as well:
they're made from someone's email. Button kinds of the email and expense cards are in
`services.own_screen_buttons`. The fold on `/chat` lists an email's cards one by one, as Home
does, when their message isn't on the page. The audit says "from the wall", "from Telegram".

### CH5 · Chat surfaces: the website does all that Telegram does
Status: [x] 2026-12-27
Depends on: CH2
Read first: `themi/standard/web_chat.py`, `chat.html`, `_chat_log.html`, `static/chat.js`; what
`TelegramChannel` receives and sends (`themi/channels/telegram.py`); `Button.link`; the wall's mic
in `wall.js`; how `/session` signs someone in; WC1's Notes.
- Pictures to Themi: a button, a paste or a drop, several as one album, with words. The same
  limits and daily cap as Telegram's; kept only as Telegram's are.
- Voice: the mic, as the wall's (30 s, shown only when the browser can record), transcribed
  through the router. What was heard shows as their message.
- Pictures and files from Themi (`send_photo`, `edit_caption`, `send_document`, `caption_limit`):
  the day card, step pictures, a sheet. Served only to the person they're for.
- A Mini App button is a link to the same page on the website, signed in as they are.
- Commands: "/" lists them with what they do, from `publish_commands`.
- Make a list from what Telegram's channel can do and check each off here, in Notes. The family
  group is Telegram's own and stays there.
**Energy:** none: the same messages by another way in. No new kind.
Tests: a picture with words reaches the agent as Telegram's does; the daily cap; an album; a clip
is transcribed; the morning message has its picture on the page; someone else's picture is a 404;
Open in the kitchen view is a link; "/" lists the commands; the page works without JavaScript for
words and one picture. No page is wider than a phone (F113d).

Notes: each thing Telegram's channel does, here: words, replies, reactions, edits, typing and
buttons (WC1); pictures and albums (a button, a paste, a drop; made smaller in the browser, 5 MB,
the daily cap); PDFs; voice notes; `send_photo`, `caption_limit`, `edit_caption` and
`send_document`, kept 30 days in `web_chat_files`; a Mini App's button as a link to its page; the
commands. Not here: the family group, and stickers or locations, which Telegram doesn't take
either. Without JavaScript the commands are a fold, and words with pictures go by the form.

### CH6 · Chat surfaces: the wall does all that Telegram does
Status: [x] 2026-12-27
Depends on: CH4, CH5
Read first: CH3 to CH5's Notes; `wall/_talk_lines.html`; `wall.js`; the Wall Plan's sizes and "A
screen guests can see".
- Every button Themi sends works under its line in Talk, not only choice cards and approvals:
  tasks, reminders, cooking, body double, [Undo]. A link opens the wall's own view when there is
  one, and otherwise isn't offered on a frame.
- Themi's pictures show in the sheet, and open full size with a tap.
- Saying which message is meant: tap a line to reply to it. 👍 👎 on Themi's lines, as on `/chat`.
- A picture to Themi where the frame or phone has a camera (hidden where it hasn't).
- "Send to my phone" on an answer, for someone with another surface: that one answer goes there.
- The sheet still closes by itself after 2 minutes, and "Who's this?" is asked again after 5.
  An answer that comes after the sheet closed is the count on their chip.
- Drawn for the frame both ways and for the phone (WL10 to WL12).
**Energy:** none: the same taps and messages from another surface. No new kind.
Tests: a task card's buttons at the wall do what Telegram's do; a reply carries the message it's
to; 👎 marks a wrong reply; a drawn picture shows; the camera button is hidden without a camera;
an answer after closing is a count; Send to my phone queues one message. The page tests at the
frame's two shapes and a phone's.

Notes: buttons go through `PageChat.press`, so whatever has a handler works. The one link
with a view of its own on the wall is the body double's (`wall_talk.VIEWS`); others aren't offered
there. A file goes to their phone or the website. A picture is served only to whoever is talking
on that frame, and never cached. "Waiting on you" starts folded, so the exchange keeps its room.

### CH7 · Chat surfaces: each one alone, and all together
Status: [x] 2026-12-27
Depends on: CH6
Read first: `tests/scenarios/test_absent_modules.py`; CH1 to CH6's Notes; the fixed text found by
`grep -rnE "(in|on) Telegram" src`.
- One set of scenarios run on each surface alone (Telegram, the website, the wall) and with all
  of them on: ask something and follow it up; add an event and approve it; answer a which-list
  card; tick off a task from its card; get a nudge and put it off; say something by voice; send a
  picture. A new surface joins by adding itself to the list. Slack runs those its Themi has.
- Fixed text names the surface meant, or none: "I've sent Michael the card in Telegram.", "isn't
  connected to Themi on Telegram yet", "/site in Telegram", the maintenance page. A unit test
  fails for new fixed text that names Telegram outside Telegram's own files and setup guides.
- Checks for `telegram_user_id` outside Telegram's own files, the family group and pairing become
  `reachable` or the surface.
- Setting up: a household can finish it with no Telegram, and the Family page says which surfaces
  each person is on, not only "Not on Telegram yet".
- FEATURES.md, the README and the setup guides say Themi can be talked to on any of them.
**Energy:** none: tests and words.
Tests: the scenarios above are the tests.

Notes: (2026-12-27)
- `tests/scenarios/test_every_surface.py`: seven scenarios on Telegram, the website, the wall
  and Slack, each alone and with the others on (56 runs). A new surface adds a `Person` to
  PEOPLE and its module to `with_surfaces` (`tests/fixtures/surfaces.py`).
- `tests/unit/test_words_name_no_surface.py` fails for new fixed text that says Telegram; its
  ABOUT_TELEGRAM lists the files that may, each with why. The family group is still Telegram's.
- An invite works on the website too: `/join/<code>`, shown on the Family page beside the code
  (no migration: the same code, once, 24 hours, used up only by Continue). Without it nobody but
  an admin could get in without Telegram. Any one surface finishes the setup (the wall too).
- Passkeys are still for admins only (SP7b's decision). Anyone else on a Themi with no Telegram
  or Slack comes back in with Google sign-in or a new invite.
- The Family page has a chip per surface each person is on ("Not on any chat yet" for none), and
  someone paired with a Telegram that's now off can be invited again.
- The maintenance page only named Telegram in a comment; what it shows never did.

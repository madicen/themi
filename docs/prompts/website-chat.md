# Website chat: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| WC1 | Website chat: live, typing, reactions, replies, edits | Website chat | [x] 2026-11-12 |

From /idea #2 (2026-11-12): "The website chat should be improved with the features that
exist in the simulator". The simulator is `tools/dev/simulator.html`; the website chat is
CR20b's `themi/standard/web_chat.py`. The simulator's dev tools (skipping time, the
control panel, the Shadow Calendar's numbers, Copy session) stay in the simulator.

### WC1 · Website chat: live, typing, reactions, replies, edits
Status: [x] 2026-11-12
Depends on: CR20b
Read first: `themi/standard/web_chat.py`, `templates/chat.html`, `tools/dev/simulator.html`,
`themi/channels/base.py` (`Reactions`), `tests/scenarios/test_web_chat.py`.
- Live: the conversation is a fragment (`GET /chat/log`) the page polls with htmx while the
  tab is visible. The page sends the version it has (the newest id and change), and the
  answer is 204 when nothing changed, so an idle page swaps nothing.
- Sending with htmx doesn't reload: the message is kept and shown at once, and the agent
  answers in a background task the channel keeps hold of. Without JavaScript the form posts
  and redirects as before, answering before the redirect.
- "Themi is typing…" while the channel's `typing` block runs for that member.
- Edits show "edited" (`edited_at`).
- Reactions: under each of Themi's messages, 👍 👎 ✅ 💤 (one at a time, as on Telegram; a
  second tap takes it off). Adding one is a `reaction` event, so approvals, 👎 marks,
  reply verdicts and snoozes work as in Telegram. The channel implements `react`, so
  Themi's own 👀 and ✍ show on their messages.
- Reply: ↩ on any message sets the message the next one replies to (shown above the box,
  with ✕ to drop it). The event carries `reply_to_message_id` (so `/bug` as a reply works)
  and the bubble shows a quote of what it answered.
- Bubbles: theirs on the right, Themi's on the left, buttons under Themi's, works at phone
  width.
- Not in this prompt: pictures and voice (sending files from the site, `send_photo`).
Tests: htmx send returns at once and the answer appears in the log; 204 when nothing
changed; typing shows while the agent runs; an edit shows "edited"; a ✅ on an approval
card approves it; Themi's reaction shows; a reply carries `reply_to_message_id` and
shows its quote; someone else's message can't be reacted to or replied to.

Notes (2026-11-12):
- `_chat_log.html` is the conversation; `chat.html` includes it. Its `data-version` is a
  hash of what it shows (messages, edits, reactions, typing, a notice), so `GET
  /chat/log?v=` answers 204 without rendering while nothing changed.
- The site's CSP forbids inline scripts and htmx's eval-based trigger filters, so the
  behaviour is in `static/chat.js`: no polling while the tab is hidden (cancelled in
  `htmx:beforeRequest`), staying at the bottom only when you were there, Enter sends
  (Shift+Enter for a new line), ↩ Reply without a reload.
- `WebChatChannel.receive(..., wait=False)` and `press(..., wait=False)` hand the event on
  in a task the channel keeps (`settle()` waits for them; `stop()` calls it). Plain form
  posts still wait, so the page works without JavaScript; ↩ is then a link
  (`/chat?reply=ID`).
- Migration 0002 on the `web_chat` track: `reactions` (on Themi's message, the member's;
  on theirs, Themi's) and `reply_to`. `react_as` only offers 👍 👎 ✅ 💤.
- Taps on buttons answer with the log under htmx too, and don't wait for the agent.
- `make test-all` locally: 4 tests in test_settings, test_dev_setups and test_dev_fakes
  fail on Michael's machine because they read the working copy's `data/dev/themi.toml`
  and `data/secret.key`; they pass in a copy without `data/`. Unrelated to WC1, but those
  tests should get an isolated working directory (follow-up).
- Not done: pictures and voice from the site. Not checked in a real browser (no Chrome
  here); try `make fresh` and /chat.

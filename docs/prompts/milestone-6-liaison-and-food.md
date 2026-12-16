# Milestone 6: Liaison and food (Phase 2): finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| 34a | Liaison: relays between partners | 6 Liaison and food | [x] 2026-11-04 |
| 34b | Liaison: family group and alignment prompts | 6 Liaison and food | [x] 2026-11-04 |
| 35a | Meal reminders and takeout rescue | 6 Liaison and food | [x] 2026-11-08 |
| 35b | Safeway cart: a Chrome extension that fills the cart on its own | 6 Liaison and food | [x] |
| 35c | Safeway cart: Themi's side (pairing, jobs, product memory) | 6 Liaison and food | [x] |
| 35d | Safeway cart: the extension takes jobs from Themi | 6 Liaison and food | [x] |

### 34 · Liaison: relays, family group, alignment prompts (split into 34a and 34b)
Split on 2026-11-04: relays (34a) stand alone. The family group needs group chats in the
Telegram channel, the agent and the outbox, which is a prompt of its own (34b).

### 34a · Liaison: relays between partners
Status: [x] 2026-11-04
Depends on: 20, 29
Read first: "Module behaviour" → A (Relays); "Accounts and data model" (Liaison item).

Build:
- `relay_to_partner` tool with urgency:
    - urgent: now
    - today: by early evening at the latest
    - whenever: the next good window
  Delivery is formatted for the recipient (with their PDA settings).
- Replaces F14b's "Themi can't pass messages on yet": `remember_fact` still refuses a
  relay, and points at the new tool. The eval relay cases run.

Tests:
- Each urgency's delivery timing.
- The recipient's PDA settings, not the sender's.
- Only when they asked to pass something on; never to someone outside the family.

Notes (2026-11-04):
- `themi.core.liaison`: `liaison_items` (migration 0106) keeps each note, its urgency, its
  outbox message and when it went (an outbox sent-listener). Outbox kind `relay`, already
  held by the "notes" pause topic. urgent is an urgent outbox message (quiet hours too);
  today is normal with a deadline at 6 pm local (said later, it's due at once, so only
  quiet hours and busy times hold it); whenever is normal with no deadline (the energy
  engine's receptive window, the daily limit). The delivered text is "From Husband: ..."
  ("Urgent, from ..."), shielded with the recipient's settings as every outbox message is.
- The sender's reply comes from the tool (`ToolContext.replies`): "Passed on to Erin.", or
  "I'll pass that on to Erin at a good moment today, by 6 pm at the latest." / "... (likely
  today around 2 pm)". Notes not sent yet are the sender's open items.
- Checks: the person's message must ask to pass something on (`ASKS_TO_PASS_ON`: tell X,
  let X know, message/text X, pass it on, ask X if/what/...); "ask him to take the bins out"
  stays a task (prompts.py says so too). `to` is a family member's name, "partner"/"him"
  with only one other person, or a nickname a household note gives exactly one member.
  Anyone else ("tell Mom") is refused, never sent to the partner. The same note to the same
  person within 30 minutes (or still waiting) isn't sent twice.
- The tool is core (not in a group), so a relay is never missing its tool. Eval cases
  `relay_message` renamed to `relay_to_partner`; they now run.
- Not done: withdrawing a waiting note ("never mind, don't tell her"), and a relay held
  in the recipient's burnout mode (relays aren't in the "burnout" topic; the partner knows).
- Setup: restart `themi run`; migration 0106 runs on start.

### 34b · Liaison: family group and alignment prompts
Status: [x] 2026-11-04
Depends on: 34a
Read first: "Module behaviour" → A (Alignment prompts); "How the family uses Themi"
(family group added in Phase 2); "AI backend" (shared tasks run on the owner's backend).

Build:
- Family group setup: add the bot to a group, and an admin links it with a command. Only member
  messages in the group are processed. Group messages need a path through the Telegram
  channel (today it ignores non-private chats), the agent and the outbox (today addressed
  to one member): decide how a group message is shielded (the stricter partner's settings).
- Alignment prompts: `flag_expectation_conflict` queues a short two-option question to the
  group, sent only when both partners are predicted receptive. Each person's tap is recorded and
  an agreed outcome can become a proposed rule. `liaison_items.kind` gains 'alignment'.

Tests:
- Group linking and the non-member filter.
- An alignment prompt waits for both windows.
- The outcome leads to a rule proposal.

Commit when done.

Notes (2026-11-04):
- `themi.channels.family_group`: one linked group (`family_group`, migration 0107). An admin
  sends `/familygroup` in the group to link it, `/familygroup off` to unlink; a non-admin is
  told only an admin can; anyone outside the family gets nothing. `/familygroup@other_bot`
  is left alone. A move to a supergroup (`migrate_to_chat_id`) follows the group. In their
  own chat, `/familygroup` says how to set it up.
- In the linked group only family members' messages meant for Themi are handled: a command,
  an @mention, or a Reply to Themi. The rest (the partners talking to each other, anyone
  else) is neither handled nor logged. Every other group is ignored. Decision: Themi doesn't
  answer every family message in the group, which also matches Telegram's privacy mode.
- Group messages: `InboundEvent.in_group`; the agent sets `group_replies` (a contextvar)
  while handling one, so that person's replies, cards and edits go to the group (stored on
  the outbox row as `chat_id`). Anything else sent meanwhile (a relay to the partner) stays
  private. In the group, the turn says "Where: the family group" (keep private things out),
  and the calendar context isn't given (K1).
- Shielding in the group: the stricter partner's settings (`shared_reader`: on if anyone
  has it on, the highest strength, gentle if anyone likes gentle, both people's phrasing
  notes), rewritten on the owner's backend.
- `Outbox.send(..., to_group=True)`: waits until everyone is free at once (quiet hours, busy
  times, their pauses, their receptive windows), worked out to a fixed point
  (`_earliest_together`). It counts toward everyone's daily limit. Its buttons can be tapped
  by any member (`callback_tokens.anyone`, not used up by the first tap). Fails with no group.
- `flag_expectation_conflict(topic, question, option_a, option_b)` (core tool):
  `liaison_items.kind = 'alignment'` (no recipient; `topic`, `options`, `resolved_at`,
  `outcome`, `rule_id`), one open question per topic, dropped after 7 days unsent. Taps are
  kept in `alignment_answers`; a change of mind counts until everyone has answered. The
  same pick from everyone becomes a household rule draft ("<topic>: <choice>"), whose card goes
  to the group for the person whose tap settled it to lock in. Different picks change nothing.
  The "notes" pause topic and burnout mode hold the questions.
- Not done: Themi doesn't yet notice conflicts by itself from the devices (feeder refill
  levels): the model calls the tool when a conversation shows one. Household-wide notices to
  the group aren't sent yet. `message_log` has no chat column, so group messages are logged
  under the speaker like private ones.
- Setup: restart `themi run` (migration 0107). In Telegram, make a group with the family,
  add the bot, and have an admin send `/familygroup` there. With BotFather's privacy mode on
  (the default) the bot only sees commands, mentions and replies, which is all it needs.

### 35a · Meal reminders and takeout rescue
Status: [x] 2026-11-08
Depends on: 27, 19
Read first: "Module behaviour" → D; "Integrations" → Safeway/DoorDash row.
Split from prompt 35 on 2026-10-30; the Safeway cart moved to 35b and 35c.

Build:
- Meal reminders: log meals (text, plus a device hook), learn each person's usual gap (median
  ×1.3, with a floor and a ceiling), and nudge once per gap during waking hours with a
  suggestion from prompt 27.
- Takeout rescue: in the dinner window, if both partners are low, no meal has been logged in the
  last 3 hours and none has been staged today, pick a saved favourite under the remaining
  monthly budget and stage a DoorDash order (Tier 1, capped). It sends a store link and the
  items, and a person does the checkout.
- Spending comes from DoorDash receipts (prompt 23).
- Saved favourites are managed on the website.

Tests:
- Gap learning.
- One nudge per gap.
- All the takeout preconditions, including budget exhaustion.
- Spending updates from receipts.

Commit when done.

Notes:
- The plan (Build Plan V1) couldn't be read from this session (the Docs and Artifact tools
  both refused it), so this follows the prompt and the earlier prompts' notes. Worth a
  look against "Module behaviour" D when someone can open it.
- Meal log: `log_meal` (pantry group; "ate", "eaten", "snack" added to its words), a
  picked meal idea, and `Meals.log_eaten(member, what, at, source="device")`, the device
  hook (nothing calls it yet). Tables `meals_eaten` and `meal_nudges`, in the meals
  module's own track (`meals_schema`).
- Gap: the median of same-day gaps over the last 30 days ×1.3, between 3 and 7 hours;
  5 hours until there are 5 gaps. Overnight gaps don't count. The gap counts from the
  last meal or the end of their quiet hours, whichever is later, so the morning's first
  reminder comes a gap after they wake. No reminder for someone who hasn't logged a meal
  in two days (nobody is reminded until they start logging). The `meals.nudges` job runs
  every 15 minutes; a reminder carries two meal ideas (prompt 27), or a plain line when
  the AI can't be reached. Kind `meal`, so "no meal reminders today" pauses it, and it
  lapses after an hour rather than arriving late.
- Takeout rescue is its own module, `takeout` (needs spending and meals), with its own
  track (`takeout_schema`: `takeout_favourites`, `takeout_rescues`). Household settings
  `TakeoutSettings`: dinner 17:00 to 19:30, at most $60 an order; admins change them on
  the Takeout page. "Low" is `suggested_level == "low"` for every member (tracking off is
  no read, so no rescue). Also held back by a takeout or eating-out spend already today.
  The favourite chosen is within the cap and the budget left, offered longest ago, then
  cheapest. No budget set: the cap alone.
- The card goes through the existing `doordash_order` category (capped, always asks), to
  an admin. Deviation: approvals gained `timely` (a set of categories whose card goes at
  once, with a deadline of now). Otherwise a card waits for a good moment, and with
  everyone low that doesn't come until after dinner. Pauses, quiet hours and busy times
  still hold it. Going ahead edits the card to the store link and the items; the checkout
  is the person's. Nothing is bought by Themi.
- Spending from DoorDash receipts was already X1's (`Spending.from_receipt`); the budget
  left reads it.
- Website: `/takeout` (favourites: add, change, remove; admins: the dinner window and
  cap), linked from Spending. No menu entry.
- Tests changed for the new module, not loosened: the key count (65), takeout leaving with
  spending in the planner and the menu test, and the meals module's job. Golden files:
  the two jobs, the five routes, `log_meal`, the `takeout.order` executor.
- Setup: restart `themi run` (the two new tracks), and save a favourite or two on the
  Takeout page.
- Also in this session: `deploy/update.sh` no longer uses `sed -i` (BSD sed on macOS took
  `.env` as the backup suffix, so the deploy script tests failed locally).

### 35b · Safeway cart: a Chrome extension that fills the cart on its own
Status: [x] 2026-10-31
Depends on: none in Themi (it is a separate program)
Read first: "Integrations" → Safeway/DoorDash row. (The plan has no section on the extension;
this prompt and `extension/safeway/NOTES.md` are its spec.)

Decided with the user on 2026-10-30, replacing prompt 35's "item search links" only. Safeway
has no public cart API. A headless browser on the cloud host would face bot checks from a
datacenter address and need the Safeway password stored. Instead, an extension in the family's
own Chrome fills the cart using the session they're already signed into, and a person still
checks out. This prompt makes it work with no Themi at all. 35c connects it.

Do first, with the user (a spike; stop and report if it fails):
- Signed in on safeway.com with DevTools open, record the requests the site makes to search
  for a product and to add one to the cart. Note the endpoints, required headers and the
  product ID field in `extension/safeway/NOTES.md`. Save one search response and one
  add-to-cart response as fixtures, with account IDs, tokens, names and addresses removed.
- Check that a content script's `fetch` to those endpoints, using the page's cookies, works.
  If the site needs per-request signatures a content script can't produce, fall back to
  clicking the site's own buttons, and say so in the Notes. If neither works, stop: 35c then
  ships only the links fallback.

Build (`extension/safeway/`):
- Manifest V3; permissions `storage` plus host access to `https://www.safeway.com/*` only.
  It is loaded unpacked; no store listing.
- A popup with a text box: one item per line, an optional quantity ("2 oat milk"). "Fill
  cart" searches each item, adds the top result, and lists what was added (product name,
  size, price), what wasn't found, and what was out of stock.
- A remembered choice per item, kept in `chrome.storage.local`: once "eggs" became a
  product, later fills add that product by ID without searching. The results list has a
  "change" link that shows the other search results.
- The extension never touches checkout, payment, delivery slots or addresses. There is no
  code path for them, and the cart is only ever added to, never emptied.
- Paced like a person: one request at a time with a short pause; it stops on the first
  sign-in or bot-check response and says "Sign in to Safeway, then try again."

Tests (`node --test`, run from `make test-all`; skipped with a notice when Node isn't
installed):
- Parsing the list (quantities, blank lines, duplicates).
- Reading the saved search and add-to-cart fixtures, including no results, out of stock and
  a signed-out response.
- Remembered choices are used before searching.

Manual check (Notes): load it unpacked, fill a three-item cart, and check the cart on
safeway.com. Write install steps in `extension/safeway/README.md`.

Commit when done.

Notes (2026-10-31):
- Spike passed in the family's signed-in Chrome (driven through Claude in Chrome): the
  extension calls safeway.com's own search and cart APIs with `fetch`; no button clicking.
  `extension/safeway/NOTES.md` has the requests; `fixtures/` the redacted responses.
- What the spike found that the prompt didn't expect:
    - The sign-in token and API keys are page globals (`AB.userInfo.SWY_SHOP_TOKEN`,
      `SWY.CONFIGSERVICE`), so `page.js` runs in the page's MAIN world (Chrome 111+) and
      hands them to the content script. Nothing is hardcoded or stored.
    - Search refuses a `request-id` not in the site's format (3 digits, ms time, 3 digits).
    - `featured=true` puts sponsored products first; the extension asks for `false`.
    - A query with no match still returns ~30 unrelated products with `isExactMatch:
      false`; that counts as not found.
    - The cart "add" **sets** the quantity. The extension reads the cart first and posts
      current + wanted, so it never lowers anything. 35d's jobs must do the same.
    - Signed out is 401, a bad token 403, a bot check HTML or a dropped connection: all
      stop the fill with "Sign in to Safeway, then try again."
- "change" adds the newly chosen product and remembers it; the old one stays in the cart
  (the extension never removes) and the popup tells them to remove it on safeway.com.
- An out-of-stock top result is reported, not swapped for the next one.
- Tests: 33 `node --test` cases in `extension/safeway/tests/` (Node 18 is enough), run by
  `make test-all` after pytest, skipped with a notice without Node.
- Manual check: the extension's real `lib/` code run in a signed-in safeway.com tab filled
  "eggs / 2 bananas / oat milk" in 15 s (Lucerne 18-count eggs, 2 bananas, Oatly 64 oz),
  and the cart page on safeway.com showed them. Loading it unpacked and using the popup
  is not yet checked: the user should follow `extension/safeway/README.md` once.
- The family's cart now has those three plus one Just Egg (16 oz) from the spike; remove
  any you don't want.
- Follow-up: products sold each but priced by weight (bananas) show a size of "1 lb".

### 35c · Safeway cart: Themi's side (pairing, jobs, product memory)
Status: [x] 2026-10-31
Depends on: 35b, 25, G1, 16
Read first: "Integrations" → Safeway/DoorDash row; "Module behaviour" → D;
`extension/safeway/NOTES.md`.
Split on 2026-10-31: 35c is everything in Themi; 35d is the extension's side. The fake
extension in the tests stands in for 35d.

Build:
- Pairing: on the website, anyone in the family can "Connect the Safeway helper". This
  creates a token shown once and stored hashed, which can only read and answer Safeway cart
  jobs (and read and set remembered products). Revoke it from the same page.
- Staging: "fill the Safeway cart" (or the weekly shop) becomes a `safeway_cart` proposal
  (Tier 1, capped): the grocery list items, with a quantity where the list has one. Its yes
  queues a cart job. One open job at a time.
- Jobs API under `/api/safeway/` (bearer token): claim the next job (claimed once), post its
  results. Everything the extension sends is validated (shape, lengths, counts, item names
  that are the job's) and treated as data. Product names are escaped on the website and never
  sent to the model: the message names the family's items, not Safeway's products.
- Results go out through the outbox: "9 things in the Safeway cart; oat milk was out of
  stock. Ready when you are." No energy words.
- Product memory moves to Themi (`safeway_products`: item name to product ID, name and
  size, plus search words), so both partners' browsers agree. A Safeway receipt line matched
  to a grocery item (`themi.core.pantry`) becomes that item's search words. The website
  lists the remembered products, with a way to change the search words or forget one.
- Fallback: no paired helper, or a job not claimed within 2 hours (or claimed and not
  answered within 30 minutes), sends the list once with a Safeway search link per item, and
  the job expires.

Tests:
- Pairing, revoking, and a wrong or revoked token refused.
- The job lifecycle: queued, claimed once, results, expiry and the links fallback.
- Bad results from the extension (wrong shape, too long, unknown job, unknown item)
  rejected.
- Product memory: sent with the next job, changed and forgotten on the website, learned from
  a receipt.
- A scenario: "fill the Safeway cart", a yes, a fake extension claims and answers, and the
  result message arrives.

Commit when done.

Notes (2026-10-31):
- `themi.core.safeway.SafewayCart`; migration 0088: `safeway_helpers` (token hash, who, last
  seen, revoked), `safeway_jobs` (queued, claimed, done or expired; items and results as
  JSON; the action it came from) and `safeway_products` (item to Safeway pid, name, size and
  search words). The `safeway_cart` category was already in migration 0008 (Tier 1, capped).
- The tool is `fill_safeway_cart` (no arguments: the whole grocery list), in the pantry tool
  group, whose words now include "safeway", "cart" and "weekly shop". The card reads "Eggs,
  2 oat milk and bananas for the Safeway cart" (an imperative "Fill the..." got an "Up
  next:" label). A quantity comes from the list's name: "2 oat milk", "oat milk x2" or
  "oat milk (2)". The yes edits the card: "I'll have the Safeway helper fill the cart...",
  or, with no helper connected, the list with a search link per item.
- API (bearer token, no cookies, so no CSRF): `POST /api/safeway/claim` (200 with the job,
  204 when there's none; claiming is one conditional UPDATE, so a job is claimed once),
  `POST /api/safeway/jobs/{id}/results`, `GET` and `PUT /api/safeway/products`. A bad
  token is 401; a bad body (over 64 kB, not JSON, the wrong shape, an item not in the job,
  an item twice, a quantity outside 1-20, a product id that isn't digits, a name over 200
  characters, someone else's job, answered twice) is 422 and changes nothing.
- Each job item goes out with `search` (the remembered search words, else its name) and
  `product` (the remembered one, or null). An added item's product is remembered.
- The result message uses only the family's item names and code-written words, so nothing
  the helper sends reaches the model; the website escapes product names (Jinja). `stopped`
  is true or false, never the helper's own text.
- Expiry (`safeway.expire`, every 5 minutes): unclaimed for 2 hours, or claimed and
  unanswered for 30 minutes, sends the links once (deduped per job).
- Receipts: the receipt schema has `as_written`, the product's name as on the receipt. A
  grocery receipt from a vendor named Safeway sets that item's search words (a picked
  product stays). The website's "Save" on search words clears the product so the next fill
  picks again; "Forget" removes it.
- Website: "Safeway" in the menu: connect (the token is shown once on the page the POST
  returns), the connected helpers with Disconnect, and the remembered products.
- Setup: restart `themi run` for migration 0088. Pairing does nothing useful until 35d.

### 35d · Safeway cart: the extension takes jobs from Themi
Status: [x] 2026-10-31
Depends on: 35c
Read first: 35b's and 35c's Notes; `extension/safeway/NOTES.md`.

Build (`extension/safeway/`):
- An options page that takes Themi's public address and the helper token. Host access to
  that address is requested there and then (`optional_host_permissions`); nothing else is
  added to the manifest's fixed permissions but `alarms`.
- A service worker asks Themi for the next job when a safeway.com tab opens and every minute
  while one is open. It claims it, has the tab fill the cart as in 35b, and posts the
  results. Calls to Themi go from the worker (the page's CORS rules don't apply there).
- When paired, remembered products are Themi's (`/api/safeway/products`), for the popup's
  own fills and "change" too, so both browsers agree. Unpaired, it works as in 35b.
- The popup shows "Connected to Themi" or a link to the options page, and a job's results
  like its own.

Tests (`node --test`):
- Options: address validation (https, or http only for localhost), the token kept in
  `chrome.storage.local`.
- The worker: polls only while a Safeway tab is open, claims, posts results, and stops on a
  401 from Themi ("The helper's connection was revoked").
- Job items with a remembered product skip the search; ones with search words search those.

Manual check (Notes): pair it with the website, say "fill the Safeway cart", answer yes, and
see the cart and the message.

Commit when done.

Notes (2026-10-31):
- Manifest 0.2.0: `permissions` storage and alarms; `optional_host_permissions` https://*/*,
  http://localhost/* and http://127.0.0.1/*, of which the options page asks for Themi's
  origin alone, on the Connect click. A `background.js` service worker and `options.html`.
- `lib/themi.js`: the address check (https, or http on this computer; no user, query or
  fragment), the API client (bearer token, `credentials: "omit"`, a 401 is `Revoked`),
  remembered products kept in Themi (read once per fill, set on each new pick) and a fill's
  result in Themi's shape (only items it got to; `stopped` true or false).
- `lib/worker.js` (driven by `background.js`): a content script tells the worker when a
  Safeway tab loads, and a 1-minute alarm runs while one is open. It claims a job, sends it to
  the tab and is busy until the tab reports back with a fresh message (`job-done`), so a long
  fill doesn't depend on the worker staying alive; "busy" is in storage and lapses after 30
  minutes, when Themi gives up on the job too. A tab that can't take the job (opened before
  the extension was installed) frees it, and Themi sends links when the job runs out. A 401
  marks the helper revoked and stops polling.
- Job items are checked in the tab as data (`jobItems`): names up to 80 characters, quantity
  1-20, a product only with a digits id. A remembered product skips the search; search words
  are what's searched.
- Paired, the popup's own fills and "change" use Themi's remembered products too. The popup
  says whether it's connected, links to the options page, and marks a cart filled for Themi.
- Tests: 43 `node --test` cases (10 new).
- Fixed the same day, after the first real try (the job sat queued): the worker only began
  checking when a Safeway page loaded, so a tab open before the extension was reloaded never
  started it. It now checks every minute while paired (and on Chrome's start, the
  extension's install or reload, and right after Connect), pings each Safeway tab, and
  skips one without its code, telling the popup to say "Reload your Safeway tab". The popup
  has an **Open Safeway** button. On Themi's side, "Safeway cart filled with the 11 items"
  went out before the yes: `CLAIMS_DONE` now knows "filled".
- Also fixed: any safeway.com tab counted as ready, including Safeway's "Not found" page at
  the end of a sign-in, which would have taken the job and stopped at once. A tab now
  answers the ping as ready only when page.js reports a store, a sign-in token and both API
  keys (`readyToShop`); otherwise the popup says "Open Safeway and sign in" (`themiTab`
  replaced `themiReloadTab`). 47 `node --test` cases.
- Not checked by hand yet: loading the extension, pairing it with the running Themi, and a
  real "fill the Safeway cart". The user should do that once (README, "Connect it to
  Themi"). Themi's address must be reachable from the browser over https (or localhost).

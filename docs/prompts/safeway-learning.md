# Safeway learning: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| SG1 | Safeway learning: order emails read by rule | Safeway learning | [x] 2026-12-09 |
| SG2 | Safeway learning: item names, and a product to one family item | Safeway learning | [x] 2026-12-09 |
| SG3 | Safeway learning: the order and the list | Safeway learning | [x] 2026-12-09 |
| SG4 | Safeway learning: item history and the order of trust | Safeway learning | [x] 2026-12-09 |
| SG5 | Safeway learning: stores on grocery items | Safeway learning | [x] 2026-12-09 |
| SG6 | Safeway learning: choosing before adding | Safeway learning | [x] 2026-12-09 |
| SG7 | Safeway learning: vague items ask | Safeway learning | [x] 2026-12-09 |
| SG8 | Safeway learning: the cart at checkout | Safeway learning | [x] 2026-12-09 |
| SG9 | Safeway learning: past purchases from "Buy it again" | Safeway learning | [x] 2026-12-09 |
| SG11 | Safeway learning: the helper as a side panel that asks | Safeway learning | [x] 2026-12-23 |

### SG1 · Safeway learning: order emails read by rule
Status: [x] 2026-12-09
Depends on: FD5
Read first: the plan's "Reading Safeway's order emails" and "What the tests found";
`themi_google/food_orders.py` (`ORDER_NUMBER`, `SAFEWAY_SUBJECTS`); `themi_google/triage.py`
(`verdict_listeners`); `tests/fixtures/food_emails/README.md`.
- `themi_home/safeway_orders.py`: `parse(body)` reads Safeway's itemized email bodies into
  lines (quantity, product name as written, size from the name's " - " tail, price in cents,
  aisle heading), substitutions (ordered name and quantity, substitute and quantity) and
  out-of-stocks (ordered, fulfilled, name), plus the "Items (N)" count. No model. Lines like
  "Regular Price", "Member Price Savings", "FreshPass Savings:$0.20", "Safeway for U
  Savings:$0.70" are skipped, never aisles. A parse whose quantities don't add up to the
  count is kept but logged.
- The stage from the subject: placed ("Your delivery order has been placed."), picked ("Your
  delivery order is ready!", "Your receipt"), delivered ("Your order has been delivered!").
  Other subjects make nothing. The order number by FD5's `ORDER_NUMBER`.
- Migration: `safeway_orders` (order number unique, member, stage, placed_at, delivered_at,
  email ids) and `safeway_order_lines` (order, kind `bought` | `substitute` | `missing`,
  product name, size, quantity, missing quantity, price cents, aisle, item name, nullable).
  A later stage replaces the earlier stage's lines; an earlier stage read after a later one
  changes nothing.
- `SafewayOrders` listens to triage's `verdict_listeners` (any category, initial sync
  included) for senders `food_orders.service(...) == "Safeway"`.
- A backfill, `themi safeway-orders --backfill`: every Safeway email already stored, oldest
  first, through the same reader. It ticks nothing off and sends nothing (SG3 adds those for
  new emails only).
Tests: fixtures from the Pi's Dec 8 delivered email (anonymised: name, address, order
number; lines kept) as `tests/fixtures/food_emails/safeway_receipt_full.txt`, with one
substitution and one out-of-stock; the existing four FD5 fixtures. Parse counts match
"Items (N)"; Savings lines aren't aisles; stages replace in order and not backwards; other
subjects and other senders make nothing; the backfill reads stored emails once.

Notes:
- `themi_home/safeway_orders.py` (`parse`, `SafewayOrders`), installed by `SafewayModule`,
  which now has its own migration track (`safeway_schema/0001_orders.sql`: `safeway_orders`,
  `safeway_order_lines`, `safeway_order_emails`). `keys.safeway_orders`.
- No CLI command for the backfill: the `safeway.orders` job (every 10 minutes) reads every
  stored Safeway email never read, oldest first, as history only. On the Pi its first run is
  the backfill; after that it only catches emails whose live reading failed. The first
  sync's emails are history only too.
- A missing line is kept for an out-of-stock's shortfall only. A substitution's ordered
  product counts as missing only if the out-of-stock section says so (Dec 8's tofu: 4
  ordered, 2 came plus 2 Azumaya, nothing missing).
- `SafewayOrders.listeners` hear an order whose lines changed; SG3 acts on them.
- Tests: `tests/unit/test_safeway_order_parse.py`, `tests/integration/test_safeway_order_lines.py`;
  fixture `safeway_receipt_full.txt`.

### SG2 · Safeway learning: item names, and a product to one family item
Status: [x] 2026-12-09
Depends on: SG1
Read first: the plan's "Stores and item names"; `themi/core/wording.py` (`item_name`,
`name_key`); `themi_home/pantry.py` (`RECEIPT_SYSTEM`, `read_receipt`).
- `item_key(name)` in `themi_home/safeway_orders.py` (not `name_key`, which 194 callers
  use): `name_key`, then hyphens as spaces, a leading size or count dropped ("14 oz", "2"),
  a plural's last word singular ("tomatoes" to "tomato", "bars" to "bar", not "hummus").
- A product name maps to one family item, kept in `safeway_item_products` (SG4 adds its
  evidence columns; this prompt makes the table with item key, item name, product name,
  product id, size, aisle). Matching a line: a known product name first; else the model, once
  per new product name, all of an order's new names in one call (`AITask.STRUCTURED_MISC`,
  background), given the grocery list, the pantry's names and the history's item names, told
  to use one of those when it fits; else no item.
- The website's Safeway page can merge one item into another: their products join under
  the kept name.
Tests: `item_key` pairs from the Pi ("all purpose flour"/"all-purpose flour", "14 oz can of
tomatoes"/"can of tomatoes"); a known product maps without a model call; new names go in one
call with the list's names; the model's unknown name is used as is; merge.

Notes:
- `item_key` and the mapping are in `safeway_orders.py` (`map_product`, `match`, `merge`,
  `items`, `family_names`); migration `safeway_schema/0002_item_products.sql`
  (`safeway_item_products`, `safeway_orders.matched_at`). The model call is injectable
  (`SafewayOrders(services, namer)`) for tests; the default goes through the router.
- An order is marked tried once the model answers, so a product it gave no usable name for
  (over 60 characters) stays unmatched instead of being asked about every 10 minutes. When
  the model is out, the catch-up tries again.
- `item_key` drops a leading number with an optional unit, so "1 gallon storage bags" is
  "gallon storage bag" (gallon and quart stay apart).
- The website's Safeway page has "From your Safeway orders" (each item and its products) and
  a Merge form (`POST /safeway/items/merge`); SG4 reworks the page.
- Tests: `tests/integration/test_safeway_items.py`.

### SG3 · Safeway learning: the order and the list
Status: [x] 2026-12-09
Depends on: SG2
Read first: the plan's "Reading Safeway's order emails" (Build); `themi_home/pantry.py`
(`read_receipt`, `_purchase`, `set_status`); `themi_home/groceries.py` (`finish`);
`themi_home/buying.py` (`bought`).
- A placed order changes nothing on the list (Michael, 2026-12-09). Until delivery its items
  aren't added to another Safeway cart (`list_items` and `things_to_buy` leave them out).
- Delivery (the delivered email, or the picked one when no delivered email comes within a
  day): each bought or substitute line's item gets one pantry purchase (vendor Safeway,
  quantity, price) and plenty, which ticks it off the grocery list; Things to Buy items are
  ticked off through `buying.bought`. A substitute ticks its ordered item off.
- A missing line (out of stock, fewer fulfilled) leaves its item on the list, and one
  message says so: "Safeway was out of the ravioli bowls, so they're still on the list."
  (family item name; the product's short name when there's no item).
- The pantry stops reading Safeway emails as receipts (a `RULE_ONLY`-style skip in
  `read_receipt` for Safeway senders); expenses still get the total from the delivered
  email through `expense_fill.receipt`.
- Not for the backfill: old orders only record purchases (so the pantry's history is right)
  and tick nothing off.
Tests: the Dec 8 fixture's delivery ticks off its items once, the out-of-stock item stays
with one message, the substitution ticks its item off; placed then delivered counts once;
the pantry no longer makes purchases from Safeway emails; the expense total still fills;
items of a placed order aren't in the next cart's items. Scenario: a placed and a delivered
email through Gmail and triage, the grocery list before and after.

Notes:
- `SafewayOrders.deliver` (a listener of its own orders, and the catch-up for a picked order
  a day old) calls `Pantry.order_purchases`, which replaces any purchases made from the
  order's emails (the model's old triple counting on the Pi goes when the backfill runs),
  then ticks off grocery rows by `item_key` and Things to Buy through `buying.bought`.
  Migration `0003_order_handled.sql` (`handled_at`): delivery is acted on once.
- The pantry's receipt reader still reads Safeway emails, but only for the expense: its
  grocery part (purchases, Things to Buy) is skipped when `keys.safeway_orders` is there.
  `_teach_safeway` is gone (`SafewayCart.learn_from_receipt` goes in SG4).
- A missing item that came partly (Dec 8's ravioli, 1 of 2) stays on the list. The message
  names family items ("vegan spinach ravioli bowls"); one not on the list gets "Safeway was
  also out of ...".
- `SafewayCart.list_items` and `things_to_buy` leave out items of an order placed in the last
  8 days and not yet delivered (`on_order_items`).
- **Wording to confirm with Michael:** "Safeway was out of X, so it's still on the list."
- Tests: `tests/scenarios/test_safeway_learning.py` (placed, delivered, the same order's
  email again, the picked email standing a day later).
- SG1 to SG3 are one commit: they share `safeway_orders.py`.

### SG4 · Safeway learning: item history and the order of trust
Status: [x] 2026-12-09
Depends on: SG3
Read first: the plan's "Item history and the order of trust"; `themi_home/safeway.py`
(`product`, `remember`, `learn_from_receipt`, `_helper_item`).
- `safeway_item_products` gains `evidence` (said, bought, chosen, guessed, not_this),
  times bought, last bought, source. Bought lines (not substitutes) from SG1 count as
  bought; a person's pick on the website or popup is chosen (said when "always" is ticked);
  a helper fill's own pick is guessed.
- The item's current choice: said; else the most recently bought, unless another was bought
  at least twice as often in the last 90 days; else chosen; else guessed. Never a not_this
  product. `safeway_products` holds the current choice, rewritten on every change, so the
  jobs API keeps its shape. `search_words` from receipts are no longer written.
- A bought product with no id gets one when the helper reports a result whose name matches
  it exactly.
- The website's Safeway page shows each item's history ("Bought 3 times, last Dec 8",
  "Guessed, not bought yet"), with Always (said), Change, Forget and Merge.
- The backfill rebuilds the history from stored orders, so soy milk becomes Silk Organic
  Unsweetened from Dec 8's order (Michael, 2026-12-09).
Tests: each rule of the order; not_this never chosen; a substitution counts neither way;
soy milk from the fixture; the jobs API's product is the current choice; the website shows
the history.

Notes:
- Bought counts aren't stored: `SafewayOrders.known` counts the orders (picked or delivered,
  not placed) whose bought lines name the product, so nothing is counted twice and the
  backfill fills it in. Migration `0004_evidence.sql` adds said, chosen_at, guessed_at and
  not_this to `safeway_item_products`. `best` is the order of trust (unit-tested).
- `safeway_products` stays as it was (35c's remembered product and search words), now the
  fallback: `SafewayCart._helper_item` uses `choice` first. A product known only from an
  email goes to the helper with no id and its name without the size as the search; the
  helper's result for it fills in the id (`learn_pick`). The helper's own picks are recorded
  as guessed; the popup's (`PUT /api/safeway/products`) as chosen.
- New search words or Forget on the website drop the item's picked and guessed products
  (`repick`), so a person's words beat Themi's guess; bought and said ones stay.
- The website's "What the cart buys" replaces SG2's "From your Safeway orders": each item's
  product and why ("Bought once, last Dec 8", in the family's time zone), Always this one,
  Not this one, and Merge.
- `SafewayCart.learn_from_receipt` is gone. `tests/scenarios/test_safeway.py::
  test_a_safeway_receipt_teaches_search_words` became `test_a_safeway_order_teaches_what_
  they_buy`: receipts no longer teach search words (the plan), so the test now checks what
  replaced it, the order's product as the item's choice.
- Not changed yet: the extension still uses its own `chrome.storage` choice before searching
  when a job item has no product. SG6 stops that.
- **Wording to confirm with Michael:** "What the cart buys", the evidence lines, "Always
  this one", "Not this one".
- Tests: `tests/unit/test_safeway_trust.py`, `tests/integration/test_safeway_items.py` (SG4
  part), `tests/scenarios/test_safeway.py` (the order teaches, the website).

### SG5 · Safeway learning: stores on grocery items
Status: [x] 2026-12-09
Depends on: SG4
Read first: the plan's "Stores and item names"; `themi_home/buying.py` (`set_usual_store`,
`from_store`, `bought`).
- A grocery item's usual store (kept as Things to Buy keeps one: see Notes), set by
  `set_usual_store` for grocery items too, by the "Where's it from?" answer, or by a
  receipt from another store. A Safeway order sets Safeway only where there's none.
- The Safeway cart leaves out items whose usual store isn't Safeway, and the result
  message says so once: "Left off: pound plus bar (Trader Joe's)."
- An item the fill reports not found asks in the result message: "I couldn't find pound plus
  bar at Safeway. Where's it from?" with buttons for the stores the family has bought from
  (at most three), [Somewhere else] and [It's at Safeway]. One question per message.
Tests: a Trader Joe's item is left out and named; the question's buttons set the store; "It's
at Safeway" keeps it in; a Safeway order sets a store only where there's none.

Notes:
- The store is kept where Things to Buy keeps one (`item_homes`, by item name), not in a new
  `pantry_items.usual_store` column: the plan says "set the way L2a sets one", a grocery row
  often has no pantry item ("pound plus bar"), and `set_usual_store` already writes there
  for any item (its description now names the Safeway cart). No migration. With Things to
  Buy off, nothing is left out and nothing is asked, as before.
- `ThingsToBuy.settle_store` sets a store only where there's none: used by a Safeway order
  (every delivered order, the backfill's too) and by another store's grocery receipt
  (`Pantry.read_receipt`). A receipt never moves an item someone placed, or one an order
  placed first; "milk's from Safeway" in chat or the buttons always do.
- `buying.same_store` is the store match `from_store` used ("Safeway's", "safeway.com").
- The question goes to the first grocery item not found with no store, never a Things to
  Buy item (it's in the cart because it's from Safeway), and not when the helper stopped
  partway. Buttons: `Pantry.vendors()` (purchases' vendors, most bought from first) without
  Safeway, at most three, then Somewhere else (store "another store") and It's at Safeway.
  A tap edits "Noted: …" under the message.
- A list that's all from other stores declines: "Everything on the grocery list comes from
  another store (pound plus bar from Trader Joe's), so there's nothing for the Safeway cart."
- Tests: `tests/scenarios/test_safeway_stores.py` (6).

### SG6 · Safeway learning: choosing before adding
Status: [x] 2026-12-09
Depends on: SG4
Read first: the plan's "Choosing a product before adding it" and "What the tests found";
`extension/safeway/lib/fill.js`, `worker.js`, `themi.js`; `themi_home/web/safeway_pages.py`.
- The search test (done 2026-12-09, in the plan): brand words help, so an item with a bought
  brand but no product (a new size, a new flavour) searches with that brand first.
- Extension: an item without a product is searched (up to 10 results, sponsored dropped) and
  the results go to `POST /api/safeway/jobs/<id>/candidates`; the answer gives one product
  id per item, or none. Only picks are added; none is "not found". No answer in 60 seconds:
  those items are not found. The popup's own fill asks Themi the same way
  (`POST /api/safeway/pick`), and `chrome.storage` choices no longer decide anything.
- Themi: a result is kept only if it shares a word with the item (`item_key` words); then one
  model call for all of a job's items, with the kept results as data and a summary of the
  family's Safeway brands and aisles from the history, returning a result number or none per
  item. A pick is guessed evidence, and the message names it once: "New: I picked Silk
  Original for soy milk."
Tests: (node) the candidates step, a timeout, none; (Python) the word check drops ground beef
for "pound plus bar" without a model call; the model's pick and none; validation of the
candidates body; the message's New line.

Notes:
- `themi_home/safeway_picks.py`: the word check (`words`, `kept`), the family's brands and
  aisles (`brand_of`, `brands`, `summary`), `brand_search`, `check_candidates` and `choose`
  (one `STRUCTURED_MISC` background call; the results and the summary each in an `as_data`
  block; the answer is an item number and a result number, 0 for none: no nullable schema
  in the repo). A model that can't answer picks nothing.
- The word check splits Safeway's one-word plant milks ("Soymilk", "Oatmilk"): found by the
  test, it dropped every Silk result for "soy milk". Spellings: chik'n, lite, yoghurt, bbq.
- A brand is the leading words (up to three) a product shares with another bought one ("O
  Organics", "Signature Select"), else its first word. A search adds the brand of a like
  bought item (at least half its words) when the item has no product and nobody set search
  words: "silken tofu" searches "O Organics silken tofu".
- Routes: `POST /api/safeway/jobs/<id>/candidates` (a claimed job of this helper) and
  `POST /api/safeway/pick` (the popup; a pick in stock is guessed evidence at once). Both
  answer `{"picks": [{"name", "id" | null}]}`, cap the body at 400 KB, and refuse anything
  else with 422. Picks are kept in `safeway_picks` (migration 0005) for the job's "New:"
  line, which names only picks that were added: "New: I picked Silk Original Soymilk for
  soy milk." A job's picks become guessed evidence through `finish`, as SG4 does.
- Extension: `fillCart` takes `pick` and `pickTimeout`. Paired, items with Themi's product
  are added first, then one ask for every searched item (at most ten results each, with
  aisle); no answer, a failed ask or 60 seconds means not found. Paired, `chrome.storage`
  choices are neither read nor written; unpaired, the old top result and memory stay.
  `productOf` gains `aisle`, and the shape test now expects it.
- `tests/unit/test_home_modules.py` now lists `safeway.orders` among the module's jobs (the
  periodic job SG1 added; the row named only `safeway.expire`).
- Setup: reload the unpacked extension in Chrome (chrome://extensions) after pulling.
- Tests: `tests/scenarios/test_safeway_picks.py` (6), `tests/unit/test_safeway_picks.py` (9),
  `extension/safeway/tests/fill.test.js` (5 more), `themi.test.js` (1 more).

### SG7 · Safeway learning: vague items ask
Status: [x] 2026-12-09
Depends on: SG6
Read first: the plan's "Choosing a product before adding it" (Vague items).
- An item is vague when its history holds two or more bought products bought in the same
  order, or when its `item_key` is a shelf or aisle word the history knows ("cereal").
- The fill leaves it out, and its own message asks: "Which cereal should I add?" with a
  button for each common product (short name, usual quantity), at most four, and [Done].
  Each tap adds that product to the cart through a small helper job; nothing is added for
  that item until someone answers.
- With no history, a vague item is not found, with its search link.
Tests: the Dec 8 cereals make "cereal" vague; the question's buttons; a tap queues a one-item
job with the usual quantity; no history is not found.

Notes:
- `SafewayOrders.vague(item)`: None, or the products to offer (at most four, most bought
  first, each with `usual_qty`: the commonest quantity, the latest on a tie). Vague: two of
  its bought products in one order, or its `item_key` is an aisle or shelf word
  (`aisle_words`: each part of "Breakfast & Cereal") **and it hasn't exactly one bought
  product** (deviation: one product isn't worth a question). A said product settles it.
- At the yes, a vague item is marked in the job (`"vague": "ask"` or `"unknown"`) and not
  sent to the helper. "ask" sends "Which cereal should I add?" with a button per product
  ("Reeses Puffs Cereal (2)", short names cut at 40) and Done. "unknown" is not found in the
  result, with its search link (and not asked "Where's it from?"). A cart of only vague
  items queues no job; the card says what it'll ask, and gives the links.
- A tap queues a one-item job (`"chosen"`: the product's name, its id when known); a second
  tap on the same product while it's waiting adds nothing. The helper gets the product by
  id, or searches its name, and Themi picks the result with that name without a model call
  (same size first). The same exact-name pick serves any product they buy that's known only
  from an email. A tap job sends no message when it all went in; its picks are chosen
  evidence.
- For Michael: with no history, "eggs" counts as vague, since "Dairy, Eggs & Cheese" is an
  aisle. SG9's purchase history should give staples a product. If it doesn't, the aisle-word
  rule can be narrowed.
- Tests: `tests/scenarios/test_safeway_vague.py` (4).

### SG8 · Safeway learning: the cart at checkout
Status: [x] 2026-12-09
Depends on: SG4
Read first: the plan's "Learning from Safeway itself" (The cart at checkout, What the tests
found); `extension/safeway/content.js`, `page.js`, `lib/safeway.js` (`readCart`).
- On `/erums/cart`, a click on the button whose text starts "Checkout" makes the helper
  read the cart (the existing `readCart`) and post `POST /api/safeway/cart-snapshot` with each
  line's product id, name, size and quantity (at most 400 lines). At most one snapshot per
  10 minutes; none without a paired helper. Nothing is shown.
- Themi compares it with the last done job: a product it added that's gone is not_this; with
  another product for the same item in its place, that one is chosen; a changed quantity is
  the item's usual quantity; a line added by hand matching a list item is chosen. A snapshot
  is dropped once its order's delivered email is read, or after 14 days.
Tests: (node) the click hook and the throttle; (Python) each comparison rule, validation, the
14-day drop.

Notes:
- `themi_home/safeway_checkout.py`: `check_snapshot` (at most 400 lines; id digits, name,
  size, quantity 1 to 99, each product once) and `Checkout.take`. Kept at most once per 10
  minutes (the server checks too, and answers `kept: false`). The rules are compared with
  the last done job finished within 14 days. A replacement must share a word with the item
  (SG6's `words`) and not be one of the job's own products; the most words wins. A hand
  line is chosen only when one list item shares the most words with it. Nothing is said.
- Migration 0006: `safeway_checkouts` and `safeway_item_products.usual_qty`. A learned
  quantity is used when the list gives no number (`usual_for`), and by SG7's offers. A
  number on the list wins.
- A live order's delivered email uses the snapshots taken before it: their lines give the
  email's products their ids, by name without size (`use_snapshots`). Then they're
  deleted. `safeway.orders` deletes ones older than 14 days.
- Bug found: a product turned down (here, or the website's Not this one) was still added
  through the older remembered product (`safeway_products`). The fallback now skips a
  turned-down id (`turned_down`). Tests: `test_not_this_one_also_stops_the_remembered_product`
  and the checkout scenario.
- **Deviation:** the route is `POST /api/safeway/cart-snapshot`, not `/checkout`, and the
  extension calls it a cart snapshot. The extension's scope test forbids "checkout" in its
  listed files, to keep it away from safeway.com's checkout. It stays strict: only the new
  `lib/snapshot.js`, which must recognise the Checkout button, is left out of that list,
  and a new test checks it makes no calls and doesn't hold up or make clicks. Extension
  0.4.0.
- SG10 must confirm on the real site that the cart can still be read during the click
  (Checkout may navigate away first).
- Tests: `tests/scenarios/test_safeway_checkout.py` (6), `extension/safeway/tests/snapshot.test.js`
  (4), `scope.test.js` (1 more).

### SG9 · Safeway learning: past purchases from "Buy it again"
Status: [x] 2026-12-09
Depends on: SG1, SG4
Read first: the plan's "What the tests found".
- The popup's "Learn from past purchases" opens safeway.com's Buy it again page
  (`/shop/purchases/buy-it-again.html?view=item`) in a tab. There the helper's page script
  reads the `purchasehistory/product-grid` responses the page itself loads (it wraps the
  page's `fetch` and `XMLHttpRequest`, reading only), for the person's own filters and
  scrolling; it makes no calls of its own. It posts each response's products (product id,
  name, department, aisle, shelf, at most 200 a post) to `POST /api/safeway/purchases`,
  with the filter in use (Last Order, Past 1, 3, 6, 9 or 13 Months) when it can tell.
- Themi records each as bought evidence (times bought unknown: 1), dated by the narrowest
  window seen; its item comes from SG2's mapping. The shelf and aisle names join the
  history, for SG7's vague items.
- The popup says "Read 32 products" when done.
Tests: (node) the wrap reads product-grid responses and nothing else; (Python) validation,
the windows, mapping, shelves.

Notes:
- Python: `check_purchases` (at most 200 products; id digits, name of at most 200
  characters, optional department, aisle and shelf of at most 80, cut at "|"; the window is
  `last_order`, `1m`, `3m`, `6m`, `9m`, `13m` or null) and `SafewayOrders.learn_purchases`.
  New products are named in one namer call (SG2's); one it can't name waits for the next
  reading. Each product gets its product id (Buy it again's id wins), its department as
  `aisle`, its shelf (else aisle) as `shelf`, and its narrowest window (migration 0007:
  `history_days`, `history_seen_at`; the same window seen later moves the date on).
- `known()` counts a Buy it again product as bought at least once, last bought halfway
  through its window (a guess: 1m is 15.5 days ago), lately when that's within 90 days.
  Emails' counts and dates win when larger or later.
- `POST /api/safeway/purchases` answers `{"ok": true, "read": n}`.
- Extension: `lib/history.js` (`isGrid`, `windowFrom`, `productsFrom`, `wrapFetch`, `wrapXhr`)
  and `history.js`, run in the page's world at document_start on safeway.com, which does
  nothing except on `/shop/purchases/buy-it-again.html`. There it wraps fetch and XHR:
  only product-grid responses are read, from a copy, and every request goes on as before.
  content.js passes them to Themi in posts of 200, paired only, and keeps a count for the
  popup ("Read 32 products"). The popup's "Learn from past purchases" resets the count and
  opens the page. Both new files are in the scope test's list.
- **For SG10 (unverified):** the window comes from the request's text ("PAST_3_MONTHS",
  "Past 13 Months", "LAST_ORDER" patterns). The real parameter wasn't captured, so a filter
  it can't read counts as 13 months. Also check that `productsInfo` is where the code looks
  (up to four levels deep).
- Setup: reload the unpacked extension (0.4.0).
- Tests: `tests/scenarios/test_safeway_purchases.py` (4), `extension/safeway/tests/history.test.js` (4).

### SG11 · Safeway learning: the helper as a side panel that asks
Status: [x] 2026-12-23
Depends on: SG7
- Design: the clickable mock (docs/DESIGN_DOCS.md, Safeway learning). Michael on 23 Dec: x takes the
  item off Themi's list, and the popup becomes a side panel.
- The panel asks what only Telegram asked: which product for a vague item, where something Safeway
  hasn't got is from, a swap for something out of stock, and a yes to a new pick.
- Every row can be removed (with Undo), has a quantity, and opens to other products they've bought,
  "Already have it" and "From another store".
Tests: the list change API, the panel's rows and questions, a pick that waits for a yes, an answer
during a fill.

Notes:
- `themi_home.safeway_panel`; `POST /api/safeway/list/change` (remove, have, store, undo). A token can put
  back only the last thing it took off, until a restart; it can't add. A thing to buy is ticked off its
  list rather than deleted, so Undo brings back the same item.
- `/api/safeway/list` also has each item's `products` and `ask`, the `stores` and the `unplaced` items.
  `/api/safeway/pick` with `check` learns only what they already buy; a new pick is learned when someone
  says yes, so one that's skipped isn't next time's product. An older helper works as before.
- Differs from the mock: the list has no prices (Themi doesn't know them until Safeway is searched), new
  picks are asked about during the fill rather than before it, with "Add all N of Themi's picks", and a
  different product or quantity chosen on a row is for this cart (the checkout teaches the rest, SG8).
- A cart started from Themi still asks in Telegram, and its new picks still go straight in.
- **Wording to confirm with Michael:** the panel's questions and buttons (`asks` in `lib/popup.js`).
- Setup: update the Pi, reload the extension (0.5.0; needs Chrome 116) and open Safeway tabs. Try it on
  the real site with SG10's run: only pretend pages have been used.

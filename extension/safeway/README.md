# Themi Safeway helper

A Chrome extension that fills your Safeway cart from a list, using the Safeway sign-in you
already have in Chrome. It only adds to the cart: you check out on safeway.com yourself. It
never touches checkout, payment, delivery times or addresses, and it never removes anything.

## Install (once per computer)

1. In Chrome, open `chrome://extensions`.
2. Turn on **Developer mode** (top right).
3. Click **Load unpacked** and choose this folder (`extension/safeway` in the Themi repo).
4. Pin it: click the puzzle-piece icon in the toolbar, then the pin next to
   "Themi Safeway helper".

After pulling a new version, click the reload arrow on its card in `chrome://extensions`, then
reload any open safeway.com tabs.

## Use

1. Click the helper's icon (the chameleon with a cart). If it says **Open Safeway**, click
   it and sign in; pick delivery or pickup and your store as usual.
   The helper opens at the side of the window and stays open while you use the page.
2. Connected to Themi, it lists Themi's grocery list (and Things to Buy that come from
   Safeway), each with the product it'll add. Not connected, add what you need in the box: one
   at a time, or paste a list. A number in front sets how many: `2 oat milk`.
   - Untick something to leave it out this time. The × takes it off Themi's list; **Undo** puts
     it back.
   - − and + set how many.
   - Click an item to switch to another product you've bought, or to say **Already have it** or
     **From another store** (then it stays off Safeway carts from now on).
   - Something you buy several kinds of ("Which cereal should I add?") waits for an answer, and
     is left out until it has one.
3. Click **Add N to cart**. It goes one item at a time with a short pause, so a long list
   takes a minute. You can close the panel; it keeps going in the Safeway tab.
4. It asks about what needs you, one question at a time, while the rest goes on: something out
   of stock (swap it, for this cart only), something new ("Is this the right nori?"), and
   something Safeway hasn't got ("Where's it from?"). **Skip** leaves it out; its row still has
   the question.
5. Each item says what happened to it. **Change** next to one that's in picks another, which is
   added and remembered. The first one stays in the cart, so remove it on safeway.com. Click
   **Done** to go back to the list; a fill also drops off on its own after 12 hours. What it
   added stays unticked for those 12 hours so it doesn't go in twice. Check the cart on
   safeway.com and check out when you're ready.

Not connected to Themi, the first time it fills "eggs" it takes the top search result and
remembers it, so next time "eggs" is the same product.

If it says **"Sign in to Safeway, then try again."**, your Safeway sign-in has expired or
Safeway wanted a check that the extension can't do. Sign in again in the tab (or reload it)
and fill again. Anything already added stays in the cart and is added on top.

## Connect it to Themi (optional)

Then the panel shows Themi's grocery list, "fill the Safeway cart" in Themi's chat fills it
here, and both of your browsers remember the same products.

Connected, the helper doesn't take the top search result. For an item Themi has no product
for yet, it searches and sends Themi the first ten results. Themi picks the one your family
would buy, from what you've bought before, or picks none. Only Themi's picks go in the cart,
and an item it doesn't answer for within a minute counts as not found. In a fill you start in the
panel, a new pick waits for your yes. In one you ask Themi for, it's added, and Themi's message names
each new pick ("New: I picked Silk Original Soymilk for soy milk."), so you can swap it.

While the cart page is open, the helper keeps a reading of the cart. When you click
**Checkout** it tells Themi what's in it, at most once every 10 minutes, without holding up
the click. Themi learns
from what you changed: a product you took out, one you put in its place, a quantity you
changed, or something you added yourself for an item on the list. It never touches
checkout itself.

**Learn from past purchases** in the panel opens Safeway's Buy it again page. As the page
loads your past purchases (scroll it, or change its dates to Past 13 Months), the helper
passes what it shows on to Themi. It reads only what the page loads and makes no calls of
its own. The panel counts what was read ("Read 32 products"). Themi takes each product as
one your family buys.

1. On Themi's website, open **Safeway** and click **Connect the Safeway helper**. Copy the
   token it shows (it's shown only once).
2. Right-click the extension's icon, choose **Options**, and enter Themi's address (the
   website's address, `https://...`) and the token. Click **Connect** and allow access to
   that address when Chrome asks.
3. Say "fill the Safeway cart" to Themi and answer **Go ahead**. The next time a safeway.com
   tab is open (signed in), the helper fills the cart within a minute and Themi messages you
   what it added. If no tab is open within 2 hours, Themi sends the list with Safeway links
   instead.

If the panel offers **Reload tab**, that Safeway tab was open before the extension was
installed or reloaded, so the helper can't use it until it's reloaded (the button does it).
If it says **Sign in on the Safeway tab**, the tab is on a sign-in or error page (or signed
out): the helper only fills a cart in a tab where you're signed in and shopping. While
Themi has a cart waiting for the helper, the panel's list starts unticked, since that cart
will add the same things on its own.

Each browser gets its own token, and either can be disconnected on Themi's Safeway page.
That page also shows the remembered products: change what to search for, or forget one.

## For developers

- `lib/` holds the logic (list parsing, the Safeway calls, the fill, talking to Themi, the
  worker's polling, the panel's rows, questions and notices in `lib/popup.js`; it was a popup before SG11), shared by the content script, the service worker, the panel and the
  tests. `background.js` is the service worker: it polls Themi while a Safeway tab is open.
  `page.js` runs in the page's own world to read the store, sign-in token and API keys from
  safeway.com's globals.
- [NOTES.md](NOTES.md) records the requests and how they were found. Safeway changes its
  site; when something breaks, start there.
- The icons are drawn by `tools/draw_icons.py` from Themi's chameleon; edit that, not the
  PNGs.
- Tests: `node --test extension/safeway/tests/*.test.js`, also run by `make test-all`. They use
  the saved responses in `fixtures/` and make no network calls.

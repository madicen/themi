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
2. Connected to Themi, the popup lists Themi's grocery list (and Things to Buy that come
   from Safeway), each with the product it'll add. Untick what you don't want. Not
   connected, add what you need in the box: one at a time, or paste a list. A number in
   front sets how many: `2 oat milk`.
3. Click **Add N to cart**. It goes one item at a time with a short pause, so a long list
   takes a minute. You can close the popup; it keeps going in the Safeway tab.
4. The popup shows what it added (with prices and a rough total), what was out of stock and
   what it couldn't find. Click **Done** when you've looked; a fill also drops off on its
   own after 12 hours. What it added stays unticked for those 12 hours so it doesn't go in
   twice. Check the cart on safeway.com and check out when you're ready.

The first time it fills "eggs" it takes the top search result and remembers it, so next time
"eggs" is the same product. If it picked the wrong one, click **Change** next to it and
choose another: that one is added and remembered. The first one stays in the cart, so remove
it on safeway.com. An out-of-stock item has **Pick another**; one it couldn't find has
**Search Safeway**.

If it says **"Sign in to Safeway, then try again."**, your Safeway sign-in has expired or
Safeway wanted a check that the extension can't do. Sign in again in the tab (or reload it)
and fill again. Anything already added stays in the cart and is added on top.

## Connect it to Themi (optional)

Then the popup shows Themi's grocery list, "fill the Safeway cart" in Themi's chat fills it
here, and both of your browsers remember the same products.

Connected, the helper doesn't take the top search result. For an item Themi has no product
for yet, it searches and sends Themi the first ten results. Themi picks the one your family
would buy, from what you've bought before, or picks none. Only Themi's picks go in the cart,
and an item it doesn't answer for within a minute counts as not found. The popup says why
each one was left out, with **Pick one** to choose from the results yourself. Themi's message names
each new pick ("New: I picked Silk Original Soymilk for soy milk."), so you can swap it.

While the cart page is open, the helper keeps a reading of the cart. When you click
**Checkout** it tells Themi what's in it, at most once every 10 minutes, without holding up
the click. Themi learns
from what you changed: a product you took out, one you put in its place, a quantity you
changed, or something you added yourself for an item on the list. It never touches
checkout itself.

**Learn from past purchases** in the popup opens Safeway's Buy it again page. As the page
loads your past purchases (scroll it, or change its dates to Past 13 Months), the helper
passes what it shows on to Themi. It reads only what the page loads and makes no calls of
its own. The popup counts what was read ("Read 32 products"). Themi takes each product as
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

If the popup offers **Reload tab**, that Safeway tab was open before the extension was
installed or reloaded, so the helper can't use it until it's reloaded (the button does it).
If it says **Sign in on the Safeway tab**, the tab is on a sign-in or error page (or signed
out): the helper only fills a cart in a tab where you're signed in and shopping. While
Themi has a cart waiting for the helper, the popup's list starts unticked, since that cart
will add the same things on its own.

Each browser gets its own token, and either can be disconnected on Themi's Safeway page.
That page also shows the remembered products: change what to search for, or forget one.

## For developers

- `lib/` holds the logic (list parsing, the Safeway calls, the fill, talking to Themi, the
  worker's polling, the popup's rows and notices in `lib/popup.js`), shared by the content script, the service worker, the popup and the
  tests. `background.js` is the service worker: it polls Themi while a Safeway tab is open.
  `page.js` runs in the page's own world to read the store, sign-in token and API keys from
  safeway.com's globals.
- [NOTES.md](NOTES.md) records the requests and how they were found. Safeway changes its
  site; when something breaks, start there.
- The icons are drawn by `tools/draw_icons.py` from Themi's chameleon; edit that, not the
  PNGs.
- Tests: `node --test extension/safeway/tests/*.test.js`, also run by `make test-all`. They use
  the saved responses in `fixtures/` and make no network calls.

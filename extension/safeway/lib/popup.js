// The popup's logic (SW1), apart from the DOM so the tests can drive it: the rows it lists
// (Themi's grocery list plus anything typed in), which are ticked, whether the last fill is
// still worth showing, and the one notice at the top.
(function (root) {
  const List = typeof module !== "undefined" && module.exports ? require("./list.js") : root.ThemiList;
  const FRESH_FOR_MS = 12 * 60 * 60 * 1000; // a fill older than this is yesterday's shop
  const MAX_EXTRAS = 30;
  const STALLED_AFTER_MS = 3 * 60 * 1000; // no progress this long: the tab closed mid-fill

  // The last fill, while it's worth showing: running, or done in the last 12 hours and not
  // dismissed with Done. Older ones were the cart from ages ago.
  function freshRun(run, now) {
    if (run && run.state === "running") return running(run, now) ? run : null;
    const recent = recentFill(run, now);
    return recent && !recent.dismissed ? recent : null;
  }

  // A fill still going: it updates `at` with each item, so one that stopped moving (its tab
  // was closed or reloaded partway) doesn't hold the button forever.
  function running(run, now) {
    return Boolean(run && run.state === "running" && typeof run.at === "number" && now - run.at < STALLED_AFTER_MS);
  }

  // The last finished fill if it was in the last 12 hours, dismissed or not: what it added
  // is still in the cart, so it isn't ticked to go in twice.
  function recentFill(run, now) {
    if (!run || run.state !== "done" || typeof run.at !== "number") return null;
    return now - run.at < FRESH_FOR_MS ? run : null;
  }

  function ago(at, now) {
    const minutes = Math.floor((now - at) / 60000);
    if (minutes < 1) return "just now";
    if (minutes < 60) return minutes === 1 ? "a minute ago" : `${minutes} minutes ago`;
    const hours = Math.floor(minutes / 60);
    return hours === 1 ? "an hour ago" : `${hours} hours ago`;
  }

  // Item keys the fresh fill put in the cart, so they aren't ticked to go in twice.
  function inCart(run) {
    const keys = new Set();
    if (run && run.state === "done" && run.result) {
      for (const e of run.result.added || []) keys.add(List.itemKey(e.item));
    }
    return keys;
  }

  // Lines typed or pasted into the add box -> extras to keep, merged into what's there.
  function addExtras(extras, text) {
    const out = (extras || []).map((e) => ({ ...e }));
    for (const item of List.parseList(text)) {
      const seen = out.find((e) => List.itemKey(e.name) === item.key);
      if (seen) seen.qty = Math.min(seen.qty + item.qty, List.MAX_QTY);
      else if (out.length < MAX_EXTRAS) out.push({ name: item.name, qty: item.qty });
    }
    return out;
  }

  // SG11: what someone settled in the panel for the cart they're making: which products a
  // vague item means, quantities, another product for an item, and the questions skipped.
  // Kept 12 hours, like a fill.
  const NO_PLAN = { answers: {}, qtys: {}, swaps: {}, skipped: [] };
  function freshPlan(plan, now) {
    return plan && typeof plan.at === "number" && now - plan.at < FRESH_FOR_MS ? { ...NO_PLAN, ...plan } : { ...NO_PLAN };
  }

  // The rows: Themi's items first (each like a job's item, plus `from`), then the extras not
  // already on Themi's list. A row is ticked unless someone unticked it, the last fill put it
  // in the cart, or Themi has a cart waiting for the helper (it'd go in twice). A vague item
  // (`ask`) has no tick until it's answered, then a row for each product picked.
  // -> [{ key, item, name, qty, search, product, products, from, extra, needs, inCart, defaultOn, checked }]
  function rows({ themiItems = [], extras = [], unchecked = [], run = null, waiting = false, plan = NO_PLAN }) {
    const off = new Set(unchecked);
    const added = inCart(run);
    const out = [];
    const keys = new Set();
    const push = (row) => {
      keys.add(row.item);
      const isInCart = added.has(row.item);
      const needs = Boolean(row.needs) && !isInCart;
      const defaultOn = !needs && !isInCart && !(waiting && !row.extra);
      const checked = needs || off.has(row.key) ? false : off.has("+" + row.key) ? true : defaultOn;
      out.push({ ...row, qty: plan.qtys[row.key] || row.qty, needs, inCart: isInCart, defaultOn, checked });
    };
    for (const item of themiItems) {
      const key = List.itemKey(item.name);
      if (!key || keys.has(key)) continue;
      const products = Array.isArray(item.products) ? item.products : [];
      const row = { key, item: key, name: item.name, qty: item.qty, search: item.search || item.name, product: item.product || null, products, from: item.from || "groceries", extra: false };
      const answer = item.ask ? plan.answers[key] : null;
      if (answer && answer.length) for (const p of answer) push({ ...row, key: `${key}#${p.name}`, product: p, qty: p.qty || 1, products: [], picked: true });
      else push({ ...row, product: plan.swaps[key] || row.product, needs: Boolean(item.ask) });
    }
    for (const e of extras) {
      const key = List.itemKey(e.name);
      if (!key || keys.has(key)) continue;
      push({ key, item: key, name: e.name, qty: e.qty, search: e.name, product: null, products: [], from: null, extra: true });
    }
    return out;
  }

  // SG11: what the panel asks, one at a time: a vague item before the fill; after or during
  // it, a new pick to check, something out of stock, and one Safeway hasn't got that nobody
  // has placed. `asked` is a question someone opened themselves (Answer, Change), so it goes
  // first, even if it was skipped. -> [{ id, type, key, item, qty, group, entry, options }]
  function questions({ list = [], run = null, plan = NO_PLAN, unplaced = [], waiting = false, going = false, asked = null }) {
    const out = [];
    const skipped = new Set(plan.skipped);
    const add = (q) => {
      const id = `${q.type}:${q.key}`;
      if (!out.some((o) => o.id === id)) out.push({ id, ...q });
    };
    if (!going) for (const r of list) if (r.needs) add({ type: "which", key: r.item, item: r.name, qty: 1, options: r.products });
    const res = (run && run.result) || {};
    const each = (group, type, extra = () => ({}), when = () => true) => {
      for (const e of res[group] || []) if (when(e)) add({ type, key: List.itemKey(e.item), item: e.item, qty: e.qty || 1, group, entry: e, ...extra(e) });
    };
    each("toCheck", "new", (e) => ({ options: [e.product, ...(e.others || [])] }));
    each("outOfStock", "swap");
    const nobody = new Set(unplaced.map((n) => List.itemKey(n)));
    each("notFound", "where", undefined, (e) => nobody.has(List.itemKey(e.item)));
    const open = out.filter((q) => !skipped.has(q.id) && !(q.type === "which" && waiting));
    if (!asked) return open;
    const found = out.find((q) => q.id === asked.id) || (asked.entry ? asked : null);
    return found ? [found, ...open.filter((q) => q.id !== found.id)] : open;
  }

  // A question's words. Product names are Safeway's; the rest is ours.
  function asks(q) {
    const many = q.qty > 1 ? ` You asked for ${q.qty}.` : "";
    return {
      which: { text: `Which ${q.item} should I add?`, sub: "You buy more than one. Pick any.", go: "Use these" },
      new: { text: `Is this the right ${q.item}?`, sub: "It's new, so Themi picked one from Safeway's results." + many, go: "Add this one" },
      swap: { text: `${cap(q.item)} is out of stock. Swap it?`, sub: "Only for this cart." + many, go: "Add this one" },
      where: { text: `Where's ${q.item} from?`, sub: whyNot(q.entry), go: "Save" },
      change: { text: `Change ${q.item} to?`, sub: "Themi remembers it for next time.", go: "Add this one" },
      pick: { text: `Which one is ${q.item}?`, sub: "Themi remembers it for next time.", go: "Add this one" },
    }[q.type];
  }
  const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

  // "Bought 3 times", under a product they know.
  function bought(times) {
    return !times ? "Picked, not bought yet" : times === 1 ? "Bought once" : `Bought ${times} times`;
  }

  // A tick toggled: `unchecked` keeps "key" for a row turned off and "+key" for a row turned
  // on against its default (in the cart already, or a cart waiting).
  function toggle(unchecked, row, on) {
    const out = (unchecked || []).filter((k) => k !== row.key && k !== "+" + row.key);
    if (on && !row.defaultOn) out.push("+" + row.key);
    if (!on && row.defaultOn) out.push(row.key);
    return out;
  }

  // What to send the tab: the ticked rows as a job's items (the tab checks them again).
  function toFill(list) {
    return list
      .filter((r) => r.checked)
      .map((r) => {
        const base = { name: r.name, qty: r.qty, search: r.search, product: null };
        if (!r.product) return base;
        // Known only by name (from an order's email): searched for, and only that one added.
        if (!r.product.id) return { ...base, search: r.product.name.replace(/ - [^-]*$/, "").slice(0, 80), wanted: r.product.name };
        return { ...base, product: { id: r.product.id, name: r.product.name, size: r.product.size || "" } };
      });
  }

  // The notice at the top, most pressing first. tab: "ready" | "none" | "reload" | "sign-in".
  // -> { kind, text, action } or null; action is what its button does.
  function notice({ tab, themiStatus, themiError }) {
    if (themiStatus === "revoked") return { kind: "warn", text: "Themi disconnected this helper. Make a new token on Themi's Safeway page.", action: "options" };
    if (tab === "none") return { kind: "info", text: "Open Safeway and sign in to fill the cart.", action: "open" };
    if (tab === "reload") return { kind: "warn", text: "The Safeway tab was open before the helper was updated. Reload it so the helper can use it.", action: "reload" };
    if (tab === "sign-in") return { kind: "warn", text: "Sign in on the Safeway tab, then come back.", action: "show" };
    if (themiError) return { kind: "warn", text: "Couldn't reach Themi for the grocery list.", action: "retry" };
    return null;
  }

  function counts(result) {
    const r = result || {};
    const added = (r.added || []).length;
    const total = added + (r.notFound || []).length + (r.outOfStock || []).length + (r.failed || []).length + (r.toCheck || []).length + (r.notTried || []).length;
    const prices = (r.added || []).map((e) => (e.product && typeof e.product.price === "number" ? e.product.price * (e.qty || 1) : null));
    const priced = prices.filter((p) => p !== null);
    return { added, total, about: priced.length ? priced.reduce((a, b) => a + b, 0) : null, allPriced: priced.length === prices.length };
  }

  // SG10: why an item under Not found wasn't added.
  const WHY_NOT = { none: "None of Safeway's results looked right.", "no-answer": "Themi couldn't choose this time." };
  function whyNot(entry) {
    return WHY_NOT[entry && entry.why] || "Safeway had no results.";
  }

  const api = { freshPlan, questions, asks, bought, freshRun, running, recentFill, ago, addExtras, rows, toggle, toFill, notice, counts, whyNot, FRESH_FOR_MS };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.ThemiPopup = api;
})(typeof globalThis !== "undefined" ? globalThis : this);

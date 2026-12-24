// Filling the cart from a parsed list, one request at a time. The cart is only ever added to.
// SG6: paired with Themi, an item without a product is searched and the results go to Themi
// (`pick`), which answers with one product id per item or none; only picks are added, and
// no answer in 60 seconds means not found. Unpaired, remembered choices (item -> product)
// are used before searching, and the top result after.
(function (root) {
  const ThemiSafeway = typeof module !== "undefined" && module.exports ? require("./safeway.js") : root.ThemiSafeway;
  const CHOICES_KEY = "choices";
  const MAX_CANDIDATES = 10;
  const PICK_WAIT_MS = 60 * 1000;
  const WHY = ["no-answer"]; // why Themi picked nothing; anything else is "none"
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  // A search result as Themi takes it.
  function candidate(p) {
    return { id: String(p.id), name: String(p.name || "").slice(0, 200), size: String(p.size || "").slice(0, 40), price: typeof p.price === "number" ? p.price : null, inStock: p.inStock !== false, aisle: String(p.aisle || "").slice(0, 80) };
  }

  // Themi's picks for the searched items, by item name; null when it didn't answer in time
  // or couldn't (then nothing searched is added: not found).
  async function askThemi(pick, searched, timeout) {
    const asked = searched.map((s) => ({ name: s.item.name, results: s.products.map(candidate) }));
    try {
      const picks = await Promise.race([pick(asked), timeout().then(() => null)]);
      if (!Array.isArray(picks)) return null;
      const byName = new Map();
      for (const p of picks) if (p && typeof p.name === "string") byName.set(p.name, { id: typeof p.id === "string" ? p.id : null, why: WHY.includes(p.why) ? p.why : "none", known: p.known === true });
      return byName;
    } catch (e) {
      return null;
    }
  }

  // SG11: the result with this product's name: the same size first, then any size.
  const plainName = (name) => String(name).toLowerCase().replace(/\s+/g, " ").trim();
  const shortName = (name) => (name.includes(" - ") ? name.slice(0, name.lastIndexOf(" - ")) : name).trim();
  function named(products, wanted) {
    return products.find((p) => plainName(p.name) === plainName(wanted)) || products.find((p) => plainName(shortName(p.name)) === plainName(shortName(wanted))) || null;
  }

  const stems = (text) => String(text).toLowerCase().split(/[^a-z0-9]+/).filter(Boolean).map((w) => w.replace(/(?<=..)(?:es|s)$/, ""));

  // SG10: Themi may put a brand before the item ("Lucerne eggs"). When none of what that
  // finds has all the item's words, its plain name is searched too, and those come first.
  async function searchFor(client, item) {
    const query = item.search || item.name;
    const found = await client.search(query);
    const branded = query !== item.name && query.endsWith(" " + item.name);
    const wanted = stems(item.name);
    const has = (p) => wanted.every((w) => stems(p.name).includes(w));
    if (!branded || found.status === "error" || found.products.some(has)) return found;
    const plain = await client.search(item.name);
    if (plain.status === "error" || !plain.products.length) return found;
    const ids = new Set(plain.products.map((p) => p.id));
    return { status: "ok", products: [...plain.products, ...found.products.filter((p) => !ids.has(p.id))] };
  }

  // A remembered product per item key, kept in chrome.storage.local (or a fake in tests).
  function createMemory(storage) {
    async function all() {
      const got = await storage.get(CHOICES_KEY);
      return (got && got[CHOICES_KEY]) || {};
    }
    return {
      all,
      async get(key) {
        return (await all())[key] || null;
      },
      async set(key, product) {
        const choices = await all();
        choices[key] = { id: product.id, name: product.name, size: product.size, price: product.price };
        await storage.set({ [CHOICES_KEY]: choices });
      },
      async forget(key) {
        const choices = await all();
        delete choices[key];
        await storage.set({ [CHOICES_KEY]: choices });
      },
    };
  }

  // Adds qty of product on top of whatever is already in the cart. One at a time per cart
  // (SG11): an answer in the side panel can come while the fill is still adding.
  const adding = new WeakMap();
  function addOnTop(client, cart, product, qty) {
    const next = (adding.get(cart) || Promise.resolve()).catch(() => {}).then(() => addNow(client, cart, product, qty));
    adding.set(cart, next);
    return next;
  }

  async function addNow(client, cart, product, qty) {
    const have = cart.has(product.id) ? cart.get(product.id).qty : 0;
    const res = await client.setQuantity(product.id, have + qty);
    if (!res.ok) return { ok: false, detail: res.detail };
    for (const [id, line] of res.cart) cart.set(id, line);
    const line = cart.get(product.id);
    if (!line) return { ok: false, detail: "Safeway didn't add it." };
    if (!line.inStock) return { ok: false, outOfStock: true, product: { ...product, ...line.product, id: product.id } };
    return { ok: true, product: { ...product, name: line.product.name || product.name, price: line.product.price ?? product.price } };
  }

  // items: [{ key, name, qty }] from parseList. A job from Themi adds `search` (what to search
  // for) and `product` (the remembered one) to each.
  // SG11: `wanted` is a product's name someone picked in the panel, known only by name: only
  // that one is added. With `check`, a new pick isn't added but goes in toCheck with two other
  // results, and the panel asks. onStart hands over the result and cart as they fill, so an
  // answer can be added meanwhile.
  // -> { added, notFound, outOfStock, failed, toCheck, notTried, stopped } where stopped is a message
  // or null, and notTried is what a stopped fill never got to (SG10). A notFound Themi didn't
  // pick for has `why`: "none" (no result was right) or "no-answer".
  // pick: (items: [{ name, results }]) -> [{ name, id | null }], or leave it out (unpaired).
  async function fillCart({ items, client, memory, pick = null, pickTimeout = () => wait(PICK_WAIT_MS), check = false, onStart = () => {}, onProgress = () => {} }) {
    const result = { added: [], notFound: [], outOfStock: [], failed: [], toCheck: [], notTried: [], stopped: null };
    const searched = [];
    try {
      const cart = await client.readCart();
      onStart({ result, cart });
      const add = async (item, product, remembered) => {
        const added = await addOnTop(client, cart, product, item.qty);
        if (added.ok) {
          if (!remembered && !pick) await memory.set(item.key, added.product, item.name);
          result.added.push({ item: item.name, key: item.key, qty: item.qty, product: added.product, remembered });
        } else if (added.outOfStock) {
          result.outOfStock.push({ item: item.name, key: item.key, qty: item.qty, product: added.product || product });
        } else {
          result.failed.push({ item: item.name, qty: item.qty, detail: added.detail });
        }
      };
      for (const [i, item] of items.entries()) {
        onProgress({ done: i, total: items.length, item: item.name });
        // Paired, Themi's product (or its pick) decides; chrome.storage choices don't.
        let product = item.product || (pick ? null : await memory.get(item.key));
        const remembered = Boolean(product);
        if (!product) {
          const found = await searchFor(client, item);
          if (found.status === "error") {
            result.failed.push({ item: item.name, qty: item.qty, detail: found.detail });
            continue;
          }
          if (!found.products.length) {
            result.notFound.push({ item: item.name, qty: item.qty });
            continue;
          }
          if (item.wanted) {
            const exact = named(found.products, item.wanted);
            if (!exact) result.notFound.push({ item: item.name, qty: item.qty, why: "none" });
            else {
              if (pick) await memory.set(item.key, exact, item.name);
              await add(item, exact, true);
            }
            continue;
          }
          if (pick) {
            searched.push({ item, products: found.products.slice(0, MAX_CANDIDATES) });
            continue;
          }
          product = found.products[0];
          if (!product.inStock) {
            result.outOfStock.push({ item: item.name, key: item.key, qty: item.qty, product });
            continue;
          }
        }
        await add(item, product, remembered);
      }
      if (searched.length) {
        const picks = await askThemi(pick, searched, pickTimeout);
        for (const { item, products } of searched) {
          const { id, why, known } = (picks && picks.get(item.name)) || { id: null, why: "no-answer" };
          const product = id ? products.find((p) => p.id === id) : null;
          if (!product) result.notFound.push({ item: item.name, qty: item.qty, why: why || "none" });
          else if (!product.inStock) result.outOfStock.push({ item: item.name, key: item.key, qty: item.qty, product });
          else if (check && !known) {
            const others = products.filter((p) => p.id !== id && p.inStock).slice(0, 2);
            result.toCheck.push({ item: item.name, key: item.key, qty: item.qty, product, others });
          } else await add(item, product, false);
        }
      }
      onProgress({ done: items.length, total: items.length, item: null });
    } catch (e) {
      if (e instanceof ThemiSafeway.SignedOut) result.stopped = ThemiSafeway.SIGN_IN_MESSAGE;
      else result.stopped = String((e && e.message) || e);
      const got = new Set([...result.added, ...result.notFound, ...result.outOfStock, ...result.failed, ...result.toCheck].map((r) => r.item));
      result.notTried = items.filter((i) => !got.has(i.name)).map((i) => ({ item: i.name, qty: i.qty }));
    }
    return result;
  }

  // "change": the other search results for an item, so a person can pick a different one.
  async function alternatives({ item, client, exclude }) {
    const found = await client.search(item);
    return found.products.filter((p) => p.id !== exclude);
  }

  // A person picked a different product: remember it and add it. The old one stays in the
  // cart (the extension never removes anything); the popup says so.
  // SG11: `cart` is a fill's own, while one is going; a swap for something out of stock isn't
  // remembered (`remember` false), as it isn't what they usually want.
  async function choose({ key, name, qty, product, client, memory, cart = null, remember = true }) {
    try {
      const added = await addOnTop(client, cart || (await client.readCart()), product, qty);
      if (remember && (added.ok || added.outOfStock)) await memory.set(key, product, name);
      return added.ok ? { ok: true, product: added.product } : { ok: false, outOfStock: Boolean(added.outOfStock), detail: added.detail };
    } catch (e) {
      if (e instanceof ThemiSafeway.SignedOut) return { ok: false, detail: ThemiSafeway.SIGN_IN_MESSAGE };
      throw e;
    }
  }

  // SG11: an answer went in the cart: its entry moves to Added (or changes there).
  function settle(result, group, item, entry) {
    const from = Array.isArray(result[group]) ? result[group] : [];
    const at = from.findIndex((e) => e.item === item && (group !== "added" || !entry.was || (e.product && e.product.id === entry.was)));
    const { was, ...added } = entry;
    if (group === "added" && at >= 0) from[at] = added;
    else {
      if (at >= 0) from.splice(at, 1);
      result.added.push(added);
    }
    return result;
  }

  const api = { settle, fillCart, alternatives, choose, createMemory, CHOICES_KEY, MAX_CANDIDATES, PICK_WAIT_MS };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.ThemiFill = api;
})(typeof globalThis !== "undefined" ? globalThis : this);

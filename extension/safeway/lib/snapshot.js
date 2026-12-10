// SG8: the cart at checkout. On safeway.com's cart page, a click on a button whose text
// starts "Checkout" reads the cart (the same readCart the fill uses) and sends Themi a
// snapshot: each line's product id, name, size and quantity. At most once per 10 minutes,
// only while paired, and nothing is shown. The click itself is never held up or changed.
(function (root) {
  const CART_PATH = "/erums/cart";
  const EVERY_MS = 10 * 60 * 1000;
  const MAX_LINES = 400;
  const SENT_KEY = "cartSnapshotAt";

  function onCartPage(pathname) {
    return String(pathname || "").replace(/\/+$/, "") === CART_PATH;
  }

  // The clicked element's button, when it's Checkout ("Checkout", "Checkout $84.12").
  function checkoutButton(target) {
    const el = target && typeof target.closest === "function" ? target.closest("button, [role='button']") : null;
    if (!el) return null;
    const text = String(el.textContent || "").replace(/\s+/g, " ").trim();
    return /^checkout\b/i.test(text) ? el : null;
  }

  // readCart's Map (id -> { qty, product }) as Themi takes it.
  function snapshotLines(cart) {
    const lines = [];
    for (const [id, line] of cart) {
      const qty = Math.floor(Number(line && line.qty) || 0);
      if (!/^\d{1,20}$/.test(String(id)) || qty < 1) continue;
      const product = (line && line.product) || {};
      lines.push({
        id: String(id),
        name: String(product.name || "").slice(0, 200) || `Product ${id}`,
        size: String(product.size || "").slice(0, 40),
        qty: Math.min(qty, 99),
      });
      if (lines.length >= MAX_LINES) break;
    }
    return lines;
  }

  // -> onClick(target, pathname), answering what it did, for the tests and the logs.
  function createSnapshotHook({ storage, paired, readCart, send, now = () => Date.now() }) {
    return async function onClick(target, pathname) {
      if (!onCartPage(pathname) || !checkoutButton(target)) return "not-checkout";
      if (!(await paired())) return "unpaired";
      const got = await storage.get(SENT_KEY);
      if (got && got[SENT_KEY] && now() - got[SENT_KEY] < EVERY_MS) return "throttled";
      await storage.set({ [SENT_KEY]: now() });
      try {
        const lines = snapshotLines(await readCart());
        if (!lines.length) return "empty";
        const res = await send(lines);
        return res && res.ok === false ? "error" : "sent";
      } catch (e) {
        return "error";
      }
    };
  }

  const api = { createSnapshotHook, checkoutButton, onCartPage, snapshotLines, EVERY_MS, MAX_LINES, SENT_KEY };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.ThemiSnapshot = api;
})(typeof globalThis !== "undefined" ? globalThis : this);

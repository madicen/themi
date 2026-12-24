// SG8: the cart at checkout. On safeway.com's cart page, a click on a button whose text
// starts "Checkout" sends Themi a snapshot of the cart, read ahead of it (the same readCart
// the fill uses): each line's product id, name, size and quantity. At most once per 10 minutes,
// only while paired, and nothing is shown. The click itself is never held up or changed.
(function (root) {
  const CART_PATH = "/erums/cart";
  const EVERY_MS = 10 * 60 * 1000;
  const REREAD_MS = 1500;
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

  // -> onClick(target, pathname), answering what it did, for the tests and the logs, with
  // onClick.prime(pathname) to call when a page opens. SG10: Checkout leaves the page at
  // once, so a read begun at the click is lost. The cart is read when the page opens and a
  // moment after each other click on it, and Checkout sends that with nothing to wait for.
  function createSnapshotHook({ storage, paired, readCart, send, now = () => Date.now(), later = (fn) => setTimeout(fn, REREAD_MS) }) {
    let ready = null; // { lines, sentAt }
    let turn = 0;

    async function prime(pathname) {
      if (!onCartPage(pathname) || !(await paired())) return;
      const mine = ++turn;
      const got = await storage.get(SENT_KEY);
      const lines = snapshotLines(await readCart());
      if (mine === turn) ready = { lines, sentAt: (got && got[SENT_KEY]) || 0 };
    }

    function reread(pathname) {
      const mine = ++turn;
      later(() => (mine === turn ? prime(pathname).catch(() => {}) : undefined));
    }

    async function onClick(target, pathname) {
      if (!onCartPage(pathname)) return "not-checkout";
      if (!checkoutButton(target)) {
        reread(pathname);
        return "not-checkout";
      }
      if (ready) {
        // No await before send: the page may be gone after this turn.
        const { lines, sentAt } = ready;
        if (sentAt && now() - sentAt < EVERY_MS) return "throttled";
        if (!lines.length) return "empty";
        ready.sentAt = now();
        const sending = send(lines);
        storage.set({ [SENT_KEY]: ready.sentAt }).catch(() => {});
        try {
          const res = await sending;
          return res && res.ok === false ? "error" : "sent";
        } catch (e) {
          return "error";
        }
      }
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
    }
    onClick.prime = prime;
    return onClick;
  }

  const api = { createSnapshotHook, checkoutButton, onCartPage, snapshotLines, EVERY_MS, MAX_LINES, SENT_KEY };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.ThemiSnapshot = api;
})(typeof globalThis !== "undefined" ? globalThis : this);

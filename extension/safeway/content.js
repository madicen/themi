// The extension's side of a safeway.com tab. The popup asks it to fill the cart, and so
// does the service worker with a job from Themi (35d); it gets the page's values from
// page.js, runs the fill and keeps progress and results in chrome.storage.local so the
// popup (a side panel since SG11) can close and reopen.
(function () {
  const { createClient, readyToShop } = globalThis.ThemiSafeway;
  const { fillCart, settle, alternatives, choose, createMemory } = globalThis.ThemiFill;
  const { itemKey } = globalThis.ThemiList;
  const { createRemoteMemory } = globalThis.ThemiLink;
  const { jobItems } = globalThis.ThemiWorker;
  const { createSnapshotHook } = globalThis.ThemiSnapshot;

  const storage = chrome.storage.local;
  const ask = (msg) => chrome.runtime.sendMessage(msg);
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  let running = false;
  let answers = Promise.resolve();
  let live = null; // the fill going on: its result and cart (SG11)

  function cartId() {
    try {
      const saved = JSON.parse(localStorage.getItem("cartId") || "null");
      return saved && saved.abs ? String(saved.abs) : "";
    } catch (e) {
      return "";
    }
  }

  function pageContext() {
    return new Promise((resolve) => {
      const nonce = crypto.randomUUID();
      const done = (ctx) => {
        window.removeEventListener("message", onMessage);
        clearTimeout(timer);
        resolve(ctx);
      };
      const onMessage = (event) => {
        const msg = event.data;
        if (event.source === window && msg && msg.source === "themi-safeway-page" && msg.nonce === nonce) done(msg.ctx);
      };
      const timer = setTimeout(() => done(null), 3000);
      window.addEventListener("message", onMessage);
      window.postMessage({ source: "themi-safeway-ext", type: "context", nonce }, window.location.origin);
    });
  }

  async function client() {
    const ctx = await pageContext();
    if (!ctx || !ctx.storeId || !ctx.searchKey) throw new Error("The Safeway page hasn't finished loading. Try again in a moment.");
    return createClient({ ctx: { ...ctx, cartId: cartId() }, fetchFn: (url, init) => fetch(url, init), sleep });
  }

  async function paired() {
    const s = await storage.get(["themiUrl", "themiToken", "themiStatus"]);
    return Boolean(s.themiUrl && s.themiToken && s.themiStatus !== "revoked");
  }

  // Paired with Themi, remembered products are Themi's, so both browsers agree.
  async function memory() {
    return (await paired()) ? createRemoteMemory(ask, itemKey) : createMemory(storage);
  }

  // SG6: paired, Themi picks from the search results (a job's, or the popup's own fill).
  async function picker(jobId) {
    if (!(await paired())) return null;
    return async (items) => {
      const msg = jobId !== undefined ? { type: "themi-candidates", jobId, items } : { type: "themi-pick", items, check: true };
      const res = await ask(msg);
      if (!res || !res.ok) throw new Error((res && res.detail) || "Themi didn't answer.");
      return res.picks;
    };
  }

  async function run(items, jobId) {
    if (!items.length) return null;
    running = true;
    let result;
    try {
      await storage.set({ run: { state: "running", at: Date.now(), done: 0, total: items.length, item: items[0].name } });
      result = await fillCart({
        items,
        client: await client(),
        memory: await memory(),
        pick: await picker(jobId),
        check: jobId === undefined, // SG11: the panel asks about new picks; Telegram names them
        onStart: (going) => (live = going),
        onProgress: (p) => storage.set({ run: { state: "running", at: Date.now(), ...p, result: live && live.result } }),
      });
    } catch (e) {
      result = { added: [], notFound: [], outOfStock: [], failed: [], stopped: String(e.message || e) };
    } finally {
      running = false;
      live = null;
    }
    await storage.set({ run: { state: "done", at: Date.now(), result, fromThemi: Boolean(jobId) } });
    if (jobId !== undefined) ask({ type: "job-done", jobId, result }).catch(() => {});
    return result;
  }

  // SG11: an answer went in: the fill's result says so, in the one going on or the last.
  async function answered(msg, product) {
    const entry = { item: String(msg.item), key: String(msg.key), qty: Number(msg.qty) || 1, product, was: msg.was };
    if (live) return void settle(live.result, msg.group, entry.item, entry);
    const { run: last } = await storage.get("run");
    if (last && last.state === "done" && last.result) await storage.set({ run: { ...last, result: settle(last.result, msg.group, entry.item, entry) } });
  }

  async function chosen(msg) {
    const picked = await choose({
      key: String(msg.key), name: String(msg.item), qty: Number(msg.qty) || 1, product: msg.product,
      client: await client(), memory: await memory(), cart: live && live.cart, remember: msg.remember !== false,
    });
    if (picked.ok) await answered(msg, picked.product);
    return picked;
  }

  chrome.runtime.onMessage.addListener((msg, sender, reply) => {
    if (sender.id !== chrome.runtime.id || !msg) return false;
    if (msg.type === "ping") {
      // Ready only on a signed-in shopping page, not Safeway's sign-in or error pages.
      pageContext().then((ctx) => reply(readyToShop(ctx) ? { ok: true } : { ok: false, reason: "sign-in" }));
      return true;
    }
    if (msg.type === "fill") {
      // The popup's ticked rows (SW1), in a job's shape so they're checked the same way.
      const items = jobItems({ items: msg.items }, itemKey);
      if (running) reply({ ok: false, detail: "Already filling the cart." });
      else if (!items.length) reply({ ok: false, detail: "Tick at least one thing to add." });
      else {
        run(items);
        reply({ ok: true });
      }
      return false;
    }
    if (msg.type === "job") {
      const items = jobItems(msg.job, itemKey);
      if (running || !items.length) reply({ ok: false });
      else {
        run(items, msg.job.id);
        reply({ ok: true });
      }
      return false;
    }
    if (msg.type === "alternatives") {
      client()
        .then((c) => alternatives({ item: String(msg.item), client: c, exclude: String(msg.exclude || "") }))
        .then((products) => reply({ ok: true, products }), (e) => reply({ ok: false, detail: String(e.message || e) }));
      return true;
    }
    if (msg.type === "choose") {
      if (!msg.product || !/^\d+$/.test(String(msg.product.id))) {
        reply({ ok: false, detail: "That isn't a Safeway product." });
        return false;
      }
      answers = answers.then(() => chosen(msg)); // one at a time
      answers.then(reply, (e) => reply({ ok: false, detail: String(e.message || e) }));
      answers = answers.catch(() => {});
      return true;
    }
    return false;
  });

  // SG8: Checkout on the cart page sends Themi the cart as it's left (paired only). The
  // click goes on as it would; the snapshot is read alongside it (lib/snapshot.js).
  const onCartClick = createSnapshotHook({
    storage,
    paired,
    readCart: async () => (await client()).readCart(),
    send: (lines) => ask({ type: "themi-cart-snapshot", lines }),
  });
  onCartClick.prime(window.location.pathname).catch(() => {}); // read before anyone checks out
  document.addEventListener("click", (event) => {
    onCartClick(event.target, window.location.pathname).catch(() => {});
  }, true);

  // SG9: on Buy it again, history.js hands over the products the page loaded; they go to
  // Themi (paired only) in posts of at most 200, and the popup shows how many were read.
  window.addEventListener("message", (event) => {
    const msg = event.data;
    if (event.source !== window || !msg || msg.source !== "themi-safeway-history" || !Array.isArray(msg.products)) return;
    sendPurchases(msg.products, typeof msg.window === "string" ? msg.window : null).catch(() => {});
  });

  async function sendPurchases(products, window_) {
    if (!(await paired())) return;
    for (let i = 0; i < products.length; i += 200) {
      const res = await ask({ type: "themi-purchases", products: products.slice(i, i + 200), window: window_ });
      if (!res || !res.ok) return;
      const { purchasesRead } = await storage.get("purchasesRead");
      const count = (purchasesRead && purchasesRead.count) || 0;
      await storage.set({ purchasesRead: { count: count + (Number(res.read) || 0), at: Date.now() } });
    }
  }

  // A Safeway tab is open: the worker asks Themi for a job now, then every minute.
  ask({ type: "safeway-tab-ready" }).catch(() => {});
})();

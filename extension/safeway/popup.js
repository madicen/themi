// The side panel (SG11; a popup before, SW1): Themi's grocery list as a checklist (or a list
// typed here when the helper isn't connected), the questions a cart needs answered, one "Add
// N to cart" button, and the last fill while it's recent. The work happens in the
// safeway.com tab (content.js); progress and results arrive through chrome.storage.local.
// lib/popup.js holds the logic. Product names come from Safeway, so everything is set with
// textContent. Taking an item off is Themi's list; nothing here takes anything out of the cart.
(function () {
  const storage = chrome.storage.local;
  const P = globalThis.ThemiPopup;
  const SAFEWAY = "https://www.safeway.com/";
  const SEARCH = "https://www.safeway.com/shop/search-results.html?q=";
  const CART = "https://www.safeway.com/erums/cart";
  const BUY_IT_AGAIN = "https://www.safeway.com/shop/purchases/buy-it-again.html?view=item";
  const $ = (id) => document.getElementById(id);

  const state = {
    paired: false,
    themiStatus: null,
    themiItems: [],
    waiting: false,
    themiError: false,
    loading: false,
    extras: [],
    unchecked: [],
    run: null,
    tab: { state: "checking" },
    purchasesRead: null,
    stores: [],
    unplaced: [],
    plan: P.freshPlan(null, 0),
    asked: null, // a question someone opened: Answer, Change, Pick one
    picked: {}, // question id -> the options ticked, by number
    found: {}, // question id -> { products } or { detail }, for the ones that search
    open: null, // the list row that's open
    placing: false, // its "From another store" was tapped
    busy: false,
    toast: null,
  };
  const ELSEWHERE = "another store"; // as Themi keeps it
  const SAFEWAY_STORE = "Safeway";
  let toastTimer = null;
  let currentRows = [];

  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }

  const money = (n) => "$" + n.toFixed(2);

  function productLine(product) {
    if (!product) return "";
    const bits = [product.name];
    if (product.size && !product.name.includes(product.size)) bits.push(product.size);
    return bits.join(", ");
  }

  // ----- the Safeway tab ------------------------------------------------------------------

  async function checkTab() {
    const tabs = await chrome.tabs.query({ url: "https://www.safeway.com/*" });
    let found = { state: "none" };
    for (const tab of tabs.sort((a, b) => Number(b.active) - Number(a.active))) {
      let pong = null;
      try {
        pong = await chrome.tabs.sendMessage(tab.id, { type: "ping" });
      } catch (e) {
        pong = null; // no helper code in it: opened before the helper was loaded
      }
      const here = { id: tab.id, windowId: tab.windowId };
      if (pong && pong.ok) {
        found = { state: "ready", ...here };
        break;
      }
      if (pong) found = { state: "sign-in", ...here };
      else if (found.state === "none") found = { state: "reload", ...here };
    }
    state.tab = found;
    render();
  }

  async function showTab() {
    if (!state.tab.id) return chrome.tabs.create({ url: SAFEWAY });
    await chrome.tabs.update(state.tab.id, { active: true });
    await chrome.windows.update(state.tab.windowId, { focused: true });
  }

  async function act(action) {
    if (action === "open") await chrome.tabs.create({ url: SAFEWAY });
    else if (action === "show") await showTab();
    else if (action === "options") chrome.runtime.openOptionsPage();
    else if (action === "retry") loadThemi();
    else if (action === "reload" && state.tab.id) {
      await chrome.tabs.reload(state.tab.id);
      $("notice-text").textContent = "Reloading the Safeway tab…";
      for (const wait of [2500, 5000, 9000]) setTimeout(checkTab, wait);
    }
  }

  // ----- Themi's list ---------------------------------------------------------------------

  async function loadThemi() {
    if (!state.paired) return;
    state.loading = true;
    state.themiError = false;
    render();
    let res = null;
    try {
      res = await chrome.runtime.sendMessage({ type: "themi-list" });
    } catch (e) {
      res = null;
    }
    state.loading = false;
    if (res && res.ok) {
      takeList(res);
    } else {
      state.themiError = true;
      const s = await storage.get("themiStatus");
      state.themiStatus = s.themiStatus || state.themiStatus;
    }
    render();
  }

  function takeList(res) {
    state.themiItems = res.items || [];
    state.waiting = Boolean(res.waiting);
    state.stores = res.stores || [];
    state.unplaced = res.unplaced || [];
  }

  // SG11: a tap on an item in Themi's list. Answers whether Themi did it.
  async function change(name, what, store) {
    state.busy = true;
    render();
    let res = null;
    try {
      res = await chrome.runtime.sendMessage({ type: "themi-change", name, do: what, store });
    } catch (e) {
      res = null;
    }
    state.busy = false;
    const ok = Boolean(res && res.ok);
    if (ok) takeList(res);
    else say("Couldn't reach Themi, so nothing changed.");
    render();
    return ok;
  }

  // ----- the message at the bottom, with Undo ------------------------------------------------

  function say(text, undo) {
    clearTimeout(toastTimer);
    state.toast = { text, undo: undo || null };
    toastTimer = setTimeout(() => {
      state.toast = null;
      renderToast();
    }, 8000);
    renderToast();
  }

  function renderToast() {
    $("toast").hidden = !state.toast;
    if (!state.toast) return;
    $("toast-text").textContent = state.toast.text;
    $("toast-undo").hidden = !state.toast.undo;
  }

  $("toast-undo").addEventListener("click", () => {
    const undo = state.toast && state.toast.undo;
    clearTimeout(toastTimer);
    state.toast = null;
    renderToast();
    if (undo) undo();
  });

  // ----- rendering --------------------------------------------------------------------------

  function renderHeader() {
    const link = $("link");
    link.textContent = "";
    const dot = el("span", null, "dot");
    let text;
    if (state.themiStatus === "revoked") {
      dot.classList.add("off");
      text = "Disconnected from Themi";
    } else if (state.paired) {
      dot.classList.add("on");
      text = "Connected to Themi";
    } else {
      text = "Not connected to Themi";
    }
    link.append(dot, text);
  }

  function renderNotice() {
    const n = P.notice({ tab: state.tab.state, themiStatus: state.themiStatus, themiError: state.themiError });
    $("notice").hidden = !n;
    if (!n) return;
    $("notice").className = "notice " + n.kind;
    $("notice-text").textContent = n.text;
    const labels = { open: "Open Safeway", reload: "Reload tab", show: "Go to tab", retry: "Try again", options: "Settings" };
    $("notice-action").textContent = labels[n.action];
    $("notice-action").onclick = () => act(n.action);
  }

  function renderProgress(run) {
    const running = P.running(run, Date.now());
    $("progress").hidden = !running;
    if (!running) return;
    const done = run.done || 0;
    const total = run.total || 1;
    $("progress-text").textContent = run.item ? `Adding ${run.item}…` : "Finishing…";
    $("progress-count").textContent = `${Math.min(done + 1, total)} of ${total}`;
    $("progress-bar").style.width = `${Math.round((done / total) * 100)}%`;
  }

  function button(text, cls, onClick, focus) {
    const b = el("button", text, cls);
    b.type = "button";
    if (focus) b.dataset.focus = focus;
    b.disabled = state.busy;
    b.addEventListener("click", onClick);
    return b;
  }

  function svg(path) {
    const ns = "http://www.w3.org/2000/svg";
    const s = document.createElementNS(ns, "svg");
    s.setAttribute("viewBox", "0 0 14 14");
    s.setAttribute("aria-hidden", "true");
    const p = document.createElementNS(ns, "path");
    p.setAttribute("d", path);
    s.append(p);
    return s;
  }

  // ----- the question (SG11) -------------------------------------------------------------------

  function openQuestions() {
    const going = P.running(state.run, Date.now());
    return P.questions({
      list: currentRows, run: going ? state.run : P.freshRun(state.run, Date.now()), plan: state.plan,
      unplaced: state.unplaced, waiting: state.waiting, going, asked: state.asked,
    });
  }

  function askAbout(q) {
    state.asked = q;
    render();
    $("main").scrollTop = 0;
    const first = $("question").querySelector("button");
    if (first) first.focus();
  }

  // The questions that need a search: a swap, a change, picking one for something left out.
  async function lookUp(q) {
    state.found[q.id] = { loading: true };
    const not = q.entry && q.entry.product ? q.entry.product.id : "";
    const res = await sendToTab({ type: "alternatives", item: q.item, exclude: not });
    if (!res || !res.ok) state.found[q.id] = { detail: (res && res.detail) || "Couldn't search." };
    else state.found[q.id] = { products: res.products.filter((p) => p.inStock).slice(0, 4) };
    render();
  }

  function optionLine(product, bits) {
    const own = [];
    if (product.size && !product.name.includes(product.size)) own.push(product.size);
    if (typeof product.price === "number") own.push(money(product.price));
    return { label: product.name, sub: [...bits, ...own].join(" · ") };
  }

  function optionsOf(q) {
    if (q.type === "which") return q.options.map((p) => ({ value: p, ...optionLine(p, [P.bought(p.times), ...(p.qty > 1 ? [`usually ${p.qty}`] : [])]) }));
    if (q.type === "new") return q.options.map((p, i) => ({ value: p, ...optionLine(p, i ? [] : ["Themi's pick"]) }));
    if (q.type === "where") {
      const off = "Left off Safeway carts from now on";
      return [
        ...state.stores.map((s) => ({ value: s, label: s, sub: off })),
        { value: ELSEWHERE, label: "Somewhere else", sub: off },
        { value: SAFEWAY_STORE, label: "It's at Safeway", sub: "Pick it from Safeway's results" },
      ];
    }
    return ((state.found[q.id] || {}).products || []).map((p) => ({ value: p, ...optionLine(p, []) }));
  }

  function renderQuestion() {
    const all = openQuestions();
    const box = $("question");
    box.hidden = !all.length;
    box.textContent = "";
    if (!all.length) return;
    const q = all[0];
    const words = P.asks(q);
    const head = el("div", null, "ask-head");
    head.append(el("h2", words.text), el("span", all.length > 1 ? `${all.length} questions` : "1 question", "muted"));
    box.append(head, el("p", words.sub, "muted"));
    const searches = ["swap", "change", "pick"].includes(q.type);
    if (searches && !state.found[q.id]) lookUp(q);
    const found = state.found[q.id] || {};
    const options = optionsOf(q);
    const many = q.type === "which";
    const picked = state.picked[q.id] || (q.type === "where" || !options.length ? [] : [0]);
    if (searches && found.loading) box.append(el("p", "Looking on Safeway…", "muted"));
    else if (searches && !options.length) box.append(el("p", found.detail || "Nothing else that's in stock.", "muted"));
    options.forEach((o, i) => {
      const on = picked.includes(i);
      const b = button(null, "option" + (on ? " on" : ""), () => {
        state.picked[q.id] = many ? (on ? picked.filter((n) => n !== i) : [...picked, i].sort()) : [i];
        render();
      }, `option-${i}`);
      b.setAttribute("aria-pressed", String(on));
      const mark = el("span", null, "mark" + (many ? " square" : ""));
      if (on) mark.append(svg("M3 7.5 6 10.5 11 4"));
      const text = el("span", null, "option-text");
      text.append(el("span", o.label));
      if (o.sub) text.append(el("span", o.sub, "muted"));
      b.append(mark, text);
      box.append(b);
    });
    const foot = el("div", null, "ask-foot");
    const go = button(words.go, "primary", () => answer(q, picked.map((i) => options[i].value)), "go");
    go.disabled = state.busy || !picked.length;
    foot.append(go, button("Skip", "small-button", () => skip(q), "skip"));
    box.append(foot);
    const news = all.filter((x) => x.type === "new");
    if (q.type === "new" && news.length > 1) box.append(button(`Add all ${news.length} of Themi's picks`, "text-button", () => addAll(news), "all"));
    if (q.type !== "which" && q.type !== "where") box.append(button(`Search Safeway for ${q.item}`, "text-button", () => chrome.tabs.create({ url: SEARCH + encodeURIComponent(q.item) }), "search"));
  }

  function skip(q) {
    state.asked = null;
    savePlan({ skipped: [...new Set([...state.plan.skipped, q.id])] });
  }

  function savePlan(values) {
    return save({ plan: { ...state.plan, ...values, at: Date.now() } });
  }

  async function put(q, product) {
    return sendToTab({
      type: "choose", item: q.item, key: q.key, qty: q.qty || 1, product, group: q.group,
      was: q.group === "added" && q.entry.product ? q.entry.product.id : undefined, remember: q.type !== "swap",
    });
  }

  function putFailed(res) {
    return (res && res.detail) || (res && res.outOfStock ? "That one's out of stock too." : "Couldn't add it.");
  }

  async function answer(q, values) {
    if (q.type === "which") {
      state.asked = null;
      await savePlan({ answers: { ...state.plan.answers, [q.key]: values }, skipped: state.plan.skipped.filter((id) => id !== q.id) });
      return;
    }
    if (q.type === "where") {
      const [store] = values;
      if (!(await change(q.item, "store", store))) return;
      if (store === SAFEWAY_STORE) askAbout({ ...q, id: `pick:${q.key}`, type: "pick" });
      else {
        state.asked = null;
        say(`${q.item} stays off Safeway carts.`, () => change(q.item, "undo"));
        render();
      }
      return;
    }
    state.busy = true;
    render();
    const res = await put(q, values[0]);
    state.busy = false;
    if (res && res.ok) {
      state.asked = null;
      say(q.group === "added" ? "Added. The first one is still in the cart; remove it on safeway.com if you don't want it." : `Added ${values[0].name}.`);
    } else say(putFailed(res));
    render();
  }

  async function addAll(news) {
    state.busy = true;
    render();
    let failed = 0;
    for (const q of news) {
      const res = await put(q, q.options[0]);
      if (!res || !res.ok) failed += 1;
    }
    state.busy = false;
    state.asked = null;
    say(failed ? `Added ${news.length - failed} of ${news.length}. The rest are still here to answer.` : `Added all ${news.length}.`);
    render();
  }

  function resultRow(entry, tag, { product, price, action } = {}) {
    const row = el("li", null, "result");
    const what = el("div", null, "what");
    const name = el("span", null, "name");
    if (entry.qty > 1) name.append(el("span", `${entry.qty}×`, "qty"));
    name.append(entry.item);
    what.append(name);
    const line = [product, price].filter(Boolean).join(" · ");
    if (line) what.append(el("span", line, "product"));
    row.append(what, el("span", tag, "tag" + (tag === "Added" ? " in-cart" : " warn")));
    if (action) row.append(action);
    return row;
  }

  function renderResults(run) {
    const fresh = P.freshRun(run, Date.now());
    const done = Boolean(fresh && fresh.state === "done");
    const r = (fresh && fresh.result) || {};
    $("results").hidden = !done;
    $("outcome").hidden = !fresh || !fresh.result;
    if (done) {
      const c = P.counts(r);
      $("results-title").textContent = r.stopped && !c.total ? "The fill stopped" : `Added ${c.added} of ${c.total}`;
      const sub = [P.ago(fresh.at, Date.now())];
      if (fresh.fromThemi) sub.push("for Themi");
      if (c.about !== null) sub.push(`about ${money(c.about)}${c.allPriced ? "" : "+"}`);
      $("results-sub").textContent = sub.join(" · ");
      $("results-stopped").hidden = !r.stopped;
      $("results-stopped").textContent = r.stopped || "";
    }
    const list = el("ul", null, "rows");
    const ask = (type, group, e, label) => {
      const key = globalThis.ThemiList.itemKey(e.item);
      const q = { id: `${type}:${key}${type === "change" ? `:${e.product.id}` : ""}`, type, key, item: e.item, qty: e.qty || 1, group, entry: e };
      return button(label, "text-button", () => askAbout(q), `ask-${q.id}`);
    };
    // What needs someone first, then what went in.
    for (const e of r.toCheck || []) list.append(resultRow(e, "New", { product: productLine(e.product), action: button("Answer", "text-button", () => askAbout({ id: `new:${globalThis.ThemiList.itemKey(e.item)}` }), `ask-new:${e.item}`) }));
    for (const e of r.outOfStock || []) list.append(resultRow(e, "Out of stock", { product: productLine(e.product), action: ask("swap", "outOfStock", e, "Swap") }));
    for (const e of r.notFound || []) list.append(resultRow(e, "Not found", { product: P.whyNot(e), action: ask("pick", "notFound", e, "Pick one") }));
    for (const e of r.failed || []) list.append(resultRow(e, "Couldn't add", { product: e.detail }));
    for (const e of r.notTried || []) list.append(resultRow(e, "Not tried"));
    for (const e of r.added || []) {
      const price = e.product && typeof e.product.price === "number" ? money(e.product.price * (e.qty || 1)) : "";
      list.append(resultRow(e, "Added", { product: productLine(e.product), price, action: done && e.product ? ask("change", "added", e, "Change") : null }));
    }
    $("outcome").textContent = "";
    $("outcome").append(list);
  }

  function renderList(run) {
    currentRows = P.rows({
      themiItems: state.paired ? state.themiItems : [],
      extras: state.extras,
      unchecked: state.unchecked,
      run: P.recentFill(run, Date.now()),
      waiting: state.waiting,
      plan: state.plan,
    });
    // While a fill is on show it's the fill's page: Done brings the list back.
    $("list").hidden = Boolean(P.freshRun(run, Date.now()));
    const ticked = currentRows.filter((r) => r.checked).length;
    const title = $("list-title");
    title.textContent = state.paired ? "Grocery list " : "Shopping list ";
    if (currentRows.length) title.append(el("span", `${ticked} of ${currentRows.length}`, "count"));
    $("waiting").hidden = !(state.paired && state.waiting);

    const toggleAll = $("toggle-all");
    const can = currentRows.filter((r) => !r.needs);
    toggleAll.hidden = can.length < 2;
    const allOn = can.length && ticked === can.length;
    toggleAll.textContent = allOn ? "Untick all" : "Tick all";
    toggleAll.onclick = () => {
      let unchecked = state.unchecked;
      for (const row of can) unchecked = P.toggle(unchecked, row, !allOn);
      save({ unchecked });
    };

    const list = $("rows");
    list.textContent = "";
    currentRows.forEach((row, i) => list.append(listRow(row, i)));

    const empty = $("empty");
    empty.hidden = currentRows.length > 0;
    empty.textContent = state.loading
      ? "Getting the grocery list from Themi…"
      : state.paired && !state.themiError
        ? "Themi's grocery list is empty. Add anything else below."
        : "Add what you need below, one at a time or a pasted list.";
  }

  function listRow(row, i) {
    const li = el("li", null, "row" + (row.checked ? "" : " off"));
    const line = el("div", null, "row-line");
    const box = el("input");
    box.type = "checkbox";
    box.checked = row.checked;
    box.disabled = row.needs;
    box.dataset.focus = "tick-" + row.key;
    box.setAttribute("aria-label", `Add ${row.name}${row.picked ? `, ${row.product.name}` : ""}`);
    box.addEventListener("change", () => save({ unchecked: P.toggle(state.unchecked, row, box.checked) }));
    line.append(box);

    const theirs = !row.extra;
    const isOpen = theirs && state.open === row.key;
    const label = theirs
      ? button(null, "row-name", () => {
        state.open = isOpen ? null : row.key;
        state.placing = false;
        render();
      }, "open-" + row.key)
      : el("div", null, "row-name");
    if (theirs) label.setAttribute("aria-expanded", String(isOpen));
    const name = el("span", null, "name");
    name.append(row.name);
    if (row.inCart) name.append(el("span", "in cart", "tag in-cart"));
    else if (row.from && row.from !== "groceries") name.append(el("span", row.from, "tag"));
    label.append(name);
    const skipped = state.plan.skipped.includes(`which:${row.item}`);
    if (row.needs) label.append(el("span", skipped ? "Skipped, so it stays out of this cart" : "Needs an answer", "product"));
    else if (row.product) label.append(el("span", productLine(row.product), "product"));
    else if (theirs) label.append(el("span", row.search !== row.name ? `New: searches “${row.search}”` : "New: Themi will search and pick", "product"));
    line.append(label);

    if (row.needs) line.append(button("Answer", "small-button", () => askAbout({ id: `which:${row.item}` }), "answer-" + row.key));
    else line.append(stepper(row));
    const remove = button(null, "remove", () => removeRow(row), "remove-" + row.key);
    remove.title = "Remove from the list";
    remove.setAttribute("aria-label", `Remove ${row.name} from the list`);
    remove.append(svg("M3 3l8 8M11 3l-8 8"));
    line.append(remove);
    li.append(line);
    if (isOpen) li.append(rowMore(row));
    return li;
  }

  function stepper(row) {
    const step = el("div", null, "step");
    const set = (qty) => savePlan({ qtys: { ...state.plan.qtys, [row.key]: qty } });
    const less = button("−", null, () => set(row.qty - 1), "less-" + row.key);
    less.setAttribute("aria-label", `One fewer ${row.name}`);
    less.disabled = state.busy || row.qty <= 1;
    const more = button("+", null, () => set(row.qty + 1), "more-" + row.key);
    more.setAttribute("aria-label", `One more ${row.name}`);
    more.disabled = state.busy || row.qty >= 20;
    step.append(less, el("b", String(row.qty)), more);
    return step;
  }

  // An open row: the other products they buy, "Already have it", "From another store".
  function rowMore(row) {
    const more = el("div", null, "more");
    if (!row.needs) {
      for (const p of row.products) {
        const on = Boolean(row.product && row.product.name === p.name);
        const b = button(null, "option" + (on ? " on" : ""), () => savePlan({ swaps: { ...state.plan.swaps, [row.item]: p } }), `swap-${p.name}`);
        b.setAttribute("aria-pressed", String(on));
        const mark = el("span", null, "mark");
        if (on) mark.append(svg("M3 7.5 6 10.5 11 4"));
        const text = el("span", null, "option-text");
        text.append(el("span", p.name), el("span", P.bought(p.times), "muted"));
        b.append(mark, text);
        more.append(b);
      }
    }
    const chips = el("div", null, "chips");
    if (state.placing) {
      for (const s of [...state.stores, ELSEWHERE]) chips.append(button(s === ELSEWHERE ? "Somewhere else" : s, "small-button", async () => {
        if (!(await change(row.name, "store", s))) return;
        state.open = null;
        say(`${row.name} stays off Safeway carts.`, () => change(row.name, "undo"));
        render();
      }, `store-${s}`));
    } else {
      chips.append(
        button("Already have it", "small-button", () => takeOff(row, "have", `Took ${row.name} off the list. You have it.`), "have"),
        button("From another store", "small-button", () => {
          state.placing = true;
          render();
        }, "elsewhere"),
      );
    }
    more.append(chips);
    return more;
  }

  async function takeOff(row, what, text) {
    if (!(await change(row.name, what))) return;
    state.open = null;
    say(text, () => change(row.name, "undo"));
    render();
  }

  function removeRow(row) {
    if (row.extra) {
      const extras = state.extras;
      save({ extras: extras.filter((e) => e.name.toLowerCase() !== row.name.toLowerCase()) });
      say(`Removed ${row.name}.`, () => save({ extras }));
      return;
    }
    const picked = state.plan.answers[row.item] || [];
    if (row.picked && picked.length > 1) { // one of the products picked for it, not the item
      const answers = state.plan.answers;
      savePlan({ answers: { ...answers, [row.item]: picked.filter((p) => p.name !== row.product.name) } });
      say(`Left out ${row.product.name}.`, () => savePlan({ answers }));
      return;
    }
    takeOff(row, "remove", `Removed ${row.name} from ${row.from === "groceries" ? "the grocery list" : row.from}.`);
  }

  function renderFill(run) {
    const button = $("fill"); // the one at the bottom
    const running = P.running(run, Date.now());
    const ticked = currentRows.filter((r) => r.checked).length;
    if (!running && P.freshRun(run, Date.now())) {
      button.textContent = "Open the Safeway cart";
      button.disabled = false;
      button.title = "";
      $("foot").textContent = "Only adds to the cart. You check out on safeway.com.";
      return;
    }
    button.textContent = running ? "Filling the cart…" : ticked ? `Add ${ticked} to cart` : "Tick something to add";
    button.disabled = running || !ticked || state.tab.state !== "ready";
    button.title = state.tab.state === "ready" ? "" : "Open a signed-in Safeway tab first";
    const left = running ? 0 : currentRows.filter((r) => r.needs).length;
    $("foot").textContent = left
      ? `${left} ${left === 1 ? "item needs" : "items need"} an answer and will be left out`
      : "Only adds to the cart. You check out on safeway.com.";
  }

  // SG9: "Learn from past purchases", while connected to Themi.
  function renderLearn() {
    $("learn").hidden = !state.paired;
    const read = $("learn-read");
    const n = state.purchasesRead ? state.purchasesRead.count : null;
    read.hidden = n === null;
    read.textContent = n === 1 ? "Read 1 product" : `Read ${n} products`;
  }

  // Everything is drawn again on each change; what had the focus keeps it.
  function render() {
    const focus = document.activeElement && document.activeElement.dataset.focus;
    renderLearn();
    renderHeader();
    renderNotice();
    renderProgress(state.run);
    renderResults(state.run);
    renderList(state.run);
    renderQuestion();
    renderFill(state.run);
    if (focus) {
      const again = [...document.querySelectorAll("[data-focus]")].find((n) => n.dataset.focus === focus);
      if (again) again.focus({ preventScroll: true });
    }
  }

  async function save(values) {
    Object.assign(state, values);
    render();
    await storage.set(values);
  }

  // ----- actions ----------------------------------------------------------------------------

  async function sendToTab(msg) {
    if (state.tab.state !== "ready") await checkTab();
    if (state.tab.state !== "ready") return { ok: false, detail: "Open a signed-in Safeway tab, then try again." };
    try {
      return await chrome.tabs.sendMessage(state.tab.id, msg);
    } catch (e) {
      return { ok: false, detail: "Reload the Safeway tab, then try again." };
    }
  }

  $("fill").addEventListener("click", async () => {
    if (P.freshRun(state.run, Date.now())) return void chrome.tabs.create({ url: CART });
    const items = P.toFill(currentRows);
    if (!items.length) return;
    $("fill").disabled = true;
    $("fill").textContent = "Starting…";
    state.asked = null;
    state.picked = {};
    state.found = {};
    await savePlan({ skipped: [] });
    const res = await sendToTab({ type: "fill", items });
    if (!res || !res.ok) {
      render();
      $("notice").hidden = false;
      $("notice").className = "notice warn";
      $("notice-text").textContent = (res && res.detail) || "Something went wrong.";
      $("notice-action").textContent = "Go to tab";
      $("notice-action").onclick = () => act("show");
    }
  });

  function addFrom(text) {
    if (!text.trim()) return;
    save({ extras: P.addExtras(state.extras, text) });
  }

  $("add-form").addEventListener("submit", (event) => {
    event.preventDefault();
    addFrom($("add").value);
    $("add").value = "";
  });
  $("add").addEventListener("paste", (event) => {
    const text = event.clipboardData && event.clipboardData.getData("text");
    if (text && /\n/.test(text.trim())) {
      event.preventDefault();
      addFrom(text);
    }
  });

  $("dismiss").addEventListener("click", async () => {
    const run = state.run;
    if (!run) return;
    // What went in is done with: typed extras it added go, and the ticks reset.
    const added = new Set(((run.result && run.result.added) || []).map((e) => e.item.toLowerCase()));
    await save({
      run: { ...run, dismissed: true },
      extras: state.extras.filter((e) => !added.has(e.name.toLowerCase())),
      unchecked: [],
      plan: P.freshPlan(null, 0),
    });
    loadThemi();
  });

  $("options").addEventListener("click", () => chrome.runtime.openOptionsPage());
  $("learn-button").addEventListener("click", async () => {
    await save({ purchasesRead: { count: 0, at: Date.now() } });
    await chrome.tabs.create({ url: BUY_IT_AGAIN });
  });

  // ----- start ------------------------------------------------------------------------------

  storage.get(["extras", "unchecked", "run", "themiUrl", "themiToken", "themiStatus", "purchasesRead", "plan"]).then((s) => {
    state.purchasesRead = s.purchasesRead || null;
    state.extras = Array.isArray(s.extras) ? s.extras : [];
    state.unchecked = Array.isArray(s.unchecked) ? s.unchecked : [];
    state.run = s.run || null;
    state.plan = P.freshPlan(s.plan, Date.now());
    state.themiStatus = s.themiStatus || null;
    state.paired = Boolean(s.themiUrl && s.themiToken && s.themiStatus !== "revoked");
    storage.remove("draft"); // the old free-text box (before SW1)
    render();
    checkTab();
    loadThemi();
  });

  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== "local") return;
    if (changes.run) {
      const was = state.run && state.run.state;
      state.run = changes.run.newValue || null;
      render();
      if (was === "running" && state.run && state.run.state === "done") loadThemi();
    }
    if (changes.purchasesRead) {
      state.purchasesRead = changes.purchasesRead.newValue || null;
      render();
    }
    if (changes.themiStatus) {
      state.themiStatus = changes.themiStatus.newValue || null;
      render();
    }
  });

  // The panel stays open while tabs come and go, and the list changes in Telegram.
  let checking = null;
  const checkSoon = () => {
    clearTimeout(checking);
    checking = setTimeout(checkTab, 800);
  };
  chrome.runtime.onMessage.addListener((msg) => {
    if (msg && msg.type === "safeway-tab-ready") checkSoon();
    return false;
  });
  chrome.tabs.onRemoved.addListener(checkSoon);
  chrome.tabs.onActivated.addListener(checkSoon);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") loadThemi();
  });
})();

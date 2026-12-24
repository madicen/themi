// SW1: the popup lists Themi's grocery list, ticks what isn't in the cart yet, and only
// shows a recent fill (the old one stayed up for weeks).
const test = require("node:test");
const assert = require("node:assert/strict");
const { freshRun, recentFill, ago, addExtras, rows, toggle, toFill, notice, counts, FRESH_FOR_MS } = require("../lib/popup.js");
const { jobItems } = require("../lib/worker.js");
const { itemKey } = require("../lib/list.js");

const NOW = 1_800_000_000_000;
const EGGS = { id: "960304348", name: "Lucerne Eggs - 18 Count", size: "18 Count" };
const THEMI = [
  { name: "eggs", qty: 1, search: "eggs", product: EGGS, from: "groceries" },
  { name: "oat milk", qty: 2, search: "oatly oat milk", product: null, from: "groceries" },
  { name: "batteries", qty: 1, search: "batteries", product: null, from: "Things to Buy" },
];
const done = (added, at = NOW - 60_000) => ({ state: "done", at, result: { added: added.map((item) => ({ item, qty: 1, product: { id: "1", name: item, price: 2.5 } })), notFound: [], outOfStock: [], failed: [] } });

test("a fill is shown while it runs and for 12 hours after, not once dismissed", () => {
  assert.equal(freshRun({ state: "running", done: 1, total: 3, at: NOW - 5000 }, NOW).state, "running");
  assert.equal(freshRun({ state: "running", done: 1, total: 3, at: NOW - 10 * 60_000 }, NOW), null); // tab closed mid-fill
  assert.equal(freshRun({ state: "running", done: 1, total: 3 }, NOW), null); // from before SW1
  assert.ok(freshRun(done([]), NOW));
  assert.equal(freshRun(done([], NOW - FRESH_FOR_MS - 1), NOW), null); // the cart from ages ago
  assert.equal(freshRun({ ...done([]), dismissed: true }, NOW), null);
  assert.equal(freshRun({ state: "done", result: {} }, NOW), null); // from before SW1: no time
  assert.equal(freshRun(null, NOW), null);
  // dismissed, what it added still counts as in the cart for those 12 hours
  assert.ok(recentFill({ ...done(["eggs"]), dismissed: true }, NOW));
  assert.equal(recentFill(done(["eggs"], NOW - FRESH_FOR_MS - 1), NOW), null);
});

test("how long ago, in words", () => {
  assert.equal(ago(NOW - 10_000, NOW), "just now");
  assert.equal(ago(NOW - 60_000, NOW), "a minute ago");
  assert.equal(ago(NOW - 25 * 60_000, NOW), "25 minutes ago");
  assert.equal(ago(NOW - 61 * 60_000, NOW), "an hour ago");
  assert.equal(ago(NOW - 5 * 3600_000, NOW), "5 hours ago");
});

test("Themi's items come first and are ticked; typed extras follow, merged by name", () => {
  const extras = addExtras(addExtras([], "bread\n2 Eggs"), "2 bread");
  assert.deepEqual(extras, [{ name: "bread", qty: 3 }, { name: "Eggs", qty: 2 }]);
  const list = rows({ themiItems: THEMI, extras });
  assert.deepEqual(list.map((r) => [r.name, r.qty, r.checked, r.extra]), [
    ["eggs", 1, true, false],
    ["oat milk", 2, true, false],
    ["batteries", 1, true, false],
    ["bread", 3, true, true], // "Eggs" is on Themi's list already
  ]);
  assert.equal(list[2].from, "Things to Buy");
});

test("what the last fill added isn't ticked again, unless someone ticks it", () => {
  const run = done(["eggs"]);
  let list = rows({ themiItems: THEMI, run });
  assert.deepEqual(list.map((r) => [r.name, r.inCart, r.checked]), [["eggs", true, false], ["oat milk", false, true], ["batteries", false, true]]);
  const unchecked = toggle(toggle([], list[0], true), list[1], false);
  list = rows({ themiItems: THEMI, run, unchecked });
  assert.deepEqual(list.map((r) => r.checked), [true, false, true]);
  assert.deepEqual(toggle(unchecked, list[0], false), ["oat milk"]); // back to its default
});

test("with a cart waiting for the helper, Themi's items start unticked; extras don't", () => {
  const list = rows({ themiItems: THEMI, extras: [{ name: "bread", qty: 1 }], waiting: true });
  assert.deepEqual(list.map((r) => r.checked), [false, false, false, true]);
});

test("the ticked rows go to the tab as a job's items, which the tab accepts", () => {
  const list = rows({ themiItems: THEMI, extras: [{ name: "bread", qty: 1 }], unchecked: ["batteries"] });
  const items = toFill(list);
  assert.deepEqual(items.map((i) => i.name), ["eggs", "oat milk", "bread"]);
  const checked = jobItems({ items }, itemKey);
  assert.deepEqual(checked.map((i) => [i.name, i.qty, i.search, i.product && i.product.id]), [
    ["eggs", 1, "eggs", "960304348"], // remembered: no search
    ["oat milk", 2, "oatly oat milk", undefined],
    ["bread", 1, "bread", undefined],
  ].map(([n, q, s, p]) => [n, q, s, p === undefined ? null : p]));
});

test("one notice, the most pressing", () => {
  assert.equal(notice({ tab: "ready" }), null);
  assert.equal(notice({ tab: "none" }).action, "open");
  assert.equal(notice({ tab: "reload" }).action, "reload");
  assert.equal(notice({ tab: "sign-in" }).action, "show");
  assert.equal(notice({ tab: "ready", themiError: true }).action, "retry");
  assert.equal(notice({ tab: "none", themiStatus: "revoked" }).action, "options");
});

test("a fill's counts and its rough total", () => {
  assert.deepEqual(counts(done(["eggs", "milk"]).result), { added: 2, total: 2, about: 5, allPriced: true });
  assert.deepEqual(counts({ added: [{ item: "x", qty: 1, product: { price: null } }], notFound: [{ item: "y" }] }), { added: 1, total: 2, about: null, allPriced: false });
});

test("SG10: what wasn't added counts, and says why in words", () => {
  const { whyNot } = require("../lib/popup.js");
  const c = counts({ added: [], notFound: [{ item: "a", qty: 1 }], notTried: [{ item: "b", qty: 1 }] });
  assert.equal(c.total, 2);
  assert.equal(whyNot({ item: "semolina", why: "none" }), "None of Safeway's results looked right.");
  assert.equal(whyNot({ item: "semolina", why: "no-answer" }), "Themi couldn't choose this time.");
  assert.equal(whyNot({ item: "semolina" }), "Safeway had no results.");
});

// ----- SG11: the side panel asks -----------------------------------------------------------

const { questions, asks, freshPlan, bought } = require("../lib/popup.js");
const REESES = { id: "960000031", name: "Reeses Puffs Cereal - 29 Oz", size: "29 Oz", qty: 2, times: 1 };
const PEBBLES = { id: null, name: "Cocoa Pebbles Cereal - 11 Oz", size: "11 Oz", qty: 1, times: 1 };
const CEREAL = { name: "cereal", qty: 1, search: "cereal", product: REESES, from: "groceries", products: [REESES, PEBBLES], ask: true };
const plan = (values) => ({ ...freshPlan(null, NOW), ...values });

test("a vague item waits for an answer, then has a row for each product picked", () => {
  let list = rows({ themiItems: [CEREAL, THEMI[0]] });
  assert.deepEqual(list.map((r) => [r.name, r.needs, r.checked]), [["cereal", true, false], ["eggs", false, true]]);
  assert.deepEqual(toFill(list).map((i) => i.name), ["eggs"]); // left out until it's answered
  const [q] = questions({ list });
  assert.equal(q.id, "which:cereal");
  assert.equal(asks(q).text, "Which cereal should I add?");
  assert.deepEqual(q.options.map((o) => o.name), [REESES.name, PEBBLES.name]);

  const answered = plan({ answers: { cereal: [REESES, PEBBLES] }, qtys: { [`cereal#${PEBBLES.name}`]: 3 } });
  list = rows({ themiItems: [CEREAL], plan: answered });
  assert.deepEqual(list.map((r) => [r.product.name, r.qty, r.checked]), [[REESES.name, 2, true], [PEBBLES.name, 3, true]]);
  assert.deepEqual(questions({ list, plan: answered }), []);
  const items = jobItems({ items: toFill(list) }, itemKey);
  assert.equal(items[0].product.id, REESES.id);
  // known only by name, from an order's email
  assert.deepEqual([items[1].product, items[1].search, items[1].wanted], [null, "Cocoa Pebbles Cereal", PEBBLES.name]);
});

test("once it's in the cart, a vague item isn't asked about again", () => {
  const [row] = rows({ themiItems: [CEREAL], run: done(["cereal"]) });
  assert.deepEqual([row.needs, row.inCart, row.checked], [false, true, false]);
});

test("another product they buy can go in instead, and a quantity changes", () => {
  const list = rows({ themiItems: THEMI, plan: plan({ swaps: { eggs: PEBBLES }, qtys: { eggs: 4 } }) });
  assert.deepEqual([list[0].product.name, list[0].qty], [PEBBLES.name, 4]);
});

test("after a fill it asks about new picks, what's out of stock, and what nobody has placed", () => {
  const run = { state: "done", at: NOW, result: {
    added: [], failed: [],
    toCheck: [{ item: "nori", qty: 1, product: { id: "1", name: "Gimme" }, others: [{ id: "2", name: "Hime" }] }],
    outOfStock: [{ item: "extra firm tofu", qty: 6, product: { id: "3", name: "O Organics" } }],
    notFound: [{ item: "pound plus bar", qty: 1, why: "none" }, { item: "semolina", qty: 1 }],
  } };
  const all = questions({ run, unplaced: ["pound plus bar"] });
  assert.deepEqual(all.map((q) => q.id), ["new:nori", "swap:extra firm tofu", "where:pound plus bar"]);
  assert.deepEqual(all[0].options.map((o) => o.id), ["1", "2"]);
  assert.equal(asks(all[1]).text, "Extra firm tofu is out of stock. Swap it?");
  assert.match(asks(all[1]).sub, /You asked for 6/);
  assert.equal(counts(run.result).total, 4);

  const skipped = plan({ skipped: ["new:nori"] });
  assert.equal(questions({ run, plan: skipped }).length, 1);
  // Answer on its row brings a skipped one back, first
  assert.equal(questions({ run, plan: skipped, asked: { id: "new:nori" } })[0].id, "new:nori");
  const change = { id: "change:eggs", type: "change", key: "eggs", item: "eggs", qty: 1, group: "added", entry: {} };
  assert.equal(questions({ run, asked: change })[0].id, "change:eggs");
});

test("Themi's own cart is asked about in Telegram, not twice", () => {
  const list = rows({ themiItems: [CEREAL], waiting: true });
  assert.deepEqual(questions({ list, waiting: true }), []);
  assert.equal(questions({ list, waiting: true, asked: { id: "which:cereal" } }).length, 1);
});

test("answers are for this cart: gone after 12 hours", () => {
  assert.deepEqual(freshPlan({ at: NOW - 1000, qtys: { eggs: 2 } }, NOW).qtys, { eggs: 2 });
  assert.deepEqual(freshPlan({ at: NOW - FRESH_FOR_MS - 1, qtys: { eggs: 2 } }, NOW).qtys, {});
  assert.deepEqual([bought(0), bought(1), bought(3)], ["Picked, not bought yet", "Bought once", "Bought 3 times"]);
});

const test = require("node:test");
const assert = require("node:assert/strict");
const { createClient, SIGN_IN_MESSAGE, SEARCH_PATH } = require("../lib/safeway.js");
const { fillCart, alternatives, choose, createMemory, CHOICES_KEY } = require("../lib/fill.js");
const { parseList } = require("../lib/list.js");
const { fixture, fakeSafeway, fakeStorage, ctx, noSleep } = require("./fakes.js");

const EGGS = "960304348";
const OUT_OF_STOCK_EGGS = "960454622";

function setup({ site = {}, choices = {} } = {}) {
  const fake = fakeSafeway({ searches: { eggs: fixture("search-eggs.json") }, ...site });
  const storage = fakeStorage({ [CHOICES_KEY]: choices });
  const client = createClient({ ctx: ctx(), fetchFn: fake.fetchFn, sleep: noSleep });
  return { fake, storage, client, memory: createMemory(storage) };
}

test("searches each item, adds the top result and remembers it", async () => {
  const { fake, storage, client, memory } = setup();
  const result = await fillCart({ items: parseList("2 eggs"), client, memory });
  assert.equal(result.stopped, null);
  assert.equal(result.added.length, 1);
  assert.equal(result.added[0].product.id, EGGS);
  assert.equal(result.added[0].qty, 2);
  assert.equal(fake.lines.get(EGGS).qty, 2);
  assert.equal(storage.data[CHOICES_KEY].eggs.id, EGGS);
});

test("a remembered choice is added by ID without searching", async () => {
  const { fake, client, memory } = setup({ choices: { "oat milk": { id: "960451820", name: "Oatly Oatmilk - 64 Oz", size: "64 Oz", price: 5.99 } } });
  const result = await fillCart({ items: parseList("oat milk"), client, memory });
  assert.equal(result.added[0].product.id, "960451820");
  assert.equal(result.added[0].remembered, true);
  assert.equal(fake.requests.filter((r) => r.path === SEARCH_PATH).length, 0);
});

test("adds on top of what's already in the cart, never lowering it", async () => {
  const { fake, client, memory } = setup({ site: { cart: { [EGGS]: { qty: 3 } } } });
  await fillCart({ items: parseList("eggs"), client, memory });
  assert.equal(fake.lines.get(EGGS).qty, 4);
  const posted = fake.requests.filter((r) => r.method === "POST").map((r) => r.body.cartItemsList[0].qty);
  assert.deepEqual(posted, [4]);
});

test("items with no real match are listed as not found", async () => {
  const { fake, client, memory } = setup();
  const result = await fillCart({ items: parseList("qzxjvwk"), client, memory });
  assert.deepEqual(result.notFound, [{ item: "qzxjvwk", qty: 1 }]);
  assert.equal(fake.requests.filter((r) => r.method === "POST").length, 0);
});

test("an out-of-stock top result isn't added and is listed", async () => {
  const json = fixture("search-eggs.json");
  json.primaryProducts.response.docs = [json.primaryProducts.response.docs[3]];
  const { fake, client, memory, storage } = setup({ site: { searches: { eggs: json } } });
  const result = await fillCart({ items: parseList("eggs"), client, memory });
  assert.equal(result.outOfStock[0].product.id, OUT_OF_STOCK_EGGS);
  assert.equal(result.added.length, 0);
  assert.equal(fake.requests.filter((r) => r.method === "POST").length, 0);
  assert.equal(storage.data[CHOICES_KEY].eggs, undefined);
});

test("a remembered product the cart says is out of stock is listed as out of stock", async () => {
  const { client, memory } = setup({ site: { outOfStock: [EGGS] }, choices: { eggs: { id: EGGS, name: "Lucerne eggs", size: "18 Count", price: 5.99 } } });
  const result = await fillCart({ items: parseList("eggs"), client, memory });
  assert.equal(result.added.length, 0);
  assert.equal(result.outOfStock[0].product.id, EGGS);
});

test("stops on the first signed-out response and says to sign in", async () => {
  const { fake, client, memory } = setup({ site: { signedOut: true } });
  const result = await fillCart({ items: parseList("eggs\nbananas\nrice"), client, memory });
  assert.equal(result.stopped, SIGN_IN_MESSAGE);
  assert.equal(fake.requests.length, 1, "nothing after the 401");
});

test("stops on a bot check partway through and keeps what was added", async () => {
  const { fake, memory } = setup();
  const realFetch = fake.fetchFn;
  let calls = 0;
  const flaky = createClient({
    ctx: ctx(),
    fetchFn: async (url, init) => (++calls > 3 ? { status: 200, text: async () => "<html>Access Denied</html>" } : realFetch(url, init)),
    sleep: noSleep,
  });
  const result = await fillCart({ items: parseList("eggs\nbananas"), client: flaky, memory });
  assert.equal(result.added.length, 1);
  assert.equal(result.stopped, SIGN_IN_MESSAGE);
});

test("progress is reported per item", async () => {
  const { client, memory } = setup();
  const seen = [];
  await fillCart({ items: parseList("eggs\nqzxjvwk"), client, memory, onProgress: (p) => seen.push(p) });
  assert.deepEqual(seen, [
    { done: 0, total: 2, item: "eggs" },
    { done: 1, total: 2, item: "qzxjvwk" },
    { done: 2, total: 2, item: null },
  ]);
});

test("change: other results, then the chosen one is remembered and added", async () => {
  const { fake, client, memory, storage } = setup({ site: { cart: { [EGGS]: { qty: 1 } } }, choices: { eggs: { id: EGGS, name: "Lucerne", size: "", price: 5.99 } } });
  const others = await alternatives({ item: "eggs", client, exclude: EGGS });
  assert.ok(others.every((p) => p.id !== EGGS));
  const picked = others[0];
  const res = await choose({ key: "eggs", qty: 1, product: picked, client, memory });
  assert.equal(res.ok, true);
  assert.equal(storage.data[CHOICES_KEY].eggs.id, picked.id);
  assert.equal(fake.lines.get(picked.id).qty, 1);
  assert.equal(fake.lines.get(EGGS).qty, 1, "the old product is left alone");
});

test("the remembered choices can be forgotten", async () => {
  const { memory } = setup({ choices: { eggs: { id: EGGS } } });
  await memory.forget("eggs");
  assert.equal(await memory.get("eggs"), null);
});

// ----- SG6: Themi picks from the search results -------------------------------------------

function picker(answer) {
  const asked = [];
  const pick = async (items) => {
    asked.push(items);
    return typeof answer === "function" ? answer(items) : answer;
  };
  return { pick, asked };
}

test("paired, the search results go to Themi and only its pick is added", async () => {
  const { fake, client, memory, storage } = setup({ choices: { eggs: { id: EGGS } } });
  const second = fixture("search-eggs.json").primaryProducts.response.docs[1].pid;
  const { pick, asked } = picker((items) => [{ name: items[0].name, id: String(second) }]);
  const result = await fillCart({ items: parseList("2 eggs"), client, memory, pick });
  assert.equal(asked.length, 1, "one call for the job");
  assert.equal(asked[0][0].name, "eggs");
  assert.ok(asked[0][0].results.length <= 10);
  assert.deepEqual(Object.keys(asked[0][0].results[0]).sort(), ["aisle", "id", "inStock", "name", "price", "size"]);
  assert.equal(result.added[0].product.id, String(second));
  assert.equal(fake.lines.get(String(second)).qty, 2);
  assert.equal(fake.lines.get(EGGS), undefined, "the remembered choice didn't decide");
  assert.equal(storage.data[CHOICES_KEY].eggs.id, EGGS, "and nothing is remembered here");
});

test("Themi's none is not found, and nothing is added", async () => {
  const { fake, client, memory } = setup();
  const { pick } = picker([{ name: "eggs", id: null }]);
  const result = await fillCart({ items: parseList("eggs"), client, memory, pick });
  assert.deepEqual(result.notFound, [{ item: "eggs", qty: 1, why: "none" }]);
  assert.equal(fake.requests.filter((r) => r.method === "POST").length, 0);
});

test("no answer in time: the searched items are not found", async () => {
  const { fake, client, memory } = setup();
  const never = () => new Promise(() => {});
  const result = await fillCart({ items: parseList("eggs"), client, memory, pick: never, pickTimeout: async () => {} });
  assert.deepEqual(result.notFound, [{ item: "eggs", qty: 1, why: "no-answer" }]);
  assert.equal(fake.requests.filter((r) => r.method === "POST").length, 0);
});

test("a failed ask is not found too, and an item with Themi's product isn't asked about", async () => {
  const { fake, client, memory } = setup();
  const failing = async () => {
    throw new Error("Themi didn't answer.");
  };
  const items = [
    { key: "oat milk", name: "oat milk", qty: 1, search: "oat milk", product: { id: "960451820", name: "Oatly", size: "", price: null, inStock: true } },
    ...parseList("eggs"),
  ];
  const result = await fillCart({ items, client, memory, pick: failing });
  assert.deepEqual(result.added.map((a) => a.item), ["oat milk"]);
  assert.deepEqual(result.notFound, [{ item: "eggs", qty: 1, why: "no-answer" }]);
  assert.equal(fake.lines.get("960451820").qty, 1);
});

test("a pick that's out of stock is listed as out of stock", async () => {
  const { client, memory } = setup();
  const oos = fixture("search-eggs.json").primaryProducts.response.docs[3].pid;
  const { pick } = picker([{ name: "eggs", id: String(oos) }]);
  const result = await fillCart({ items: parseList("eggs"), client, memory, pick });
  assert.equal(result.outOfStock[0].product.id, String(oos));
  assert.equal(result.added.length, 0);
});

// ----- SG10: what the Dec 23 fill left out, and why --------------------------------------

test("an item Themi doesn't pick for says why", async () => {
  const { client, memory } = setup();
  const why = async (pick, pickTimeout) => (await fillCart({ items: parseList("eggs"), client, memory, pick, ...(pickTimeout ? { pickTimeout } : {}) })).notFound[0].why;
  assert.equal(await why(async () => [{ name: "eggs", id: null }]), "none");
  assert.equal(await why(async () => [{ name: "eggs", id: null, why: "no-answer" }]), "no-answer");
  assert.equal(await why(() => new Promise(() => {}), async () => {}), "no-answer");
});

test("a fill that stops partway lists what it never got to", async () => {
  const { client, memory } = setup({ site: { signedOut: true } });
  const result = await fillCart({ items: parseList("eggs\n2 bananas"), client, memory });
  assert.deepEqual(result.notTried, [{ item: "eggs", qty: 1 }, { item: "bananas", qty: 2 }]);
});

test("a brand search that misses the item searches its plain name too", async () => {
  const { fake, client, memory } = setup();
  const asked = [];
  const pick = async (items) => (asked.push(...items), []);
  const items = [{ key: "eggs", name: "eggs", qty: 1, search: "CLIF BAR eggs", product: null }];
  await fillCart({ items, client, memory, pick });
  const queries = fake.requests.filter((r) => r.path === SEARCH_PATH).map((r) => r.params.q);
  assert.deepEqual(queries, ["CLIF BAR eggs", "eggs"]);
  assert.ok(asked[0].results.some((r) => r.id === EGGS));
});

test("a brand search that finds the item isn't repeated", async () => {
  const { fake, client, memory } = setup({ site: { searches: { "Lucerne eggs": fixture("search-eggs.json") } } });
  const items = [{ key: "eggs", name: "eggs", qty: 1, search: "Lucerne eggs", product: null }];
  await fillCart({ items, client, memory, pick: async () => [] });
  assert.equal(fake.requests.filter((r) => r.path === SEARCH_PATH).length, 1);
});

// ----- SG11: the side panel ------------------------------------------------------------------

const { settle } = require("../lib/fill.js");
const others = () => fixture("search-eggs.json").primaryProducts.response.docs.map((d) => String(d.pid));

test("with check, a new pick waits for a yes; what they buy goes straight in", async () => {
  const { fake, client, memory } = setup();
  const second = others()[1];
  const { pick } = picker([{ name: "eggs", id: second }]);
  let result = await fillCart({ items: parseList("2 eggs"), client, memory, pick, check: true });
  assert.equal(result.added.length, 0);
  assert.equal(result.toCheck[0].product.id, second);
  assert.equal(result.toCheck[0].qty, 2);
  assert.equal(result.toCheck[0].others.length, 2);
  assert.ok(result.toCheck[0].others.every((p) => p.inStock && p.id !== second));
  assert.equal(fake.requests.filter((r) => r.method === "POST").length, 0);
  result = await fillCart({ items: parseList("eggs"), client, memory, pick: async () => [{ name: "eggs", id: second, known: true }], check: true });
  assert.equal(result.added[0].product.id, second);
});

test("a product picked by name is the only one added, and remembered", async () => {
  const { client, memory, storage } = setup();
  const doc = fixture("search-eggs.json").primaryProducts.response.docs[1];
  const item = { key: "eggs", name: "eggs", qty: 1, search: "eggs", product: null, wanted: doc.name };
  const never = async () => assert.fail("Themi isn't asked");
  const result = await fillCart({ items: [item], client, memory, pick: never });
  assert.equal(result.added[0].product.id, String(doc.pid));
  assert.equal(storage.data[CHOICES_KEY].eggs.id, String(doc.pid));
  const gone = await fillCart({ items: [{ ...item, wanted: "Some Other Eggs - 6 Count" }], client, memory, pick: never });
  assert.deepEqual([gone.added.length, gone.notFound[0].why], [0, "none"]);
});

test("an answer during the fill never lowers what the fill adds", async () => {
  const { fake, client, memory } = setup();
  let going = null;
  const items = [{ key: "eggs", name: "eggs", qty: 2, search: "eggs", product: { id: EGGS, name: "Eggs", inStock: true } }];
  let answer = null;
  const filled = fillCart({ items, client, memory, onStart: (g) => (going = g), onProgress: () => {
    answer = answer || choose({ key: "more eggs", qty: 3, product: { id: EGGS, name: "Eggs" }, client, memory, cart: going.cart, remember: false });
  } });
  await filled;
  assert.equal((await answer).ok, true);
  assert.equal(fake.lines.get(EGGS).qty, 5);
  assert.equal(await memory.get("more eggs"), null); // a swap isn't what they usually want
});

test("an answered question's entry moves to Added; a change takes the place of the first one", () => {
  const result = { added: [{ item: "cereal", product: { id: "1" } }, { item: "cereal", product: { id: "2" } }], outOfStock: [{ item: "tofu", qty: 6 }] };
  settle(result, "outOfStock", "tofu", { item: "tofu", qty: 6, product: { id: "9" }, was: undefined });
  assert.equal(result.outOfStock.length, 0);
  assert.equal(result.added[2].product.id, "9");
  settle(result, "added", "cereal", { item: "cereal", product: { id: "3" }, was: "2" });
  assert.deepEqual(result.added.map((e) => e.product.id), ["1", "3", "9"]);
});

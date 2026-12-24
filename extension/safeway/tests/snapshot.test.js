const test = require("node:test");
const assert = require("node:assert/strict");
const { createSnapshotHook, checkoutButton, snapshotLines, EVERY_MS } = require("../lib/snapshot.js");
const { fakeStorage } = require("./fakes.js");

// A clicked element: `closest` finds the button it's in (or nothing).
function clicked(buttonText) {
  const button = buttonText === null ? null : { textContent: buttonText };
  return { closest: () => button };
}

const CART = new Map([
  ["960304348", { qty: 2, product: { name: "Lucerne Farms Eggs Cage Free Large - 18 Count", size: "18 Count" } }],
  ["960451820", { qty: 1, product: { name: "Oatly Oatmilk - 64 Oz", size: "64 Oz" } }],
]);

function setup({ isPaired = true, cart = CART } = {}) {
  let clock = 1_000_000;
  const sent = [];
  const onClick = createSnapshotHook({
    storage: fakeStorage(),
    paired: async () => isPaired,
    readCart: async () => cart,
    send: async (lines) => (sent.push(lines), { ok: true, kept: true }),
    now: () => clock,
  });
  return { onClick, sent, later: (ms) => (clock += ms) };
}

test("Checkout on the cart page sends the cart's lines", async () => {
  const { onClick, sent } = setup();
  assert.equal(await onClick(clicked("  Checkout\n $84.12 "), "/erums/cart"), "sent");
  assert.deepEqual(sent, [[
    { id: "960304348", name: "Lucerne Farms Eggs Cage Free Large - 18 Count", size: "18 Count", qty: 2 },
    { id: "960451820", name: "Oatly Oatmilk - 64 Oz", size: "64 Oz", qty: 1 },
  ]]);
});

test("other buttons, other pages, and unpaired send nothing", async () => {
  const { onClick, sent } = setup();
  assert.equal(await onClick(clicked("Continue shopping"), "/erums/cart"), "not-checkout");
  assert.equal(await onClick(clicked(null), "/erums/cart"), "not-checkout");
  assert.equal(await onClick(clicked("Checkout"), "/shop/search-results.html"), "not-checkout");
  const unpaired = setup({ isPaired: false });
  assert.equal(await unpaired.onClick(clicked("Checkout"), "/erums/cart"), "unpaired");
  assert.equal(sent.length + unpaired.sent.length, 0);
});

test("at most one snapshot per 10 minutes", async () => {
  const { onClick, sent, later } = setup();
  assert.equal(await onClick(clicked("Checkout"), "/erums/cart/"), "sent");
  later(EVERY_MS - 1);
  assert.equal(await onClick(clicked("Checkout"), "/erums/cart"), "throttled");
  later(2);
  assert.equal(await onClick(clicked("Checkout"), "/erums/cart"), "sent");
  assert.equal(sent.length, 2);
});

test("an empty cart sends nothing, and lines are capped and cleaned", async () => {
  const empty = setup({ cart: new Map() });
  assert.equal(await empty.onClick(clicked("Checkout"), "/erums/cart"), "empty");
  const many = new Map(Array.from({ length: 450 }, (_, n) => [String(960000000 + n), { qty: 150, product: {} }]));
  many.set("not-a-pid", { qty: 1, product: { name: "x" } });
  const lines = snapshotLines(many);
  assert.equal(lines.length, 400);
  assert.deepEqual(lines[0], { id: "960000000", name: "Product 960000000", size: "", qty: 99 });
  assert.equal(checkoutButton({}), null);
});

// SG10: Dec 23's real checkout sent nothing: the read only began at the click, as the page left.
test("a cart read when the page opened goes in the click itself, before the page can leave", async () => {
  const { onClick, sent } = setup();
  await onClick.prime("/erums/cart");
  onClick(clicked("Checkout 3 items"), "/erums/cart"); // not awaited: the page is gone
  assert.equal(sent.length, 1);
  assert.equal(sent[0].length, 2);
});

test("a change on the cart page is read again, and that's what Checkout sends", async () => {
  let cart = CART;
  const waits = [];
  const sent = [];
  const onClick = createSnapshotHook({
    storage: fakeStorage(), paired: async () => true, readCart: async () => cart,
    send: async (lines) => (sent.push(lines), { ok: true }), later: (fn) => waits.push(fn),
  });
  await onClick.prime("/erums/cart");
  cart = new Map([...CART].slice(0, 1));
  assert.equal(await onClick(clicked("Remove"), "/erums/cart"), "not-checkout");
  await waits.pop()();
  onClick(clicked("Checkout"), "/erums/cart");
  assert.equal(sent[0].length, 1);
});

test("nothing is read ahead away from the cart page or unpaired", async () => {
  let reads = 0;
  const make = (isPaired) => createSnapshotHook({ storage: fakeStorage(), paired: async () => isPaired, readCart: async () => (reads++, CART), send: async () => ({ ok: true }) });
  await make(true).prime("/shop/deals.html");
  await make(false).prime("/erums/cart");
  assert.equal(reads, 0);
});

const test = require("node:test");
const assert = require("node:assert/strict");
const { isGrid, windowFrom, productsFrom, wrapFetch, wrapXhr } = require("../lib/history.js");

const GRID_URL = "https://www.safeway.com/abs/pub/xapi/purchases/purchasehistory/product-grid?storeId=1196&orderDate=PAST_3_MONTHS";
const GRID = {
  response: {
    productsInfo: [
      { pid: "960555000", name: "Silk Organic Unsweetened Soy Milk - 64 Fl. Oz.", departmentName: "Dairy, Eggs & Cheese", aisleName: "Milk|1_7_2", shelfName: "Soy Milk", price: 4.99 },
      { pid: "bad", name: "No id" },
      { pid: "960555001", name: "" },
    ],
    nextPageToken: "abc",
  },
};

// A fetch Response stand-in: the page reads its own body; the copy is the helper's.
function response(json) {
  let read = false;
  const res = {
    json: async () => {
      if (read) throw new Error("body already read");
      read = true;
      return json;
    },
    clone: () => response(json),
  };
  return res;
}

test("a product grid response's products, and nothing else", () => {
  assert.ok(isGrid(GRID_URL));
  assert.ok(!isGrid("https://www.safeway.com/abs/pub/xapi/pgmsearch/v1/search/products?q=eggs"));
  assert.deepEqual(productsFrom(GRID), [
    { id: "960555000", name: "Silk Organic Unsweetened Soy Milk - 64 Fl. Oz.", department: "Dairy, Eggs & Cheese", aisle: "Milk|1_7_2", shelf: "Soy Milk" },
  ]);
  assert.deepEqual(productsFrom({ other: [1, 2] }), []);
});

test("the date filter, when the request shows it", () => {
  assert.equal(windowFrom(GRID_URL), "3m");
  assert.equal(windowFrom("x?orderDate=Past%2013%20Months"), "13m");
  assert.equal(windowFrom("x", JSON.stringify({ filters: { orderDate: "LAST_ORDER" } })), "last_order");
  assert.equal(windowFrom("x?orderDate=past_2_months"), null); // not one of Safeway's
  assert.equal(windowFrom("x?page=2"), null);
});

test("the wrapped fetch hands the page its own response and reads only grid responses", async () => {
  const seen = [];
  const calls = [];
  const page = async (url) => (calls.push(url), response(url.includes("product-grid") ? GRID : { cart: true }));
  const wrapped = wrapFetch(page, (products, window_) => seen.push({ products, window_ }));
  const own = await wrapped(GRID_URL);
  assert.deepEqual(await own.json(), GRID, "the page can still read its body");
  const other = await wrapped("https://www.safeway.com/abs/pub/erums/cartservice/api/v2/cart/1");
  assert.deepEqual(await other.json(), { cart: true });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(calls.length, 2, "no calls of its own");
  assert.equal(seen.length, 1);
  assert.equal(seen[0].window_, "3m");
  assert.equal(seen[0].products[0].id, "960555000");
});

test("the wrapped XMLHttpRequest reads a grid response once it loads", () => {
  const seen = [];
  class FakeXhr {
    constructor() {
      this.listeners = {};
      this.responseType = "";
    }
    open(method, url) {
      this.url = url;
    }
    send() {
      this.responseText = JSON.stringify(this.url.includes("product-grid") ? GRID : {});
      for (const fn of this.listeners.load || []) fn();
    }
    addEventListener(name, fn) {
      (this.listeners[name] = this.listeners[name] || []).push(fn);
    }
  }
  wrapXhr(FakeXhr, (products, window_) => seen.push({ products, window_ }));
  const grid = new FakeXhr();
  grid.open("GET", GRID_URL);
  grid.send();
  const other = new FakeXhr();
  other.open("GET", "https://www.safeway.com/abs/pub/xapi/pgmsearch/v1/search/products?q=eggs");
  other.send();
  assert.equal(seen.length, 1);
  assert.equal(seen[0].products.length, 1);
  assert.equal(other.listeners.load, undefined, "nothing hooked on other requests");
});

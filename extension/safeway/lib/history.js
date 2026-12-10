// SG9: Safeway's "Buy it again" page, read as the page itself loads it. The page script
// (history.js) wraps the page's fetch and XMLHttpRequest, reading only: a response from the
// purchase history's product grid is copied out, and every request and response goes on
// exactly as it would. The helper never makes a call of its own here.
(function (root) {
  const GRID = "/purchasehistory/product-grid";
  const PAGE = "/shop/purchases/buy-it-again.html";
  const MONTHS = new Set([1, 3, 6, 9, 13]);

  function isGrid(url) {
    try {
      return new URL(String(url), "https://www.safeway.com").pathname.includes(GRID);
    } catch (e) {
      return false;
    }
  }

  // The date filter in use, from the request, when it can tell: "last_order", "1m" ... "13m".
  function windowFrom(url, body) {
    let text = String(url || "") + " " + (typeof body === "string" ? body : "");
    try {
      text = decodeURIComponent(text);
    } catch (e) {}
    if (/last[\s_-]*order/i.test(text)) return "last_order";
    const m = /(?:past|last)?[\s_-]*(\d{1,2})[\s_-]*months?\b/i.exec(text);
    return m && MONTHS.has(Number(m[1])) ? `${Number(m[1])}m` : null;
  }

  function findProducts(json, depth = 0) {
    if (!json || typeof json !== "object" || depth > 4) return null;
    if (Array.isArray(json.productsInfo)) return json.productsInfo;
    for (const value of Object.values(json)) {
      const found = findProducts(value, depth + 1);
      if (found) return found;
    }
    return null;
  }

  // A product-grid response's products, as Themi takes them.
  function productsFrom(json) {
    const out = [];
    for (const p of findProducts(json) || []) {
      const id = String((p && (p.pid || p.id)) || "");
      const name = String((p && p.name) || "").trim();
      if (!/^\d{1,20}$/.test(id) || !name) continue;
      out.push({
        id,
        name: name.slice(0, 200),
        department: String(p.departmentName || "").slice(0, 80),
        aisle: String(p.aisleName || "").slice(0, 80),
        shelf: String(p.shelfName || "").slice(0, 80),
      });
    }
    return out;
  }

  // fetch, wrapped: the page gets its own response; a grid response's copy is read.
  function wrapFetch(fetchFn, onGrid) {
    return async function (input, init) {
      const res = await fetchFn(input, init);
      const url = typeof input === "string" ? input : input && input.url;
      if (isGrid(url) && res && typeof res.clone === "function") {
        res
          .clone()
          .json()
          .then((json) => onGrid(productsFrom(json), windowFrom(url, init && init.body)))
          .catch(() => {});
      }
      return res;
    };
  }

  // XMLHttpRequest, wrapped the same way: open and send note the address and body, and a
  // grid response is read once it has loaded.
  function wrapXhr(Xhr, onGrid) {
    const open = Xhr.prototype.open;
    const send = Xhr.prototype.send;
    Xhr.prototype.open = function (method, url, ...rest) {
      this.__themiUrl = url;
      return open.call(this, method, url, ...rest);
    };
    Xhr.prototype.send = function (body) {
      const url = this.__themiUrl;
      if (isGrid(url)) {
        this.addEventListener("load", () => {
          try {
            const json = this.responseType === "json" ? this.response : JSON.parse(this.responseText);
            onGrid(productsFrom(json), windowFrom(url, body));
          } catch (e) {}
        });
      }
      return send.call(this, body);
    };
  }

  const api = { isGrid, windowFrom, productsFrom, wrapFetch, wrapXhr, GRID, PAGE };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.ThemiHistory = api;
})(typeof globalThis !== "undefined" ? globalThis : this);

// SG9: runs in safeway.com's own world from the start, so on the Buy it again page it sees
// the page's own product-grid responses (lib/history.js). It hands their products to
// content.js and does nothing else; on every other page it does nothing at all.
(function () {
  const { wrapFetch, wrapXhr, PAGE } = globalThis.ThemiHistory;
  if (window.location.pathname !== PAGE) return;
  const hand = (products, window_) => {
    if (products.length) window.postMessage({ source: "themi-safeway-history", products, window: window_ }, window.location.origin);
  };
  window.fetch = wrapFetch(window.fetch.bind(window), hand);
  wrapXhr(window.XMLHttpRequest, hand);
})();

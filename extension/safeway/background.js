// The service worker (35d): Chrome's side of lib/worker.js. Calls to Themi go from here,
// where the host permission granted on the options page applies (a content script would be
// held to safeway.com's CORS rules).
importScripts("lib/themi.js", "lib/worker.js");

const ALARM = "themi-poll";

const worker = ThemiWorker.createWorker({
  storage: chrome.storage.local,
  safewayTabs: () => chrome.tabs.query({ url: "https://www.safeway.com/*" }),
  sendToTab: (tabId, msg) => chrome.tabs.sendMessage(tabId, msg).catch(() => null),
  fetchFn: (url, init) => fetch(url, init),
  setPolling: async (on) => {
    const alarm = await chrome.alarms.get(ALARM);
    if (on && !alarm) await chrome.alarms.create(ALARM, { periodInMinutes: 1 });
    if (!on && alarm) await chrome.alarms.clear(ALARM);
  },
});

// SG11: the icon opens the side panel, which stays open while you use the Safeway page.
chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === ALARM) worker.poll();
});
// Start checking as soon as Chrome or the extension starts, not only when a Safeway page
// loads: a tab open before a reload has no content script to say so.
chrome.runtime.onStartup.addListener(() => worker.poll());
chrome.runtime.onInstalled.addListener(() => worker.poll());

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (sender.id !== chrome.runtime.id || !msg) return false;
  switch (msg.type) {
    case "safeway-tab-ready":
    case "themi-connected":
      worker.poll();
      return false;
    case "job-done":
      worker.jobDone(msg.jobId, msg.result || {});
      return false;
    case "themi-list":
      worker.list().then(reply);
      return true;
    case "themi-products":
      worker.products().then(reply);
      return true;
    case "themi-candidates": // SG6: Themi picks from a job's search results
      worker.candidates(msg.jobId, msg.items || []).then(reply);
      return true;
    case "themi-pick":
      worker.pick(msg.items || [], msg.check === true).then(reply);
      return true;
    case "themi-change": // SG11: a tap on an item in the side panel
      worker.change({ name: String(msg.name), do: String(msg.do), store: msg.store }).then(reply);
      return true;
    case "themi-cart-snapshot": // SG8: the cart as someone leaves it
      worker.snapshot(Array.isArray(msg.lines) ? msg.lines : []).then(reply);
      return true;
    case "themi-purchases": // SG9: Buy it again's products
      worker.purchases(Array.isArray(msg.products) ? msg.products : [], msg.window || null).then(reply);
      return true;
    case "themi-set-product":
      worker.setProduct(String(msg.name), msg.product).then(reply);
      return true;
    case "themi-test":
      worker.test().then(reply);
      return true;
    default:
      return false;
  }
});

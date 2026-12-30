// AP8b: notifications for the website's chat, on this phone or computer. Turning them on
// starts from a press (iPhones ask only then, and only in a Home Screen app). Afterwards the
// page tells Themi when this browser's push address has changed.
(function () {
  "use strict";
  var ID = "themi_push_phone";
  var box = document.querySelector("[data-push-key]");
  function kept() { try { return localStorage.getItem(ID) || ""; } catch (e) { return ""; } }
  function keep(id) { try { if (id) localStorage.setItem(ID, id); else localStorage.removeItem(ID); } catch (e) { /* storage off */ } }
  function csrf() {
    try { return JSON.parse(document.body.getAttribute("hx-headers"))["X-CSRF-Token"]; } catch (e) { return ""; }
  }
  var can = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

  function tell(subscription) {
    var keys = subscription.toJSON().keys;
    var form = { csrf: csrf(), url: subscription.endpoint, key: keys.p256dh, auth: keys.auth };
    if (kept()) form.phone = kept();
    return fetch("/chat/notifications/on", {
      method: "POST", credentials: "same-origin", body: new URLSearchParams(form)
    }).then(function (r) { return r.ok ? r.json() : Promise.reject(new Error(String(r.status))); });
  }

  if (!box) {  // any page of the chat: still on, and is the address the same?
    if (!can || !kept() || Notification.permission !== "granted") return;
    navigator.serviceWorker.ready.then(function (worker) {
      return worker.pushManager.getSubscription();
    }).then(function (subscription) {
      if (!subscription) return null;
      return tell(subscription).then(function (answer) {
        if (!answer.phone) { keep(""); return subscription.unsubscribe(); }
        return null;
      });
    }).catch(function () {});
    return;
  }

  var button = box.querySelector("button");
  var words = box.querySelector("[role=status]");
  function say(text) { words.textContent = text; }
  document.querySelectorAll("[data-phone]").forEach(function (row) {
    if (row.dataset.phone !== kept()) return;
    row.querySelector("[data-this-one]").hidden = false;
    button.hidden = true;
    say("They're on here.");
    row.querySelector("form").addEventListener("submit", function () { keep(""); });
  });
  if (!can) {
    button.hidden = true;
    var apple = /iPhone|iPad/.test(navigator.userAgent) || (navigator.maxTouchPoints > 1 && /Mac/.test(navigator.platform));
    var app = /\sThemiPhone\/[\d.]+$/.test(navigator.userAgent);  // AP9: a WebView has no push
    say(app ? "The Themi app can't show notifications. Open Themi in this phone's browser and turn them on there."
      : apple ? "On an iPhone or iPad, add Themi to your Home Screen first, then open it from there."
      : "This browser can't show notifications.");
    return;
  }
  function bytes(text) {
    var raw = atob(text.replace(/-/g, "+").replace(/_/g, "/"));
    return Uint8Array.from(raw, function (c) { return c.charCodeAt(0); });
  }
  button.addEventListener("click", function () {
    button.disabled = true;
    say("");
    // asked for at once, while it still counts as this press
    Notification.requestPermission().then(function (answer) {
      if (answer !== "granted") throw new Error("denied");
      return navigator.serviceWorker.ready;
    }).then(function (worker) {
      return worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(box.dataset.pushKey) });
    }).then(function (subscription) {
      keep("");
      return tell(subscription);
    }).then(function (answer) {
      keep(String(answer.phone));
      location.reload();
    }).catch(function (e) {
      button.disabled = false;
      say(e.message === "denied" ? "Your phone isn't allowing notifications from Themi. You can change that in its settings."
        : "That didn't work. Try again in a minute.");
    });
  });
})();

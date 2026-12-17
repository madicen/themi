// CK16: what the two session screens (cook.js, session.js) share: the sheets, and a redraw
// that changes only what's different, so an open sheet, the scroll, the focus, typed words
// and playing music stay as they are.
(function () {
  "use strict";
  var body = document.body;

  // ----- sheets: one open at a time. [data-sheet-open="music"] opens #sheet-music; ✕, a tap
  // outside or Escape closes it, and the focus goes back to what opened it.
  var current = "", opener = null, openerName = "";

  function sheet(name) { return document.getElementById("sheet-" + name); }
  function behind(on) {  // nothing behind a sheet takes a tap or the focus
    document.querySelectorAll("[data-shell]").forEach(function (el) { el.inert = on; });
    var scrim = document.querySelector(".scrim");
    if (scrim) scrim.hidden = !on;
    body.classList.toggle("sheet-open", on);
  }
  function mark() {
    document.querySelectorAll("[data-sheet-open]").forEach(function (b) {
      b.setAttribute("aria-haspopup", "dialog");
      b.setAttribute("aria-expanded", b.dataset.sheetOpen === current ? "true" : "false");
    });
  }
  function tell(what, name) {
    document.dispatchEvent(new CustomEvent(what, { detail: name }));
  }
  function open(name, from) {
    var box = sheet(name);
    if (!box) return false;
    if (current && current !== name) {
      var was = sheet(current);
      if (was) was.hidden = true;
    } else if (!current) {
      opener = from || document.activeElement;
      openerName = (from && from.dataset.sheetOpen) || name;
    }
    current = name;
    box.hidden = false;
    box.scrollTop = 0;
    behind(true);
    mark();
    var first = box.querySelector("[data-first]") || box;
    first.focus({ preventScroll: true });
    tell("sheetopen", name);
    return true;
  }
  function close() {
    if (!current) return;
    var box = sheet(current), name = current;
    current = "";
    if (box) box.hidden = true;
    behind(false);
    mark();
    var back = opener && opener.isConnected ? opener
      : document.querySelector('[data-shell] [data-sheet-open="' + openerName + '"]');
    if (back && back !== body && back.focus) back.focus({ preventScroll: true });
    opener = null;
    tell("sheetclose", name);
  }

  document.addEventListener("click", function (event) {
    var t = event.target;
    if (!t.closest) return;
    var from = t.closest("[data-sheet-open]");
    if (from) { open(from.dataset.sheetOpen, from); return; }
    if (t.closest(".sheet-close, .scrim")) close();
  });
  document.addEventListener("keydown", function (event) {
    if (!current) return;
    if (event.key === "Escape") { event.preventDefault(); close(); return; }
    if (event.key !== "Tab") return;
    var box = sheet(current);
    var stops = Array.prototype.filter.call(
      box.querySelectorAll("a[href], button, input:not([type=hidden]), select, textarea, summary"),
      function (el) { return !el.disabled && el.getClientRects().length && el.tabIndex >= 0; });
    if (!stops.length) return;
    var first = stops[0], last = stops[stops.length - 1], here = document.activeElement;
    if (event.shiftKey && (here === first || here === box)) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && here === last) { event.preventDefault(); first.focus(); }
  });

  // ----- the redraw. `data-key` names a child that keeps its place in a list that changes;
  // `data-live` is the page's own (music, the scene): never redrawn; `data-hold` keeps what
  // it had while its sheet is open (a note belongs to the step it was opened on).
  var OURS = { style: 1, open: 1, inert: 1, "data-folded": 1, "aria-expanded": 1, "aria-haspopup": 1 };

  function key(node) {
    return node.nodeType === 1 ? (node.dataset && node.dataset.key) || node.id || "" : "";
  }
  function alike(a, b) { return a.nodeType === b.nodeType && a.nodeName === b.nodeName; }

  function one(from, to) {
    if (from.nodeType !== 1) {
      if (from.nodeValue !== to.nodeValue) from.nodeValue = to.nodeValue;
      return;
    }
    if (from.dataset && from.dataset.live !== undefined) return;
    if (from.dataset && from.dataset.hold !== undefined && current && from.closest("#sheet-" + current)) return;
    var kept = from.dataset && from.dataset.keepHidden !== undefined;  // shown or not by the page
    Array.prototype.slice.call(from.attributes).forEach(function (a) {
      if (!to.hasAttribute(a.name) && !OURS[a.name] && !(kept && a.name === "hidden")) from.removeAttribute(a.name);
    });
    Array.prototype.forEach.call(to.attributes, function (a) {
      if (OURS[a.name] || (kept && a.name === "hidden")) return;
      if (from.getAttribute(a.name) !== a.value) from.setAttribute(a.name, a.value);
    });
    kids(from, to);
  }

  function kids(from, to) {
    var wanted = {}, have = {}, used = new Set();
    Array.prototype.forEach.call(to.childNodes, function (n) { if (key(n)) wanted[key(n)] = n; });
    Array.prototype.slice.call(from.childNodes).forEach(function (n) {
      var k = key(n);
      if (!k) return;
      if (wanted[k] && alike(n, wanted[k]) && !have[k]) have[k] = n; else from.removeChild(n);
    });
    var at = from.firstChild;
    Array.prototype.slice.call(to.childNodes).forEach(function (n) {
      var k = key(n), match = null;
      if (k) match = have[k] || null;
      else for (var c = at; c && !key(c); c = c.nextSibling) if (alike(c, n)) { match = c; break; }
      if (!match) { from.insertBefore(document.importNode(n, true), at); return; }
      used.add(match);
      while (at && at !== match && !key(at)) {  // passed over: gone from the new one
        var gone = at;
        at = at.nextSibling;
        from.removeChild(gone);
      }
      if (at === match) at = at.nextSibling; else from.insertBefore(match, at);
      one(match, n);
    });
    while (at) {
      var next = at.nextSibling;
      if (!used.has(at)) from.removeChild(at);
      at = next;
    }
  }

  // `html` has the regions by id; each is brought up to date where it stands
  function redraw(html) {
    var fresh = document.createElement("template");
    fresh.innerHTML = html;
    var focused = document.activeElement;
    Array.prototype.slice.call(fresh.content.children).forEach(function (to) {
      var from = to.id && document.getElementById(to.id);
      if (from) one(from, to);
    });
    mark();
    if (current && !sheet(current)) close();  // what it showed is over
    if (focused && focused !== document.activeElement && focused.isConnected && !focused.closest("[inert]")) {
      focused.focus({ preventScroll: true });
    }
  }

  // ----- CK11: [Full screen] where the browser offers it (Android Chrome, iPad Safari; not
  // iPhone Safari), hidden in an installed app that already runs full screen. In Telegram
  // (from 8.0) it asks Telegram instead, through CK10's bridge (miniapp.js).
  var tg = window.themiMiniApp || null;
  function inTelegram() { return !!(tg && tg.inTelegram); }
  function fsElement() { return document.fullscreenElement || document.webkitFullscreenElement || null; }
  function isFull() { return inTelegram() ? tg.isFullscreen() : !!fsElement(); }
  function canFull() {
    if (inTelegram()) return !!tg.canFullscreen;
    if (!(document.fullscreenEnabled || document.webkitFullscreenEnabled)) return false;
    return !(window.matchMedia && window.matchMedia("(display-mode: fullscreen)").matches && !fsElement());
  }
  function fullscreenButton() {
    var button = document.querySelector(".shell-fullscreen");
    if (!button) return;
    var on = isFull();
    button.hidden = !canFull();
    button.textContent = on ? "Exit full screen" : "Full screen";
    button.setAttribute("aria-pressed", on ? "true" : "false");
  }
  function toggleFull() {
    if (inTelegram()) { tg.toggleFullscreen(); return; }
    var done = null;
    if (fsElement()) {
      done = (document.exitFullscreen || document.webkitExitFullscreen).call(document);
    } else {
      var el = document.documentElement;
      var go = el.requestFullscreen || el.webkitRequestFullscreen;
      if (go) done = go.call(el, { navigationUI: "hide" });
    }
    if (done && done.then) done.then(function () {}, function () { fullscreenButton(); });
  }
  document.addEventListener("click", function (event) {
    if (event.target.closest && event.target.closest(".shell-fullscreen")) toggleFull();
  });
  ["fullscreenchange", "webkitfullscreenchange"].forEach(function (name) {
    document.addEventListener(name, fullscreenButton);
  });
  if (tg) tg.onChange(fullscreenButton);

  // a row of steps scrolls sideways on its own when it doesn't fit, with the current one
  // brought to the middle (never moving the page); someone's own scroll is left until the next
  // move
  function railInView() {
    var rail = document.querySelector(".shell-rail");
    var here = rail && rail.querySelector("li.current");
    if (!here || rail.scrollWidth <= rail.clientWidth) return;
    var still = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    rail.scrollTo({ left: here.offsetLeft - (rail.clientWidth - here.offsetWidth) / 2,
                    behavior: still || !railInView.seen ? "auto" : "smooth" });
    railInView.seen = true;
  }

  // what a tap says once ("Now for 6."), for a few seconds
  var saidTimer = null;
  function say(text) {
    var el = document.querySelector(".shell-toast");
    if (!el || !text) return;
    el.textContent = text;
    el.hidden = false;
    clearTimeout(saidTimer);
    saidTimer = setTimeout(function () { el.hidden = true; }, 4000);
  }

  mark();
  fullscreenButton();
  window.themiShell = { open: open, close: close, current: function () { return current; }, redraw: redraw,
                        railInView: railInView, say: say };
})();

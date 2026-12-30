// WM1, WM2 (Michael, 2026-12-29: "Popups and closing things right now jump between states"):
// how the wall moves. Every time and curve is here, and two ideas:
//
// - *Enter and leave.* What arrives moves in; what goes is taken off the page at once, as it
//   always was, and a copy of it that takes no touches (`.wall-leaving`) moves out over the
//   wall. So nothing else on the page ever waits for, or trips over, something on its way out.
// - *Settle.* Where things are is noted before a swap, by their own key, and each one glides
//   from there to where the swap put it. What didn't change place doesn't move.
//
// wall.js decides when; this knows no feature. Only moving, scaling and fading
// (`Element.animate`), so a frame can draw it cheaply. `still()` is when nothing moves: less
// motion asked for, a hidden or still loading page, or no `Element.animate`. Every function then does its end
// state at once, and `done` runs straight away.
(function (root) {
  "use strict";
  var doc = root.document;
  var TIMES = { open: 280, dim: 200, close: 200, settle: 260, gone: 200, turn: 220, alert: 400,
                lift: 200, fold: 160, strip: 260, undo: 260, undoOut: 200, night: 1200, wake: 600, morning: 1200 };
  var SETTLE = "cubic-bezier(.2,.8,.2,1)", AWAY = "cubic-bezier(.4,0,1,1)";
  var SMALL = "scale(.82)";

  var loaded = doc.readyState === "complete";  // what's there from the start doesn't move in
  root.addEventListener("load", function () { loaded = true; });
  function still() {
    return !loaded || !root.Element || !root.Element.prototype.animate || doc.hidden ||
      !!(root.matchMedia && root.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }
  function rem(n) { return n * parseFloat(root.getComputedStyle(doc.documentElement).fontSize) + "px"; }
  function all(within, what) { return Array.prototype.slice.call(within.querySelectorAll(what)); }
  function drawn(el) { return el.getClientRects().length > 0; }

  // ----- one move --------------------------------------------------------------------------

  var going = [];  // every move of ours that's running: {el, move}
  function play(el, frames, ms, done, more) {
    var options = { duration: ms, easing: SETTLE };
    Object.keys(more || {}).forEach(function (k) { options[k] = more[k]; });
    var move = el.animate(frames, options);
    going.push({ el: el, move: move });
    var over = false;
    function end() {
      if (over) return;
      over = true;
      going = going.filter(function (g) { return g.move !== move; });
      if (done) done();
    }
    if (move.finished) move.finished.then(end, end);
    else { move.onfinish = end; move.oncancel = end; }
    return move;
  }
  function stop(el) {  // a new move takes over: where things are now has been noted
    going.slice().forEach(function (g) { if (g.el === el) g.move.cancel(); });
  }
  // The page hidden mid-move: no frame may come to end it, so each one ends now.
  doc.addEventListener("visibilitychange", function () {
    if (doc.hidden) going.slice().forEach(function (g) { g.move.finish(); });
  });

  // An element's own transform (a card is centred by one), kept under a move's.
  var bases = new WeakMap();
  function base(el) {
    if (bases.has(el)) return bases.get(el).own;
    var own = root.getComputedStyle(el).transform;
    return own && own !== "none" ? own : "";
  }
  function moving(el, frames, ms) {  // `play`, over the element's own transform
    var mine = { own: base(el) };
    stop(el);
    bases.set(el, mine);
    play(el, frames.map(function (f) {
      var frame = {};
      Object.keys(f).forEach(function (k) { frame[k] = f[k]; });
      frame.transform = (f.transform + " " + mine.own).trim();
      return frame;
    }), ms, function () { if (bases.get(el) === mine) bases.delete(el); });
  }

  // ----- what's leaving --------------------------------------------------------------------

  // A copy that nothing finds, posts, polls or taps. One left inside a list or a column
  // (`bare`) also loses the data- attributes wall.js looks for there. An svg keeps its ids:
  // its gradients are found by them.
  function copyOf(el, bare) {
    var copy = el.cloneNode(true), lose = bare ? /^(id|name|for|hx-.*|data-.*)$/ : /^(id|name|for|hx-.*)$/;
    [copy].concat(all(copy, "*")).forEach(function (n) {
      if (n.closest("svg")) return;
      Array.prototype.slice.call(n.attributes).forEach(function (a) {
        if (lose.test(a.name)) n.removeAttribute(a.name);
      });
    });
    copy.inert = true;
    copy.setAttribute("aria-hidden", "true");
    return copy;
  }
  function layer() {  // over the wall and its alerts, under a card that's open
    var over = doc.createElement("div");
    over.className = "wall-leaving";
    doc.body.appendChild(over);
    return over;
  }

  // ----- cards and pages (#wall-view) ------------------------------------------------------

  var opened = null;   // {x, y}: where the open card came out of
  var closing = null;  // the layer a closing card is in
  var SCROLLERS = ".cal, .talk-log, .talk-waiting";

  function sheetOf(view) { return view.querySelector(".wall-sheet"); }
  function middle(el) {
    var r = el.getBoundingClientRect();
    return r.width || r.height ? { x: r.left + r.width / 2, y: r.top + r.height / 2 } : null;
  }
  // A card grows about the point it came from, wherever its own transform has put it.
  function about(sheet, from) {
    var r = sheet.getBoundingClientRect(), own = base(sheet), x = 0, y = 0;
    if (own && root.DOMMatrix) { var m = new root.DOMMatrix(own); x = m.m41; y = m.m42; }
    return (from.x - r.left + x) + "px " + (from.y - r.top + y) + "px";
  }
  // What's in the view now, for `viewLeft` or `viewSwapped` once it's gone.
  function viewNow(view) {
    var sheet = sheetOf(view);
    if (!sheet || still() || !drawn(sheet)) return null;
    var back = view.querySelector(".wall-backdrop"), looks = root.getComputedStyle(sheet);
    return {
      nodes: Array.prototype.slice.call(view.childNodes),
      label: sheet.getAttribute("aria-label"),
      page: sheet.classList.contains("wall-page"),
      inFlow: looks.position === "static",  // the phone's People tab: the tab itself
      sheet: { opacity: looks.opacity, transform: looks.transform, base: base(sheet),
               origin: sheet.style.transformOrigin },
      back: back && drawn(back) ? root.getComputedStyle(back).opacity : null,
      scrolls: [sheet].concat(all(sheet, SCROLLERS)).map(function (el) { return el.scrollTop; }),
    };
  }
  function viewCopy(was) {
    var over = layer();
    was.nodes.forEach(function (n) { if (n.nodeType === 1) over.appendChild(copyOf(n)); });
    var sheet = sheetOf(over);
    [sheet].concat(all(sheet, SCROLLERS)).forEach(function (el, i) { el.scrollTop = was.scrolls[i] || 0; });
    return over;
  }
  // The view was emptied: what was in it goes back to where it came from.
  function viewLeft(was) {
    if (!was || was.inFlow || still()) { opened = null; return; }
    var over = viewCopy(was), sheet = sheetOf(over), back = over.querySelector(".wall-backdrop");
    var small = { opacity: 0 };
    if (opened) {
      sheet.style.transformOrigin = was.sheet.origin || about(sheet, opened);
      small.transform = (SMALL + " " + was.sheet.base).trim();
    }
    opened = null;
    if (closing) closing.remove();
    closing = over;
    if (back) play(back, [{ opacity: was.back || 1 }, { opacity: 0 }], TIMES.close, null, { fill: "forwards" });
    play(sheet, [{ opacity: was.sheet.opacity, transform: was.sheet.transform }, small], TIMES.close,
      function () { over.remove(); if (closing === over) closing = null; }, { easing: AWAY, fill: "forwards" });
  }
  // Something was put in the view. `was`: what was there (`viewNow`); `from`: the middle of
  // what was tapped. True when it's a card or page that wasn't showing.
  function viewSwapped(view, was, from) {
    var sheet = sheetOf(view);
    if (!sheet) { viewLeft(was); return false; }
    if (was && was.label === sheet.getAttribute("aria-label") &&
        was.page === sheet.classList.contains("wall-page")) return false;
    if (still() || !drawn(sheet)) { opened = null; return true; }
    var back = view.querySelector(".wall-backdrop");
    if (back && !drawn(back)) back = null;
    var inFlow = root.getComputedStyle(sheet).position === "static";
    if (was) {  // one for another: they fade across, and a backdrop both have stays
      if (!was.inFlow) {
        var over = viewCopy(was), old = over.querySelector(".wall-backdrop");
        if (old && back) old.remove();
        play(over, [{ opacity: 1 }, { opacity: 0 }], TIMES.close, function () { over.remove(); }, { fill: "forwards" });
      }
      if (back && was.back === null) play(back, [{ opacity: 0 }, { opacity: 1 }], TIMES.dim);
      play(sheet, [{ opacity: 0 }, { opacity: 1 }], TIMES.close);
      return true;
    }
    var dimmed = 0;  // a card opened while one was closing: it takes over the backdrop too
    if (closing) {
      var last = closing.querySelector(".wall-backdrop");
      if (last && back) { dimmed = root.getComputedStyle(last).opacity; last.remove(); }
    }
    if (back) play(back, [{ opacity: dimmed }, { opacity: 1 }], TIMES.dim);
    opened = inFlow ? null : from || null;
    if (!opened) { play(sheet, [{ opacity: 0 }, { opacity: 1 }], TIMES.dim); return true; }
    sheet.style.transformOrigin = about(sheet, opened);
    moving(sheet, [{ opacity: 0, transform: SMALL }, { opacity: 1, transform: "scale(1)" }], TIMES.open);
    return true;
  }

  // The day in a card, turned to the next (1) or the one before (-1): the card stays put.
  var DAY = ".sheet-nav .sheet-head, .sheet-nav .cal-picker, .cal-dayplan, .cal-grid";
  function turned(view, step) {
    if (still()) return;
    all(view, DAY).filter(drawn).forEach(function (part) {
      play(part, [{ opacity: 0, transform: "translateX(" + rem(2.5 * step) + ")" },
                  { opacity: 1, transform: "none" }], TIMES.turn);
    });
  }

  // ----- settle ----------------------------------------------------------------------------

  // What glides, inside a column, a page or a list. A row is found by its own data-key; what
  // stands between the rows, by its words or its place's name. Never by its number in a list.
  var ROW = "[data-key]";
  var REST = ".wall-col h3, .wall-col-body > .wall-more, .wall-col-body > .wall-fold, " +
    ".wall-col-body > .wall-empty, .wall-col-body > .wall-up-for, .wall-col-body > .wall-rest, " +
    ".page-banner, .page-cols, .page-pair, .page-box, .page-fold, .page-sub-head, .page-home, " +
    ".wall-edit, .sheet-list > *, .sheet-foot, .sheet-back, .wall-sheet:not(.wall-page)";
  var SCROLLER = ".wall-col-body, .wall-sheet";

  function nameOf(el) {
    if (el.matches("h3, h4, .page-fold")) return (el.textContent || "").split("·")[0].trim();
    var head = el.querySelector("h3");
    if (el.matches(".page-box") && head) return head.textContent.trim();
    if (el.matches(".wall-more, .wall-fold, .wall-empty")) {  // its section's heading
      var before = el.previousElementSibling;
      while (before && before.localName !== "h3") before = before.previousElementSibling;
      return el.classList[0] + (before ? nameOf(before) : "");
    }
    return el.classList[0] || el.localName;
  }
  function things(target) {
    var seen = {}, found = [];
    function add(el, key, row) {
      var col = el.closest(".wall-col"), list = el.closest("[data-list]");
      key = (col ? col.id : list ? list.getAttribute("data-list") : "") + "|" + key;
      seen[key] = (seen[key] || 0) + 1;
      found.push({ el: el, key: key + "|" + seen[key], row: row });
    }
    all(target, ROW + ", " + REST).forEach(function (el) {
      if (el.matches(ROW)) add(el.closest("li") || el, "row " + el.getAttribute("data-key"),
        el.localName === "li" ? el.firstElementChild || el : el);
      else add(el, nameOf(el), null);
    });
    return found;
  }
  function boxOf(el) {
    var r = el.getBoundingClientRect();
    return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height };
  }
  function windowOf(el) {  // the part of the screen its scroller shows
    var s = el.closest(SCROLLER), b = s ? s.getBoundingClientRect() : null;
    return { left: b ? Math.max(b.left, 0) : 0, top: b ? Math.max(b.top, 0) : 0,
             right: b ? Math.min(b.right, root.innerWidth) : root.innerWidth,
             bottom: b ? Math.min(b.bottom, root.innerHeight) : root.innerHeight };
  }
  function inside(r, w) { return r.bottom > w.top && r.top < w.bottom && r.right > w.left && r.left < w.right; }

  // Where everything in `target` is now, mid-move or not.
  function places(target) {
    if (still() || !drawn(target)) return null;
    var was = { of: {}, order: [], bar: target.querySelector(BAR) };
    things(target).forEach(function (t) {
      if (!drawn(t.el) || t.el.hasAttribute("data-put-away")) return;
      var box = boxOf(t.el), show = windowOf(t.el), col = t.el.closest(".wall-col");
      was.of[t.key] = { el: t.el, box: box, seen: t.el.classList.contains("held") || inside(box, show),
                        show: show, col: col ? col.id : "", row: !!t.row,
                        done: !!t.row && t.row.classList.contains("done") };
      was.order.push(t.key);
    });
    return was;
  }
  // `target` was drawn again: each thing glides from where it was. New rows fade in, ones
  // that are gone fade out, and the ring of one just ticked fills.
  function settle(target, was) {
    if (!was || still() || !drawn(target)) return;
    var now = things(target).filter(function (t) { return drawn(t.el); });
    now.forEach(function (t) { stop(t.el); });
    now.forEach(function (t) { t.box = boxOf(t.el); });  // all measured before any moves
    var moved = new WeakMap(), here = {};
    now.forEach(function (t) {
      here[t.key] = true;
      var old = was.of[t.key], show = windowOf(t.el);
      var x = 0, y = 0;
      if (old) {
        x = old.box.left - t.box.left;
        y = old.box.top - t.box.top;
        if (!old.seen && !inside(t.box, show)) x = y = 0;  // out of sight, before and after
      }
      moved.set(t.el, { x: x, y: y });
      if (!old) {
        if (t.row && inside(t.box, show)) {
          moving(t.el, [{ opacity: 0, transform: "scale(.94)" }, { opacity: 1, transform: "scale(1)" }], TIMES.settle);
        }
        return;
      }
      // what's around it moves too, and carries it: only the difference is its own
      for (var up = t.el.parentElement; up && up !== target; up = up.parentElement) {
        if (moved.has(up)) { x -= moved.get(up).x; y -= moved.get(up).y; break; }
      }
      if (Math.abs(x) >= 0.5 || Math.abs(y) >= 0.5) {
        moving(t.el, [{ transform: "translate(" + x + "px," + y + "px)" }, { transform: "translate(0px,0px)" }], TIMES.settle);
      }
      var ring = t.row && !old.done && t.row.classList.contains("done") && t.row.querySelector(".ring");
      if (ring) play(ring, [{ transform: "scale(.6)" }, { transform: "scale(1.2)", offset: 0.6 }, { transform: "none" }], TIMES.settle);
    });
    was.order.forEach(function (key) {
      var old = was.of[key];
      if (old.row && !here[key] && old.seen && !old.el.classList.contains("held")) fadeAway(target, old);
    });
  }
  // A row that's gone, where it was, fading: laid over its list, taking up no room in it.
  function fadeAway(target, old) {
    var col = old.col && doc.getElementById(old.col);
    var host = (col && (col.querySelector(".wall-col-body") || col)) || (old.col ? null : sheetOf(target) || target);
    if (!host) return;
    var list = doc.createElement("ul"), copy = copyOf(old.el, true);
    list.className = "wall-gone";
    copy.style.width = old.box.width + "px";
    copy.style.height = old.box.height + "px";
    list.appendChild(copy);
    host.appendChild(list);
    var at = copy.getBoundingClientRect(), b = old.box, w = old.show;
    copy.style.left = b.left - at.left + "px";
    copy.style.top = b.top - at.top + "px";
    copy.style.clipPath = "inset(" + [w.top - b.top, b.right - w.right, b.bottom - w.bottom, w.left - b.left]
      .map(function (n) { return Math.max(0, n) + "px"; }).join(" ") + ")";
    play(copy, [{ opacity: 1 }, { opacity: 0 }], TIMES.gone, function () { list.remove(); }, { fill: "forwards" });
  }
  // Where a row will be once nothing moves, for a finger held over it.
  function restingTop(el) {
    var y = el.getBoundingClientRect().top, own = root.getComputedStyle(el).transform;
    return own && own !== "none" && root.DOMMatrix ? y - new root.DOMMatrix(own).m42 : y;
  }

  // ----- a chore let go --------------------------------------------------------------------

  // It glides from the finger into the gap, still `held` (a column cuts off what's outside it).
  function land(li, gap, done) {
    if (still() || !drawn(li) || !drawn(gap)) { done(); return; }
    var from = li.getBoundingClientRect(), to = gap.getBoundingClientRect();
    play(li, [{ transform: "none" }, { transform: "translate(" + (to.left - from.left) + "px," + (to.top - from.top) + "px)" }],
      TIMES.settle, done, { fill: "none" });
  }
  // Put on Delete, or on a person: it fades there, and stays away until its answer draws the
  // list again. `back()` puts it back, for an answer that never came.
  function putAway(li, back) {
    if (still() || !drawn(li)) { back(); return null; }
    li.setAttribute("data-put-away", "");
    var fade = play(li, [{ opacity: 0.92, transform: "none" }, { opacity: 0, transform: "scale(.9)" }],
      TIMES.gone, null, { easing: AWAY, fill: "forwards" });
    return function () { li.removeAttribute("data-put-away"); fade.cancel(); back(); };
  }

  // ----- the Undo bar ----------------------------------------------------------------------

  var BAR = ".wall-bar, .sheet-undo";
  function fromFoot(bar) { return bar.classList.contains("wall-bar") ? "translateY(" + rem(8.75) + ")" : "none"; }
  function barSwapped(target, was) {
    if (!was || still() || !drawn(target)) return;
    var now = target.querySelector(BAR), old = was.bar;
    if (now && !old && drawn(now)) {  // one for another keeps its place
      play(now, [{ opacity: 0, transform: fromFoot(now) }, { opacity: 1, transform: "none" }], TIMES.undo);
    } else if (old && !now && old.classList.contains("wall-bar")) {
      var copy = copyOf(old, true);  // tapped: it goes the way it came
      target.appendChild(copy);
      barAway(copy);
    }
  }
  function barAway(bar) {
    function gone() {
      var page = bar.closest("#wall-view"), was = page && places(page);
      bar.remove();
      if (was) settle(page, was);  // one on a page stood in it: the rest closes up
    }
    if (still() || !drawn(bar)) { gone(); return; }
    bar.inert = true;
    bar.removeAttribute("data-undo-for");
    play(bar, [{ opacity: 1, transform: "none" }, { opacity: 0, transform: fromFoot(bar) }], TIMES.undoOut,
      gone, { easing: AWAY, fill: "forwards" });
  }

  // ----- the alerts ------------------------------------------------------------------------

  // The wall's own parts, for what moves or dims all of it. Never a parent of something fixed
  // to the screen (a card, a held chore, the Undo bar): a transform would take it along.
  function parts() {
    var found = [], main = doc.querySelector(".wall-screen");
    function add(el) {
      var looks = root.getComputedStyle(el);
      if (looks.display === "contents") Array.prototype.forEach.call(el.children, add);
      else if (looks.position !== "fixed" && drawn(el) && !el.querySelector(".held")) found.push(el);
    }
    if (main) Array.prototype.forEach.call(main.children, function (el) {
      if (el.id === "wall-columns" || el.id === "wall-view") Array.prototype.forEach.call(el.children, add);
      else add(el);
    });
    return found;
  }
  // `change()` moves the wall (its alerts tucked or back): its parts slide to their new places.
  function slide(change) {
    if (still()) { change(); return; }
    var was = parts().map(function (el) { return { el: el, top: el.getBoundingClientRect().top }; });
    was.forEach(function (p) { stop(p.el); });
    change();
    was.map(function (p) { return { el: p.el, y: p.top - p.el.getBoundingClientRect().top }; })
      .forEach(function (p) {
        if (Math.abs(p.y) < 0.5) return;
        moving(p.el, [{ transform: "translateY(" + p.y + "px)" }, { transform: "translateY(0px)" }], TIMES.strip);
      });
  }
  // `change()` dims the wall under an alert, or brings it back: it fades there.
  function dim(change, ms) {
    if (still()) { change(); return; }
    var main = doc.querySelector(".wall-screen");
    var under = (main ? Array.prototype.slice.call(main.children) : []).concat(all(doc, ".wall-night")).filter(drawn);
    var was = under.map(function (el) { return root.getComputedStyle(el).opacity; });
    under.forEach(stop);
    change();
    under.forEach(function (el, i) {
      var now = root.getComputedStyle(el).opacity;
      if (now !== was[i]) play(el, [{ opacity: was[i] }, { opacity: now }], ms);
    });
  }
  var arriving = [];  // the alerts that have just come in, by a move of their own
  function alertsNow(target) {
    if (still()) return null;
    return all(target, ".wall-alert").filter(drawn).map(function (el) {
      return { el: el, key: el.getAttribute("data-alert"), box: boxOf(el) };
    });
  }
  // The alerts were drawn again. Only one that wasn't there comes in, and one that's over lifts
  // away (`left` once it has). True while one is leaving.
  function alertsSwapped(target, was, left) {
    if (!was || still()) return false;
    var before = {}, now = all(target, ".wall-alert").filter(drawn), here = {};
    was.forEach(function (a) { before[a.key] = a; });
    now.forEach(function (el) { here[el.getAttribute("data-alert")] = true; });
    var gone = was.filter(function (a) { return !here[a.key]; });
    var fresh = now.filter(function (el) { return !before[el.getAttribute("data-alert")]; });
    var boxes = now.map(boxOf);
    if (gone.length || fresh.length) now.forEach(function (el, i) {  // the other makes room
      var old = before[el.getAttribute("data-alert")];
      if (!old) return;
      var x = old.box.left - boxes[i].left, y = old.box.top - boxes[i].top;
      if (Math.abs(x) < 0.5 && Math.abs(y) < 0.5) return;
      play(el, [{ transform: "translate(" + x + "px," + y + "px)" }, { transform: "none" }], TIMES.settle);
    });
    arriving = fresh;
    fresh.forEach(function (el) {
      play(el, [{ opacity: 0, transform: "translateY(" + rem(-3) + ")" }, { opacity: 1, transform: "none" }], TIMES.alert);
    });
    if (!gone.length) return false;
    var over = layer(), waiting = gone.length;
    gone.forEach(function (a) {
      var copy = copyOf(a.el);
      copy.classList.add("wall-lifting");
      ["left", "top", "width", "height"].forEach(function (k) { copy.style[k] = a.box[k] + "px"; });
      over.appendChild(copy);
      play(copy, [{ opacity: 1, transform: "none" }, { opacity: 0, transform: "translateY(" + rem(-3) + ")" }], TIMES.lift,
        function () { waiting -= 1; if (!waiting) { over.remove(); left(); } }, { easing: AWAY, fill: "forwards" });
    });
    return true;
  }
  // The alerts fold up, then `then()` makes them the strip. Returns what ends the fold early.
  function fold(then) {
    var cards = still() ? [] : all(doc, "#wall-alerts .wall-alert").filter(drawn);
    if (!cards.length) { then(); return null; }
    var moves = [], over = false;
    function end(tuck) {
      if (over) return;
      over = true;
      if (tuck) then();
      moves.forEach(function (m) { m.cancel(); });
    }
    cards.forEach(function (el) {
      moves.push(play(el, [{ opacity: 1, transform: "none" }, { opacity: 0, transform: "translateY(" + rem(-12) + ") scale(.9)" }],
        TIMES.fold, function () { end(true); }, { easing: AWAY, fill: "forwards" }));
    });
    return end;
  }
  function unfolded(tucked) {  // the strip, or the alerts back from it, coming in
    if (still()) return;
    all(doc, "#wall-alerts .wall-alert").filter(drawn).forEach(function (el) {
      if (arriving.indexOf(el) >= 0 && !tucked) return;
      stop(el);
      play(el, [{ opacity: 0, transform: tucked ? "translateY(" + rem(3.75) + ")" : "translateY(" + rem(-12) + ") scale(.9)" },
                { opacity: 1, transform: "none" }], TIMES.strip);
    });
  }

  // ----- the night -------------------------------------------------------------------------

  // `showing` is a class on <body> that keeps the night clock over the wall while it fades to
  // `to`, in `ms`. Going, the clock also grows a little, so it lifts off the wall under it. An
  // even curve both ways: from black, one that starts fast looks like a cut. Returns what ends
  // it early, or null when nothing moves (`done` has run).
  var nightAt = null;  // how far a fade that was ended early had got: the next goes on from it
  function nightFade(showing, to, ms, done) {
    var night = doc.getElementById("wall-night"), body = doc.body, ended = false;
    var from = nightAt === null ? 1 - to : nightAt;
    nightAt = null;
    if (still() || !night) { done(); return null; }
    body.classList.add(showing);
    var move = play(night, [{ opacity: from, transform: "scale(1)" },
                            { opacity: to, transform: to ? "scale(1)" : "scale(1.04)" }], ms, end,
      { easing: "ease-in-out", fill: "forwards" });
    function end() {
      if (ended) return;
      ended = true;
      body.classList.remove(showing);
      done();
      move.cancel();
    }
    return function () { nightAt = root.getComputedStyle(night).opacity; end(); };
  }

  root.themiWallMotion = {
    times: TIMES, still: still, middle: middle,
    viewNow: viewNow, viewLeft: viewLeft, viewSwapped: viewSwapped, turned: turned,
    places: places, settle: settle, restingTop: restingTop, land: land, putAway: putAway,
    barSwapped: barSwapped, barAway: barAway,
    slide: slide, dim: dim, alertsNow: alertsNow, alertsSwapped: alertsSwapped, fold: fold, unfolded: unfolded,
    nightFade: nightFade,
  };
})(window);

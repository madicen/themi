// F69c (Michael, 2026-11-30): the lists at the foot of the wall as a coverflow. One list
// faces the room in the middle; the others turn away to each side, smaller and shaded, with
// their names drawn flat over them. A swipe moves along (a quick flick carries on a card or
// two); a tap on a side card brings it to the middle. It never moves on its own. F70d
// (Michael, 1 Dec: "keeps resetting back to the first one instead of staying on the one I
// selected"): no slide back after a while, and the list in the middle is kept in
// localStorage, so a reload comes back to it. With reduced motion nothing turns: one card at
// a time slides flat.
//
// `place` is the arithmetic, kept apart from the page so a test can run it: `d` is how far a
// card is from the middle in cards (fractional while dragging), `w` the strip's width in px.
// Every distance is the mock-up's at 1080 px wide, scaled to the strip.
(function (root) {
  "use strict";
  var ANGLE = 50;       // degrees a side card turns
  var SPREAD = 500;     // px from the middle to the first side card, at 1080 wide
  var STEP = 120;       // px further for each card after that
  var TAG = 450;        // px from the middle to a side card's flat name
  var PER_CARD = 420;   // px of drag that moves one card
  var SLIDE = 760;      // px between cards when nothing turns
  var MOVE_AFTER = 10;  // px before a touch is a drag

  function place(d, w, flat) {
    var k = w / 1080, a = Math.abs(d), sign = d < 0 ? -1 : 1;
    if (flat) {
      return { transform: "translateX(" + (d * SLIDE * k).toFixed(1) + "px)", z: 1,
               opacity: a > 0.98 ? 0 : 1, shade: 0, tag: 0, tagX: 0, hidden: a > 0.98 };
    }
    var x, rot, scale, shade;
    if (a < 1) {
      x = sign * a * SPREAD; rot = -sign * a * ANGLE; scale = 1 - 0.15 * a; shade = 0.3 * a;
    } else {
      x = sign * (SPREAD + (a - 1) * STEP); rot = -sign * ANGLE; scale = 0.85;
      shade = Math.min(0.6, 0.3 + (a - 1) * 0.15);
    }
    return {
      transform: "translateX(" + (x * k).toFixed(1) + "px) rotateY(" + rot.toFixed(1) +
        "deg) scale(" + scale.toFixed(3) + ")",
      z: 100 - Math.round(a * 10),
      opacity: a <= 2.5 ? 1 : Math.max(0, 1 - (a - 2.5) * 1.5),
      shade: shade,
      tag: Math.max(0, 1 - Math.abs(a - 1) * 2),  // a name only over the nearest side cards
      tagX: sign * TAG * k,
      hidden: a > 3.2,
    };
  }

  // ----- the page ------------------------------------------------------------------------

  var KEPT = "themi.wall.flow";
  var kept = null;      // the middle list's key, kept across refreshes and (F70d) reloads
  var drag = null;
  var dragged = 0;      // when a drag last ended: the click it makes does nothing

  function flat() {
    return !!(root.matchMedia && root.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }
  function strip() { return root.document && root.document.querySelector("[data-flow]"); }
  function slots(flow) { return Array.prototype.slice.call(flow.querySelectorAll(".flow-slot")); }
  function middleOf(flow) {
    var all = slots(flow);
    for (var i = 0; i < all.length; i++) if (all[i].classList.contains("middle")) return i;
    return 0;
  }

  // WL11: in landscape (and on the phone, WL12) the lists are stacked cards, not a
  // coverflow: every card usable, nothing placed.
  function stacked() {
    var shape = root.document && root.document.documentElement.getAttribute("data-shape");
    return shape === "landscape" || shape === "phone" || shape === "phone-wide";
  }

  // F77d: with the people in two rows, portrait's lists are a one-line bar and the carousel
  // is hidden: it isn't started (nor its kept middle list touched) until the frame turns.
  function barred(flow) {
    return flow.classList.contains("has-bar") && !stacked();
  }

  function unlay(flow) {
    slots(flow).forEach(function (slot) {
      ["transform", "z-index", "opacity", "visibility", "--shade"].forEach(function (p) {
        slot.style.removeProperty(p);
      });
      var card = slot.querySelector(".wall-card");
      if (card) { card.inert = false; card.removeAttribute("aria-hidden"); }
      var bring = slot.querySelector(".flow-bring");
      if (bring) bring.hidden = true;
    });
  }

  function lay(flow, at) {
    if (stacked()) { unlay(flow); return; }
    var w = flow.clientWidth || 1080, still = flat();
    var all = slots(flow);
    var middle = Math.round(at);
    all.forEach(function (slot, i) {
      var p = place(i - at, w, still);
      slot.style.transform = p.transform;
      slot.style.zIndex = String(p.z);
      slot.style.opacity = String(p.opacity);
      slot.style.visibility = p.hidden ? "hidden" : "visible";
      slot.style.setProperty("--shade", String(p.shade));
      var card = slot.querySelector(".wall-card");
      var bring = slot.querySelector(".flow-bring");
      var isMiddle = i === middle && !drag;
      slot.classList.toggle("middle", isMiddle);
      if (card) card.inert = !isMiddle;
      if (card) card.setAttribute("aria-hidden", isMiddle ? "false" : "true");
      if (bring) bring.hidden = isMiddle;
      var tag = flow.querySelector('[data-flow-tag="' + slot.getAttribute("data-flow-key") + '"]');
      if (tag) {
        tag.style.transform = "translateX(" + p.tagX.toFixed(1) + "px)";
        tag.style.opacity = String(still ? 0 : p.tag);
      }
    });
  }

  function go(flow, i) {
    var count = slots(flow).length;
    i = Math.max(0, Math.min(count - 1, i));
    flow.setAttribute("data-at", String(i));
    var slot = slots(flow)[i];
    kept = slot ? slot.getAttribute("data-flow-key") : null;
    remember(kept);
    lay(flow, i);
  }

  function remember(key) {
    try {
      if (key) root.localStorage.setItem(KEPT, key);
    } catch (e) { /* storage refused: kept for this page's life only */ }
  }
  function remembered() {
    try { return root.localStorage.getItem(KEPT); } catch (e) { return null; }
  }

  // A flick's speed is timed by when each move happened, not by when its handler ran: on a
  // busy frame (or a loaded test runner) the handlers fall behind, and a flick read as a
  // slow drag.
  function when(event) {
    return event && event.timeStamp ? event.timeStamp : Date.now();
  }

  function start(flow) {
    if (!flow || flow.getAttribute("data-flow-on") || barred(flow)) return;
    flow.setAttribute("data-flow-on", "1");
    var all = slots(flow), at = middleOf(flow);
    kept = kept || remembered();
    if (kept) {
      for (var i = 0; i < all.length; i++) {
        if (all[i].getAttribute("data-flow-key") === kept) { at = i; break; }
      }
    }
    flow.classList.add("flow-moving");  // placed where it was, without sliding there
    go(flow, at);
    void flow.offsetWidth;
    flow.classList.remove("flow-moving");
    flow.classList.add("flow-ready");

    flow.addEventListener("pointerdown", function (event) {
      if (stacked()) return;  // WL11: stacked cards scroll; nothing to drag
      drag = { x: event.clientX, lastX: event.clientX, lastT: when(event), v: 0, moved: false,
               id: event.pointerId, from: Number(flow.getAttribute("data-at")) || 0 };
    });
    flow.addEventListener("pointermove", function (event) {
      if (!drag) return;
      var dx = event.clientX - drag.x;
      if (!drag.moved) {
        if (Math.abs(dx) < MOVE_AFTER) return;
        drag.moved = true;
        if (flow.setPointerCapture) { try { flow.setPointerCapture(drag.id); } catch (e) { /* gone */ } }
        flow.classList.add("flow-moving");
      }
      var now = when(event);
      if (now > drag.lastT) drag.v = (event.clientX - drag.lastX) / (now - drag.lastT);
      drag.lastX = event.clientX; drag.lastT = now;
      lay(flow, drag.from - dx / (PER_CARD * (flow.clientWidth || 1080) / 1080));
    });
    function end(event) {
      if (!drag) return;
      var was = drag;
      drag = null;
      if (!was.moved) return;
      dragged = Date.now();
      flow.classList.remove("flow-moving");
      var perCard = PER_CARD * (flow.clientWidth || 1080) / 1080;
      var dx = (event && event.clientX !== undefined ? event.clientX : was.lastX) - was.x;
      var fling = Math.max(-2, Math.min(2, was.v * 2.5));
      go(flow, Math.round(was.from - dx / perCard - fling));
    }
    flow.addEventListener("pointerup", end);
    flow.addEventListener("pointercancel", end);
    // a drag's click ticks and opens nothing; a side card's own click brings it in
    flow.addEventListener("click", function (event) {
      if (Date.now() - dragged < 400) {
        event.preventDefault();
        event.stopPropagation();
        return;
      }
      var bring = event.target.closest && event.target.closest(".flow-bring");
      if (!bring) return;
      event.preventDefault();
      event.stopPropagation();
      go(flow, slots(flow).indexOf(bring.parentElement));
    }, true);
  }

  root.themiWallFlow = { place: place, start: start, go: go,
                         reset: function () { kept = null; } };
  if (typeof module !== "undefined" && module.exports) module.exports = root.themiWallFlow;
  if (!root.document) return;
  root.document.addEventListener("DOMContentLoaded", function () { start(strip()); });
  root.document.addEventListener("htmx:afterSwap", function (event) {
    if (event.target && event.target.id === "wall-smalls") start(strip());
  });
  function relay() {
    var flow = strip();
    if (!flow || barred(flow)) return;
    if (!flow.getAttribute("data-flow-on")) { start(flow); return; }  // F77d: turned from the bar
    lay(flow, Number(flow.getAttribute("data-at")) || 0);
  }
  root.addEventListener("resize", relay);
  root.addEventListener("wall-shape", relay);  // WL10: the frame turned
})(typeof window !== "undefined" ? window : globalThis);

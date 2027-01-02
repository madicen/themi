// The wall is one screen tall (F58c, Michael's bug #249). What fits is the page's business:
//
// - F70e (Michael's bug #309, "there's unused space already where tasks could go. Maybe these
//   elements should be scrollable so we can show them all"): a column's body scrolls and draws
//   every item the server sends. F58c and F65c cut items that didn't fit into "+N more" and
//   "N done", measured once; a column whose height changed later (the alerts tucking, the
//   night) stayed cut with empty room below. Now nothing is cut. While there's more below,
//   the body has `more-below`, a fade at its foot; it's worked out on scroll and whenever the
//   body's size changes (a ResizeObserver), not only on load.
// - F63a (Michael's bug #269): the top row's date and time never give way (`fitTop`).
//
// `moreBelow` is the arithmetic, kept apart from the page so a test can run it.
(function (root) {
  "use strict";
  var SLACK = 4;  // px: a column scrolled to within this of its end is at its end

  function moreBelow(scrollTop, clientHeight, scrollHeight) {
    return scrollTop + clientHeight < scrollHeight - SLACK;
  }

  // F105: the night screen's lists scroll too, and fade at their top once scrolled
  var SCROLLS = ".wall-col-body, .night-scroll";
  function fade(body) {
    if (body.classList.contains("night-scroll")) {
      body.classList.toggle("more-above", body.scrollTop > SLACK);
    }
    body.classList.toggle("more-below", moreBelow(body.scrollTop, body.clientHeight, body.scrollHeight));
  }

  // F63a (Michael's bug #269, the date wrapped onto two lines): the top row's date and time
  // never give way. When the row is too tight, the buttons sit closer to their words first,
  // then drop to their icons, then the weather's "low ... tonight" goes. Everything scales with the frame's width, so this
  // depends only on what the row holds (the longest date, the body double's button).
  var TIGHT = ["wall-top-snug", "wall-top-snugger", "wall-top-tight", "wall-top-tighter"];
  function fitTop(doc) {
    var top = doc.querySelector(".wall-top");
    if (!top) return;
    TIGHT.forEach(function (c) { top.classList.remove(c); });
    // F82a: in landscape the bar's parts are cells of the screen's grid (the bar has no box
    // of its own to measure), and Themi's note gives way first, by its own cell
    var view = doc.defaultView;
    if (view && view.getComputedStyle && view.getComputedStyle(top).display === "contents") return;
    for (var i = 0; i < TIGHT.length && overfull(top); i++) top.classList.add(TIGHT[i]);
  }
  function overfull(top) {
    if (top.scrollWidth > top.clientWidth + 1) return true;
    var asks = top.querySelector(".wall-asks"), when = top.querySelector(".wall-when");
    if (asks && asks.scrollWidth > asks.clientWidth + 1) return true;
    return !!(when && top.getBoundingClientRect().right < when.getBoundingClientRect().right);
  }

  // Each column's body is watched for size changes once; a swap brings new bodies.
  var watched = typeof WeakSet !== "undefined" ? new WeakSet() : null;
  var sizes = null;
  function watch(body) {
    if (!watched || watched.has(body)) return;
    watched.add(body);
    if (typeof ResizeObserver === "undefined") return;
    if (!sizes) sizes = new ResizeObserver(function (seen) { seen.forEach(function (e) { fade(e.target); }); });
    sizes.observe(body);
  }

  function fitWall(doc) {
    doc = doc || document;
    fitTop(doc);
    doc.querySelectorAll(SCROLLS).forEach(function (body) {
      watch(body);
      fade(body);
    });
  }

  // a column scrolled: its fade (scroll doesn't bubble, so this listens on the way down)
  if (root.document) {
    root.document.addEventListener("scroll", function (event) {
      var body = event.target;
      if (body && body.matches && body.matches(SCROLLS)) fade(body);
    }, true);
  }

  root.themiWallFit = { moreBelow: moreBelow, fitWall: fitWall, fitTop: fitTop };
  if (typeof module !== "undefined" && module.exports) module.exports = root.themiWallFit;
})(typeof window !== "undefined" ? window : globalThis);

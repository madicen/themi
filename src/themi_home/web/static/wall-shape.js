// WL10: the wall's shape, on <html data-shape>: "portrait", "landscape", "phone" or
// "phone-wide", from the screen. A frame's Layout (Wall frames) holds portrait or landscape
// whatever the screen says (<html data-layout>). Loaded in <head>, not deferred, so the
// first paint already has its shape; the page's CSS sizes and lays out by it. Turning the
// frame or the phone picks again, with no reload, and tells the page ("wall-shape" on
// window) so wall.js can fit it again.
(function (root) {
  "use strict";
  var PHONE = 600; // CSS px: a screen whose shorter side is under this is a phone

  function pick(width, height, held) {
    if (held === "portrait" || held === "landscape") return held;
    var wide = width > height;
    if (Math.min(width, height) < PHONE) return wide ? "phone-wide" : "phone";
    return wide ? "landscape" : "portrait";
  }

  function apply(doc) {
    var html = (doc || root.document).documentElement;
    var shape = pick(root.innerWidth, root.innerHeight, html.getAttribute("data-layout"));
    if (html.getAttribute("data-shape") === shape) return false;
    html.setAttribute("data-shape", shape);
    return true;
  }

  function changed() {
    if (apply()) root.dispatchEvent(new root.Event("wall-shape"));
  }

  apply();
  if (root.matchMedia) {
    ["(orientation: landscape)", "(max-width: " + (PHONE - 0.02) + "px)",
     "(max-height: " + (PHONE - 0.02) + "px)"].forEach(function (query) {
      var m = root.matchMedia(query);
      if (m.addEventListener) m.addEventListener("change", changed);
      else if (m.addListener) m.addListener(changed);
    });
  }
  root.addEventListener("resize", changed);  // a window dragged to a new size
  root.themiWallShape = { pick: pick, apply: apply };
})(window);

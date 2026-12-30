// AP4: a visit on a shared screen. A touch tells the server the visit goes on (at most every
// 20 seconds); with none for a while, the screen goes back by itself. The server ends the
// visit whatever this does.
(function () {
  "use strict";
  var EVERY = 20000;
  var strip = document.getElementById("visit");
  if (!strip) return;
  var idle = Number(strip.dataset.idle) * 1000;
  var end = Date.now() + Number(strip.dataset.left) * 1000;
  var until = Date.now() + Number(strip.dataset.longest) * 1000;
  var sent = 0;
  var waiting = false;
  var left = false;

  function tell(what) {
    navigator.sendBeacon("/visit/" + what, new URLSearchParams({ csrf: strip.dataset.csrf }));
  }
  function still() {
    sent = Date.now();
    waiting = false;
    end = Math.min(sent + idle, until);
    tell("still");
  }
  function leave() {
    if (left) return;
    left = true;
    tell("done");
    window.location.replace(strip.dataset.back);
  }
  function touched(event) {
    if (!event.isTrusted || !idle) return;
    if (Date.now() >= end) leave();
    else if (Date.now() - sent >= EVERY) still();
    else waiting = true;
  }
  ["pointerdown", "keydown"].forEach(function (type) {
    window.addEventListener(type, touched, { capture: true, passive: true });
  });
  window.addEventListener("pagehide", function () { if (waiting && !left) still(); });
  window.addEventListener("pageshow", function (event) {
    if (event.persisted) window.location.reload();  // kept by the browser: ask the server again
  });
  setInterval(function () {
    if (waiting && Date.now() - sent >= EVERY) still();
    if (Date.now() >= end) leave();
  }, 1000);
})();

// SY2, SY3: a story, a page of it at a time, read aloud when it has a voice: on the wall
// (#wall-view) and on the website's Stories page ([data-story-place]).
// - A tap on the words or Go on turns the page; the arrows, Space and Escape do too.
// - Read aloud, the sentence being said is marked and the page turns with it. Back says the one
//   before again. It's heard only after a tap: a page can't make a sound by itself.
// - It stops at once when it's closed, when an alert comes over it and when the page is hidden;
//   after those two, a tap carries on. A clip that won't play leaves the words there.
// - After "The end." the wall goes back to where it was.
(function (root) {
  "use strict";
  var document = root.document;
  var END_FOR = 8000;  // ms on "The end." before the wall is as it was
  var REST = 700, TURN = 1200;  // ms between two sentences, and between two pages
  var PLACES = "#wall-view [data-story], [data-story-place] [data-story]";
  var OPENS = "[hx-get*='/stor'], [data-story]";  // what's tapped before one is heard
  var open = null, from = null;  // the story that's up; what opened it, on the website

  function all(el, what) { return Array.prototype.slice.call(el.querySelectorAll(what)); }
  function part(what) { return open.el.querySelector(what); }
  function onWall() { return !!open.el.closest("#wall-view"); }

  // ----- the sound -------------------------------------------------------------------------

  var audio = null, buffers = {};
  function unlock(event) {
    if (event.target.closest && !event.target.closest(OPENS) && !open) return;
    var Context = root.AudioContext || root.webkitAudioContext;
    if (!Context) return;
    if (!audio) audio = new Context();
    if (audio.state !== "running") audio.resume().then(function () { heard(); }, function () {});
  }
  function unlocked() { return !!audio && audio.state === "running"; }
  function buffer(url) {
    if (!buffers[url]) {
      buffers[url] = fetch(url).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.arrayBuffer();
      }).then(function (bytes) {
        return new Promise(function (done, failed) { audio.decodeAudioData(bytes, done, failed); });
      });
      buffers[url].catch(function () { delete buffers[url]; });
    }
    return buffers[url];
  }
  function clip(n) { return open.said[n] && open.said[n].getAttribute("data-clip"); }
  function hush() {  // nothing said, and nothing on its way
    open.run += 1;
    clearTimeout(open.rest);
    if (open.source) { open.source.onended = null; open.source.stop(); open.source = null; }
    open.said.forEach(function (s) { s.classList.remove("saying"); });
  }
  function say(n) {  // that sentence, and then the ones after it
    hush();
    go(n);
    if (!open.reading || !unlocked() || !clip(n)) return;
    var run = open.run, mine = open;
    open.said[n].classList.add("saying");
    if (clip(n + 1)) buffer(clip(n + 1)).catch(function () {});
    buffer(clip(n)).then(function (decoded) {
      if (open !== mine || open.run !== run) return;  // closed, paused or gone on meanwhile
      var source = audio.createBufferSource(), gain = audio.createGain();
      gain.gain.value = Number(open.el.getAttribute("data-level"));
      source.buffer = decoded;
      source.connect(gain);
      gain.connect(audio.destination);
      source.onended = function () {
        if (open !== mine || open.run !== run) return;
        open.source = null;
        var turns = open.pageOf[n + 1] !== open.page;
        open.rest = setTimeout(function () { say(n + 1); }, turns ? TURN : REST);
      };
      open.source = source;
      source.start();
    }).catch(function () {});  // the words are there, and a tap goes on
  }
  function reads(on) {
    open.reading = on;
    open.held = false;
    if (on) say(open.at); else hush();
    buttons();
  }
  function heard() {  // sound has just been let through
    if (open && open.reading && !open.source) say(open.at);
  }
  // An alert over it, or nobody there: a tap carries on.
  function hold() {
    if (!open || !open.reading) return;
    reads(false);
    open.held = true;
  }
  function alerted() {
    var is = document.body.classList;
    return is.contains("alerting") && !is.contains("alerts-tucked");
  }

  // ----- the pages ---------------------------------------------------------------------------

  function ended() { return open.page === open.pages.length - 1; }
  function go(n) {  // to a sentence; past the last is "The end."
    open.at = Math.max(0, Math.min(n, open.said.length));
    var page = open.pageOf[open.at];
    if (page !== open.page) {
      open.page = page;
      open.pages.forEach(function (p, i) { p.hidden = i !== page; });
      part("[data-story-on]").scrollTop = 0;
    }
    clearTimeout(open.ending);
    if (ended() && onWall()) open.ending = setTimeout(close, END_FOR);
    buttons();
  }
  function buttons() {
    part("[data-story-back]").disabled = open.at === 0;
    part("[data-story-next]").disabled = ended();
    var pause = part("[data-story-pause]");
    if (!pause) return;
    pause.hidden = ended();
    pause.setAttribute("aria-label", open.reading ? "Pause" : "Read aloud");
    pause.classList.toggle("paused", !open.reading);
    part("[data-story-on]").setAttribute("aria-live", open.reading ? "off" : "polite");
  }
  function first(page) { return open.pageOf.indexOf(page); }
  function on() {
    if (open.held) reads(true);
    else if (ended()) close();
    else say(first(open.page + 1));
  }
  function back() {  // a sentence when it's read aloud, a page when it isn't
    open.held = false;
    say(clip(0) ? open.at - 1 : first(Math.max(0, open.page - 1)));
  }
  function close() { if (open) part("[data-story-close]").click(); }

  function start(el) {
    var said = all(el, "[data-sentence]"), pages = all(el, "[data-story-page]");
    open = {
      el: el, said: said, pages: pages, page: -1, at: 0, run: 0, source: null, held: false,
      pageOf: said.map(function (s) { return pages.indexOf(s.closest("[data-story-page]")); })
        .concat(pages.length - 1),
      reading: !!said[0].getAttribute("data-clip"),
    };
    el.classList.add("telling");
    part(".story-foot").hidden = false;
    if (open.reading && !unlocked() && !(audio && audio.state === "suspended" && tapped())) open.reading = false;
    say(0);
    buttons();
    el.focus({ preventScroll: true });
  }
  // a tap a moment ago whose sound is still being let through
  function tapped() { return !!root.navigator.userActivation && root.navigator.userActivation.isActive; }
  function leave() {
    hush();
    clearTimeout(open.ending);
    open = null;
    buffers = {};
  }
  // Whatever put it there or took it away: a tap, the wall's own Close, another story.
  function look() {
    var el = document.querySelector(PLACES);
    if (open && open.el !== el) leave();
    if (el && !open) start(el);
  }

  ["pointerdown", "click", "keydown"].forEach(function (type) {
    document.addEventListener(type, unlock, true);
  });
  document.addEventListener("click", function (event) {
    if (!open || !event.target.closest) return;
    if (event.target.closest("[data-story-back]")) back();
    else if (event.target.closest("[data-story-pause]")) reads(!open.reading);
    else if (event.target.closest("[data-story-next], [data-story-on]")) on();
    else if (event.target.closest("[data-story-close]") && !onWall() && from) {
      event.preventDefault();  // the Stories page is still there, under it
      var opener = from;
      from = null;
      open.el.parentNode.innerHTML = "";
      look();
      opener.focus();
    }
  });
  document.addEventListener("keydown", function (event) {
    if (!open || event.altKey || event.ctrlKey || event.metaKey) return;
    var key = event.key;
    if (key === " " && event.target.closest && event.target.closest("button, a")) return;
    if (key === "Escape") close();
    else if (key === "ArrowLeft") back();
    else if (key === "ArrowRight") { if (!ended()) on(); }
    else if (key === " ") { if (ended()) return; if (clip(0)) reads(!open.reading); else on(); }
    else return;
    event.preventDefault();
  });
  document.addEventListener("visibilitychange", function () { if (document.hidden) hold(); });
  root.addEventListener("pagehide", hold);
  document.addEventListener("htmx:afterSwap", function (event) {
    if (event.target.matches && event.target.matches("[data-story-place]")) {
      from = event.detail.requestConfig && event.detail.requestConfig.elt;
    }
    look();
  });
  all(document, "#wall-view, [data-story-place]").forEach(function (place) {
    new MutationObserver(look).observe(place, { childList: true });
  });
  new MutationObserver(function () { if (alerted()) hold(); })
    .observe(document.body, { attributes: true, attributeFilter: ["class"] });
  look();
})(window);

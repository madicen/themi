// NY2: the ball drop on the wall. The server says once how things stand (data-ball: which part of
// it this is, and how long is left) and this works out every moment from then by the page's own
// running time, so a frame whose clock is wrong still counts right, and the time it lands at is
// never on the page. The sums are `state`'s in themi_home/new_year_drop.py: change both together
// (tests/unit/test_new_year_page.py checks them against each other).
(function (root) {
  "use strict";
  var OPENS = 60000;       // it opens itself this long before the ball starts down
  var NEAR = 120000;       // from here until it lands it's asked after often
  var OFTEN = 5000, SELDOM = 60000;
  var DRIFT = 400;         // closer than this and the count isn't touched: it'd be seen to jump
  var UNTOUCHED = 600000;  // opened hours early and left: back to the wall after ten minutes
  var TOP = 432, WAY = 700;  // where the ball is on the pole, and how far it comes down

  // ----- the sums ---------------------------------------------------------------------

  // How `ball` stands `gone` ms after the server said it: {phase, left, fallen}
  function at(ball, gone) {
    if (ball.phase === "over" || ball.phase === "gone") {
      return { phase: ball.phase, left: ball.left, fallen: ball.phase === "over" ? 1 : 0 };
    }
    var left = ball.left - gone;
    if (left > ball.fall) return { phase: "before", left: left, fallen: 0 };
    if (ball.waits) return { phase: "waiting", left: ball.fall, fallen: 0 };
    if (left > 0) return { phase: "falling", left: left, fallen: 1 - left / ball.fall };
    return { phase: left > -ball.show ? "landed" : "over", left: left, fallen: 1 };
  }
  function two(n) { return (n < 10 ? "0" : "") + n; }
  // What the sign says, and how big: "5:42:18", "42:18", then from 60 one number.
  function sign(now) {
    var s = Math.ceil(now.left / 1000);
    if (now.phase !== "waiting" && s <= 60) return { size: "one", text: String(Math.max(s, 0)) };
    var h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
    if (h) return { size: "long", text: h + ":" + two(m) + ":" + two(s % 60) };
    return { size: "clock", text: m + ":" + two(s % 60) };
  }
  // How long until the server is asked again.
  function every(ball, now) {
    if (now.phase === "waiting" || now.phase === "falling") return OFTEN;
    var near = now.left - ball.fall - NEAR;
    return now.phase === "before" ? Math.min(Math.max(near, OFTEN), SELDOM) : SELDOM;
  }

  root.themiBall = { at: at, sign: sign, every: every };
  if (!root.document) return;

  // ----- the page ---------------------------------------------------------------------

  var LAYER = "wall-new_year_ball";
  var still = root.matchMedia ? root.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
  var open = null;  // {el, id, ball, from, show, view, frame}: the one that's on the screen
  var ticking = null, asking = null, opening = null, touched = 0, asks = 0;

  function clock() { return performance.now(); }
  function layer() { return document.getElementById(LAYER); }
  function now() { return at(open.ball, clock() - open.from); }
  function part(name) { return open.el.querySelector('[data-ny="' + name + '"]'); }
  function set(name, text) {
    var el = part(name);
    if (el && el.textContent !== text) el.textContent = text;
  }

  // Closed on this frame: it doesn't open itself here again, for this drop.
  function closedKey(id) { return "new-year-closed:" + id; }
  function wasClosed(id) {
    try { return !!sessionStorage.getItem(closedKey(id)); } catch (e) { return false; }
  }
  function setClosed(id) {
    try { sessionStorage.setItem(closedKey(id), "1"); } catch (e) { /* it opens again */ }
  }

  // ----- NY3: the fireworks -----------------------------------------------------------

  // The canvas lies between the city and the ball, in the scene's units like them: 1080 by 1920
  // kept whole at the foot of the screen, and at most 1080 pixels wide itself.
  function canvas() {
    var sky = part("sky");
    if (!sky) return null;
    var wide = sky.clientWidth, high = sky.clientHeight;
    var fine = Math.min(root.devicePixelRatio || 1, 1080 / wide);
    if (sky.width !== Math.round(wide * fine) || sky.height !== Math.round(high * fine)) {
      sky.width = Math.round(wide * fine);
      sky.height = Math.round(high * fine);
    }
    var unit = Math.min(wide / 1080, high / 1920), show = open.show;
    open.view = { unit: unit, x: (wide - 1080 * unit) / 2, y: high - 1920 * unit };
    show.left = -open.view.x / unit;
    show.right = 1080 + open.view.x / unit;
    var g = sky.getContext("2d");
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, sky.width, sky.height);
    g.setTransform(unit * fine, 0, 0, unit * fine, open.view.x * fine, open.view.y * fine);
    return g;
  }
  // A pop, unless something's over the ball drop (the away screen): then it's silent too.
  function pop() {
    var urls = (open.el.getAttribute("data-pops") || "").split(" ").filter(Boolean);
    var top = document.elementFromPoint(root.innerWidth / 2, root.innerHeight / 3);
    if (!urls.length || !root.themiWallSound || !open.el.contains(top)) return;
    var url = urls[Math.floor(Math.random() * urls.length)];
    root.themiWallSound(url, Number(open.el.getAttribute("data-volume")) * (0.6 + 0.4 * Math.random()));
  }
  function fireworks(phase) {
    if (!open.show) {  // from a dark sky, whenever it's opened
      if (phase !== "landed" || !root.ThemiShow || !part("sky")) return;
      open.show = new root.ThemiShow(open.el.getAttribute("data-look"), null, pop);
      open.frame = clock();
      if (still.matches) { canvas(); open.show.still(); open.show.draw(canvas()); return; }
    }
    if (still.matches) return;
    var took = (clock() - open.frame) / 1000;
    open.frame = clock();
    if (phase === "over") open.show.stop();
    open.show.took(took);
    open.show.step(took);
    open.show.draw(canvas());
  }
  function sendUp(event) {
    var show = open.show, spot = [];
    if (!show) return;
    if (event && event.detail) {  // where the sky was touched; a key has no place
      var box = part("sky").getBoundingClientRect();
      spot = [(event.clientX - box.left - open.view.x) / open.view.unit,
              (event.clientY - box.top - open.view.y) / open.view.unit];
    }
    if (still.matches) { show.still(spot[0], spot[1]); show.draw(canvas()); } else show.send(spot[0], spot[1]);
  }

  function draw() {
    var here = now(), el = open.el;
    if (el.getAttribute("data-phase") !== here.phase) el.setAttribute("data-phase", here.phase);
    // with reduced motion the ball moves once a second, with the number
    var fallen = still.matches && here.phase === "falling"
      ? Math.max(0, 1 - (Math.ceil(here.left / 1000) * 1000) / open.ball.fall) : here.fallen;
    part("ball").setAttribute("transform", "translate(540 " + (TOP + WAY * fallen).toFixed(1) + ")");
    var small = part("small"), said = part("said"), down = here.phase === "landed" || here.phase === "over";
    var shown = down ? { size: "year", text: said.getAttribute("data-year") } : sign(here);
    if (part("sign").getAttribute("data-size") !== shown.size) part("sign").setAttribute("data-size", shown.size);
    set("big", shown.text);
    set("small", small.getAttribute(down ? "data-after" : "data-before"));
    set("whose", open.ball.whose);
    if (down) set("said", said.getAttribute("data-year") + ". " + said.getAttribute("data-after"));
    return here;
  }

  // The wall as it is now: the banner went while the ball drop was over it.
  function refresh() { if (root.htmx) root.htmx.trigger(document.body, "wall-refresh"); }
  function shut() {
    var el = open.el;
    if (el.closest("#" + LAYER)) { layer().innerHTML = ""; find(); refresh(); }
    else el.querySelector(".ny-x").click();  // wall.js closes a view
  }
  function tick() {
    if (ticking) { cancelAnimationFrame(ticking.frame); clearTimeout(ticking.timer); ticking = null; }
    if (!open) return;
    if (!open.el.isConnected) { find(); return; }
    var here = draw();
    fireworks(here.phase);
    // when its time's up the last ones finish first
    var finishing = here.phase === "over" && open.show && !still.matches && !open.show.over();
    if ((here.phase === "over" && !finishing) || here.phase === "gone") { shut(); return; }
    var early = here.phase === "before" && here.left - open.ball.fall > NEAR;
    if (early && clock() - touched > UNTOUCHED) { shut(); return; }
    ticking = (here.phase === "falling" || open.show) && !still.matches
      ? { frame: requestAnimationFrame(tick) } : { timer: setTimeout(tick, 100) };
  }

  // The drop as it stands: a grown-up may have held it, sent it down or called it off.
  function ask() {
    clearTimeout(asking);
    if (!open) return;
    var mine = open, sent = clock(), nth = ++asks;
    function later() { if (open === mine && nth === asks) asking = setTimeout(ask, every(open.ball, now())); }
    if (document.hidden) { later(); return; }
    fetch("/wall/new-year/ball", { cache: "no-store" }).then(function (r) {
      if (r.status === 404) return { id: null };
      return r.ok ? r.json() : null;
    }).then(function (ball) {
      if (open !== mine || nth !== asks || !ball) return;  // a newer one has been asked since
      var here = now();
      if (ball.id !== mine.id) {  // there isn't one now; what's being celebrated finishes
        if (here.phase !== "landed" && here.phase !== "over") shut();
        return;
      }
      var from = (sent + clock()) / 2, told = at(ball, clock() - from);
      var moved = Math.abs(told.left - here.left) > DRIFT || told.phase !== here.phase;
      if (!moved) { ball.left = mine.ball.left; from = mine.from; }  // the count carries on as it was
      mine.ball = ball;
      mine.from = from;
      tick();
    }).catch(function () {}).then(later);
  }

  function find() {
    var el = document.querySelector("#wall-view .ny-view") || document.querySelector("#" + LAYER + " .ny-view");
    if (open && open.el === el) return;
    clearTimeout(asking);
    open = null;
    if (el) {
      var ball = JSON.parse(el.getAttribute("data-ball"));
      open = { el: el, id: ball.id, ball: ball, from: clock() };
      touched = clock();
      ask();
    }
    tick();
  }
  // It's told a few minutes before when it opens itself, and asks for itself just then.
  function plan() {
    clearTimeout(opening);
    var soon = layer() && layer().querySelector("[data-ball-opens]");
    if (!soon) return;
    opening = setTimeout(function () {
      if (root.htmx) root.htmx.ajax("GET", "/wall/part/new_year_ball", { target: "#" + LAYER, swap: "innerHTML" });
    }, Number(soon.getAttribute("data-ball-opens")) + 150);
  }
  // Whether what the layer has been given isn't to show: it's open already, or was closed here.
  function unwanted(html) {
    var id = /data-ball-id="([^"]+)"/.exec(html || "");
    return !!id && (wasClosed(id[1]) || !!document.querySelector("#wall-view .ny-view"));
  }

  function start() {
    var over = layer();
    if (over && unwanted(over.innerHTML)) over.innerHTML = "";
    find();
    plan();
  }
  document.addEventListener("DOMContentLoaded", start);
  document.addEventListener("htmx:beforeSwap", function (event) {
    var target = event.detail && event.detail.target;
    if (!target || target.id !== LAYER) return;
    // one that's open runs itself, to its end; and never two of them
    if (target.querySelector(".ny-view") || unwanted(event.detail.serverResponse)) event.detail.shouldSwap = false;
  });
  document.addEventListener("htmx:afterSwap", function (event) {
    if (event.target.id === LAYER || event.target.id === "wall-view") start();
  });
  document.addEventListener("click", function (event) {
    var close = event.target.closest && event.target.closest("[data-close]");
    if (!close || !open || !close.parentNode.closest("#wall-view, #" + LAYER)) return;
    var here = now(), mine = open.id;
    if (here.phase !== "before" || here.left - open.ball.fall <= OPENS) setClosed(mine);
    if (open.el.closest("#" + LAYER) && close.closest("#" + LAYER)) {
      event.stopPropagation();  // a view of something else under it stays
      layer().innerHTML = "";
    }
    setTimeout(function () { find(); refresh(); }, 0);
  }, true);
  // "Send one up", or a tap on the sky, which sends one there
  document.addEventListener("click", function (event) {
    if (!open || !open.show || !open.el.contains(event.target)) return;
    if (event.target.closest("[data-ny=up]")) sendUp(null);
    else if (!event.target.closest("[data-close]")) sendUp(event);
  });
  document.addEventListener("pointerdown", function () { touched = clock(); }, true);
  document.addEventListener("visibilitychange", function () { if (!document.hidden && open) { tick(); ask(); } });
})(typeof window === "undefined" ? globalThis : window);

// SN2: Santa's globe on the wall's card and in the tracker. The server gives his night once
// (`Santa.for_page`, in data-way) and this works out every moment from it, by the same sums as
// `where` in themi_home/santa_route.py: change both together (tests/unit/test_santa_globe.py
// checks them against each other). The land is dots (santa-land.json, tools/make_land_dots.py),
// drawn as two paths, lit east of him and dim west of him.
(function (root) {
  "use strict";
  var RAD = Math.PI / 180;
  var MILES = 3958.8;
  var UNTOUCHED = 120000; // the slider goes back to now after two minutes
  var TILT = 0.62;

  // ----- the sums (santa_route.py's) ------------------------------------------------

  function vector(lat, lon) {
    var a = lat * RAD, b = lon * RAD;
    return [Math.cos(a) * Math.cos(b), Math.cos(a) * Math.sin(b), Math.sin(a)];
  }
  function angle(a, b) {
    var p = vector(a[0], a[1]), q = vector(b[0], b[1]);
    return Math.acos(Math.max(-1, Math.min(1, p[0] * q[0] + p[1] * q[1] + p[2] * q[2])));
  }
  function along(a, b, share) {
    var w = angle(a, b);
    if (w < 1e-6) return b;
    var p = vector(a[0], a[1]), q = vector(b[0], b[1]);
    var k = Math.sin((1 - share) * w) / Math.sin(w), m = Math.sin(share * w) / Math.sin(w);
    var r = [k * p[0] + m * q[0], k * p[1] + m * q[1], k * p[2] + m * q[2]];
    return [Math.atan2(r[2], Math.hypot(r[0], r[1])) / RAD, Math.atan2(r[1], r[0]) / RAD];
  }
  function spot(v) { return [v.lat, v.lon]; }
  function miles(way, here, at) {
    var ours = way.visits.filter(function (v) { return v.home; })[0];
    if (!way.known || (at && at.home)) return null;
    return Math.round((angle(here, spot(ours)) * MILES) / 50) * 50 || null;
  }
  // Where he is at `t` (ms): {here: [lat, lon], i: the last visit, at, next, circling, miles}
  function where(way, t) {
    var visits = way.visits, i = 0, here, at = null;
    if (way.stays !== null && t >= way.since) {
      i = way.stays;
      here = spot(visits[i]);
      return { here: here, i: i, at: visits[i], next: visits[i + 1] || null,
        circling: !visits[i].home, miles: miles(way, here, visits[i]) };
    }
    visits.forEach(function (v, k) { if (v.at <= t) i = k; });
    var last = visits[i], next = visits[i + 1] || null;
    if (t <= last.leaves || !next) {
      at = last;
      here = spot(last);
    } else {
      here = along(spot(last), spot(next), (t - last.leaves) / (next.at - last.leaves));
    }
    return { here: here, i: i, at: at, next: next, circling: false, miles: miles(way, here, at) };
  }
  function words(way, w) {
    var last = way.visits[w.i];
    if (w.circling) return "Circling " + last.name;
    if (!w.at) return "Between " + last.name + " and " + w.next.name;
    return (w.at.home || w.at.pole ? "At " : "In ") + w.at.name;
  }

  // ----- the globe --------------------------------------------------------------------

  var dots = null;
  function unpack(rows) {
    var out = [];
    rows.forEach(function (row) {
      var i = 0, land = false;
      row.slice(2).forEach(function (run) {
        for (var j = i; land && j < i + run; j++) out.push([row[0], -180 + (360 * (j + 0.5)) / row[1]]);
        i += run;
        land = !land;
      });
    });
    return out;
  }
  function west(lon) { return lon < -169 ? lon + 360 : lon; }  // the date line's far side first

  function globe(way, t, R) {
    var w = where(way, t), la = w.here[0] * TILT * RAD, lo = w.here[1];
    if (Math.abs(w.here[0]) > 89) {  // at the pole: turned to where he's going, or came from
      var by = way.visits[w.i === 0 ? 1 : way.visits.length - 2];
      lo = by.lon;
    }
    function on(p) {
      var a = p[0] * RAD, l = (p[1] - lo) * RAD;
      return [R * Math.cos(a) * Math.sin(l),
        -R * (Math.cos(la) * Math.sin(a) - Math.sin(la) * Math.cos(a) * Math.cos(l)),
        Math.sin(la) * Math.sin(a) + Math.cos(la) * Math.cos(a) * Math.cos(l)];
    }
    function f(p) { return p[0].toFixed(1) + " " + p[1].toFixed(1); }
    var count = way.visits.length;
    // everything's lit once he's past the last stop, and nothing before the first
    var edge = w.i === 0 ? 203 : w.i >= count - 2 ? -170 : west(w.here[1]);
    var lit = "", dim = "";
    (dots || []).forEach(function (d) {
      var p = on(d);
      if (p[2] < 0.04) return;
      if (west(d[1]) > edge) lit += "M" + f(p) + "h.1"; else dim += "M" + f(p) + "h.1";
    });
    function line(points) {
      var out = "", up = true;
      points.forEach(function (point) {
        var p = on(point);
        if (p[2] < 0.02) { up = true; return; }
        out += (up ? "M" : "L") + f(p);
        up = false;
      });
      return out;
    }
    function leg(a, b) {
      var out = [];
      for (var k = 0; k <= 24; k++) out.push(along(a, b, k / 24));
      return out;
    }
    var home = way.visits.findIndex(function (v) { return v.home; });
    var been = [], ahead = [];
    for (var i = 0; i < w.i; i++) been = been.concat(leg(spot(way.visits[i]), spot(way.visits[i + 1])));
    if (!w.at) been = been.concat(leg(spot(way.visits[w.i]), w.here));
    if (w.i < home) {
      ahead = leg(w.here, spot(way.visits[w.i + 1]));
      for (var j = w.i + 1; j < home; j++) ahead = ahead.concat(leg(spot(way.visits[j]), spot(way.visits[j + 1])));
    }
    var us = on(spot(way.visits[home])), last = on(spot(way.visits[w.i])), him = on(w.here);
    var apart = Math.hypot(us[0] - him[0], us[1] - him[1]);
    var clear = Math.hypot(last[0] - him[0], last[1] - him[1]);
    return { lit: lit, dim: dim, been: line(been), ahead: line(ahead), santa: f(him),
      home: way.known && us[2] > 0.1 && apart > R * 0.16 ? f(us) : null,
      last: last[2] > 0.1 && clear > R * 0.2 && !way.visits[w.i].home && w.i > 0 ? f(last) : null,
      lastName: way.visits[w.i].name, circling: w.circling };
  }

  // ----- the page ---------------------------------------------------------------------

  var drawn = {};  // the last drawing at each size, so a part that's refreshed is only filled in
  function part(svg, name) { return svg.querySelector('[data-globe="' + name + '"]'); }
  function place(el, at) {
    if (!el) return;
    if (at) el.setAttribute("transform", "translate(" + at + ")");
    el.setAttribute("display", at ? "inline" : "none");
  }
  function draw(svg, way, t) {
    var R = Number(svg.getAttribute("data-r"));
    var key = [Math.floor(t / 60000), svg.getAttribute("data-way-key"), dots ? 1 : 0].join("|");
    var had = drawn[R];
    var g = had && had.key === key ? had.g : globe(way, t, R);
    drawn[R] = { key: key, g: g };
    ["lit", "dim", "been", "ahead"].forEach(function (name) { part(svg, name).setAttribute("d", g[name]); });
    place(part(svg, "home"), g.home);
    place(part(svg, "last"), g.last);
    place(part(svg, "santa"), g.santa);
    part(svg, "last-name").textContent = g.lastName;
    part(svg, "santa").classList.toggle("circling", g.circling);
  }

  // The server's clock, not the frame's own: `now` is when it answered.
  function read(el) {
    var text = el.getAttribute("data-way");
    if (!el.santaWay || el.santaText !== text) {
      el.santaText = text;
      el.santaWay = JSON.parse(text);
      el.santaWay.from = el.santaWay.now - performance.now();
    }
    return el.santaWay;
  }
  function nowOf(way) { return way.from + performance.now(); }

  function clock(way, t) {
    return new Intl.DateTimeFormat("en-US", { timeZone: way.zone, hour: "numeric", minute: "2-digit" })
      .format(new Date(t)).replace(":00", "").replace(/.AM$/, "\u00a0am").replace(/.PM$/, "\u00a0pm");
  }
  function near(way, t) { return clock(way, Math.round(t / 300000) * 300000); }

  var chosen = null, back = null;  // the slider's moment, or null for now

  function say(way, t) {
    var w = where(way, t), bits = [];
    if (w.miles) bits.push("About " + w.miles.toLocaleString("en-US") + " miles from us.");
    if (w.circling) bits.push("He’ll come to ours in a while.");
    else if (w.next && !w.next.pole && !(w.at && w.at.home)) {
      bits.push("Next is " + w.next.name + ", around " + near(way, w.next.at) + ".");
    }
    return { head: words(way, w), line: bits.join(" "), i: w.i };
  }
  function set(view, name, text) {
    var el = view.querySelector('[data-santa="' + name + '"]');
    if (el && el.textContent !== text) el.textContent = text;
  }
  function tell(view, way, t) {
    var said = say(way, t), shown = chosen === null ? "now" : t < nowOf(way) ? "looking back" : "looking ahead";
    set(view, "when", clock(way, t) + ", " + shown);
    set(view, "head", said.head);
    set(view, "line", said.line);
    var past = way.visits.slice(1, Math.max(1, said.i + 1)).filter(function (v) { return !v.pole; }).slice(-3);
    view.querySelectorAll("[data-santa-stop]").forEach(function (el, k) {
      var v = past[k];
      el.classList.toggle("empty", !v);
      el.children[0].textContent = v ? v.name.charAt(0).toUpperCase() + v.name.slice(1) : "";
      el.children[1].textContent = v ? near(way, v.at) : "";
    });
    var slider = view.querySelector('[data-santa="slider"]');
    if (chosen === null) slider.value = String(Math.round((t - way.visits[0].leaves) / 60000));
    slider.setAttribute("aria-valuetext", clock(way, t) + ". " + said.head);
  }

  function show() {
    document.querySelectorAll("[data-santa-globe]").forEach(function (el) {
      var way = read(el), tracker = el.hasAttribute("data-santa-tracker");
      var t = tracker && chosen !== null ? chosen : nowOf(way);
      draw(el.querySelector("svg[data-r]"), way, t);
      if (tracker) tell(el, way, t);
    });
  }
  function toNow() {
    chosen = null;
    if (back) { clearTimeout(back); back = null; }
    show();
  }
  function load() {
    var el = document.querySelector("[data-santa-globe]");
    if (!el || dots || load.asked) return;
    load.asked = true;
    fetch(el.getAttribute("data-land")).then(function (r) { return r.json(); }).then(function (rows) {
      dots = unpack(rows);
      show();
    }).catch(function () { load.asked = false; });  // asked for again with the next refresh
  }
  // The tracker follows a grown-up's word: his night again each minute, while it's open.
  function again() {
    var el = document.querySelector("[data-santa-tracker]");
    if (!el || document.hidden) return;
    fetch("/wall/santa/way").then(function (r) { return r.ok ? r.text() : null; }).then(function (text) {
      if (text && el.isConnected) { el.setAttribute("data-way", text); setKeys(el, text); show(); }
    }).catch(function () {});
  }
  function setKeys(el, text) {
    var way = JSON.parse(text);
    way.now = 0;
    el.querySelector("svg[data-r]").setAttribute("data-way-key", JSON.stringify(way));
  }
  function start() {
    if (!document.querySelector("[data-santa-globe]")) { chosen = null; return; }
    document.querySelectorAll("[data-santa-globe]").forEach(function (el) { setKeys(el, el.getAttribute("data-way")); });
    if (!document.querySelector("[data-santa-tracker]")) chosen = null;
    show();
    load();
  }

  if (root.document) {
    document.addEventListener("DOMContentLoaded", start);
    document.addEventListener("htmx:afterSwap", start);
    document.addEventListener("input", function (event) {
      if (!event.target.matches || !event.target.matches('[data-santa="slider"]')) return;
      var way = read(event.target.closest("[data-santa-globe]"));
      chosen = way.visits[0].leaves + Number(event.target.value) * 60000;
      if (back) clearTimeout(back);
      back = setTimeout(toNow, UNTOUCHED);
      show();
    });
    document.addEventListener("click", function (event) {
      if (event.target.closest && event.target.closest('[data-santa="now"]')) toNow();
    });
    setInterval(show, 60000);
    setInterval(again, 60000);
  }
  root.themiSanta = { where: where, words: words, globe: globe, unpack: unpack, use: function (d) { dots = d; } };
})(typeof window === "undefined" ? globalThis : window);

// NY3: the fireworks. The sky starts dark: a rocket climbs from behind the rooftops and bursts,
// then another, closer together over the first ten seconds. Nothing's ever drawn half way
// through: a burst only comes from a rocket that was seen to climb, whenever the page was opened.
// It has its own time (`step`) and its own random, so node can run it
// (tests/unit/test_new_year_show.py). Places are the scene's: 1080 wide, 1920 to the foot.
(function (root) {
  "use strict";
  var FIRST = 0.3;     // seconds of dark before the first rocket
  var CLIMB = 1.2;     // every rocket's, so bursts begin as far apart as the rockets did
  var APART = 0.34;    // so never more than three in any second, taps included
  var ROOFS = 1240, HIGHEST = 120, LOWEST = 1000;
  var MOST = 900, FEWEST = 260;  // sparks in the sky: fewer when the frames come slowly
  var WAITING = 40;    // taps kept waiting their turn
  var KINDS = ["round", "round", "ring", "willow", "heart"];
  var SPARKS = { round: 130, ring: 60, willow: 96, heart: 64 };
  var COLOURS = {
    bright: ["#ff5d6c", "#ffd9a0", "#7fe0cf", "#fff3e6", "#ff9ecb", "#9ec5ff"],
    soft: ["#d98a9a", "#e6cdb0", "#8fc4bb", "#d9c9dd"]
  };

  // `look`: "bright" or "soft" (muted, and slower). `burst(share)`: told as each begins.
  function Show(look, random, burst) {
    this.colours = COLOURS[look] || COLOURS.bright;
    this.pace = look === "soft" ? 0.62 : 1;
    this.random = random || Math.random;
    this.told = burst || function () {};
    this.left = 0;        // how far each way the sky goes, in the scene's units
    this.right = 1080;
    this.t = 0;
    this.next = FIRST;    // when the next one of its own goes up
    this.last = -1;       // when the last one did
    this.limit = MOST;
    this.rockets = [];
    this.sparks = [];
    this.taps = [];
    this.stopped = false;
  }
  Show.prototype.pick = function (from) { return from[Math.floor(this.random() * from.length)]; };
  // The wait after a rocket that went up at `t`: long at first, short from ten seconds on.
  Show.prototype.gap = function (t) {
    return (Math.max(1, 2.4 - 0.14 * t) + this.random() * 0.3) / this.pace;
  };
  Show.prototype.place = function () {
    var edge = Math.min(150, (this.right - this.left) / 6);
    return { x: this.left + edge + this.random() * (this.right - this.left - 2 * edge),
             y: 200 + this.random() * 560 };
  };
  // One more, there or anywhere. Too soon after another, it waits its turn.
  Show.prototype.send = function (x, y) {
    if (this.stopped || this.taps.length >= WAITING) return;
    var to = this.place();
    if (typeof x === "number") {
      to = { x: Math.min(Math.max(x, this.left), this.right), y: Math.min(Math.max(y, HIGHEST), LOWEST) };
    }
    this.taps.push(to);
  };
  Show.prototype.stop = function () { this.stopped = true; this.taps = []; };
  Show.prototype.over = function () { return this.stopped && !this.rockets.length && !this.sparks.length; };

  Show.prototype.launch = function (to, t) {
    this.last = t;
    this.rockets.push({ x: to.x, y: ROOFS, to: to.y, at: t, kind: this.pick(KINDS), colour: this.pick(this.colours) });
  };
  Show.prototype.launches = function () {
    while (!this.stopped) {
      var free = this.last < 0 ? 0 : this.last + APART;
      var tapped = this.taps.length ? Math.max(free, this.t) : Infinity;
      var own = Math.max(free, this.next);
      if (tapped <= this.t && this.taps.length) this.launch(this.taps.shift(), this.t);
      else if (own <= this.t) {
        this.launch(this.place(), own);
        this.next = own + this.gap(own);
      } else return;
    }
  };
  Show.prototype.burst = function (x, y, kind, colour) {
    var n = Math.min(SPARKS[kind], Math.max(24, this.limit - this.sparks.length));
    var over = this.sparks.length + n - this.limit;
    if (over > 0) this.sparks.splice(0, over);  // the oldest: they've nearly gone out
    var other = this.pick(this.colours), random = this.random;
    for (var i = 0; i < n; i++) {
      var a = (i / n) * Math.PI * 2, vx, vy, lasts = 1.7 + random() * 0.5, tail = 0.13;
      if (kind === "heart") {
        vx = 26 * 16 * Math.pow(Math.sin(a), 3);
        vy = -26 * (13 * Math.cos(a) - 5 * Math.cos(2 * a) - 2 * Math.cos(3 * a) - Math.cos(4 * a));
      } else {
        var ring = kind === "ring", v = ring ? 430 : 480 * Math.sqrt(0.08 + 0.92 * random());
        if (!ring) a = random() * Math.PI * 2;
        vx = Math.cos(a) * v;
        vy = Math.sin(a) * v;
        if (kind === "round") tail = 0.24;
        if (kind === "willow") { vx *= 0.8; vy = vy * 0.8 - 90; lasts = 2.8; tail = 0.42; }
      }
      this.sparks.push({ x: x, y: y, vx: vx, vy: vy, age: 0, lasts: lasts, tail: tail,
                         colour: kind === "round" && i % 3 === 0 ? other : colour });
    }
  };
  // `dt` seconds on. A long wait (the page was hidden) isn't caught up with: it carries on.
  Show.prototype.step = function (dt) {
    dt = Math.min(dt, 0.1);
    this.t += dt;
    this.fly(dt * this.pace);
    var self = this, climb = CLIMB / this.pace;
    this.launches();
    this.rockets = this.rockets.filter(function (r) {
      var share = (self.t - r.at) / climb;
      if (share < 1) { r.y = r.to + (ROOFS - r.to) * (1 - share) * (1 - share); return true; }
      self.burst(r.x, r.to, r.kind, r.colour);
      self.told((r.x - self.left) / (self.right - self.left));
      return false;
    });
  };
  Show.prototype.fly = function (dt) {
    var drag = Math.exp(-1.7 * dt);
    this.sparks = this.sparks.filter(function (p) {
      p.vx *= drag;
      p.vy = p.vy * drag + 95 * dt;
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      p.age += dt;
      return p.age < p.lasts;
    });
  };
  // How long the last frame took: a slow frame gets fewer sparks, and more again once it can.
  Show.prototype.took = function (seconds) {
    if (seconds > 0.5) return;  // it was hidden, not slow
    if (seconds > 0.04) this.limit = Math.max(FEWEST, this.limit * 0.96);
    else if (seconds < 0.025) this.limit = Math.min(MOST, this.limit + 1);
    this.limit = Math.round(this.limit);
  };
  // For reduced motion: a picture of some, at different moments, and the one asked for.
  Show.prototype.still = function (x, y) {
    var self = this, wide = this.right - this.left, all = [];
    var where = [[0.24, 330, 0.75], [0.76, 300, 0.7], [0.5, 640, 0.5], [0.14, 760, 0.8], [0.87, 730, 0.55]]
      .map(function (p) { return { x: self.left + p[0] * wide, y: p[1] + 60 * self.random(), age: p[2] }; });
    if (typeof x === "number") {
      where = where.slice(0, 2).concat([{ x: x, y: Math.min(Math.max(y, HIGHEST), LOWEST), age: 0.6 }]);
    }
    where.forEach(function (p) {
      self.sparks = [];
      self.burst(p.x, p.y, self.pick(KINDS), self.pick(self.colours));
      for (var t = 0; t < p.age; t += 0.03) self.fly(0.03);
      all = all.concat(self.sparks);
    });
    this.sparks = all;
  };

  // On a canvas already in the scene's units.
  Show.prototype.draw = function (g) {
    function line(x, y, x2, y2, colour, width) {
      g.strokeStyle = colour;
      g.lineWidth = width;
      g.beginPath();
      g.moveTo(x, y);
      g.lineTo(x2, y2);
      g.stroke();
    }
    g.lineCap = "round";
    g.globalAlpha = 1;
    this.rockets.forEach(function (r) { line(r.x, r.y, r.x, Math.min(r.y + 60, ROOFS), r.colour, 6); });
    this.sparks.forEach(function (p) {
      var k = 1 - p.age / p.lasts;
      g.globalAlpha = Math.min(1, k * 1.8);
      line(p.x, p.y, p.x - p.vx * p.tail, p.y - p.vy * p.tail, p.colour, 2.5 + 4 * k);
    });
    g.globalAlpha = 1;
  };
  root.ThemiShow = Show;
})(typeof window === "undefined" ? globalThis : window);

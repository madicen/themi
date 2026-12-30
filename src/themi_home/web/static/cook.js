// CK1: the cook screen. The server is the truth: every 5 seconds the page asks
// /session/state, and when what it shows has changed ("drawn"), it fetches its regions again
// from /session/cook/view. Timers count down in between from the server's ends_at.
// The plumbing (the session header, reload with a ticket, the error report, the wake lock)
// is the body double page's (session.js), kept the same. CK16: the sheets and the redraw in
// place are shell.js's, shared with it.
(function () {
  "use strict";
  var body = document.body;
  var POLL = 5000;
  var shell = window.themiShell;
  var session = body.dataset.session || "";
  if (location.search.indexOf("ticket=") !== -1) history.replaceState(null, "", "/session" + location.hash);
  var offset = body.dataset.now ? Date.parse(body.dataset.now) - Date.now() : 0;

  var reported = 0;
  function report(what) {
    if (reported++ > 20) return;
    try {
      fetch("/session/report", { method: "POST", credentials: "same-origin", body: String(what).slice(0, 500),
        headers: auth({ "Content-Type": "text/plain" }) }).then(function () {}, function () {});
    } catch (e) { /* nothing more to do */ }
  }
  window.addEventListener("error", function (e) {
    report("cook error: " + e.message + " at " + (e.filename || "").split("/").pop() + ":" + e.lineno);
  });

  function auth(headers) {
    headers = headers || {};
    if (session) headers["X-Themi-Session"] = session;
    return headers;
  }

  function reload() {
    if (!session) { location.reload(); return; }
    fetch("/session/ticket", {
      method: "POST", credentials: "same-origin",
      headers: auth({ "X-CSRF-Token": body.dataset.csrf })
    }).then(function (r) { return r.ok ? r.json() : null; })
      .then(function (t) {
        if (t && t.ticket) location.replace("/session?ticket=" + encodeURIComponent(t.ticket) + location.hash);
        else location.reload();
      }, function () { location.reload(); });
  }

  function main() { return document.querySelector(".cook-main"); }

  function two(n) { return (n < 10 ? "0" : "") + n; }
  function words(ms) {
    var s = Math.max(0, Math.ceil(ms / 1000));
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    return h ? h + ":" + two(m) + ":" + two(s % 60) : m + ":" + two(s % 60);
  }

  function tick() {
    var now = Date.now() + offset;
    var cards = document.querySelectorAll(".cook-timer[data-ends]");
    for (var i = 0; i < cards.length; i++) {
      var left = cards[i].querySelector(".cook-timer-left");
      if (!left || cards[i].dataset.fired) continue;
      var ms = Date.parse(cards[i].dataset.ends) - now;
      left.textContent = words(ms);
      // CK12: the bar empties as the timer counts (the page's CSP allows no inline styles,
      // so the width is set here)
      var bar = cards[i].querySelector(".cook-bar span"), whole = Number(cards[i].dataset.seconds) * 1000;
      if (bar && whole > 0) {
        var width = (Math.max(0, Math.min(1, ms / whole)) * 100).toFixed(1) + "%";
        if (!bar.style.width) {  // a bar just drawn starts where it is, not sliding from full
          bar.classList.add("cook-bar-now");
          bar.style.width = width;
          void bar.offsetWidth;
          bar.classList.remove("cook-bar-now");
        } else bar.style.width = width;
      }
    }
    document.querySelectorAll(".cook-going-timer[data-ends]").forEach(function (t) {  // F64f
      t.textContent = words(Date.parse(t.dataset.ends) - now);
    });
    soonest();
  }

  // the soonest timer, over an open sheet (which covers the others)
  function soonest() {
    var pill = document.querySelector(".cook-soonest");
    if (!pill) return;
    var fired = document.querySelector(".cook-timer[data-fired]"), first = null;
    document.querySelectorAll(".cook-timer[data-ends]").forEach(function (t) {
      if (!t.dataset.fired && (!first || t.dataset.ends < first.dataset.ends)) first = t;
    });
    var left = first && first.querySelector(".cook-timer-left");
    pill.textContent = fired ? "Time's up" : left ? left.textContent : "";
    pill.classList.toggle("up", !!fired);
  }

  function view() {
    return fetch("/session/cook/view", { credentials: "same-origin", cache: "no-store", headers: auth() })
      .then(function (r) {
        if (r.status === 204) { reload(); return null; }
        return r.ok ? r.text() : null;
      })
      .then(function (html) {
        if (html === null || html === undefined) return;
        var place = placed();
        shell.redraw(html);
        if (placed() !== place) toTop();
        drawnAgain(placed() !== place);
        alerts();
        tick();
      }, function (e) { report("view failed: " + e); });
  }

  // where the screen is: the stage, or the step. A new place starts at its top.
  function area() { return document.querySelector(".cook-area"); }
  function placed() { var a = area(); return a ? a.dataset.place : ""; }
  function toTop() {
    var a = area();
    if (!a) return;
    a.scrollTop = 0;
    a.querySelectorAll(".cook-step, .cook-side").forEach(function (el) { el.scrollTop = 0; });
  }
  function drawnAgain(moved) {
    if (moved) { railInView(); fold(true); } else folds();
    document.querySelectorAll(".cook-note-open").forEach(function (b) {  // a note is on a step
      b.hidden = !document.getElementById("sheet-note");
    });
  }

  function redraw(state) {
    if (!state || !state.active || state.kind !== "cooking") { reload(); return; }
    offset = Date.parse(state.now) - Date.now();
    if (state.quiet) body.dataset.quiet = "1"; else delete body.dataset.quiet;
    var shown = main();
    if (!shown || String(state.id) !== shown.dataset.session) { reload(); return; }
    if (state.drawn !== shown.dataset.drawn) view();
    looks(state);
    company(state);
  }

  function poll() {
    fetch("/session/state", { credentials: "same-origin", cache: "no-store", headers: auth() })
      .then(function (r) {
        if (r.redirected && document.getElementById("visit")) { reload(); return null; }  // AP6: it's over
        return r.ok ? r.json() : null;
      })
      .then(function (s) { if (s) redraw(s); }, function () {});
  }

  // Every tap is a form posted with fetch (with the session header), then the state redrawn.
  // Each form has a hidden input named "action", which shadows form.action: read the attribute.
  // A tick moves the session's seq on, so a tap made right after one, before the screen is drawn
  // again, waits for it and goes with the seq it left: else the server takes it for an older
  // screen's and drops it.
  var ticking = Promise.resolve(), waiting = 0, left = {};
  function post(form, extra, submitter) {
    var data = new URLSearchParams(new FormData(form));
    if (submitter && submitter.name) data.set(submitter.name, submitter.value);
    if (extra) Object.keys(extra).forEach(function (k) { data.set(k, extra[k]); });
    var tick = /^(use|tick|untick)$/.test(data.get("action"));
    waiting++;
    var sent = ticking.then(function () { return sendTap(form, data, tick); });
    if (tick) ticking = sent;
    return sent;
  }
  function sendTap(form, data, tick) {
    var where = form.getAttribute("action"), seq = data.get("seq");
    while (left[where + seq]) seq = left[where + seq];
    data.set("seq", seq);
    return fetch(where, {
      method: "POST", body: data.toString(), credentials: "same-origin",
      headers: auth({ "Content-Type": "application/x-www-form-urlencoded", "X-Requested-With": "fetch" })
    }).then(function (r) {
      waiting--;
      if (!r.ok) report("cook tap " + data.get("action") + " answered " + r.status);
      return r.ok ? r.json() : null;
    }).then(function (s) {
      // only its own step on: anything more, and something else moved the session too
      if (s && tick && s.seq === Number(seq) + 1) left[where + seq] = String(s.seq);
      if (s) {
        say(s.said);
        if (!waiting || !tick) redraw(s);  // the last of a few quick ticks draws them all
        if (s.open_chat) chatOpen(true);
      }
      return s;
    }, function (e) { waiting = Math.max(0, waiting - 1); report("cook tap failed: " + e); });
  }

  // CK3: a fired timer chimes and pulses the screen (slowly, never a strobe), again every
  // 30 seconds, until its card is tapped. Under prefers-reduced-motion, a steady border.
  var alerting = null;
  function chime(volume) {
    var Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx || volume <= 0) return;
    try {
      var ctx = chime.ctx || (chime.ctx = new Ctx());
      if (ctx.state === "suspended") ctx.resume();
      [660, 880].forEach(function (hz, n) {
        var osc = ctx.createOscillator(), gain = ctx.createGain(), at = ctx.currentTime + n * 0.35;
        osc.frequency.value = hz;
        gain.gain.setValueAtTime(0.0001, at);
        gain.gain.exponentialRampToValueAtTime(Math.max(0.0002, volume / 100 * 0.6), at + 0.03);
        gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.9);
        osc.connect(gain); gain.connect(ctx.destination);
        osc.start(at); osc.stop(at + 1);
      });
    } catch (e) { report("chime: " + e); }
  }
  function ring() {
    var shown = main();
    var volume = shown ? Number(shown.dataset.chime || 70) : 70;
    // AP6: with the cook screen on a wall frame too, only that one chimes
    if (!body.dataset.quiet) (window.themiCook.playChime || chime)(volume);
    body.dataset.rings = String(Number(body.dataset.rings || 0) + 1);
    var pulse = document.querySelector(".cook-pulse");
    if (pulse) { pulse.classList.remove("on"); void pulse.offsetWidth; pulse.classList.add("on"); }
  }
  function alerts() {
    var fired = !!document.querySelector(".cook-timer[data-fired]");
    body.classList.toggle("cook-alerting", fired);
    if (fired && alerting === null) {
      ring();
      alerting = setInterval(ring, window.themiCook.alertEvery || 30000);
    } else if (!fired && alerting !== null) {
      clearInterval(alerting);
      alerting = null;
    }
  }

  // CK7: A- and A+, kept as a preference; the theme and size follow the state
  function looks(state) {
    if (!state.view) return;
    body.dataset.theme = state.view.theme;
    body.dataset.textSize = String(state.view.text_size);
    document.documentElement.dataset.textSize = String(state.view.text_size);
  }
  function prefs(form, submitter) {  // A-, A+ and the look, from the menu
    var data = new URLSearchParams(new FormData(form));
    if (submitter && submitter.name) data.set(submitter.name, submitter.value);
    fetch(form.getAttribute("action"), {
      method: "POST", body: data.toString(), credentials: "same-origin",
      headers: auth({ "Content-Type": "application/x-www-form-urlencoded", "X-Requested-With": "fetch" })
    }).then(function (r) { return r.ok ? r.json() : null; })
      .then(function (s) { if (s) { looks(s); redraw(s); } }, function (e) { report("look failed: " + e); });
  }

  // CK8: push-to-talk, only where the browser recognises speech and they've turned it on.
  // Hold to talk, or tap: one phrase a press. The words go to /session/cook/{id}/say.
  var heardTimer = null;
  function heard(text) {
    var el = document.querySelector(".cook-heard");
    if (!el) return;
    el.textContent = text ? "\u201c" + text + "\u201d" : "";
    if (text && shell.current() !== "themi") say(el.textContent);
    clearTimeout(heardTimer);
    heardTimer = setTimeout(function () { el.textContent = ""; }, 4000);
  }
  function sayWords(text) {
    var shown = main();
    if (!shown || !text) return;
    heard(text);
    sendWords(shown, new URLSearchParams({ csrf: body.dataset.csrf, text: text }));
  }
  function sayClip(blob) {  // AP6: what was heard comes back with the answer
    var shown = main();
    if (!shown) return Promise.resolve();
    var data = new FormData();
    data.append("csrf", body.dataset.csrf);
    data.append("audio", blob, "clip");
    return sendWords(shown, data);
  }
  function sendWords(shown, data) {
    return fetch("/session/cook/" + shown.dataset.session + "/say", {
      method: "POST", credentials: "same-origin", body: data,
      headers: auth({ "X-Requested-With": "fetch" })
    }).then(function (r) {
      if (!r.ok) report("say answered " + r.status);
      return r.ok ? r.json() : null;
    }).then(function (s) {
      if (!s) return;
      if (data instanceof FormData && s.heard) heard(s.heard);
      if (s.said || !(data instanceof FormData)) say(s.said);
      redraw(s);
      if (s.open_chat) chatOpen(true);
    }, function (e) { report("say failed: " + e); });
  }
  function setupVoice() {  // one in the dock, one in Themi's sheet (a phone's)
    document.querySelectorAll(".cook-mic").forEach(voice);
  }
  // AP6: without speech recognition (the Themi app's WebView, on a wall or a phone, has none that works), the phrase
  // is recorded and written out as a voice note is.
  var CLIP = 15000;
  function recognizer() {
    if (/(^|\s)Themi(App|Phone)\/[\d.]+$/.test(navigator.userAgent)) return null;
    return window.SpeechRecognition || window.webkitSpeechRecognition || null;
  }
  function canRecord() {
    return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);
  }
  // A recording, with the recognizer's own `stop`: `done` gets the clip, or null for none.
  function recordClip(done) {
    var media = null, stopped = false, chunks = [], limit = null;
    navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
      function off() { stream.getTracks().forEach(function (t) { t.stop(); }); }
      if (stopped) { off(); done(null); return; }  // let go before it was allowed
      try {
        media = new MediaRecorder(stream);
        media.ondataavailable = function (e) { if (e.data.size) chunks.push(e.data); };
        media.onstop = function () {
          clearTimeout(limit);
          off();
          done(chunks.length ? new Blob(chunks, { type: media.mimeType || "audio/webm" }) : null);
        };
        media.start();
        limit = setTimeout(stop, CLIP);
      } catch (e) { off(); done(null, "aborted"); }
    }, function () { done(null, "not-allowed"); });
    function stop() {
      stopped = true;
      if (media && media.state !== "inactive") media.stop();
    }
    return { stop: stop };
  }
  function voice(mic) {
    mic.hidden = !(recognizer() || canRecord()) || mic.dataset.on !== "1";
    if (mic.hidden || mic.dataset.ready) return;
    mic.dataset.ready = "1";
    var label = mic.querySelector(".cook-mic-label");
    var rec = null, listening = false, held = false, downAt = 0;
    var TROUBLE = {  // F45c: said under the button, not only in the log
      "aborted": "Didn't catch that. Tap to try again.",
      "network": "Didn't catch that. Tap to try again.",
      "not-allowed": "The microphone isn't allowed for this page.",
      "service-not-allowed": "The microphone isn't allowed for this page.",
      "audio-capture": "The microphone isn't allowed for this page."
    };
    function shown(on) {
      listening = on;
      mic.setAttribute("aria-pressed", on ? "true" : "false");
      if (label) label.textContent = on ? "Listening\u2026" : "Hold to talk";
    }
    function trouble(text) {
      var el = document.querySelector(".cook-heard");
      if (!el) return;
      el.textContent = text;
      if (shell.current() !== "themi") say(text);
      clearTimeout(heardTimer);
      heardTimer = setTimeout(function () { el.textContent = ""; }, 6000);
    }
    function clip() {
      if (listening) { rec.stop(); return; }  // tapped, not held: the next tap sends it
      shown(true);
      if (label) label.textContent = "Listening\u2026 tap to send";
      rec = recordClip(function (blob, wrong) {
        shown(false);
        if (wrong) { trouble(TROUBLE[wrong]); report("clip: " + wrong); }
        if (!blob) return;
        mic.disabled = true;
        if (label) label.textContent = "Working it out\u2026";
        sayClip(blob).then(function () {
          mic.disabled = false;
          if (label && !listening) label.textContent = "Hold to talk";
        });
      });
    }
    function start() {
      var Now = recognizer();
      if (!Now) { if (canRecord()) clip(); return; }
      if (listening) return;
      try {
        rec = new Now();
        rec.lang = document.documentElement.lang || "en";
        rec.continuous = false;
        rec.interimResults = false;
        rec.maxAlternatives = 1;
        rec.onresult = function (e) {
          var said = e.results && e.results[0] && e.results[0][0] ? e.results[0][0].transcript : "";
          sayWords(String(said).trim());
        };
        rec.onend = function () { shown(false); };
        rec.onerror = function (e) {
          shown(false);
          var code = e && e.error;
          if (code === "no-speech") return;
          if (TROUBLE[code]) trouble(TROUBLE[code]);
          report("voice: " + code);
        };
        shown(true);
        rec.start();
      } catch (e) { shown(false); report("voice start: " + e); }
    }
    function letGo() {  // held: stop when let go; tapped: the recognizer stops after a phrase
      if (!held) return;
      held = false;
      if (rec && listening && Date.now() - downAt > 400) rec.stop();
    }
    mic.addEventListener("pointerdown", function (e) {
      e.preventDefault();  // F45c: no text selection, no callout, no focus dance
      try { mic.setPointerCapture(e.pointerId); } catch (ignored) { /* a synthetic press */ }
      held = true; downAt = Date.now(); start();
    });
    mic.addEventListener("pointerup", letGo);
    mic.addEventListener("pointercancel", function () {  // F45c: iOS took the press
      if (!held) return;
      held = false;
      if (rec && listening) rec.stop();
    });
    mic.addEventListener("pointerleave", letGo);
    mic.addEventListener("contextmenu", function (e) { e.preventDefault(); });
    mic.addEventListener("selectstart", function (e) { e.preventDefault(); });
    mic.addEventListener("click", function (e) { if (e.detail === 0) start(); });  // keyboard
  }

  // CK3: the chime's volume, kept for next time (a preference)
  document.addEventListener("change", function (event) {
    var t = event.target;
    if (!t.closest || !t.closest(".cook-chime")) return;
    var form = t.closest("form"), shown = main();
    if (shown) shown.dataset.chime = t.value;
    fetch(form.getAttribute("action"), {
      method: "POST", credentials: "same-origin", body: new URLSearchParams(new FormData(form)).toString(),
      headers: auth({ "Content-Type": "application/x-www-form-urlencoded" })
    }).then(function () {}, function () {});
  });

  // CK5: the company bar, kept live from the state: the scene, Themi's line, Ask Themi
  function company(state) {
    document.querySelectorAll(".session-scene").forEach(function (scene) {  // and the dock's face
      if (state.scene) scene.dataset.state = state.scene;
      if (state.phase) scene.dataset.phase = state.phase;  // F49f: the counter by phase
    });
    document.querySelectorAll('[data-live="line"]').forEach(function (line) {
      if (line.textContent !== state.line) line.textContent = state.line || "";
    });
    var list = document.querySelector(".cook-chat ol");
    var chat = state.chat || [];
    if (list && list.dataset.count !== String(chat.length)) {
      list.dataset.count = String(chat.length);
      list.textContent = "";
      chat.forEach(function (said) {
        var li = document.createElement("li");
        li.className = said.who;
        li.textContent = said.text;
        list.appendChild(li);
      });
      list.scrollTop = list.scrollHeight;
    }
  }
  function chatOpen(on) {
    if (on) shell.open("ask"); else if (shell.current() === "ask") shell.close();
  }
  document.addEventListener("sheetopen", function (event) {
    var here = event.detail === "steps" && document.querySelector(".cook-every-go.current");
    if (here) here.scrollIntoView({ block: "center" });
    var list = event.detail === "ask" && document.querySelector(".cook-chat ol");
    if (list) list.scrollTop = list.scrollHeight;
    soonest();
  });
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form.closest) return;
    if (form.closest(".cook-chat")) {
      event.preventDefault();
      var data = new URLSearchParams(new FormData(form)).toString();
      form.reset();
      fetch(form.getAttribute("action"), {
        method: "POST", body: data, credentials: "same-origin",
        headers: auth({ "Content-Type": "application/x-www-form-urlencoded", "X-Requested-With": "fetch" })
      }).then(function (r) { return r.ok ? r.json() : null; })
        .then(function (s) { if (s) redraw(s); }, function (e) { report("ask failed: " + e); });
    } else if (form.closest(".cook-spotify")) {
      event.preventDefault();
      var said = document.querySelector(".cook-spotify .session-spotify-said");
      var sent = new URLSearchParams(new FormData(form));
      sent.set("action", event.submitter && event.submitter.value ? event.submitter.value : "play");
      fetch(form.getAttribute("action"), {
        method: "POST", body: sent.toString(), credentials: "same-origin",
        headers: auth({ "Content-Type": "application/x-www-form-urlencoded", "X-Requested-With": "fetch" })
      }).then(function (r) { return r.ok ? r.json() : null; })
        .then(function (s) { if (said) said.textContent = s && s.said ? s.said : "That didn't reach Spotify. Try again in a moment."; },
              function () { if (said) said.textContent = "That didn't reach Spotify. Try again in a moment."; });
    }
  });

  // F47a: Shuffle, the chosen playlist in order or at random: kept, and Spotify told at once
  document.addEventListener("change", function (event) {
    var box = event.target;
    if (!box.closest || !box.matches('.session-spotify input[name="shuffle"][type="checkbox"]')) return;
    var form = box.closest("form");
    var said = form.parentNode.querySelector(".session-spotify-said");
    var data = new URLSearchParams(new FormData(form));
    data.set("action", "shuffle");
    data.set("shuffle", box.checked ? "on" : "off");
    fetch(form.getAttribute("action"), {
      method: "POST", body: data.toString(), credentials: "same-origin",
      headers: auth({ "Content-Type": "application/x-www-form-urlencoded", "X-Requested-With": "fetch" })
    }).then(function (r) {
      if (!r.ok) report("spotify shuffle answered " + r.status);
      return r.ok ? r.json() : null;
    }).then(function (s) { if (said && s && s.said) said.textContent = s.said; },
            function (e) { report("spotify shuffle failed: " + e); });
  });

  // CK5/CK14: the built-in mixes. Each kind (lofi, soft piano...) has a few tracks: one at
  // random to start, and Next plays another of the same kind. Nothing plays until they tap.
  // CK15a: a track with a mix (data-mix, no file) plays live through mix.js.
  function music() {
    var box = document.querySelector(".cook-music");
    if (!box) return;
    var audio = box.querySelector("audio"), play = box.querySelector(".session-play");
    var sound = box.querySelector("select[name=sound]"), volume = box.querySelector("input[type=range]");
    var next = box.querySelector(".cook-track-next");
    var kindName = box.querySelector('[data-live="track"]'), trackName = box.querySelector('[data-live="track-name"]');
    var playing = box.querySelector('[data-live="playing"]'), label = play.querySelector(".cook-play-label");
    var current = null, mix = null, live = null, started = false;
    var canMix = !!(window.themiMix && window.themiMix.supported);
    audio.volume = Number(volume.value) / 100;
    function save(fields) {
      fields.csrf = body.dataset.csrf;
      fetch("/session/music", {
        method: "POST", credentials: "same-origin",
        headers: auth({ "Content-Type": "application/x-www-form-urlencoded" }),
        body: new URLSearchParams(fields).toString()
      }).then(function () {}, function () {});
    }
    function tracks() {
      var list = box.querySelector('.cook-tracks[data-sound="' + sound.value + '"]');
      return list ? Array.prototype.slice.call(list.querySelectorAll("li")).filter(function (li) {
        return li.dataset.src || (li.dataset.mix && canMix);
      }) : [];
    }
    function isPlaying() { return live ? live.playing : !audio.paused; }
    function shown(on) {
      if (on && window.themiNowPlaying) {  // F49f: the lock screen's player
        var kind = sound.options[sound.selectedIndex].textContent;
        window.themiNowPlaying(box, current ? kind + " · " + current.textContent : kind, {
          play: function () { if (!isPlaying()) start(); },
          pause: function () { if (isPlaying()) { stop(); shown(false); } }
        });
      }
      label.textContent = on ? "Pause" : "Play";
      play.setAttribute("aria-pressed", on ? "true" : "false");
      box.classList.toggle("is-playing", on);
      if (on) started = true;
      if (playing) playing.textContent = on ? "Playing" : (started ? "Paused" : "Ready to play");
      document.querySelectorAll('[data-live="music"]').forEach(function (b) {  // the dock says so
        b.textContent = on ? sound.options[sound.selectedIndex].textContent + " on" : "Music";
      });
    }
    function stop() {
      if (live) { live.stop(); live = null; }
      audio.pause();
    }
    function start() {
      if (mix) {
        live = window.themiMix.play(mix, { volume: Number(volume.value) / 100 });
        shown(!!live);
        return;
      }
      audio.play().then(function () { shown(true); }, function () { shown(false); });
    }
    // set this track up (and play it, if something was playing or they asked)
    function load(li, andPlay) {
      stop();
      current = li;
      mix = null;
      if (li.dataset.mix) {
        try { mix = JSON.parse(li.dataset.mix); } catch (e) { mix = null; }
      } else {
        audio.src = li.dataset.src;
      }
      if (kindName) kindName.textContent = sound.options[sound.selectedIndex].textContent;
      if (trackName) trackName.textContent = li.textContent;
      if (andPlay) start(); else shown(false);
    }
    // another of this kind, never the one just playing (when there's more than one); to start,
    // the recipe's own mix if it has one (CK15b)
    function choose(andPlay, first) {
      var all = tracks();
      if (!all.length) return;
      var made = all.filter(function (li) { return li.dataset.made; });
      if (first && made.length) { load(made[0], andPlay); return; }
      var others = all.filter(function (li) { return li !== current; });
      var pool = others.length ? others : all;
      load(pool[Math.floor(Math.random() * pool.length)], andPlay);
    }

    // CK15b: a mix made for this recipe. On the first Play of a kind that has none, the
    // built-in track plays while it's made, then the mix takes over; Next asks for a fresh one
    // while the session may (the server says when it can't: null), else picks as before.
    var asked = {}, noMore = {}, waiting = false;
    function list() { return box.querySelector('.cook-tracks[data-sound="' + sound.value + '"]'); }
    function musical() { var l = list(); return !!(canMix && l && l.dataset.musical); }
    function ask(fresh, then) {
      var kind = sound.value;
      waiting = true;
      fetch("/session/cook/mix", {
        method: "POST", credentials: "same-origin",
        headers: auth({ "Content-Type": "application/x-www-form-urlencoded" }),
        body: new URLSearchParams({ csrf: body.dataset.csrf, kind: kind, fresh: fresh ? "1" : "0" }).toString()
      }).then(function (r) { return r.ok ? r.json() : null; })
        .then(function (answer) {
          waiting = false;
          var mix = answer && answer.mix;
          if (!mix) { noMore[kind] = true; then(null); return; }
          var l = box.querySelector('.cook-tracks[data-sound="' + kind + '"]');
          var li = l && l.querySelector('li[data-made="' + mix.id + '"]');
          if (l && !li) {
            li = document.createElement("li");
            li.dataset.made = String(mix.id);
            li.dataset.mix = JSON.stringify(mix.page);
            li.textContent = mix.name;
            l.insertBefore(li, l.firstChild);
          }
          then(kind === sound.value ? li : null);
        }, function () { waiting = false; then(null); });
    }
    choose(false, true);
    play.addEventListener("click", function () {
      if (isPlaying()) { stop(); shown(false); return; }
      start();
      var l = list();
      if (!musical() || asked[sound.value] || l.querySelector("li[data-made]")) return;
      asked[sound.value] = true;
      var startedWith = current;
      ask(false, function (li) {
        // still on the track that Play started, so nobody chose another meanwhile
        if (li && current === startedWith) load(li, isPlaying());
      });
    });
    next.addEventListener("click", function () {
      if (waiting) return;
      if (!musical() || noMore[sound.value]) { choose(true); return; }
      if (playing) playing.textContent = "Making another";
      ask(true, function (li) {
        if (li) load(li, true); else choose(true);
      });
    });
    sound.addEventListener("change", function () {
      var was = isPlaying();
      current = null;
      choose(was, true);
      save({ sound: sound.value });
    });
    volume.addEventListener("input", function () {
      audio.volume = Number(volume.value) / 100;
      if (live) live.setVolume(Number(volume.value) / 100);
    });
    volume.addEventListener("change", function () { save({ volume: volume.value }); });
    window.themiCook.music = { load: load, tracks: tracks, playing: isPlaying, player: function () { return live; } };
  }

  // CK14: "Cooking mixes" or "Spotify playlists"; the one they chose is kept on this device
  function moodTabs() {
    var tabs = Array.prototype.slice.call(document.querySelectorAll('.cook-mood-tabs [role="tab"]'));
    if (!tabs.length) return;
    function pick(tab, focus) {
      tabs.forEach(function (t) {
        var on = t === tab;
        t.setAttribute("aria-selected", on ? "true" : "false");
        t.tabIndex = on ? 0 : -1;
        var panel = document.getElementById(t.getAttribute("aria-controls"));
        if (panel) panel.hidden = !on;
      });
      if (focus) tab.focus();
      try { localStorage.setItem("themi_cook_mood", tab.id); } catch (e) { /* storage off */ }
    }
    tabs.forEach(function (tab, i) {
      tab.addEventListener("click", function () { pick(tab, false); });
      tab.addEventListener("keydown", function (e) {
        var step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
        if (step) { e.preventDefault(); pick(tabs[(i + step + tabs.length) % tabs.length], true); }
      });
    });
    var kept = null;
    try { kept = localStorage.getItem("themi_cook_mood"); } catch (e) { /* storage off */ }
    var first = tabs.filter(function (t) { return t.id === kept; })[0];
    if (first) pick(first, false);
  }

  // CK14: "Open in Spotify" goes to the chosen playlist; in Telegram, through Telegram, which
  // hands open.spotify.com to the Spotify app
  function spotifyLink() {
    var link = document.querySelector(".cook-spotify-open");
    if (!link) return;
    var which = document.querySelector('.cook-spotify select[name="uri"]');
    if (which) which.addEventListener("change", function () {
      var chosen = which.options[which.selectedIndex];
      if (chosen && chosen.dataset.link) link.href = chosen.dataset.link;
    });
    link.addEventListener("click", function (e) {
      var tg = window.themiMiniApp;
      if (!tg || !tg.inTelegram) return;
      e.preventDefault();
      tg.send("web_app_open_link", { url: link.href });
    });
  }

  var say = shell.say, railInView = shell.railInView;

  // CK12: an ingredient ticks the moment it's tapped; the post and the redraw follow
  function ticked(form) {
    var button = form.querySelector(".cook-amount");
    if (!button) return;
    var on = button.getAttribute("aria-pressed") !== "true";
    var n = form.querySelector("input[name=n]").value;
    document.querySelectorAll("form .cook-amount").forEach(function (b) {
      var f = b.closest("form");
      if (f && f.querySelector("input[name=n]").value === n) b.setAttribute("aria-pressed", on ? "true" : "false");
    });
    var card = document.querySelector(".cook-amounts");
    if (card) {
      var lines = card.querySelectorAll(".cook-amount").length;
      var count = card.querySelectorAll('.cook-amount[aria-pressed="true"]').length;
      document.querySelectorAll(".cook-added").forEach(function (el) { el.textContent = count + " of " + lines + " added"; });
    }
    folds();
  }

  // CK19: what's been added to this step, folded away by [Hide] or when the step changes,
  // never as it's ticked: no row moves under a finger
  function fold(hide) {
    document.querySelectorAll(".cook-uses li").forEach(function (li) {
      if (hide && li.querySelector('[aria-pressed="true"]')) li.dataset.folded = "1";
      else if (!hide) delete li.dataset.folded;
    });
    folds();
  }
  function folds() {
    document.querySelectorAll(".cook-uses").forEach(function (box) {
      var away = box.querySelectorAll("li[data-folded]").length;
      var ticks = box.querySelectorAll('li:not([data-folded]) [aria-pressed="true"]').length;
      var hide = box.querySelector('[data-fold="hide"]'), show = box.querySelector('[data-fold="show"]');
      hide.hidden = !ticks;
      hide.textContent = "Hide " + ticks + " added";
      show.hidden = !away;
      show.textContent = away + " added \u00b7 Show";
    });
  }
  // what a line opens under it (the pencil, "Might be out"): one at a time
  function under(button) {
    var on = !!button && button.getAttribute("aria-expanded") !== "true";
    document.querySelectorAll(".cook-under").forEach(function (b) {
      var open = on && b === button;
      b.setAttribute("aria-expanded", open ? "true" : "false");
      document.getElementById(b.getAttribute("aria-controls")).hidden = !open;
    });
  }
  document.addEventListener("click", function (event) {
    var t = event.target;
    if (!t.closest) return;
    var which = t.closest("[data-fold]");
    if (which) fold(which.dataset.fold === "hide");
    if (t.closest(".cook-under")) under(t.closest(".cook-under"));
  });
  document.addEventListener("sheetclose", function () { under(null); });

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form.closest || !form.closest("#cook, #cook-sheets")) return;
    event.preventDefault();
    if (form.matches(".cook-size, .cook-look")) { prefs(form, event.submitter); return; }
    if (form.matches(".cook-chime")) return;
    var what = form.querySelector("input[name=action]");
    if (what && what.value === "use") ticked(form);
    var sent = post(form, null, event.submitter);
    if (what && what.value === "note") {  // CF2: the sheet closes once it's sent
      sent.then(function (s) { if (s) { form.reset(); if (shell.current() === "note") shell.close(); } });
    } else if (what && what.value === "line_note") {
      sent.then(function (s) { if (s && s.ok !== false) { form.reset(); under(null); } });
    } else if (what && /^out_/.test(what.value)) {
      sent.then(function (s) { if (s) under(null); });
    } else if (form.matches(".cook-new-timer")) {
      sent.then(function (s) { if (s) { form.reset(); if (shell.current() === "timer") shell.close(); } });
    } else if (what && /^(stop|goto)$/.test(what.value)) shell.close();
  });

  // Swipe left for Next (or All done), right for Back.
  var startX = null, startY = null;
  document.addEventListener("touchstart", function (e) {
    // not on the rail, which scrolls sideways itself, nor in a sheet
    if (e.touches.length !== 1 || !e.target.closest || !e.target.closest(".cook-step")) { startX = null; return; }
    startX = e.touches[0].clientX; startY = e.touches[0].clientY;
  }, { passive: true });
  document.addEventListener("touchend", function (e) {
    if (startX === null) return;
    var dx = e.changedTouches[0].clientX - startX, dy = e.changedTouches[0].clientY - startY;
    startX = null;
    if (Math.abs(dx) < 60 || Math.abs(dy) > 50) return;
    var form = dx < 0
      ? document.querySelector('form[data-move="next"], form[data-move="finish"]')
      : document.querySelector('form[data-move="back"]');
    if (form) post(form);
  }, { passive: true });

  // CK11: [Full screen] is the shell's (shell.js); the wake lock is taken again after it
  ["fullscreenchange", "webkitfullscreenchange"].forEach(function (name) {
    document.addEventListener(name, function () { hold(); });
  });

  var lock = null;
  function awake(on) { // CK12: the menu says so, only while the lock holds
    var note = document.querySelector(".cook-awake");
    if (note) note.hidden = !on;
  }
  function hold() { // keep the screen on, where the browser offers it
    if (!("wakeLock" in navigator) || document.visibilityState !== "visible") return;
    navigator.wakeLock.request("screen").then(function (l) {
      lock = l;
      awake(true);
      if (l && l.addEventListener) l.addEventListener("release", function () { awake(false); });
    }, function () { awake(false); });
  }

  window.themiCook = window.themiCook || {};
  window.themiCook.alerts = alerts;
  window.themiCook.chatOpen = chatOpen;
  window.themiCook.setupVoice = setupVoice;
  window.themiCook.sayWords = sayWords;
  window.themiCook.post = post;
  window.themiCook.poll = poll;
  window.themiCook.view = view;
  window.themiCook.auth = auth;
  window.themiCook.report = report;
  window.themiCook.now = function () { return Date.now() + offset; };
  window.themiCook.say = say;

  document.addEventListener("visibilitychange", function () { hold(); if (document.visibilityState === "visible") poll(); });
  hold();
  drawnAgain(true);
  setupVoice();
  music();
  moodTabs();
  spotifyLink();
  alerts();
  tick();
  setInterval(tick, 1000);
  setInterval(poll, POLL);
})();

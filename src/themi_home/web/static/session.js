// BD3a: the body double session page. The server is the truth: every 5 seconds the page
// asks /session/state, and when what it shows has changed ("drawn"), it fetches its regions
// again from /session/view. The timer counts in between from the server's times. BD6a: the
// sheets and the redraw in place are shell.js's, shared with the cook screen.
(function () {
  "use strict";
  var body = document.body;
  var POLL = 5000;
  var shell = window.themiShell;
  // Bug 2026-11-07: Telegram's in-app browser may not keep cookies, so the page carries its
  // session in a header, and reloads itself with a fresh one-time ticket.
  // Only the session the server drew this page for: its CSRF token is that session's (an
  // old one kept in the browser made every tap fail).
  var session = body.dataset.session || "";
  try { sessionStorage.removeItem("themi_session"); } catch (e) { /* storage off */ }
  if (location.search.indexOf("ticket=") !== -1) history.replaceState(null, "", "/session" + location.hash);

  // Problems in the page itself go to the server's log (Telegram's browser shows nothing).
  var reported = 0;
  function report(what) {
    if (reported++ > 20) return;
    try {
      fetch("/session/report", { method: "POST", credentials: "same-origin", body: String(what).slice(0, 500),
        headers: auth({ "Content-Type": "text/plain" }) }).then(function () {}, function () {});
    } catch (e) { /* nothing more to do */ }
  }
  window.addEventListener("error", function (e) {
    report("error: " + e.message + " at " + (e.filename || "").split("/").pop() + ":" + e.lineno);
  });
  window.addEventListener("unhandledrejection", function (e) { report("rejection: " + e.reason); });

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
  var offset = 0; // server time minus this browser's time, in ms

  function signIn() {
    var hash = new URLSearchParams(location.hash.slice(1));
    var data = hash.get("tgWebAppData");
    var help = document.getElementById("sign-in-help");
    if (!data) {  // CK11: a plain browser (the kitchen tablet): how to sign in, not "Opening…"
      var opening = document.getElementById("signing-in");
      if (opening) opening.hidden = true;
      if (help) help.hidden = false;
      return;
    }
    fetch("/session/telegram", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ init_data: data }).toString(),
      credentials: "same-origin"
    }).then(function (r) { return r.ok ? r.json() : null; })
      .then(function (t) {
        if (t && t.ticket) location.replace("/session?ticket=" + encodeURIComponent(t.ticket) + location.hash);
        else if (help) help.hidden = false;
      }, function () { if (help) help.hidden = false; });
  }

  function two(n) { return (n < 10 ? "0" : "") + n; }
  function words(ms) {
    var s = Math.max(0, Math.round(ms / 1000));
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    return h ? h + ":" + two(m) + ":" + two(s % 60) : m + ":" + two(s % 60);
  }

  function tick() {
    var now = Date.now() + offset, big = "";
    document.querySelectorAll("[data-timer]").forEach(function (el) {
      var down = el.dataset.timer === "down";
      el.textContent = words(down ? Date.parse(el.dataset.to) - now : now - Date.parse(el.dataset.from));
      if (down) big = el.textContent;
    });
    var over = document.querySelector(".session-over");  // in sight over an open sheet
    if (over) over.textContent = big;
  }

  function main() { return document.querySelector("#session[data-id]"); }

  function view() {
    return fetch("/session/view", { credentials: "same-origin", cache: "no-store", headers: auth() })
      .then(function (r) {
        if (r.status === 204) { reload(); return null; }
        return r.ok ? r.text() : null;
      })
      .then(function (html) {
        if (html === null || html === undefined) return;
        shell.redraw(html);
        picture();
        shell.railInView();
        tick();
      }, function (e) { report("view failed: " + e); });
  }

  function redraw(state) {
    var showing = main();
    if (!state.active) { if (showing) reload(); return; }  // it ended; "no session" stays put
    if (!showing || state.kind === "cooking") { reload(); return; }
    offset = Date.parse(state.now) - Date.now();
    looks(state);
    company(state);
    if (state.drawn !== showing.dataset.drawn) view();
  }

  // what the server doesn't draw again: the scene, Themi's line, the break's chat
  function company(state) {
    document.querySelectorAll(".session-scene").forEach(function (scene) {  // and the dock's face
      scene.dataset.mode = state.mode;
      scene.dataset.phase = state.phase;
      scene.dataset.state = state.scene;
    });
    document.querySelectorAll('[data-live="line"]').forEach(function (line) {
      if (line.textContent !== state.line) line.textContent = state.line;
    });
    drawChat(state);
  }

  // A- and A+ and the look, kept as their settings; the page follows the state
  function looks(state) {
    body.dataset.theme = state.view.theme;
    body.dataset.textSize = String(state.view.text_size);
    document.documentElement.dataset.textSize = String(state.view.text_size);
  }

  // BD4b: the step's picture, a soft placeholder while it's made, or the text alone
  function picture() {
    var figure = document.querySelector(".session-picture");
    if (!figure) return;
    var img = figure.querySelector("img"), url = figure.dataset.url;
    if (!url) { img.hidden = true; img.removeAttribute("src"); delete img.dataset.url; return; }
    if (img.dataset.url === url) return;
    img.dataset.url = url;
    fetch(url, { credentials: "same-origin", headers: auth() })
      .then(function (r) { return r.ok ? r.blob() : null; })
      .then(function (b) {
        if (b && img.dataset.url === url) { img.src = URL.createObjectURL(b); img.hidden = false; }
      }, function () {});
  }

  // BD3b: chat on the page during a sprint's break; the countdown stays over it
  function drawChat(state) {
    if (state.phase !== "break" && shell.current() === "ask") shell.close();
    var list = document.querySelector(".session-chat ol"), chat = state.chat || [];
    if (!list || list.dataset.said === JSON.stringify(chat)) return;
    list.dataset.said = JSON.stringify(chat);
    list.textContent = "";
    chat.forEach(function (line) {
      var li = document.createElement("li");
      li.className = line.who;
      li.textContent = line.text;
      list.appendChild(li);
    });
    list.scrollTop = list.scrollHeight;
  }
  document.addEventListener("sheetopen", function (event) {
    var list = event.detail === "ask" && document.querySelector(".session-chat ol");
    if (list) list.scrollTop = list.scrollHeight;
    tick();
  });

  function onChat(event) {
    var form = event.target;
    if (!form.closest || !form.closest(".session-chat")) return false;
    event.preventDefault();
    var data = new URLSearchParams(new FormData(form)).toString();
    form.reset();
    fetch(form.getAttribute("action"), {
      method: "POST", body: data, credentials: "same-origin",
      headers: auth({ "Content-Type": "application/x-www-form-urlencoded", "X-Requested-With": "fetch" })
    }).then(function (r) { return r.ok ? r.json() : null; })
      .then(function (s) { if (s) redraw(s); }, function () {});
    return true;
  }

  function poll() {
    fetch("/session/state", { credentials: "same-origin", cache: "no-store", headers: auth() })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (s) { if (s) redraw(s); }, function () {});
  }

  function onRedo(event) {
    var form = event.target;
    if (!form.closest || !form.closest(".session-redo")) return false;
    event.preventDefault();
    var data = new URLSearchParams(new FormData(form)).toString();
    form.reset();
    shell.close();
    shell.say("Drawing it again.");
    fetch(form.getAttribute("action"), {
      method: "POST", body: data, credentials: "same-origin",
      headers: auth({ "Content-Type": "application/x-www-form-urlencoded", "X-Requested-With": "fetch" })
    }).then(function () {}, function () {});
    return true;
  }

  // F34i, bug 2026-11-08: My Spotify. A plain form post carried no session header, so in
  // Telegram the page reloaded, nothing played and the playlist went back to the first.
  function onSpotify(event) {
    var form = event.target;
    if (!form.closest || !form.closest(".session-spotify")) return false;
    event.preventDefault();
    var data = new URLSearchParams(new FormData(form));
    var tapped = event.submitter;
    data.set("action", tapped && tapped.value ? tapped.value : "play");
    var said = form.parentNode.querySelector(".session-spotify-said");
    var buttons = form.querySelectorAll("button");
    for (var i = 0; i < buttons.length; i++) buttons[i].disabled = true;
    function done(text) {
      for (var j = 0; j < buttons.length; j++) buttons[j].disabled = false;
      if (said) said.textContent = text;
    }
    fetch(form.getAttribute("action"), {
      method: "POST", body: data.toString(), credentials: "same-origin",
      headers: auth({ "Content-Type": "application/x-www-form-urlencoded", "X-Requested-With": "fetch" })
    }).then(function (r) {
      if (!r.ok) report("spotify " + data.get("action") + " answered " + r.status);
      return r.ok ? r.json() : null;
    }).then(function (s) {
      done(s && s.said ? s.said : "That didn't reach Spotify. Try again in a moment.");
      if (s && s.active) redraw(s);
    }, function (e) { done("That didn't reach Spotify. Try again in a moment."); report("spotify failed: " + e); });
    return true;
  }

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

  // A-, A+ and the look, from the menu
  function onLook(event) {
    var form = event.target;
    if (!form.matches || !form.matches(".session-look")) return false;
    event.preventDefault();
    var data = new URLSearchParams(new FormData(form)), tapped = event.submitter;
    if (tapped && tapped.name) data.set(tapped.name, tapped.value);
    send(form, data, "look");
    return true;
  }

  function send(form, data, what) {
    return fetch(form.getAttribute("action"), {
      method: "POST", body: data.toString(), credentials: "same-origin",
      headers: auth({ "Content-Type": "application/x-www-form-urlencoded", "X-Requested-With": "fetch" })
    }).then(function (r) {
      if (!r.ok) report(what + " answered " + r.status);
      return r.ok ? r.json() : null;
    }).then(function (s) { if (s) { shell.say(s.said); redraw(s); } return s; },
            function (e) { report(what + " failed: " + e); });
  }

  function onSubmit(event) {
    if (onChat(event) || onRedo(event) || onSpotify(event) || onLook(event)) return;
    var form = event.target;
    if (!form.closest || !form.closest("#session, #session-sheets")) return;
    event.preventDefault();
    var mode = form.querySelector("input[name=mode]");
    if (form.closest(".sheet")) shell.close();
    if (mode && mode.value === "guided") shell.say("Working out the steps\u2026");
    send(form, new URLSearchParams(new FormData(form)), "tap " + form.dataset.move);
  }

  // BD5a: the built-in loop; nothing plays until they tap Play (browsers insist anyway)
  function music() {
    var box = document.querySelector(".session-music");
    if (!box) return;
    var audio = box.querySelector("audio"), play = box.querySelector(".session-play");
    var sounds = box.querySelectorAll(".session-sounds button"), volume = box.querySelector("input[type=range]");
    function sound() { return box.querySelector('.session-sounds [aria-pressed="true"]'); }
    audio.volume = Number(volume.value) / 100;
    function save(fields) {
      fields.csrf = body.dataset.csrf;
      fetch("/session/music", {
        method: "POST", credentials: "same-origin",
        headers: auth({ "Content-Type": "application/x-www-form-urlencoded" }),
        body: new URLSearchParams(fields).toString()
      }).then(function () {}, function () {});
    }
    function shown(on) {
      play.textContent = on ? "Pause" : "Play";
      play.setAttribute("aria-pressed", on ? "true" : "false");
      document.querySelectorAll('[data-live="music"]').forEach(function (b) {  // the dock says so
        b.textContent = on ? sound().textContent + " on" : "Music";
      });
      if (on && window.themiNowPlaying) {  // F49f: the lock screen's player
        window.themiNowPlaying(box, sound().textContent, {
          play: function () { if (audio.paused) audio.play().then(function () { shown(true); }, function () {}); },
          pause: function () { audio.pause(); shown(false); }
        });
      }
    }
    play.addEventListener("click", function () {
      if (audio.paused) {
        audio.play().then(function () { shown(true); save({ played: "1" }); }, function () { shown(false); });
      }
      else { audio.pause(); shown(false); }
    });
    sounds.forEach(function (button) {
      button.addEventListener("click", function () {
        var playing = !audio.paused;
        sounds.forEach(function (b) { b.setAttribute("aria-pressed", b === button ? "true" : "false"); });
        audio.src = button.dataset.src;
        if (playing) audio.play().then(function () { shown(true); }, function () { shown(false); });
        save(playing ? { sound: button.value, played: "1" } : { sound: button.value });
      });
    });
    volume.addEventListener("input", function () { audio.volume = Number(volume.value) / 100; });
    volume.addEventListener("change", function () { save({ volume: volume.value }); });
  }

  var lock = null;
  function hold() { // keep the screen on, where the browser offers it
    if (!("wakeLock" in navigator) || document.visibilityState !== "visible") return;
    navigator.wakeLock.request("screen").then(function (l) { lock = l; }, function () {});
  }

  if (body.dataset.signedIn !== "1") { signIn(); return; }
  if (body.dataset.now) offset = Date.parse(body.dataset.now) - Date.now();
  document.addEventListener("submit", onSubmit);
  document.addEventListener("visibilitychange", function () { hold(); if (document.visibilityState === "visible") poll(); });
  hold();
  music();
  tick();
  picture();
  shell.railInView();
  setInterval(tick, 1000);
  poll();  // now: the page is open, so its questions stay on it (CK13)
  window.themiSession = { poll: poll, view: view };
  setInterval(poll, POLL);
})();

// The wall (WL2, WL3).
// - When a part can't be refreshed, the last good screen stays and says when it was last
//   brought up to date ("Updated 7:40 PM"). The next good refresh clears it.
// - The timeline's blocks are placed from their data- attributes (the site's policy allows
//   no inline styles), and the "now" line moves through the day between refreshes.
// - WM1, WM2: how things move is wall-motion.js's. Everything here is done at once, as if
//   nothing moved, and works the same without it.
(function () {
  "use strict";
  var motion = window.themiWallMotion || null;
  function stale(on) {
    var note = document.getElementById("wall-stale");
    if (!note) return;
    if (on) {
      var stamp = document.querySelector(".wall-stamp");
      note.querySelector("span").textContent = stamp ? stamp.getAttribute("data-at") : "";
    }
    note.hidden = !on;
  }

  function place(root) {
    root.querySelectorAll("[data-x]").forEach(function (el) {
      el.style.left = el.getAttribute("data-x") + "%";
    });
    root.querySelectorAll("[data-w]").forEach(function (el) {
      el.style.width = el.getAttribute("data-w") + "%";
    });
    // F64h: the day planner, down the screen: top and height, and overlaps side by side
    root.querySelectorAll("[data-y]").forEach(function (el) {
      el.style.top = el.getAttribute("data-y") + "%";
    });
    root.querySelectorAll("[data-h]").forEach(function (el) {
      el.style.height = el.getAttribute("data-h") + "%";
    });
    root.querySelectorAll("[data-cols]").forEach(function (el) {
      var cols = Number(el.getAttribute("data-cols")) || 1;
      var col = Number(el.getAttribute("data-col")) || 0;
      el.style.left = (col * 100) / cols + "%";
      el.style.width = 100 / cols + "%";
    });
    root.querySelectorAll("[data-lanes]").forEach(function (el) {
      var lanes = Number(el.getAttribute("data-lanes")) || 1;
      var lane = Number(el.getAttribute("data-lane")) || 0;
      if (lanes > 1) {
        el.style.top = (lane * 100) / lanes + "%";
        el.style.height = 100 / lanes + "%";
      }
    });
  }

  function tick() {
    var today = document.querySelector(".wall-today[data-start]");
    if (!today) return;
    var start = Date.parse(today.getAttribute("data-start"));
    var end = Date.parse(today.getAttribute("data-end"));
    var at = Math.min(Math.max((Date.now() - start) / (end - start), 0), 1) * 100;
    var line = today.querySelector(".tl-now");
    if (line) line.style.left = at + "%";
    today.querySelectorAll(".tl-past").forEach(function (el) { el.style.width = at + "%"; });
  }

  function tickPlanner() {  // F64h: today's planner keeps its now line moving too
    var day = document.querySelector(".pl[data-start]");
    var line = day && day.querySelector(".pl-now");
    if (!line) return;
    var start = Date.parse(day.getAttribute("data-start"));
    var end = Date.parse(day.getAttribute("data-end"));
    var at = Math.min(Math.max((Date.now() - start) / (end - start), 0), 1) * 100;
    line.style.top = at + "%";
    day.querySelectorAll(".pl-past").forEach(function (el) { el.style.height = at + "%"; });
  }

  // WL5a: a view slides up into #wall-view. Close, a tap on the dimmed screen, or its
  // data-close-after seconds without a touch empty it again.
  var idle = null;
  // F66e (bug #293): anything posted from a view (a task moved to someone, reordered,
  // edited, ticked) reloads the columns when the view closes, so nothing is left stale.
  var viewChanged = false;
  document.addEventListener("htmx:afterRequest", function (event) {
    var source = event.detail && event.detail.elt;
    var verb = event.detail && event.detail.requestConfig && event.detail.requestConfig.verb;
    if (source && source.closest && source.closest("#wall-view") && verb && verb !== "get") {
      viewChanged = true;
    }
  });
  function closeView(atOnce) {
    var view = document.getElementById("wall-view");
    var was = view && motion && !atOnce ? motion.viewNow(view) : null;
    if (view) view.innerHTML = "";
    if (was) motion.viewLeft(was);  // a copy of it shrinks back to where it came from
    if (idle) { clearTimeout(idle); idle = null; }
    if (viewChanged && window.htmx) {
      viewChanged = false;
      window.htmx.trigger(document.body, "wall-refresh");
    }
  }
  function watchView() {
    if (idle) clearTimeout(idle);
    var sheet = document.querySelector("#wall-view .wall-sheet");
    if (!sheet) { idle = null; return; }
    // F60e: "0" is a body double session going on: it stays until closed by hand.
    if (sheet.getAttribute("data-close-after") === "0") { idle = null; return; }
    // WL12: the phone's People tab is a person's page; it stays while the tab does
    if (onPhone() && tabNow() === "people" && sheet.classList.contains("wall-page")) {
      idle = null;
      return;
    }
    var seconds = Number(sheet.getAttribute("data-close-after")) || 120;
    idle = setTimeout(function () { closeView(); }, seconds * 1000);
  }
  document.addEventListener("click", function (event) {
    if (event.target.closest && event.target.closest("[data-close]")) closeView();
  });
  document.addEventListener("pointerdown", function () { if (idle) watchView(); });

  // F59g (idea #257): the Talk sheet's mic, only where the frame can record. A tap starts,
  // a second (or 30 s) stops and sends the clip; the answer replaces the sheet.
  // F60d (idea #264): it says what it's doing: listening (red, a stop square, "Send", a
  // pulsing dot and the seconds), working ("Working it out…") and what went wrong. Cancel
  // throws a clip away.
  var LIMIT = 30;
  var recorder = null, cancelled = false, counting = null, busy = false;
  function canRecord() {
    return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);
  }
  function showMics(root) {
    showCameras(root);
    if (!canRecord()) return;
    root.querySelectorAll("[data-talk-mic]").forEach(function (b) { b.hidden = false; });
  }
  function talkStatus(text, kind) {
    var line = document.querySelector("[data-talk-status]");
    if (!line) return;
    line.textContent = text;
    line.className = "talk-status" + (kind ? " " + kind : "");
  }
  function mmss(seconds) {
    return Math.floor(seconds / 60) + ":" + ("0" + (seconds % 60)).slice(-2);
  }
  function micState(button, state) {
    var form = button.closest("form");
    var words = button.querySelector(".talk-mic-words");
    var cancel = form && form.querySelector("[data-talk-cancel]");
    button.classList.toggle("on", state === "listening");
    button.classList.toggle("busy", state === "working");
    button.disabled = state === "working";
    button.setAttribute("aria-pressed", state === "listening" ? "true" : "false");
    button.setAttribute("aria-label", state === "listening" ? "Send: tap when you're done"
      : state === "working" ? "Working it out" : "Talk: tap to start, tap again to send");
    if (words) words.textContent = state === "listening" ? "Send" : "Talk";
    if (cancel) cancel.hidden = state !== "listening";
    if (form) {
      form.querySelectorAll("input[name=text], button.primary").forEach(function (el) {
        el.disabled = state !== "idle";
      });
    }
  }
  function listening(seconds) {
    var left = LIMIT - seconds;
    talkStatus("Listening… tap Send when you're done · " +
      (left <= 5 ? left + " s left" : mmss(seconds) + " of " + mmss(LIMIT)), "listening");
  }
  function missed() {
    talkStatus("I didn't catch that. Try again, or type it.", "missed");
  }
  function sendClip(button, blob) {
    var form = new FormData();
    form.append("member", button.getAttribute("data-member"));
    form.append("audio", blob, "clip.webm");
    form.append("reply_to", replyingTo());
    busy = true;
    micState(button, "working");
    talkStatus("Working it out…", "working");
    postTalk("/wall/say", form).catch(function () {
      busy = false;
      micState(button, "idle");
      missed();
    });
  }
  // A clip or a picture, sent; the sheet that comes back takes this one's place.
  function postTalk(url, form) {
    var token = (JSON.parse(document.body.getAttribute("hx-headers") || "{}"))["X-CSRF-Token"] || "";
    return fetch(url, { method: "POST", body: form, headers: { "X-CSRF-Token": token, "HX-Request": "true" } })
      .then(function (r) {
        if (!r.ok) throw new Error("refused " + r.status);
        return r.text();
      })
      .then(function (html) {
        busy = false;
        var view = document.getElementById("wall-view");
        if (!view) return;
        var was = motion && motion.viewNow(view);
        view.innerHTML = html;
        if (motion) motion.viewSwapped(view, was, null);
        if (window.htmx) window.htmx.process(view);
        showMics(view);
        talkSheetIn();  // F82b (bug #333): no htmx swap here, so do what one does
      });
  }

  // CH6: the camera, where there is one: the picture goes at once, with the box's words.
  var cameras = null;
  function showCameras(root) {
    var found = root.querySelectorAll("[data-talk-camera]");
    if (!found.length || !navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) return;
    cameras = cameras || navigator.mediaDevices.enumerateDevices().then(function (all) {
      return all.some(function (d) { return d.kind === "videoinput"; });
    }).catch(function () { return false; });
    cameras.then(function (any) { found.forEach(function (el) { el.hidden = !any; }); });
  }
  function smaller(file) {  // a camera's picture is bigger than Themi takes
    if (!window.createImageBitmap) return Promise.resolve(file);
    return createImageBitmap(file).then(function (image) {
      var scale = Math.min(1, 2048 / Math.max(image.width, image.height));
      var canvas = document.createElement("canvas");
      canvas.width = Math.round(image.width * scale);
      canvas.height = Math.round(image.height * scale);
      canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
      return new Promise(function (done) {
        canvas.toBlob(function (blob) { done(blob || file); }, "image/jpeg", 0.85);
      });
    }).catch(function () { return file; });
  }
  document.addEventListener("change", function (event) {
    var input = event.target;
    if (!input.closest || !input.closest("[data-talk-camera]") || !input.files.length) return;
    var words = document.getElementById("wall-talk");
    talkStatus("Sending the picture…", "working");
    smaller(input.files[0]).then(function (picture) {
      var form = new FormData();
      form.append("member", input.getAttribute("data-member"));
      form.append("text", words ? words.value : "");
      form.append("reply_to", replyingTo());
      form.append("pictures", picture, "picture.jpg");
      return postTalk("/wall/show", form);
    }).catch(function () { talkStatus("That didn't go through. Try again in a moment.", "missed"); });
  });

  // CH6: which line is meant, and a picture at full size.
  function replyingTo() {
    var held = document.querySelector(".talk-form input[name=reply_to]");
    return held ? held.value : "";
  }
  function reply(id, quote) {
    var form = document.querySelector(".talk-form");
    if (!form) return;
    form.querySelector("input[name=reply_to]").value = id;
    var line = form.querySelector("[data-talk-replying]");
    line.querySelector("span").textContent = quote ? "Replying to “" + quote + "”" : "Replying";
    line.hidden = !id;
  }
  document.addEventListener("click", function (event) {
    if (!event.target.closest) return;
    var line = event.target.closest("[data-talk-reply]");
    if (line) {
      reply(line.getAttribute("data-talk-reply"), line.getAttribute("data-quote"));
      var box = document.getElementById("wall-talk");
      if (box) box.focus();
    }
    if (event.target.closest("[data-talk-noreply]")) reply("", "");
    var picture = event.target.closest("[data-talk-picture]");
    if (picture) picture.classList.toggle("full");
  });
  document.addEventListener("htmx:beforeSwap", function (event) {
    // the poll waits while someone looks at a picture
    var log = document.querySelector(".talk-log");
    if (log && event.detail.target === log && log.querySelector(".talk-picture.full")) {
      event.detail.shouldSwap = false;
    }
  });
  document.addEventListener("click", function (event) {
    var cancel = event.target.closest && event.target.closest("[data-talk-cancel]");
    if (cancel) {
      event.preventDefault();
      if (recorder) { cancelled = true; recorder.stop(); }
      return;
    }
    var button = event.target.closest && event.target.closest("[data-talk-mic]");
    if (!button) return;
    event.preventDefault();
    if (busy) return;
    if (recorder) { recorder.stop(); return; }
    navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
      var chunks = [], seconds = 0;
      cancelled = false;
      recorder = new MediaRecorder(stream);
      recorder.ondataavailable = function (e) { if (e.data.size) chunks.push(e.data); };
      recorder.onstop = function () {
        stream.getTracks().forEach(function (t) { t.stop(); });
        if (counting) { clearInterval(counting); counting = null; }
        var type = recorder.mimeType || "audio/webm";
        recorder = null;
        micState(button, "idle");
        if (cancelled) { talkStatus("", ""); return; }
        if (chunks.length) sendClip(button, new Blob(chunks, { type: type }));
        else missed();
      };
      recorder.start();
      micState(button, "listening");
      listening(0);
      counting = setInterval(function () {
        seconds += 1;
        if (seconds >= LIMIT) { if (recorder) recorder.stop(); return; }
        listening(seconds);
      }, 1000);
    }).catch(function () {
      talkStatus("The frame didn't let Themi use the microphone. Typing works.", "missed");
      button.hidden = true;
    });
  });
  document.addEventListener("htmx:afterSwap", function (event) { showMics(event.target); });

  // F80c (bugs #326, #327): Send empties the box at once and keeps the finger's place in it;
  // the exchange opens at its newest line and follows each new one, unless they've scrolled
  // up to read (then it stays put until they come back down).
  var talkTyping = false, talkAtFoot = true;
  function talkLog() { return document.querySelector(".talk-log"); }
  function atFoot(log) {
    var line = log.querySelector(".talk-line");
    var room = line ? line.getBoundingClientRect().height : 48;
    return log.scrollHeight - log.scrollTop - log.clientHeight <= room;
  }
  function toFoot() {
    var log = talkLog();
    if (log) log.scrollTop = log.scrollHeight;
  }
  document.addEventListener("htmx:beforeRequest", function (event) {
    var form = event.detail.elt;
    if (!form || !form.classList || !form.classList.contains("talk-form")) return;
    var box = form.querySelector("#wall-talk");
    if (box) { box.value = ""; talkTyping = true; }
  });
  document.addEventListener("htmx:beforeSwap", function (event) {
    var log = talkLog();
    if (log && event.detail.target === log) talkAtFoot = atFoot(log);
  });
  document.addEventListener("htmx:afterSwap", function (event) {
    var log = talkLog();
    if (!log) return;
    if (event.target === log) {
      if (talkAtFoot) toFoot();
    } else if (event.target.contains(log)) {  // the sheet, opened or after a Send
      talkSheetIn();
    }
  });
  // The Talk sheet was put in, by htmx or by the mic's own fetch (F82b): its newest line
  // shows, and the next poll follows it.
  function talkSheetIn() {
    if (!talkLog()) return;
    toFoot();
    talkAtFoot = true;
    var box = document.getElementById("wall-talk");
    if (box && talkTyping) box.focus();
    talkTyping = false;
  }

  // F60e (idea #263): the body double's timer counts between the server's redraws (from
  // its end or start and the server's now), and a finished session closes after 10 s.
  var skew = 0;
  function focusTimers() {
    document.querySelectorAll(".focus-timer[data-timer]").forEach(function (el) {
      var now = el.getAttribute("data-now");
      if (now && !el.hasAttribute("data-skew")) {
        skew = Date.parse(now) - Date.now();
        el.setAttribute("data-skew", "1");
      }
      var at = Date.now() + skew;
      var down = el.getAttribute("data-timer") === "down";
      var mark = Date.parse(el.getAttribute(down ? "data-to" : "data-from"));
      if (isNaN(mark)) return;
      var s = Math.max(0, Math.round((down ? mark - at : at - mark) / 1000));
      var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
      el.textContent = (h ? h + ":" + ("0" + m).slice(-2) : m) + ":" + ("0" + sec).slice(-2);
    });
  }
  setInterval(focusTimers, 1000);
  var ending = null;
  document.addEventListener("htmx:afterSwap", function () {
    if (document.querySelector("#wall-view [data-focus-finished], #wall-view [data-focus-over]")) {
      if (!ending) ending = setTimeout(function () { ending = null; closeView(); }, 10000);
      stopMusic();  // the session's over: its loop stops with it
    }
    // Closed by hand and then ended elsewhere: the columns' redraw has no chip left.
    if (!document.querySelector(".wall-focus-chip, #wall-view [data-focus-running]")) stopMusic();
    musicShown();
  });

  // WA2: the alerts. Each countdown ticks every second between the 15-second polls, from
  // the server's now (data-now) and never the frame's own clock; the wall dims under them.
  var alertSkew = 0, dueAsked = [];
  function clockText(s) {
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
    return (h ? h + ":" + ("0" + m).slice(-2) : m) + ":" + ("0" + sec).slice(-2);
  }
  function alertsSeen() {
    var list = document.querySelector(".wall-alert-list[data-now]");
    if (list && !list.hasAttribute("data-skew")) {
      alertSkew = Date.parse(list.getAttribute("data-now")) - Date.now();
      list.setAttribute("data-skew", "1");
    }
    var showing = !!document.querySelector("#wall-alerts .wall-alert");
    if (showing !== document.body.classList.contains("alerting")) {
      var dim = function () { document.body.classList.toggle("alerting", showing); };
      if (motion) motion.dim(dim, showing ? motion.times.alert : motion.times.lift);
      else dim();
    }
    if (!showing && lifting) return;  // WM1: its strip lifts away, then the wall comes back up
    if (!showing || (tucked() && alertMarks().some(function (m) { return tuckedWith.indexOf(m) < 0; }))) {
      tuck(false);  // nothing left, or a new alert or state: front and centre again
    }
  }
  function alertsTick() {
    alertsSeen();
    var at = Date.now() + alertSkew;
    document.querySelectorAll("#wall-alerts [data-count][data-to]").forEach(function (el) {
      var mark = Date.parse(el.getAttribute("data-to"));
      if (isNaN(mark)) return;
      var up = el.getAttribute("data-count") === "up";
      var s = Math.max(0, Math.floor((up ? at - mark : mark - at) / 1000));
      el.textContent = (up ? "+" : "") + clockText(s);
      // A countdown that's just reached 0:00 asks for the alerts now, not on the next
      // 15-second poll, so a timer goes off on time (once for each end).
      if (!up && at >= mark + 1000 && at - mark < 60000 && dueAsked.indexOf(mark) < 0) {
        dueAsked.push(mark);
        if (window.htmx) window.htmx.trigger("#wall-alerts", "wall-due");
      }
    });
    // bug #287 (WA5): the bar is the time left, emptying towards its end
    document.querySelectorAll("#wall-alerts [data-bar-from][data-bar-to]").forEach(function (el) {
      var from = Date.parse(el.getAttribute("data-bar-from"));
      var to = Date.parse(el.getAttribute("data-bar-to"));
      if (isNaN(from) || isNaN(to) || to <= from) return;
      el.style.width = Math.min(Math.max((to - at) / (to - from), 0), 1) * 100 + "%";
    });
  }
  setInterval(alertsTick, 1000);

  // F84: a timer set, moved or stopped on the oven or the cook screen shows here within a few
  // seconds: a short mark of the kitchen's timers is asked for, and the alerts when it changes.
  // F103e (bug #361): with it comes a mark of the tasks and routines. One changed in chat is on
  // the open wall, and on the person's page over it, within seconds. The wall's own taps draw
  // their answer themselves, so the mark after one is only kept (that also leaves its Undo up).
  var kitchenMark = null, marking = false, dayMark = null, ownChanges = 0;
  document.addEventListener("htmx:afterRequest", function (event) {
    var sent = event.detail && event.detail.requestConfig;
    if (!sent || !sent.verb || sent.verb === "get") return;
    if (/^\/wall\/talk/.test(sent.path || "")) return;  // asked for in words, like any chat
    ownChanges += 1;
    dayMark = null;
  });
  function midChange() {  // something a fresh page would take away: it waits for the next mark
    return !!(held || document.querySelector(
      "#wall-columns [data-undo-for], #wall-columns .wall-who, #wall-columns .wall-ask, " +
      "#wall-view [data-undo-for], #wall-view .wall-who, #wall-view .sheet-ask, #wall-view .wall-edit"));
  }
  function dayChanged(mark, asked) {
    if (!mark || asked !== ownChanges || !window.htmx) return;
    if (dayMark !== null && mark !== dayMark) {
      if (midChange()) return;
      window.htmx.trigger(document.body, "wall-refresh");
      var page = document.querySelector("#wall-view [data-reload]");
      if (page) {
        window.htmx.ajax("GET", page.getAttribute("data-reload"), { target: "#wall-view", swap: "innerHTML" });
      }
    }
    dayMark = mark;
  }
  function askMark() {
    if (marking || document.hidden || !document.getElementById("wall-alerts")) return;
    marking = true;
    var asked = ownChanges;
    fetch("/wall/alerts/mark").then(function (reply) {
      if (reply.ok && reply.headers) dayChanged(reply.headers.get("X-Day-Mark"), asked);
      return reply.ok ? reply.text() : null;
    }).then(function (mark) {
      marking = false;
      if (mark === null) return;
      var changed = kitchenMark !== null && mark !== kitchenMark;
      kitchenMark = mark;
      if (changed && window.htmx) window.htmx.trigger("#wall-alerts", "wall-due");
    }, function () { marking = false; });
  }
  setInterval(askMark, 3000);

  // WA7: a tap on the wall while the alerts show tucks them into a strip at the top, so the
  // wall can be used with a timer going; that tap does nothing else (it lands on the alerts'
  // layer, never on a chore). A tap on the strip, a new alert or state (a timer going off),
  // or the list's data-tuck-after seconds without a touch bring them back.
  // WM1: the alerts fold up first (`folding` ends that early), and one that's over lifts
  // away (`lifting`) before the wall moves.
  var tuckTimer = null, tuckedWith = [], folding = null, lifting = false;
  function tucked() { return document.body.classList.contains("alerts-tucked"); }
  function alertMarks() {
    return Array.prototype.map.call(document.querySelectorAll("#wall-alerts .wall-alert"), function (card) {
      return [card.getAttribute("data-alert"), card.getAttribute("data-state"),
              card.getAttribute("data-sound-key") || ""].join(":");
    });
  }
  function tuckLater() {
    if (tuckTimer) clearTimeout(tuckTimer);
    var list = document.querySelector(".wall-alert-list[data-tuck-after]");
    var seconds = (list && Number(list.getAttribute("data-tuck-after"))) || 30;
    tuckTimer = setTimeout(function () { tuck(false); }, seconds * 1000);
  }
  function tuck(on) {
    if (folding) { var end = folding; folding = null; end(on); if (on) return; }
    if (tuckTimer) { clearTimeout(tuckTimer); tuckTimer = null; }
    if (on === tucked()) return;
    tuckedWith = on ? alertMarks() : [];  // as they were at the tap: a newer one unfolds them
    if (!motion) { tuckNow(on); return; }
    if (!on) { tuckNow(false); return; }
    var now = false;
    var ends = motion.fold(function () { now = true; folding = null; tuckNow(true); });
    if (!now) folding = ends;
  }
  function tuckNow(on) {
    function change() {
      document.body.classList.toggle("alerts-tucked", on);
      fit();  // the wall moves down under the strip, and back
    }
    if (motion) motion.slide(change); else change();
    if (motion) motion.unfolded(on);
    if (on) tuckLater();
  }
  document.addEventListener("click", function (event) {
    if (!document.body.classList.contains("alerting")) return;
    var target = event.target;
    if (!tucked() && (target.id === "wall-alerts" || target.classList.contains("wall-alert-list"))) {
      tuck(true);
    } else if (tucked() && target.closest && target.closest("#wall-alerts .wall-alert")) {
      event.preventDefault();
      tuck(false);
    }
  });
  document.addEventListener("pointerdown", function () { if (tucked()) tuckLater(); }, true);
  var alertsWere = null;
  document.addEventListener("htmx:beforeSwap", function (event) {
    var target = event.detail && event.detail.target;
    if (motion && target && target.id === "wall-alerts") alertsWere = motion.alertsNow(target);
  });
  document.addEventListener("htmx:afterSwap", function (event) {
    if (event.target.id !== "wall-alerts") return;
    if (motion) {
      if (folding && !event.target.querySelector(".wall-alert")) tuck(false);
      var going = motion.alertsSwapped(event.target, alertsWere, function () { lifting = false; alertsSeen(); });
      lifting = lifting || going;
      alertsWere = null;
    }
    alertsTick();
    alertSounds();
  });

  // WA4: Themi's trills. A card's sound plays once for its alert and state (kept in
  // sessionStorage, so a poll or a reload doesn't play it again); a timer that's up has a
  // second state two minutes on. Half volume at night.
  // WA5 (the frame played nothing): through the Web Audio API. One touch anywhere on the
  // page unlocks its audio context, which then stays unlocked while the page is open, so
  // a trill can play when a timer goes off with nobody touching the frame. An <audio>
  // element (which a frame's web view may refuse without a touch every time) is only the
  // fallback. Each try is reported to the server's log (POST /wall/alert/sound). The cards
  // have no "Tap for sound" (Michael, 22 Dec 2026: the frame plays without one).
  var audio = null, buffers = {};
  function unlocked() { return !!audio && audio.state === "running"; }
  function unlock() {
    var Context = window.AudioContext || window.webkitAudioContext;
    if (!Context) return;
    if (!audio) audio = new Context();
    if (audio.state !== "running") audio.resume().then(function () {}, function () {});
  }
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
  function volume() {
    var list = document.querySelector(".wall-alert-list[data-volume]");
    return list ? Number(list.getAttribute("data-volume")) || 1 : 1;
  }
  function report(name, outcome, detail) {
    var headers = {};
    try { headers = JSON.parse(document.body.getAttribute("hx-headers") || "{}"); } catch (e) {}
    var form = new URLSearchParams({ sound: name, outcome: outcome, detail: detail || "" });
    fetch("/wall/alert/sound", { method: "POST", headers: headers, body: form }).catch(function () {});
  }
  function soundName(url) { return (url.split("/").pop() || "").split(".")[0]; }
  function trill(url) {
    var name = soundName(url);
    if (unlocked()) {
      return buffer(url).then(function (decoded) {
        var source = audio.createBufferSource(), gain = audio.createGain();
        gain.gain.value = volume();
        source.buffer = decoded;
        source.connect(gain);
        gain.connect(audio.destination);
        source.start();
        report(name, "played", "web audio");
      }, function (error) {
        report(name, "failed", "decode: " + (error && (error.name || error.message)));
        throw error;
      });
    }
    var element = new Audio(url);
    element.volume = volume();
    return element.play().then(function () {
      report(name, "played", "audio element");
    }, function (error) {
      report(name, (error && error.name) || "failed", "audio element, not unlocked yet");
      throw error;
    });
  }
  // NY3: for a module's own page script: a sound at `level` (0 to 1), through the audio a touch
  // has already unlocked, and only then. It isn't an alert: a missed one is no matter, so
  // it's not tried again or reported.
  window.themiWallSound = function (url, level) {
    if (!unlocked()) return;
    buffer(url).then(function (decoded) {
      var source = audio.createBufferSource(), gain = audio.createGain();
      gain.gain.value = level;
      source.buffer = decoded;
      source.connect(gain);
      gain.connect(audio.destination);
      source.start();
    }).catch(function () {});
  };
  function playedKey(card) {
    return "wall-trill:" + card.getAttribute("data-alert") + ":" + card.getAttribute("data-sound-key");
  }
  function alertSounds() {
    document.querySelectorAll("#wall-alerts .wall-alert[data-sound-url]").forEach(function (card) {
      var key = playedKey(card);
      if (sessionStorage.getItem(key)) return;
      sessionStorage.setItem(key, "trying");
      trill(card.getAttribute("data-sound-url")).then(function () {
        sessionStorage.setItem(key, "1");
      }, function () {
        sessionStorage.removeItem(key);  // tried again on the next poll, or the first touch
      });
    });
  }
  // Any touch unlocks sound; one that lands while a trill is waiting plays it.
  document.addEventListener("pointerdown", function () {
    var was = unlocked();
    unlock();
    if (!was && audio) audio.resume().then(alertSounds, function () {});
  }, true);
  document.addEventListener("click", function (event) {
    // We're off or Got it: one tiny chirp, on a card whose sounds are on (data-chirp)
    var done = event.target.closest && event.target.closest(".wall-alert[data-chirp] .alert-button");
    var answer = done && done.getAttribute("data-answer");
    var list = document.querySelector(".wall-alert-list[data-got-it]");
    if ((answer === "off" || answer === "got_it") && list) {
      unlock();
      trill(list.getAttribute("data-got-it")).then(function () {}, function () {});
    }
  });

  // F60e: the built-in loop plays from the frame through #wall-music, which lives outside
  // the sheet so a tap or a redraw doesn't stop it. Nothing plays until Play is tapped.
  // The choice and volume are kept as /session keeps them (POST /wall/focus/music).
  function player() { return document.getElementById("wall-music"); }
  function musicBox() { return document.querySelector("#wall-view [data-focus-music]"); }
  function saveMusic(fields) {
    var box = musicBox();
    if (!box) return;
    fields.member = box.getAttribute("data-member");
    var token = (JSON.parse(document.body.getAttribute("hx-headers") || "{}"))["X-CSRF-Token"] || "";
    fetch("/wall/focus/music", {
      method: "POST",
      headers: { "X-CSRF-Token": token, "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams(fields).toString()
    }).then(function () {}, function () {});
  }
  function chosenSrc(box) {
    var sound = box.querySelector("[data-music-sound]");
    return sound ? sound.options[sound.selectedIndex].getAttribute("data-src") : "";
  }
  function musicShown() {
    var box = musicBox(), audio = player();
    if (!box || !audio) return;
    var on = !audio.paused;
    var play = box.querySelector("[data-music-play]");
    play.textContent = on ? "Pause" : "Play";
    play.setAttribute("aria-pressed", on ? "true" : "false");
    var volume = box.querySelector("[data-music-volume]");
    if (volume) audio.volume = Number(volume.value) / 100;
  }
  function stopMusic() {
    var audio = player();
    if (audio && !audio.paused) audio.pause();
  }
  document.addEventListener("click", function (event) {
    var play = event.target.closest && event.target.closest("[data-music-play]");
    if (!play) return;
    var box = musicBox(), audio = player();
    if (!box || !audio) return;
    if (audio.paused) {
      var src = chosenSrc(box);
      if (src && audio.getAttribute("src") !== src) audio.setAttribute("src", src);
      audio.play().then(function () { musicShown(); saveMusic({ played: "1" }); },
                        function () { musicShown(); });
    } else {
      audio.pause();
      musicShown();
    }
  });
  document.addEventListener("change", function (event) {
    var box = musicBox(), audio = player();
    if (!box || !audio || !box.contains(event.target)) return;
    if (event.target.matches("[data-music-sound]")) {
      var playing = !audio.paused;
      audio.setAttribute("src", chosenSrc(box));
      if (playing) audio.play().then(function () {}, function () { musicShown(); });
      saveMusic(playing ? { sound: event.target.value, played: "1" } : { sound: event.target.value });
    } else if (event.target.matches("[data-music-volume]")) {
      saveMusic({ volume: event.target.value });
    }
  });
  document.addEventListener("input", function (event) {
    var audio = player();
    if (audio && event.target.matches && event.target.matches("#wall-view [data-music-volume]")) {
      audio.volume = Number(event.target.value) / 100;
    }
  });

  // F59f (idea #258): on the calendar screen, a swipe left or right is › or ‹.
  var swipeFrom = null;
  document.addEventListener("touchstart", function (event) {
    var area = event.target.closest && event.target.closest("[data-swipe]");
    swipeFrom = area && event.touches.length === 1
      ? { x: event.touches[0].clientX, y: event.touches[0].clientY } : null;
  }, { passive: true });
  document.addEventListener("touchend", function (event) {
    if (!swipeFrom || !event.changedTouches.length) return;
    var dx = event.changedTouches[0].clientX - swipeFrom.x;
    var dy = event.changedTouches[0].clientY - swipeFrom.y;
    swipeFrom = null;
    if (Math.abs(dx) < 60 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
    var go = document.querySelector(dx < 0 ? "[data-swipe-next]" : "[data-swipe-prev]");
    if (go) go.click();
  });

  document.addEventListener("htmx:sendError", function () { stale(true); });
  document.addEventListener("htmx:responseError", function () { stale(true); });
  // wall-fit.js: the top row's fit, and (F70e) each column's fade while there's more below.
  function fit() { if (window.themiWallFit) window.themiWallFit.fitWall(document); }
  var refit = null;
  window.addEventListener("load", function () { fit(); });  // fonts and icons in
  function later() {
    if (refit) clearTimeout(refit);
    refit = setTimeout(fit, 150);
  }
  window.addEventListener("resize", later);
  window.addEventListener("wall-shape", later);  // WL10: the frame turned (wall-shape.js)
  // F70e: a refresh of the columns keeps where each was scrolled to
  var scrolled = null;
  // F71a: so does a re-render of the same whole page over the wall (a tick, a move), or (WM1) card
  var pageScroll = null;
  // F105: and the night's lists, which go back to their top once left alone for a minute
  var nightScroll = {}, nightRest = null;
  document.addEventListener("scroll", function (event) {
    if (!event.target.matches || !event.target.matches(".night-scroll")) return;
    clearTimeout(nightRest);
    nightRest = setTimeout(function () {
      document.querySelectorAll(".night-scroll").forEach(function (list) { list.scrollTop = 0; });
    }, 60000);
  }, true);
  document.addEventListener("htmx:beforeSwap", function (event) {
    var target = (event.detail && event.detail.target) || event.target;
    if (target && target.id === "wall-view") {
      var open = target.querySelector(".wall-sheet");
      pageScroll = open ? [open.getAttribute("aria-label"), open.scrollTop] : null;
    }
    if (target && target.id === "wall-night") {
      nightScroll = {};
      target.querySelectorAll(".night-scroll").forEach(function (list) {
        nightScroll[list.dataset.keep] = list.scrollTop;
      });
    }
    if (!target || target.id !== "wall-columns") return;
    scrolled = {};
    target.querySelectorAll(".wall-col").forEach(function (col) {
      var body = col.querySelector(".wall-col-body");
      if (body && col.id) scrolled[col.id] = body.scrollTop;
    });
  });
  function rescroll(target) {
    if (target.id === "wall-view" && pageScroll) {
      var page = target.querySelector(".wall-sheet");
      if (page && page.getAttribute("aria-label") === pageScroll[0]) page.scrollTop = pageScroll[1];
      pageScroll = null;
    }
    if (target.id === "wall-night") {
      target.querySelectorAll(".night-scroll").forEach(function (list) {
        list.scrollTop = nightScroll[list.dataset.keep] || 0;
      });
    }
    if (!scrolled || target.id !== "wall-columns") return;
    Object.keys(scrolled).forEach(function (id) {
      var body = document.querySelector("#" + id + " .wall-col-body");
      if (body) body.scrollTop = scrolled[id];
    });
    scrolled = null;
  }
  // WM1, WM2: what was tapped to open a card (its place now: a refresh may have replaced it
  // by the time the card comes), and where things were before a part is drawn again.
  var tappedAt = typeof WeakMap === "undefined" ? null : new WeakMap(), before = null;
  document.addEventListener("htmx:beforeRequest", function (event) {
    var elt = event.detail && event.detail.elt;
    if (!motion || !elt || !elt.closest || elt === document.body || elt.id === "wall-view") return;
    tappedAt.set(elt, motion.middle(elt));
  });
  document.addEventListener("htmx:beforeSwap", function (event) {
    var target = event.detail && event.detail.target;
    before = null;
    if (!motion || !target || ["wall-view", "wall-columns", "wall-smalls"].indexOf(target.id) < 0) return;
    if (target.id !== "wall-view" && document.querySelector("#wall-view .wall-page")) return;  // it's covered
    before = { target: target, places: motion.places(target),
               view: target.id === "wall-view" ? motion.viewNow(target) : null };
  });
  function moved(target, detail) {
    var was = before, elt = detail && detail.requestConfig && detail.requestConfig.elt;
    before = null;
    if (!was || was.target !== target) return;
    if (target.id === "wall-view") {
      var step = was.view && elt && elt.getAttribute ? Number(elt.getAttribute("data-turn")) : 0;
      if (step) { motion.turned(target, step); return; }
      if (motion.viewSwapped(target, was.view, elt && tappedAt.get(elt))) return;
    }
    motion.settle(target, was.places);
    motion.barSwapped(target, was.places);
  }
  document.addEventListener("htmx:afterSwap", function (event) {
    stale(false);
    place(event.target);
    rescroll(event.target);
    fit();
    moved(event.target, event.detail);
    if (event.target.id === "wall-view") watchView();
    if (event.target.id === "wall-night") nightMode();
    // F91: "How much?" keeps its place through the refreshes, but not for ever
    event.target.querySelectorAll("[data-hold-for]").forEach(function (asks) {
      setTimeout(function () { asks.removeAttribute("data-hold-for"); },
                 Number(asks.dataset.holdFor) * 1000);
    });
    // F64g: an Undo bar goes after its few seconds
    event.target.querySelectorAll("[data-undo-for]").forEach(function (bar) {
      setTimeout(function () { if (motion) motion.barAway(bar); else bar.remove(); }, Number(bar.dataset.undoFor) * 1000);
    });
  });
  // WL6: the night. The night part says whether it's night (data-night); a touch shows
  // the full screen until it's left alone for two minutes.
  var awake = null;
  function nightMode() {
    var mode = document.querySelector("#wall-night .wall-night-mode");
    var night = mode && mode.getAttribute("data-night") === "1" &&
      !document.querySelector("#wall-view [data-focus-running]");  // F60e: not mid-session
    var is = document.body.classList;
    if (night && !is.contains("night")) fallAsleep();
    else if (!night) {
      if (sleeping) sleeping();
      var was = asleep();
      is.remove("night");
      wake(false);
      if (was && motion) motion.nightFade("dawn", 0, motion.times.morning, function () {});
    }
    if (mode) applyLook(mode.getAttribute("data-look"));
    tellApp();  // the setting may have changed
  }

  // F52b: the look. The server says "light", "dark" or "auto" (on <html>, and again with
  // the night part every minute, so "Dark in the evening" turns at its time); "auto" follows
  // the frame's own dark theme, and changes with it.
  var frameDark = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  function applyLook(look) {
    var root = document.documentElement;
    if (look) root.setAttribute("data-look", look);
    look = root.getAttribute("data-look") || "light";
    var dark = look === "dark" || (look === "auto" && !!frameDark && frameDark.matches);
    root.classList.toggle("dark", dark);
    var colors = { light: "#e8ece6", dark: "#111317" };
    document.querySelectorAll('meta[name="theme-color"]:not([media])').forEach(function (m) {
      m.setAttribute("content", dark ? colors.dark : colors.light);
    });
  }
  if (frameDark && frameDark.addEventListener) {
    frameDark.addEventListener("change", function () { applyLook(null); });
  }
  // WM2: the wall dims to the night clock. Until it's dark it keeps its colours and its place
  // under the clock (.dusk), and counts as asleep; `sleeping` ends that early.
  var sleeping = null;
  function fallAsleep() {
    if (sleeping) return;
    function dark() {
      sleeping = null;
      document.body.classList.add("night");
      document.body.classList.remove("awake");
    }
    if (motion) sleeping = motion.nightFade("dusk", 1, motion.times.night, dark); else dark();
  }
  function wake(on) {
    if (awake) { clearTimeout(awake); awake = null; }
    // SY2: something being read or listened to without a touch; it closes by itself
    if (!on && document.querySelector("#wall-view [data-keeps-awake]")) on = true;
    if (!on && motion && document.body.classList.contains("night")) {
      if (document.body.classList.contains("awake")) fallAsleep();
      return;
    }
    if (on && sleeping) sleeping();
    var was = on && asleep();
    document.body.classList.toggle("awake", on);
    if (was && motion) motion.nightFade("dawn", 0, motion.times.wake, function () {});
    if (on) awake = setTimeout(function () { wake(false); }, 120000);
    if (on) fit();  // F58c: hidden at night, the columns had no height to fit into
  }
  // F80b (bug #325): the touch that wakes the wall is only a wake. The screen shows at once,
  // so without this the same touch's click lands on whatever is now under the finger (a
  // task's tick). On the window, capturing, so it runs before anything else hears it.
  var waking = null;
  function asleep() {
    var is = document.body.classList;
    return is.contains("dusk") || (is.contains("night") && !is.contains("awake"));
  }
  // AP7: the Themi app lowers its own screen while the wall sleeps. It's told once a change,
  // as "night 30" (of 100) or "day"; the listener is there only in the app.
  var appTold = "day";
  function tellApp() {
    var app = window.themiApp;
    if (!app || !app.postMessage) return;
    var mode = document.querySelector("#wall-night .wall-night-mode");
    var dim = Number(mode && mode.getAttribute("data-dim")) || 100;
    var dark = asleep() && dim < 100 && !document.body.classList.contains("alerting");
    var now = dark ? "night " + dim : "day";
    if (now === appTold) return;
    appTold = now;
    app.postMessage(now);
  }
  if (window.MutationObserver) {
    new MutationObserver(tellApp).observe(document.body, { attributes: true, attributeFilter: ["class"] });
  }
  function swallowWake(event) {
    if (!waking) return;
    event.preventDefault();
    event.stopPropagation();
    // a touch's end cancelled means no click follows it; a mouse's ends with the click
    if (event.type === "click" || event.type === "touchend") { clearTimeout(waking); waking = null; }
  }
  window.addEventListener("pointerdown", function (event) {
    if (!document.body.classList.contains("night") && !sleeping) return;
    // KB7, F95, F96: the baby's buttons and slider and the last call's steps work at once,
    // with nothing to unlock
    if (event.target.closest && event.target.closest(
        // NY6: and a module's layer that's meant for the night
        ".wall-baby button, .wall-baby-amount, .night-last button, [data-works-at-night], " +
        ".night-scroll:is(.more-below, .more-above)")) return;  // F105: a scroll, not a wake
    if (asleep()) {
      if (waking) clearTimeout(waking);
      waking = setTimeout(function () { waking = null; }, 700);  // no click came: let go
      event.preventDefault();
      event.stopPropagation();
    }
    wake(true);
  }, true);
  ["pointerup", "mousedown", "mouseup", "touchstart", "touchend", "click"].forEach(function (type) {
    window.addEventListener(type, swallowWake, { capture: true, passive: false });
  });

  // F52a: how the frame shows the wall, for Wall frames. F74a (Michael, 3 Dec): full screen
  // comes from the button in the frame's corner, no longer from the first touch (the phone
  // never shows the button: wall.css). It's hidden where the browser can't, and once full
  // screen (the installed app, or after a press), and back after Back or a swipe has left it.
  // The root element, not body, so the page's scaling and background hold.
  // AP2: the Themi app says so in its user agent; it's full screen always, with no button.
  function shownAs() {
    if (/(^|\s)ThemiApp\/[\d.]+$/.test(navigator.userAgent)) return "app";
    if (document.fullscreenElement) return "fullscreen-api";
    var modes = ["fullscreen", "standalone"];
    for (var i = 0; i < modes.length; i++) {
      if (window.matchMedia && window.matchMedia("(display-mode: " + modes[i] + ")").matches) {
        return modes[i];
      }
    }
    return "browser";
  }
  var fullButton = document.getElementById("wall-full");
  function fullButtonShown() {
    if (!fullButton) return;
    var can = !!document.fullscreenEnabled && !!document.documentElement.requestFullscreen;
    var shown = shownAs();
    fullButton.hidden = !can || shown !== "standalone" && shown !== "browser";
  }
  function fullScreen() {
    var root = document.documentElement;
    if (shownAs() === "app" || shownAs() === "fullscreen" || document.fullscreenElement || !root.requestFullscreen) return;
    root.requestFullscreen({ navigationUI: "hide" }).catch(function () {});
  }
  if (fullButton) fullButton.addEventListener("click", fullScreen);
  document.addEventListener("fullscreenchange", fullButtonShown);
  fullButtonShown();
  // Each poll says how the frame shows the wall, for Wall frames.
  document.addEventListener("htmx:configRequest", function (event) {
    event.detail.headers["Themi-Wall-Display"] = shownAs();
  });

  // F64i (idea #274): on a person's page, press and hold a chore or to-do to pick it up.
  // While it's held, the rest of its card makes room as it moves, chips for the others
  // and Family show at the top, and Delete at the bottom. A plain tap still ticks it.
  // F70f (Michael, 1 Dec): the home screen's columns too (#wall-columns, data-home). There
  // the other columns are the targets, so there are no chips: the column under the finger is
  // outlined and the gap opens in its section of the held task's kind (an empty one shows
  // while a task is held over it), a column that scrolls scrolls near its top and bottom, and
  // Delete covers the lists strip. The columns' 30-second refresh waits while a task is held
  // or an Undo bar is up.
  var press = null, held = null, swallow = false;
  function targets(on) {
    var page = held && held.page;
    if (!page) return;
    page.querySelectorAll(".drag-to-people, .drag-delete").forEach(function (el) { el.hidden = !on; });
    if (held.home) {
      document.body.classList.toggle("wall-holding", on);
      if (!on) {
        page.querySelectorAll("[data-spare]").forEach(function (el) {
          el.hidden = !(motion && !motion.still() && el.contains(held.gap));  // WM2: it lands there
        });
        page.querySelectorAll(".wall-col.drop-over").forEach(function (el) { el.classList.remove("drop-over"); });
      }
    }
  }
  function overColumn(x, y) {
    var el = document.elementFromPoint(x, y);
    var col = el && el.closest && el.closest(".wall-col");
    held.page.querySelectorAll(".wall-col").forEach(function (c) { c.classList.toggle("drop-over", c === col); });
    if (!col) return;
    var list = col.querySelector('ul[data-drop="' + held.li.getAttribute("data-drag") + '"]');
    var spare = list && list.closest("[data-spare]");
    held.page.querySelectorAll("[data-spare]").forEach(function (el) {
      if (el.hidden !== (el !== spare)) making(function () { el.hidden = el !== spare; });
    });
    if (list) held.list = list;
    var body = col.querySelector(".wall-col-body");
    if (body) {  // near its top or bottom: scroll it
      var r = body.getBoundingClientRect(), edge = r.height * 0.12;
      if (y < r.top + edge) body.scrollTop -= 14;
      else if (y > r.bottom - edge) body.scrollTop += 14;
    }
  }
  function pickUp(li, x, y) {
    var rect = li.getBoundingClientRect();
    var gap = document.createElement("li");
    gap.className = "drag-gap";
    gap.style.height = rect.height + "px";
    li.parentNode.insertBefore(gap, li);
    var page = li.closest("[data-moves]");
    held = { li: li, gap: gap, list: li.parentNode, page: page, from: li.parentNode,
             home: !!(page && page.hasAttribute("data-home")),
             offset: y - rect.top, offsetX: x - rect.left, before: li.nextElementSibling };
    li.classList.add("held");
    li.style.left = rect.left + "px";
    li.style.top = rect.top + "px";
    li.style.width = rect.width + "px";
    targets(true);
  }
  function over(x, y) {
    var el = document.elementFromPoint(x, y);
    var chip = el && el.closest(".drag-to, .drag-delete");
    if (held.page) held.page.querySelectorAll(".drag-to, .drag-delete").forEach(function (t) {
      t.classList.toggle("over", t === chip);
    });
    return chip;
  }
  function moveTo(x, y) {
    held.li.style.left = (x - held.offsetX) + "px";  // follows the finger both ways
    held.li.style.top = (y - held.offset) + "px";
    if (over(x, y)) {
      if (held.home) held.page.querySelectorAll(".wall-col.drop-over").forEach(function (c) { c.classList.remove("drop-over"); });
      return;
    }
    if (held.home) overColumn(x, y);
    var rows = Array.prototype.filter.call(held.list.children, function (c) {
      return c !== held.li && c !== held.gap && c.hasAttribute("data-drag");
    });
    var next = rows.filter(function (c) {
      var r = c.getBoundingClientRect();
      // WM2: by where it's going, not where it is on its way there
      return (motion ? motion.restingTop(c) : r.top) + r.height / 2 > y;
    })[0];
    var last = rows[rows.length - 1];
    if (!last && held.gap.parentNode === held.list) return;
    if (next ? held.gap.nextElementSibling === next || skipsHeld(held.gap, next)
      : last && (last.nextElementSibling === held.gap || skipsHeld(last, held.gap))) return;
    making(function () {
      if (next) held.list.insertBefore(held.gap, next);
      else if (last) last.after(held.gap);
      else held.list.appendChild(held.gap);  // F70f: an empty section
    });
  }
  function skipsHeld(one, other) {  // only the held chore's own row is between them
    return one.nextElementSibling === held.li && held.li.nextElementSibling === other;
  }
  function making(room) {  // WM2: the rows make room smoothly
    var within = motion && held.page, was = within && motion.places(within);
    room();
    if (was) motion.settle(within, was);
  }
  // Let go. WM2: `away`, it fades where it was dropped (Delete, a person); otherwise it
  // glides into the gap. Returns what puts it back in its place at once.
  function putDown(away) {
    var li = held.li, gap = held.gap;
    function down() {
      li.classList.remove("held");
      li.style.left = li.style.top = li.style.width = "";
      gap.replaceWith(li);
    }
    targets(false);
    held = null;
    if (!motion) { down(); return null; }
    if (away) return motion.putAway(li, down);
    motion.land(li, gap, down);
    return null;
  }
  function drop(x, y) {
    var chip = over(x, y);
    var values = { task: held.li.getAttribute("data-task") };
    if (chip && chip.classList.contains("drag-delete")) values.op = "delete";
    else if (chip) { values.op = "give"; values.to = chip.getAttribute("data-to"); }
    else {
      var after = held.gap.nextElementSibling;
      while (after && (after === held.li || !after.hasAttribute("data-drag"))) after = after.nextElementSibling;
      values.op = "move";
      values.before = after ? after.getAttribute("data-task") : "";
      var col = held.home && held.gap.closest(".wall-col");
      if (col) values.to = col.getAttribute("data-to");  // F70f: whose column it's in
    }
    var moved = values.op !== "move" || held.list !== held.from ||
      held.gap.nextElementSibling !== held.before;
    var url = held.page && held.page.getAttribute("data-moves");
    var target = (held.page && held.page.getAttribute("data-moves-target")) || "#wall-view";
    var back = putDown(values.op !== "move");
    swallow = true;  // the click that ends a drag isn't a tick
    setTimeout(function () { swallow = false; }, 400);
    var asked = null;
    if (moved && url && window.htmx) {
      asked = window.htmx.ajax("POST", url, { target: target, swap: "innerHTML", values: values });
    }
    if (back && asked && asked.then) asked.then(back, back);  // no answer drew the list again
    else if (back) back();
  }
  // F70f: the columns' poll waits while a task is held, or its Undo or question is up
  document.addEventListener("htmx:beforeRequest", function (event) {
    var elt = event.detail && event.detail.elt;
    if (!elt || ["wall-columns", "wall-night", "wall-baby"].indexOf(elt.id) < 0) return;
    if (elt.querySelector("[data-hold-for]")) { event.preventDefault(); return; }  // F91
    if (elt.id !== "wall-columns") return;
    if (held || elt.querySelector("[data-undo-for], .wall-ask")) event.preventDefault();
  });
  document.addEventListener("pointerdown", function (event) {
    var li = event.target.closest && event.target.closest("[data-drag]");
    if (!li || event.button > 0) return;
    var x = event.clientX, y = event.clientY;
    press = { x: x, y: y, timer: setTimeout(function () { press = null; pickUp(li, x, y); }, 450) };
  });
  document.addEventListener("pointermove", function (event) {
    if (held) { event.preventDefault(); moveTo(event.clientX, event.clientY); return; }
    if (press && Math.abs(event.clientX - press.x) + Math.abs(event.clientY - press.y) > 12) {
      clearTimeout(press.timer);  // a scroll, not a hold
      press = null;
    }
  }, { passive: false });
  document.addEventListener("pointerup", function (event) {
    if (press) { clearTimeout(press.timer); press = null; }
    if (held) drop(event.clientX, event.clientY);
  });
  document.addEventListener("pointercancel", function () {
    if (press) { clearTimeout(press.timer); press = null; }
    if (held) putDown();
  });
  document.addEventListener("touchmove", function (event) { if (held) event.preventDefault(); }, { passive: false });
  document.addEventListener("contextmenu", function (event) {
    if (event.target.closest && event.target.closest("[data-drag]")) event.preventDefault();
  });
  // KL4: a long press on a done Together chore puts her picture on it for the day (or takes
  // it off). Its click is swallowed, so the press doesn't untick the chore.
  var helpPress = null;
  document.addEventListener("pointerdown", function (event) {
    var li = event.target.closest && event.target.closest("[data-helped]");
    if (!li || event.button > 0 || !window.htmx) return;
    var x = event.clientX, y = event.clientY;
    helpPress = { x: x, y: y, timer: setTimeout(function () {
      helpPress = null;
      swallow = true;
      setTimeout(function () { swallow = false; }, 400);
      window.htmx.ajax("POST", "/wall/helped", { target: "#wall-columns", swap: "innerHTML",
                                                values: { key: li.getAttribute("data-helped") } });
    }, 600) };
  });
  document.addEventListener("pointermove", function (event) {
    if (helpPress && Math.abs(event.clientX - helpPress.x) + Math.abs(event.clientY - helpPress.y) > 12) {
      clearTimeout(helpPress.timer);
      helpPress = null;
    }
  });
  ["pointerup", "pointercancel"].forEach(function (name) {
    document.addEventListener(name, function () {
      if (helpPress) { clearTimeout(helpPress.timer); helpPress = null; }
    });
  });
  document.addEventListener("contextmenu", function (event) {
    if (event.target.closest && event.target.closest("[data-helped]")) event.preventDefault();
  });
  document.addEventListener("click", function (event) {
    if (swallow) { event.preventDefault(); event.stopPropagation(); return; }
    // F65k (idea #276): a tap on a task's words on a person's or the Together page unfolds
    // it to change its words and day; its ring (and the rest of the row) still ticks.
    var words = event.target.closest && event.target.closest(".wall-words");
    var li = words && words.closest("[data-drag]");
    var page = li && li.closest("[data-moves]");
    if (!page || page.hasAttribute("data-home") || !window.htmx) return;  // F70f: home ticks
    event.preventDefault();
    event.stopPropagation();
    var url = page.getAttribute("data-moves").replace(/\/move$/, "");
    window.htmx.ajax("GET", url + "?edit=" + li.getAttribute("data-task"),
                     { target: "#wall-view", swap: "innerHTML" });
  }, true);

  // WL12: the phone's tabs. Today, Lists and People switch in place (the bar's links reload
  // the page without the script); the address keeps the tab and whose page People shows, so
  // a refresh comes back to it. Only the shown tab's parts poll.
  var TAB_PARTS = { today: ["top", "note", "today", "week"], lists: ["top", "smalls"], people: ["top"] };
  var PART_TAB = { "wall-note": "today", "wall-baby": "people", "wall-today": "today", "wall-week": "today",
                   "wall-smalls": "lists", "wall-columns": "frame" };
  function onPhone() {
    var shape = document.documentElement.getAttribute("data-shape") || "";
    return shape.indexOf("phone") === 0;
  }
  function tabNow() { return document.documentElement.getAttribute("data-tab") || "today"; }
  function address(tab, who) {
    var url = new URL(window.location.href);
    url.searchParams.set("tab", tab);
    if (who) url.searchParams.set("who", who);
    if (tab !== "people") url.searchParams.delete("who");
    window.history.replaceState(null, "", url.pathname + url.search);
  }
  // F78a: the switcher scrolls sideways when the pills don't fit; the chosen one is brought
  // fully into view, and an edge with more past it fades (`more-before`, `more-after`).
  // F78d: the landscape week's calendar chips too: any `data-fade` row.
  function fadeEdges(row) {
    var left = row.scrollLeft, rest = row.scrollWidth - row.clientWidth - left;
    row.classList.toggle("more-before", left > 1);
    row.classList.toggle("more-after", rest > 1);
  }
  function allEdges() {
    document.querySelectorAll("[data-fade]").forEach(fadeEdges);
  }
  function showPick(pick) {
    var row = document.getElementById("wall-people");
    if (!row || !pick) return;
    var r = row.getBoundingClientRect(), p = pick.getBoundingClientRect();
    // only sideways (the page stays put); the first and last go to the row's very ends, so its
    // padding and snapping don't leave them a few pixels short. One between that isn't wholly
    // in goes to its own snap point (its start, less the scroll padding): scrolled by just the
    // few pixels it stood out, the row snapped straight back to the pill before it
    var pad = parseFloat(window.getComputedStyle(row).scrollPaddingLeft) || 0;
    if (!pick.previousElementSibling) row.scrollLeft = 0;
    else if (!pick.nextElementSibling) row.scrollLeft = row.scrollWidth;
    else if (p.left < r.left || p.right > r.right) row.scrollLeft += p.left - r.left - pad;
    fadeEdges(row);
  }
  function openPerson(pick) {
    if (!pick) return;
    document.querySelectorAll(".wall-who-pick").forEach(function (p) {
      var on = p === pick;
      p.classList.toggle("on", on);
      if (on) p.setAttribute("aria-current", "true"); else p.removeAttribute("aria-current");
    });
    showPick(pick);
    if (!window.htmx) return;
    var people = document.querySelector('.wall-tab[data-tab="people"]');
    if (people) people.setAttribute("href", "/wall?tab=people&who=" + pick.getAttribute("data-who"));
    window.htmx.ajax("GET", pick.getAttribute("data-opens"), { target: "#wall-view", swap: "innerHTML" });
  }
  function showTab(tab) {
    var was = tabNow();
    document.documentElement.setAttribute("data-tab", tab);
    document.querySelectorAll(".wall-tab").forEach(function (t) {
      if (t.getAttribute("data-tab") === tab) t.setAttribute("aria-current", "page");
      else t.removeAttribute("aria-current");
    });
    var pick = document.querySelector(".wall-who-pick.on");
    address(tab, tab === "people" && pick ? pick.getAttribute("data-who") : "");
    if (was === "people" && tab !== "people") closeView(true);  // WM1: the tabs switch at once
    if (tab === "people") openPerson(pick);
    if (!window.htmx) return;
    (TAB_PARTS[tab] || []).forEach(function (part) {  // what was hidden is brought up to date
      if (part === "top") return;
      window.htmx.ajax("GET", "/wall/part/" + part, { target: "#wall-" + part, swap: "innerHTML" });
    });
    if (tab === "today") document.querySelectorAll(".wall-notice").forEach(function (el) {
      window.htmx.ajax("GET", el.getAttribute("hx-get"), { target: "#" + el.id, swap: "innerHTML" });
    });
    var main = document.querySelector(".wall-screen");
    if (main) main.scrollTop = 0;
  }
  document.addEventListener("click", function (event) {
    if (!onPhone() || !event.target.closest) return;
    var tab = event.target.closest(".wall-tab");
    if (tab) {
      event.preventDefault();
      showTab(tab.getAttribute("data-tab"));
      return;
    }
    var pick = event.target.closest(".wall-who-pick");
    if (pick) {
      event.preventDefault();
      address("people", pick.getAttribute("data-who"));
      openPerson(pick);
    }
  });
  document.addEventListener("htmx:beforeRequest", function (event) {
    var elt = event.detail && event.detail.elt;
    if (!onPhone()) {
      if (elt && elt.id === "wall-baby") event.preventDefault();  // F94: a frame has it in Together
      return;
    }
    var trigger = event.detail && event.detail.requestConfig && event.detail.requestConfig.triggeringEvent;
    var belongs = elt && (PART_TAB[elt.id] || (elt.classList.contains("wall-notice") && "today"));
    // a part's own poll (a timer, or wall-refresh) when it isn't on the shown tab: skipped
    if (belongs && belongs !== tabNow() && (!trigger || trigger.type !== "click")) event.preventDefault();
  });

  // WL6: keep the screen on while the wall is open, and ask again when it's seen again.
  function hold() {
    if (!("wakeLock" in navigator) || document.visibilityState !== "visible") return;
    navigator.wakeLock.request("screen").catch(function () {});
  }
  document.addEventListener("visibilitychange", hold);

  document.addEventListener("scroll", function (event) {
    var row = event.target;
    if (row && row.hasAttribute && row.hasAttribute("data-fade")) fadeEdges(row);
  }, true);
  function reshown() {
    showPick(document.querySelector(".wall-who-pick.on"));
    allEdges();
  }
  window.addEventListener("resize", reshown);
  window.addEventListener("wall-shape", reshown);
  // a fading row's width can change with no window resize (a scrollbar coming in as the view
  // fills, the top bar tightening, a font arriving): the chosen pill is kept in, the fades
  // redone. Rows a swap brings are watched too (observing one twice is a no-op).
  var rows = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(function (seen) {
    seen.forEach(function (e) {
      if (e.target.id === "wall-people") showPick(document.querySelector(".wall-who-pick.on"));
      else fadeEdges(e.target);
    });
  });
  function watchRows() {
    if (rows) document.querySelectorAll("[data-fade]").forEach(function (row) { rows.observe(row); });
  }
  document.addEventListener("htmx:afterSwap", function () { watchRows(); allEdges(); });
  watchRows();
  reshown();  // deferred: the page is parsed

  document.addEventListener("DOMContentLoaded", function () {
    place(document);
    nightMode();
    alertsTick();
    alertSounds();
    hold();
    fit();
    setInterval(function () { tick(); tickPlanner(); }, 60000);
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/wall/sw.js", { scope: "/wall" }).catch(function () {});
    }
  });
})();

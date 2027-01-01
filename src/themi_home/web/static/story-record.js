// SY5: recording a story, a sentence at a time. What the browser records (WebM on some, MP4 on
// others) is made into plain 16-bit sound here, so every other browser can play it.
(function () {
  "use strict";
  var RATE = 24000, LONGEST = 30, PEAK = 0.8, MOST = 8;  // MOST: how much a quiet one is turned up
  var box = document.getElementById("record");
  if (!box) return;
  var lines = Array.prototype.slice.call(box.querySelectorAll("[data-line]"));
  var url = box.getAttribute("data-url"), at = 0, recorder = null, stopping = null, busy = false;
  var done = {}, audio = null, playing = null;
  (box.getAttribute("data-done") || "").split(",").forEach(function (n) { if (n) done[n] = true; });
  function part(name) { return box.querySelector("[data-" + name + "]"); }
  function say(words) { part("said").textContent = words; }

  function can() {
    return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);
  }
  function draw() {
    lines.forEach(function (p, n) { p.hidden = n !== at; });
    part("where").textContent = (at + 1) + " of " + lines.length + (done[at] ? " · recorded" : "");
    part("record").textContent = recorder ? "Stop" : done[at] ? "Do it again" : "Record";
    part("record").disabled = busy;
    part("listen").disabled = !done[at] || !!recorder || busy;
    part("back").disabled = at === 0 || !!recorder || busy;
    part("next").disabled = at === lines.length - 1 || !!recorder || busy;
    document.querySelector("[data-use]").disabled = Object.keys(done).length < lines.length;
  }
  function go(n) { hush(); at = n; say(done[at] ? "" : "Tap Record, read it, then tap Stop."); draw(); }
  function hush() { if (playing) { playing.onended = null; playing.stop(); playing = null; } }
  function sound() {
    var Context = window.AudioContext || window.webkitAudioContext;
    if (!audio) audio = new Context();
    if (audio.state !== "running") audio.resume();
    return audio;
  }
  function decoded(bytes) {
    return new Promise(function (ok, no) { sound().decodeAudioData(bytes, ok, no); });
  }

  // One channel at RATE, its quiet ends cut off, and about as loud as Themi's own voice.
  function plain(buffer) {
    var Offline = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    var off = new Offline(1, Math.max(1, Math.ceil(buffer.duration * RATE)), RATE);
    var source = off.createBufferSource();
    source.buffer = buffer;
    source.connect(off.destination);
    source.start();
    return off.startRendering().then(function (out) { return wav(trimmed(out.getChannelData(0))); });
  }
  function trimmed(samples) {
    var top = 0, i, from, to, near = RATE / 10;
    for (i = 0; i < samples.length; i++) top = Math.max(top, Math.abs(samples[i]));
    if (top < 0.01) throw new Error("silent");
    for (from = 0; Math.abs(samples[from]) < top * 0.05; from++);
    for (to = samples.length - 1; Math.abs(samples[to]) < top * 0.05; to--);
    var part = samples.slice(Math.max(0, from - near), Math.min(samples.length, to + 2 * near, LONGEST * RATE));
    var up = Math.min(MOST, PEAK / top);
    return part.map(function (s) { return s * up; });
  }
  function wav(samples) {
    var view = new DataView(new ArrayBuffer(44 + samples.length * 2)), i;
    function word(offset, text) {
      for (var c = 0; c < text.length; c++) view.setUint8(offset + c, text.charCodeAt(c));
    }
    word(0, "RIFF"); view.setUint32(4, 36 + samples.length * 2, true); word(8, "WAVEfmt ");
    view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
    view.setUint32(24, RATE, true); view.setUint32(28, RATE * 2, true);
    view.setUint16(32, 2, true); view.setUint16(34, 16, true);
    word(36, "data"); view.setUint32(40, samples.length * 2, true);
    for (i = 0; i < samples.length; i++) {
      view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, samples[i])) * 32767, true);
    }
    return new Blob([view.buffer], { type: "audio/wav" });
  }

  function send(n, blob) {
    var form = new FormData();
    var token = JSON.parse(document.body.getAttribute("hx-headers") || "{}")["X-CSRF-Token"] || "";
    form.append("audio", blob, "sentence.wav");
    return fetch(url + "/" + n, { method: "POST", body: form, headers: { "X-CSRF-Token": token } })
      .then(function (r) { return r.json().then(function (said) { if (!r.ok) throw { said: said.detail }; }); });
  }
  function keep(chunks, type) {
    var n = at;
    busy = true;
    say("Saving…");
    draw();
    new Blob(chunks, { type: type }).arrayBuffer().then(decoded).then(plain)
      .then(function (blob) { return send(n, blob); })
      .then(function () {
        done[n] = true;
        say(Object.keys(done).length === lines.length ? "That's all of it. Listen, or tap Use this."
          : "Saved. Listen, or go on.");
      })
      .catch(function (error) {
        say((error && typeof error.said === "string" && error.said) || "Nothing was heard. Try it again.");
      })
      .then(function () { busy = false; draw(); });
  }
  function record() {
    hush();
    sound();  // in the tap, or a phone won't play it after
    busy = true;
    draw();
    navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
      var chunks = [];
      recorder = new MediaRecorder(stream);
      recorder.ondataavailable = function (e) { if (e.data.size) chunks.push(e.data); };
      recorder.onstop = function () {
        var type = recorder.mimeType || "audio/webm";
        clearTimeout(stopping);
        stream.getTracks().forEach(function (t) { t.stop(); });
        recorder = null;
        keep(chunks, type);
      };
      recorder.start();
      stopping = setTimeout(stop, LONGEST * 1000);
      busy = false;
      say("Listening…");
      draw();
    }).catch(function () {
      busy = false;
      document.getElementById("no-mic").hidden = false;
      say("");
      draw();
    });
  }
  function stop() { if (recorder && recorder.state !== "inactive") recorder.stop(); }
  function listen() {
    hush();
    sound();
    var n = at;
    fetch(url + "/" + n).then(function (r) { return r.arrayBuffer(); }).then(decoded).then(function (buffer) {
      if (at !== n || recorder) return;
      playing = audio.createBufferSource();
      playing.buffer = buffer;
      playing.connect(audio.destination);
      playing.onended = function () { playing = null; };
      playing.start();
    }).catch(function () { say("That one wouldn't play. Try recording it again."); });
  }

  part("record").addEventListener("click", function () { if (recorder) stop(); else record(); });
  part("listen").addEventListener("click", listen);
  part("back").addEventListener("click", function () { go(at - 1); });
  part("next").addEventListener("click", function () { go(at + 1); });
  if (!can()) { document.getElementById("no-mic").hidden = false; box.hidden = true; }
  for (at = 0; done[at] && at < lines.length - 1; at++);  // where they left off
  go(at);
})();

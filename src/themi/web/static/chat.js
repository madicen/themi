// WC1: the website chat (/chat). htmx brings the conversation; this keeps it scrolled to
// the newest message, skips polling while the tab is hidden, handles ↩ Reply without a
// reload, sends on Enter (Shift+Enter for a new line) and clears the box once it's sent.
// WS6: a suggestion fills the box (never sends), and "Themi is writing…" shows at once.
(function () {
  "use strict";
  const form = document.getElementById("say");
  if (!form) return;
  const text = form.querySelector("textarea[name=text]");
  const replyTo = form.querySelector("input[name=reply_to]");
  const replying = form.querySelector(".chat-replying");
  const replyingQuote = form.querySelector(".chat-replying-quote");
  let follow = true; // the newest message was in view before the last swap

  function nearBottom() {
    return window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 120;
  }

  function toBottom() {
    window.scrollTo(0, document.documentElement.scrollHeight);
  }

  function setReply(id, quote) {
    replyTo.value = id || "";
    replyingQuote.textContent = quote || "";
    replying.hidden = !id;
    if (id) text.focus();
  }

  document.body.addEventListener("htmx:beforeRequest", function (event) {
    // The poll waits while nobody is looking; sends and taps always go.
    const elt = event.detail.elt;
    if (elt && elt.id === "chat-log" && document.hidden) event.preventDefault();
    if (elt === form) {
      const typing = document.querySelector("#chat-log .chat-typing");
      if (typing) typing.textContent = "Themi is writing\u2026";
    }
  });

  document.body.addEventListener("htmx:beforeSwap", function (event) {
    if (event.detail.target && event.detail.target.id === "chat-log") follow = nearBottom();
  });

  document.body.addEventListener("htmx:afterSettle", function (event) {
    if (event.detail.target && event.detail.target.id === "chat-log" && follow) toBottom();
  });

  document.body.addEventListener("htmx:afterRequest", function (event) {
    if (event.detail.elt === form && event.detail.successful) {
      form.querySelector("textarea[name=text]").value = "";
      grow();
      drop();
      setReply(null, "");
      follow = true;
      toBottom();
    }
  });

  document.addEventListener("click", function (event) {
    const reply = event.target.closest("a.chat-reply");
    if (reply) {
      event.preventDefault();
      setReply(reply.dataset.reply, reply.dataset.quote);
      return;
    }
    if (event.target.closest("a.chat-replying-cancel")) {
      event.preventDefault();
      setReply(null, "");
      return;
    }
    const idea = event.target.closest("a[data-say]");
    if (idea) {
      event.preventDefault();
      text.value = idea.dataset.say;
      text.focus();
      text.setSelectionRange(text.value.length, text.value.length);
      grow();
    }
  });

  function grow() {
    text.style.height = "auto";
    text.style.height = Math.min(text.scrollHeight, 200) + "px";
  }
  text.addEventListener("input", grow);

  // CH5: what the line above the box says, with one button beside it (or none).
  const status = form.querySelector("[data-chat-status]");
  function say(words, label, act) {
    status.textContent = words;
    status.hidden = !words;
    if (!words || !label) return;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "small";
    button.textContent = label;
    button.addEventListener("click", act);
    status.appendChild(button);
  }

  // CH5: "/" opens the commands, and what follows narrows them.
  const commands = form.querySelector(".chat-commands");
  let byTyping = false;
  if (commands) {
    text.addEventListener("input", function () {
      const typed = /^\/\S*$/.test(text.value) ? text.value.toLowerCase() : "";
      if (typed && !commands.open) { commands.open = true; byTyping = true; }
      if (!typed && byTyping) { commands.open = false; byTyping = false; }
      commands.querySelectorAll("li").forEach(function (li) {
        li.hidden = !!typed && li.dataset.command.indexOf(typed) !== 0;
      });
    });
    commands.addEventListener("click", function (event) {
      if (event.target.closest("a[data-say]")) { commands.open = false; byTyping = false; }
    });
  }

  // CH5: pictures, chosen, pasted or dropped. A big photo is made smaller here first, as
  // Telegram does.
  const files = form.querySelector("input[name=pictures]");
  const box = form.querySelector(".chat-box");
  const SIDE = 2048, BIG = 1500000, ALBUM = 10;
  function drop() {
    if (!files) return;
    files.value = "";
    chosen();
  }
  function chosen() {
    const n = files.files.length;
    files.closest("label").classList.toggle("on", n > 0);
    say(n ? (n === 1 ? "1 picture to send" : n + " pictures to send") : "", "Take off", drop);
  }
  function smaller(file) {
    if (!/^image\/(jpeg|png|webp)$/.test(file.type) || file.size < BIG || !window.createImageBitmap) {
      return Promise.resolve(file);
    }
    return createImageBitmap(file).then(function (image) {
      const scale = Math.min(1, SIDE / Math.max(image.width, image.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(image.width * scale);
      canvas.height = Math.round(image.height * scale);
      canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
      return new Promise(function (done) {
        canvas.toBlob(function (blob) {
          done(blob && blob.size < file.size
            ? new File([blob], "picture.jpg", { type: "image/jpeg" }) : file);
        }, "image/jpeg", 0.85);
      });
    }).catch(function () { return file; });
  }
  function put(list) {
    return Promise.all(list.slice(0, ALBUM).map(smaller)).then(function (made) {
      const held = new DataTransfer();
      made.forEach(function (file) { held.items.add(file); });
      files.files = held.files;
      chosen();
    });
  }
  function pictures(transfer) {
    return Array.from(transfer ? transfer.files : []).filter(function (file) {
      return /^image\//.test(file.type) || file.type === "application/pdf";
    });
  }
  if (files) {
    files.addEventListener("change", function () { put(Array.from(files.files)); });
    text.addEventListener("paste", function (event) {
      const found = pictures(event.clipboardData);
      if (!found.length) return;
      event.preventDefault();
      put(Array.from(files.files).concat(found));
    });
    ["dragover", "dragleave", "drop"].forEach(function (name) {
      form.addEventListener(name, function (event) {
        if (!event.dataTransfer || Array.from(event.dataTransfer.types).indexOf("Files") < 0) return;
        event.preventDefault();
        box.classList.toggle("dropping", name === "dragover");
        const found = name === "drop" ? pictures(event.dataTransfer) : [];
        if (found.length) put(Array.from(files.files).concat(found));
      });
    });
  }

  // CH5: the mic, only where the browser can record: a tap starts, a second (or 30 s) sends.
  const mic = form.querySelector("[data-chat-mic]");
  const LIMIT = 30;
  let recorder = null, thrownAway = false, counting = null;
  if (mic && navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder) {
    mic.hidden = false;
    mic.addEventListener("click", function () {
      if (recorder) { recorder.stop(); return; }
      navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
        const chunks = [];
        let seconds = 0;
        const tick = function () {
          say("Listening\u2026 " + seconds + " of " + LIMIT + " s. Tap the mic to send.", "Cancel",
            function () { thrownAway = true; if (recorder) recorder.stop(); });
        };
        thrownAway = false;
        recorder = new MediaRecorder(stream);
        recorder.ondataavailable = function (e) { if (e.data.size) chunks.push(e.data); };
        recorder.onstop = function () {
          stream.getTracks().forEach(function (t) { t.stop(); });
          clearInterval(counting);
          const type = recorder.mimeType || "audio/webm";
          recorder = null;
          mic.classList.remove("on");
          mic.setAttribute("aria-pressed", "false");
          say("");
          if (!thrownAway && chunks.length) send(new Blob(chunks, { type: type }));
        };
        recorder.start();
        mic.classList.add("on");
        mic.setAttribute("aria-pressed", "true");
        tick();
        counting = setInterval(function () {
          seconds += 1;
          if (seconds >= LIMIT) { if (recorder) recorder.stop(); return; }
          tick();
        }, 1000);
      }).catch(function () {
        say("The browser didn't let Themi use the microphone. Typing works.");
        mic.hidden = true;
      });
    });
  }
  function send(blob) {
    const body = new FormData();
    body.append("csrf", form.querySelector("input[name=csrf]").value);
    body.append("reply_to", replyTo.value);
    body.append("audio", blob, "clip.webm");
    fetch("/chat/say", { method: "POST", body: body, headers: { "HX-Request": "true" } })
      .then(function (r) { if (!r.ok) throw new Error("refused"); return r.text(); })
      .then(function (html) {
        const old = document.getElementById("chat-log");
        old.outerHTML = html;
        setReply(null, "");
        if (window.htmx) window.htmx.process(document.getElementById("chat-log"));
        toBottom();
      })
      .catch(function () { say("That didn't go through. Try again, or type it."); });
  }

  text.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (text.value.trim() || (files && files.files.length)) form.requestSubmit();
    }
  });

  toBottom();
})();

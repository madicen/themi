// WS19: Emails to archive. A sender's box ticks all of its emails; the bar says what it will
// do ("Archive all 8", or "Archive the 3 ticked"). Without this, the sender's box is sent
// as it is and the server ticks its emails, and the bar's button archives all when nothing
// is ticked.
(function () {
  "use strict";
  document.addEventListener("DOMContentLoaded", function () {
    var form = document.getElementById("noise-form");
    if (!form) return;
    var archive = document.getElementById("noise-archive");
    var keep = document.getElementById("noise-keep");
    var said = document.getElementById("noise-said");
    var mails = form.querySelectorAll("input[name=action]");

    function update() {
      var n = form.querySelectorAll("input[name=action]:checked").length;
      archive.textContent = n ? archive.dataset.some.replace("{n}", n) : archive.dataset.all;
      said.textContent = n ? said.dataset.wordsSome.replace("{n}", n) : said.dataset.wordsAll;
      keep.hidden = !n;
      form.querySelectorAll("input[data-sender]").forEach(function (box) {
        var own = form.querySelectorAll('input[data-in="' + box.dataset.sender + '"]');
        var on = Array.prototype.filter.call(own, function (m) { return m.checked; }).length;
        box.checked = on > 0 && on === own.length;
        box.indeterminate = on > 0 && on < own.length;
      });
    }

    form.querySelectorAll("input[data-sender]").forEach(function (box) {
      box.addEventListener("change", function () {
        form.querySelectorAll('input[data-in="' + box.dataset.sender + '"]').forEach(function (m) {
          m.checked = box.checked;
        });
        update();
      });
    });
    mails.forEach(function (m) { m.addEventListener("change", update); });
    // The sender's own box is only for ticking: its emails are sent one by one.
    form.addEventListener("submit", function () {
      form.querySelectorAll("input[data-sender]").forEach(function (box) { box.disabled = true; });
    });
    update();
  });
})();

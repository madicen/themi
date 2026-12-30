// AP8a: the website as an app on someone's own phone: its service worker, and the Copy button
// for a sign-in link (/phone).
(function () {
  "use strict";
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function () {});
  }
  var added = window.navigator.standalone === true ||
    (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches);
  document.querySelectorAll("[data-when-added]").forEach(function (el) { el.hidden = !added; });
  document.addEventListener("click", function (event) {
    var button = event.target.closest && event.target.closest("[data-copy]");
    if (!button) return;
    var box = document.getElementById(button.dataset.copy);
    box.select();
    function done() { button.textContent = "Copied"; }
    if (navigator.clipboard) navigator.clipboard.writeText(box.value).then(done, function () {});
    else if (document.execCommand("copy")) done();
  });
})();

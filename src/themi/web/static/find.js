// ST3: finding something on a long page (Settings, More, what Themi does alone). Without
// this the box stays hidden and everything is shown.
(function () {
  "use strict";
  var ROWS = ".row-item, .row-plain, .row-link, .menu-entry, [data-find-item]";

  function words(el) {
    return (el.textContent || "").toLowerCase();
  }

  // A row's words: its title, its line, and everything inside it.
  function filter(box, text) {
    var q = text.trim().toLowerCase();
    var found = false;
    document.querySelectorAll("[data-group]").forEach(function (group) {
      var heading = group.querySelector("h2");
      var all = q && heading && words(heading).indexOf(q) !== -1;
      var any = false;
      group.querySelectorAll(ROWS).forEach(function (row) {
        var hit = !q || all || words(row).indexOf(q) !== -1;
        row.hidden = !hit;
        any = any || hit;
      });
      group.hidden = q !== "" && !any;
      found = found || any;
    });
    document.getElementById(box.id.replace(/-find$/, "-none")).hidden = !q || found;
    // Settings' other tabs look for the same thing
    document.querySelectorAll("a[data-tab]").forEach(function (tab) {
      tab.href = tab.getAttribute("href").split("?")[0] + (q ? "?q=" + encodeURIComponent(q) : "");
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("input[data-find]").forEach(function (box) {
      box.parentElement.hidden = false;
      var param = box.dataset.find;
      box.value = (param && new URLSearchParams(window.location.search).get(param)) || "";
      if (box.value) filter(box, box.value);
      ["input", "search"].forEach(function (kind) {
        box.addEventListener(kind, function () {
          filter(box, box.value);
        });
      });
    });
  });
})();

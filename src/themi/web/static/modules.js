// MP6: the Modules page, quicker to use. Everything here is an extra: without it the
// search is a form that looks through every module (as Enter does with it).
(function () {
  "use strict";
  document.documentElement.classList.add("js");

  // Yours and Browse: only what matches is drawn, under its heading. What each is found by
  // is in its `data-module`: its name, its line, other words for it and its group.
  function filter(text) {
    var q = text.trim().toLowerCase();
    document.querySelectorAll("[data-group]").forEach(function (group) {
      var any = false;
      group.querySelectorAll("[data-module]").forEach(function (item) {
        var hit = !q || item.dataset.module.indexOf(q) !== -1;
        item.hidden = !hit;
        any = any || hit;
      });
      group.hidden = !any;
      var rest = group.querySelector("details.show-rest");
      if (rest) rest.open = q !== "" || rest.dataset.opened === "1";
    });
    document.getElementById("module-more").hidden = !q;
  }

  // MP7: a module's page. Settings typed and not saved are asked about before leaving;
  // the setup guide starts folded on a phone, under the settings.
  function modulePage() {
    var dirty = false;
    document.querySelectorAll("form[data-watch]").forEach(function (form) {
      form.addEventListener("input", function () {
        dirty = true;
      });
      form.addEventListener("submit", function () {
        dirty = false;
      });
    });
    window.addEventListener("beforeunload", function (event) {
      if (dirty) {
        event.preventDefault();
        event.returnValue = "";
      }
    });
    var guide = document.querySelector("details.module-guide");
    if (guide && window.matchMedia && window.matchMedia("(max-width: 52rem)").matches) {
      guide.open = false;
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    modulePage();
    var find = document.getElementById("module-find");
    if (!find) return;
    document.querySelectorAll("details.show-rest > summary").forEach(function (summary) {
      summary.addEventListener("click", function () {
        summary.parentElement.dataset.opened = "1"; // theirs, so it stays after a search
      });
    });
    find.addEventListener("input", function () {
      filter(find.value);
    });
    document.addEventListener("keydown", function (event) {
      var tag = (event.target.tagName || "").toLowerCase();
      if (event.key === "/" && tag !== "input" && tag !== "textarea" && tag !== "select") {
        event.preventDefault();
        find.focus();
      }
    });
  });
})();

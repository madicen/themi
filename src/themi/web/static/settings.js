// ST1: the Settings page, quicker to use. Everything here is an extra: without it the rows
// are <details>, Save saves the page, and links to a row open it by themselves (?open=).
(function () {
  "use strict";
  var KEY = "themi.settings.open";

  function words(el) {
    return (el.textContent || "").toLowerCase();
  }

  // A row's words: its title, what it's set to, and every label and hint inside it.
  function filter(text) {
    var q = text.trim().toLowerCase();
    var found = false;
    document.querySelectorAll("[data-group]").forEach(function (group) {
      var all = q && words(group.querySelector("h2")).indexOf(q) !== -1;
      var any = false;
      group.querySelectorAll(".row-item").forEach(function (row) {
        var hit = !q || all || words(row).indexOf(q) !== -1;
        row.hidden = !hit;
        any = any || hit;
      });
      group.hidden = !any;
      found = found || any;
    });
    document.getElementById("settings-none").hidden = found;
    document.querySelectorAll("a[data-tab]").forEach(function (tab) {
      tab.href = tab.getAttribute("href").split("?")[0] + (q ? "?q=" + encodeURIComponent(q) : "");
    });
  }

  function openRow(id) {
    var row = id && document.getElementById(id);
    var details = row && row.querySelector("details");
    if (!details) return;
    details.open = true;
    row.scrollIntoView();
  }

  // Saving reloads the page: the rows that were open, and the place on it, come back.
  function remember() {
    var open = [];
    document.querySelectorAll(".row-item > details[open]").forEach(function (d) {
      open.push(d.parentNode.id);
    });
    try {
      var kept = { path: window.location.pathname, open: open, top: window.scrollY };
      window.sessionStorage.setItem(KEY, JSON.stringify(kept));
    } catch (e) {
      /* no storage here: the page comes back with its rows closed */
    }
  }

  function comeBack() {
    var kept = null;
    try {
      kept = JSON.parse(window.sessionStorage.getItem(KEY) || "null");
      window.sessionStorage.removeItem(KEY);
    } catch (e) {
      return;
    }
    if (!kept || kept.path !== window.location.pathname) return;
    kept.open.forEach(function (id) {
      var row = document.getElementById(id);
      if (row) row.querySelector("details").open = true;
    });
    if (!window.location.hash) window.scrollTo(0, kept.top);
  }

  document.addEventListener("DOMContentLoaded", function () {
    var dirty = false;
    var said = document.getElementById("save-said");
    document.querySelectorAll("form[data-watch]").forEach(function (form) {
      form.addEventListener("input", function (event) {
        if (event.target.form !== form) return; // a busy time's own form
        dirty = true;
        if (said) said.textContent = "Changes not saved yet";
      });
      // A value the browser won't take may be in a closed row, where it can't be shown.
      form.addEventListener(
        "invalid",
        function (event) {
          for (var el = event.target; el && el !== form; el = el.parentElement) {
            if (el.tagName === "DETAILS") el.open = true;
          }
        },
        true
      );
      form.addEventListener("submit", function () {
        dirty = false;
        remember();
      });
    });
    window.addEventListener("beforeunload", function (event) {
      if (dirty) {
        event.preventDefault();
        event.returnValue = "";
      }
    });
    comeBack();
    openRow(window.location.hash.slice(1));
    window.addEventListener("hashchange", function () {
      openRow(window.location.hash.slice(1));
    });
    var find = document.getElementById("settings-find");
    find.parentElement.hidden = false;
    find.value = new URLSearchParams(window.location.search).get("q") || "";
    if (find.value) filter(find.value);
    find.addEventListener("input", function () {
      filter(find.value);
    });
    find.addEventListener("search", function () {
      filter(find.value);
    });
  });
})();

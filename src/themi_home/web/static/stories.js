// SY2: a story, a page of it at a time: on the wall (#wall-view) and on the website's Stories
// page ([data-story-place]). A tap on the words or Go on turns the page; the arrows, Space and
// Escape do too. After "The end." the wall goes back to where it was.
(function (root) {
  "use strict";
  var document = root.document;
  var END_FOR = 8000;  // ms on "The end." before the wall is as it was
  var PLACES = "#wall-view [data-story], [data-story-place] [data-story]";
  var open = null, from = null;  // the story that's up; what opened it, on the website

  function all(el, what) { return Array.prototype.slice.call(el.querySelectorAll(what)); }
  function onWall() { return !!open.el.closest("#wall-view"); }

  function show(page) {
    open.page = Math.max(0, Math.min(page, open.pages.length - 1));
    open.pages.forEach(function (p, n) { p.hidden = n !== open.page; });
    var words = open.el.querySelector("[data-story-on]");
    words.scrollTop = 0;
    open.el.querySelector("[data-story-back]").disabled = open.page === 0;
    open.el.querySelector("[data-story-next]").disabled = ended();
    clearTimeout(open.ending);
    if (ended() && onWall()) open.ending = setTimeout(close, END_FOR);
  }
  function ended() { return open.page === open.pages.length - 1; }
  function on() { if (ended()) close(); else show(open.page + 1); }
  function back() { show(open.page - 1); }
  function close() {
    if (open) open.el.querySelector("[data-story-close]").click();
  }

  function start(el) {
    open = { el: el, pages: all(el, "[data-story-page]"), page: 0, ending: null };
    el.classList.add("telling");
    el.querySelector(".story-foot").hidden = false;
    show(0);
    el.focus({ preventScroll: true });
  }
  function leave() {
    clearTimeout(open.ending);
    open = null;
  }
  // Whatever put it there or took it away: a tap, the wall's own Close, another story.
  function look() {
    var el = document.querySelector(PLACES);
    if (open && open.el !== el) leave();
    if (el && !open) start(el);
  }

  document.addEventListener("click", function (event) {
    if (!open || !event.target.closest) return;
    if (event.target.closest("[data-story-back]")) back();
    else if (event.target.closest("[data-story-next], [data-story-on]")) on();
    else if (event.target.closest("[data-story-close]") && !onWall() && from) {
      event.preventDefault();  // the Stories page is still there, under it
      var opener = from;
      from = null;
      open.el.parentNode.innerHTML = "";
      look();
      opener.focus();
    }
  });
  document.addEventListener("keydown", function (event) {
    if (!open || event.altKey || event.ctrlKey || event.metaKey) return;
    var key = event.key;
    if (key === " " && event.target.closest && event.target.closest("button, a")) return;
    if (key === "Escape") close();
    else if (key === "ArrowLeft") back();
    else if (key === "ArrowRight" || key === " ") { if (!ended()) on(); }
    else return;
    event.preventDefault();
  });
  document.addEventListener("htmx:afterSwap", function (event) {
    if (event.target.matches && event.target.matches("[data-story-place]")) {
      from = event.detail.requestConfig && event.detail.requestConfig.elt;
    }
    look();
  });
  all(document, "#wall-view, [data-story-place]").forEach(function (place) {
    new MutationObserver(look).observe(place, { childList: true });
  });
  look();
})(window);

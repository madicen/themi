// F95: the baby card's "How much?" slider, on the wall and the sitter's page. The line is
// filled up to the thumb (--at, 0 to 1: baby-card.css) and the button says what it logs. Set
// here and not in the page: its style attributes are refused (the site's CSP).
(function () {
  "use strict";
  function show(input) {
    var said = Number(input.value) + "oz";
    input.style.setProperty("--at", (input.value - input.min) / (input.max - input.min));
    input.setAttribute("aria-valuetext", said);
    var words = input.form && input.form.querySelector("[data-ounces]");
    if (words) words.textContent = said;
  }
  function showAll() { document.querySelectorAll(".wall-baby-slide input").forEach(show); }
  document.addEventListener("input", function (event) {
    if (event.target.matches && event.target.matches(".wall-baby-slide input")) show(event.target);
  });
  document.addEventListener("htmx:afterSwap", showAll);
  window.addEventListener("pageshow", showAll);  // Back can bring the page with its slider moved
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", showAll);
  else showAll();
})();

// F95: the baby card's "How much?" slider, on the wall and the sitter's page. The line is
// filled up to the thumb (--at, 0 to 1: baby-card.css) and the button says what it logs. Set
// here and not in the page: its style attributes are refused (the site's CSP).
(function () {
  "use strict";
  function show(input) {
    var said = Number(input.value) + (input.dataset.unit || "oz");
    input.style.setProperty("--at", (input.value - input.min) / (input.max - input.min));
    input.setAttribute("aria-valuetext", said);
    var words = input.form && input.form.querySelector("[data-ounces]");
    if (words) words.textContent = said;
  }
  function showAll() { document.querySelectorAll(".wall-baby-slide input").forEach(show); }
  document.addEventListener("input", function (event) {
    if (event.target.matches && event.target.matches(".wall-baby-slide input")) show(event.target);
  });
  // KB13: "Welcome back": each rough number counted up and down, "–" when nobody said.
  document.addEventListener("click", function (event) {
    var button = event.target.closest && event.target.closest("[data-count] [data-by]");
    if (!button) return;
    var row = button.closest("[data-count]"), input = row.querySelector("input");
    var next = Number(input.value) + Number(button.dataset.by) * Number(row.dataset.step);
    next = Math.max(0, Math.min(Number(row.dataset.most), next));
    input.value = next || "";
    row.querySelector("output").textContent = !next ? "–" : input.name !== "slept" ? next :
      [next >= 60 ? Math.floor(next / 60) + "h" : "", next % 60 ? next % 60 + "m" : ""].join(" ").trim();
  });
  document.addEventListener("htmx:afterSwap", showAll);
  window.addEventListener("pageshow", showAll);  // Back can bring the page with its slider moved
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", showAll);
  else showAll();
})();

// Paper for the printed bill and return slip (D46): A4 with two copies, or one receipt on
// an 80 mm or 58 mm roll printer. Chosen next to the Print button and remembered on this
// computer, so the print right after checkout uses it too. Runs before chalan-print.js.
// A receipt is one copy per print: the main button prints the customer copy (also the print
// right after checkout), "Print Shop Copy" prints the shop's copy on its own.
(function () {
  var KEY = "rms.billPaper";
  var PAPERS = ["a4", "80", "58"];
  var pageSize = document.createElement("style");
  document.head.appendChild(pageSize);

  function saved() {
    try { return localStorage.getItem(KEY); } catch (e) { return null; }
  }

  function apply(paper) {
    if (PAPERS.indexOf(paper) < 0) paper = "a4";
    PAPERS.forEach(function (p) { document.body.classList.remove("paper-" + p); });
    document.body.classList.add("paper-" + paper);
    // A4: the bill keeps its own margin. Receipt: no size, so the roll printer's own
    // paper (set in its Windows driver) decides the length; the bill is as long as it needs.
    pageSize.textContent = paper === "a4" ? "@page { size: A4 portrait; margin: 0; }" : "@page { margin: 0; }";
    document.querySelectorAll("[data-print-label]").forEach(function (label) {
      label.textContent = paper === "a4" ? label.dataset.a4 : "Print Customer Copy";
    });
    document.querySelectorAll("[data-print-copy=shop]").forEach(function (button) {
      button.hidden = paper === "a4";
    });
    return paper;
  }

  var choice = document.querySelector("[data-bill-paper]");
  var paper = apply(saved() || (choice && choice.dataset.default) || "a4");
  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-print-label]").forEach(function (label) {
      label.dataset.a4 = label.dataset.a4 || label.textContent.trim();
    });
    document.querySelectorAll("[data-print-copy]").forEach(function (button) {
      button.addEventListener("click", function () {
        // print-shop-copy swaps which copy a receipt prints (chalan.css); A4 prints both anyway.
        document.body.classList.toggle("print-shop-copy", button.dataset.printCopy === "shop");
        window.print();
      });
    });
    window.addEventListener("afterprint", function () { document.body.classList.remove("print-shop-copy"); });
    choice = document.querySelector("[data-bill-paper]");
    if (!choice) return;
    paper = apply(saved() || choice.dataset.default || "a4");
    choice.value = paper;
    choice.addEventListener("change", function () {
      try { localStorage.setItem(KEY, choice.value); } catch (e) { /* private window: this page only */ }
      apply(choice.value);
    });
  });
})();

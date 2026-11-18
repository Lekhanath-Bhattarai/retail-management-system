// Choosing products for barcode stickers on the product list (D50). Tick products, search
// for others and tick those too: the choice is kept on this computer until the stickers are
// printed or "Clear" is pressed. "Print Labels" then prints the ticked products; with none
// ticked it prints the products shown on the page, as before.
(function () {
  var KEY = "rms.labelPick";
  var button = document.querySelector("[data-label-print]");
  if (!button) return;
  var boxes = Array.prototype.slice.call(document.querySelectorAll("[data-label-pick]"));
  var all = document.querySelector("[data-label-pick-all]");
  var clear = document.querySelector("[data-label-clear]");
  var text = button.querySelector("[data-label-text]");

  function load() {
    try { return JSON.parse(localStorage.getItem(KEY) || "[]").map(String); } catch (e) { return []; }
  }
  var picked = load();
  function save() {
    try { localStorage.setItem(KEY, JSON.stringify(picked)); } catch (e) { /* private window: this page only */ }
  }

  function show() {
    boxes.forEach(function (box) { box.checked = picked.indexOf(box.value) >= 0; });
    if (all) all.checked = boxes.length > 0 && boxes.every(function (box) { return box.checked; });
    var ids = picked.length ? picked : boxes.map(function (box) { return box.value; });
    button.href = button.dataset.base + "?ids=" + ids.join(",");
    text.textContent = picked.length
      ? "Print Labels (" + picked.length + " chosen)"
      : "Print Labels (this page)";
    if (clear) clear.hidden = !picked.length;
  }

  function set(id, on) {
    var at = picked.indexOf(id);
    if (on && at < 0) picked.push(id);
    if (!on && at >= 0) picked.splice(at, 1);
  }
  boxes.forEach(function (box) {
    box.addEventListener("change", function () { set(box.value, box.checked); save(); show(); });
  });
  if (all) all.addEventListener("change", function () {
    boxes.forEach(function (box) { set(box.value, all.checked); });
    save(); show();
  });
  if (clear) clear.addEventListener("click", function () { picked = []; save(); show(); });
  // Printing uses up the choice, so the next round starts empty.
  button.addEventListener("click", function () { if (picked.length) { picked = []; save(); } });
  window.addEventListener("pageshow", function () { picked = load(); show(); });  // back button
  show();
})();

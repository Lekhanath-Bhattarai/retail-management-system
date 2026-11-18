/* Barcode sticker page (templates/barcodes/labels.html): redraws the preview the moment a
   setting changes, so nobody has to press "update". The pages drawn here match the ones
   views.labels draws for the first load. The address bar keeps the settings (a reload or a
   bookmark prints the same), and this browser remembers what stickers show.
   Only the shop's roll (D48): 2 stickers side by side, one row per printed page; "Left
   sticker only" / "Right sticker only" leave the other sticker of every row empty. */
(function () {
  "use strict";

  var form = document.getElementById("settings");
  var pagesBox = document.getElementById("pages");
  var dataNode = document.getElementById("label-items");
  if (!form || !pagesBox || !dataNode) return;

  var items = JSON.parse(dataNode.textContent);
  if (!items.length) return;  // nothing chosen: the page only explains how to choose
  var shopName = form.dataset.shop || "";
  var maxLabels = parseInt(form.dataset.maxLabels, 10) || 600;
  var PREFS_KEY = "barcodeStickerPrefs";
  var PREF_FIELDS = ["layout", "shop", "name", "price", "code", "text"];
  var body = document.body;
  var $ = function (id) { return document.getElementById(id); };

  var field = function (name) { return form.querySelector("[name='" + name + "']:not([type=hidden])"); };
  var checked = function (name) {
    var input = form.querySelector("[name='" + name + "']:checked");
    return input ? input.value : null;
  };
  var number = function (input, fallback) {
    if (!input) return fallback;
    var value = parseFloat(input.value);
    if (isNaN(value)) return fallback;
    return Math.min(Math.max(value, parseFloat(input.min)), parseFloat(input.max));
  };
  var plural = function (n, word) { return n + " " + word + (n === 1 ? "" : "s"); };
  var trim = function (n) { return String(Math.round(n * 10) / 10); };

  // One finished sticker per product, cloned as many times as needed.
  var stickers = {};
  items.forEach(function (item) {
    var label = document.createElement("div");
    label.className = "label";
    var add = function (cls, text) {
      var part = document.createElement("div");
      part.className = cls;
      part.textContent = text;
      label.appendChild(part);
    };
    add("shop", shopName);
    add("name", item.name);
    if (item.price) add("price", item.price);
    label.insertAdjacentHTML("beforeend", item.svg);  // drawn by the server, value escaped there
    add("code", item.value);
    stickers[item.id] = label;
  });

  function side() {  // "left", "right", or "" for both stickers
    var radio = form.querySelector("[name=layout]:checked");
    return (radio && radio.dataset.side) || "";
  }

  function counts() {
    var mode = checked("mode") || "same";
    var copies = number(field("copies"), 1);
    var most = parseInt(field("copies").max, 10);
    return items.map(function (item) {
      if (mode === "stock") return Math.min(Math.max(item.stock || 0, 1), most);
      if (mode === "each") return number(field("q_" + item.id), copies);
      return copies;
    });
  }

  function fitPreview() {
    var rowWidthMm = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--pw")) || 72;
    var room = pagesBox.parentNode.clientWidth - 48;
    var zoom = Math.max(Math.min(2, room / (rowWidthMm * 96 / 25.4)), 0.3);
    pagesBox.style.setProperty("--zoom", zoom);
    var size = zoom > 1.05 ? "Shown " + trim(zoom) + "× bigger than real size so you can read it."
      : zoom < 0.95 ? "Shown smaller to fit your screen." : "Shown at real size.";
    $("preview-note").textContent = size + " Each box is one row of the roll; dotted lines show the sticker edges, they are not printed.";
  }

  function render() {
    // What each sticker shows
    form.querySelectorAll("[data-hide]").forEach(function (box) {
      body.classList.toggle("hide-" + box.dataset.hide, !box.checked);
    });
    body.classList.toggle("big-text", checked("text") === "big");

    // How many
    var mode = checked("mode") || "same";
    form.querySelectorAll(".mode-panel").forEach(function (panel) { panel.hidden = panel.dataset.mode !== mode; });
    var wanted = [];
    counts().forEach(function (count, i) {
      for (var c = 0; c < count; c++) wanted.push(items[i].id);
    });
    var total = wanted.length;
    wanted = wanted.slice(0, maxLabels);
    $("too-many").hidden = total <= maxLabels;

    // Rows of the roll: two stickers each, or only the left or the right one
    var rows = [], only = side();
    if (only) {
      wanted.forEach(function (id) { rows.push(only === "left" ? [id, null] : [null, id]); });
    } else {
      for (var start = 0; start < wanted.length; start += 2) rows.push([wanted[start], wanted[start + 1] || null]);
    }
    var out = document.createDocumentFragment();
    rows.forEach(function (row) {
      var page = document.createElement("section");
      page.className = "page";
      row.forEach(function (id) {
        if (id) return page.appendChild(stickers[id].cloneNode(true));
        var blank = document.createElement("div");
        blank.className = "label empty";
        page.appendChild(blank);
      });
      out.appendChild(page);
    });
    pagesBox.innerHTML = "";
    pagesBox.appendChild(out);

    // Summary and print button
    var count = wanted.length;
    $("summary").innerHTML = count
      ? "<strong>" + plural(count, "sticker") + "</strong> on " + plural(rows.length, "row") + " of the roll"
      : "Nothing to print — every count is 0.";
    $("print-text").textContent = count ? "Print " + plural(count, "sticker") : "Nothing to print";
    $("print-button").disabled = !count;

    fitPreview();
    $("too-small").hidden = !Array.prototype.some.call(
      pagesBox.querySelectorAll(".label:not(.empty)"),
      function (label, n) { return n < 2 + items.length && label.scrollHeight > label.clientHeight + 1; });
    remember(mode);
  }

  // The address bar always holds the current settings; this browser keeps what stickers show.
  function remember(mode) {
    var params = new URLSearchParams();
    params.set("ids", form.elements.ids.value);
    params.set("layout", checked("layout"));
    params.set("mode", mode);
    params.set("copies", field("copies").value);
    if (mode === "each") items.forEach(function (item) { params.set("q_" + item.id, field("q_" + item.id).value); });
    form.querySelectorAll("[data-hide]").forEach(function (box) { if (!box.checked) params.set(box.name, "0"); });
    if (checked("text") === "big") params.set("text", "big");
    try { history.replaceState(null, "", "?" + params.toString()); } catch (e) { /* not important */ }

    var prefs = {};
    PREF_FIELDS.forEach(function (name) {
      var box = form.querySelector("input[type=checkbox][name='" + name + "']");
      prefs[name] = box ? (box.checked ? "1" : "0") : checked(name);
    });
    try { localStorage.setItem(PREFS_KEY, JSON.stringify(prefs)); } catch (e) { /* private window */ }
  }

  function restorePrefs() {
    if (new URLSearchParams(location.search).has("layout")) return;  // a link with settings wins
    var prefs;
    try { prefs = JSON.parse(localStorage.getItem(PREFS_KEY) || "null"); } catch (e) { prefs = null; }
    if (!prefs) return;
    PREF_FIELDS.forEach(function (name) {
      var value = prefs[name];
      if (value == null) return;
      var box = form.querySelector("input[type=checkbox][name='" + name + "']");
      var radio = form.querySelector("input[type=radio][name='" + name + "'][value='" + value + "']");
      if (box) box.checked = value === "1";
      else if (radio) radio.checked = true;  // an old choice (A4, own size) is simply not found
      else if (name === "layout" && value === "single") form.querySelector("[name=layout][value=left]").checked = true;
    });
  }

  form.addEventListener("click", function (event) {
    var step = event.target.closest("[data-step]");
    if (!step) return;
    var input = step.parentNode.querySelector("input");
    var value = (parseInt(input.value, 10) || 0) + parseInt(step.dataset.step, 10);
    input.value = Math.min(Math.max(value, parseInt(input.min, 10)), parseInt(input.max, 10));
    render();
  });
  form.addEventListener("input", render);
  form.addEventListener("change", function (event) {
    // Tidy a typed number once the user leaves the box (e.g. 0 copies becomes 1).
    if (event.target.type === "number" && event.target.value !== "") {
      event.target.value = trim(number(event.target, parseFloat(event.target.min)));
    }
    render();
  });
  form.addEventListener("submit", function (event) { event.preventDefault(); render(); });
  $("print-button").addEventListener("click", function () { window.print(); });
  window.addEventListener("resize", fitPreview);

  restorePrefs();
  render();
})();

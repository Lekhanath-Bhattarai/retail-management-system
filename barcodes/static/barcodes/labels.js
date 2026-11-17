/* Barcode sticker page (templates/barcodes/labels.html): redraws the preview the moment a
   setting changes, so nobody has to press "update". The pages drawn here match the ones
   views.labels draws for the first load. The address bar keeps the settings (a reload or a
   bookmark prints the same), and this browser remembers the paper and what stickers show. */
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
  var A4 = { w: 210, h: 297 };
  var PREFS_KEY = "barcodeStickerPrefs";
  var PREF_FIELDS = ["layout", "cw", "ch", "ckind", "across", "gap", "turn", "shop", "name", "price", "code", "text"];
  var root = document.documentElement;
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

  function layout() {
    var key = checked("layout");
    if (key !== "custom") {
      var radio = form.querySelector("[name=layout]:checked");
      var d = radio.dataset;
      return { kind: d.kind, cols: +d.cols, rows: +d.rows, w: +d.w, h: +d.h, gap: 0 };
    }
    var w = number(field("cw"), 50), h = number(field("ch"), 25);
    if (checked("ckind") === "roll") {
      // A roll may have 2 (or more) stickers side by side: one row of it is one page (D47).
      var across = Math.round(number(field("across"), 1));
      return { kind: "roll", cols: across, rows: 1, w: w, h: h, gap: across > 1 ? number(field("gap"), 2) : 0, custom: true };
    }
    return { kind: "sheet", w: w, h: h, gap: 0, custom: true,
             cols: Math.max(Math.floor((A4.w + 0.01) / w), 1), rows: Math.max(Math.floor((A4.h + 0.01) / h), 1) };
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

  function drawSheetMap(paper, skip) {
    var map = $("sheet-map");
    if (!map) return;
    var total = paper.cols * paper.rows;
    if (map.children.length !== total || map.dataset.cols !== String(paper.cols)) {
      map.dataset.cols = paper.cols;
      map.style.setProperty("--c", paper.cols);
      map.innerHTML = "";
      for (var n = 0; n < total; n++) {
        var cell = document.createElement("button");
        cell.type = "button";
        cell.dataset.slot = n;
        cell.textContent = n + 1;
        cell.setAttribute("aria-label", "Start at sticker " + (n + 1));
        map.appendChild(cell);
      }
    }
    Array.prototype.forEach.call(map.children, function (cell, n) {
      cell.className = n < skip ? "used" : n === skip ? "start" : "";
    });
    var row = Math.floor(skip / paper.cols) + 1, col = (skip % paper.cols) + 1;
    $("skip-text").innerHTML = skip
      ? "Printing starts at sticker <strong>" + (skip + 1) + "</strong> (row " + row + ", column " + col + "). The " + plural(skip, "sticker") + " before it stay empty."
      : "Printing starts at the <strong>top left</strong> sticker.";
    $("skip-reset").hidden = !skip;
  }

  function rowWidth(paper) { return paper.cols * paper.w + (paper.cols - 1) * paper.gap; }

  function fitPreview(paper) {
    var pageWidthPx = (paper.kind === "sheet" ? A4.w : rowWidth(paper)) * 96 / 25.4;
    var room = pagesBox.parentNode.clientWidth - 48;
    var zoom = paper.kind === "roll" ? Math.min(2, room / pageWidthPx) : Math.min(1, room / pageWidthPx);
    zoom = Math.max(zoom, 0.3);
    pagesBox.style.setProperty("--zoom", zoom);
    var size = zoom > 1.05 ? "Shown " + trim(zoom) + "× bigger than real size so you can read it."
      : zoom < 0.95 ? "Shown smaller to fit your screen." : "Shown at real size.";
    $("preview-note").textContent = size + " Dotted lines show the sticker edges; they are not printed.";
  }

  function render() {
    var paper = layout();
    var perPage = paper.cols * paper.rows;
    var skipInput = form.querySelector("[name=skip]");
    var skip = paper.kind === "sheet" ? Math.min(Math.max(parseInt(skipInput.value, 10) || 0, 0), perPage - 1) : 0;
    if (skipInput) skipInput.value = skip;

    // What the paper looks like
    body.classList.toggle("kind-sheet", paper.kind === "sheet");
    body.classList.toggle("kind-roll", paper.kind === "roll");
    root.style.setProperty("--cols", paper.cols);
    root.style.setProperty("--rows", paper.rows);
    root.style.setProperty("--w", paper.w + "mm");
    root.style.setProperty("--h", paper.h + "mm");
    root.style.setProperty("--gap", paper.gap + "mm");
    root.style.setProperty("--pw", rowWidth(paper) + "mm");
    // A driver that turns the page: send it tall and narrow, the stickers turned back (D47).
    var turn = paper.kind === "roll" ? (checked("turn") || "0") : "0";
    body.classList.toggle("turn-90", turn === "90");
    body.classList.toggle("turn-270", turn === "270");
    var size = paper.kind !== "roll" ? "A4"
      : turn === "0" ? rowWidth(paper) + "mm " + paper.h + "mm" : paper.h + "mm " + rowWidth(paper) + "mm";
    $("page-size").textContent = "@page { size: " + size + "; margin: 0; }";
    $("custom-size").hidden = !paper.custom;
    $("roll-across").hidden = checked("ckind") !== "roll";
    $("roll-paper").textContent = trim(rowWidth(paper)) + " × " + trim(paper.h) + " mm";
    $("custom-fit").innerHTML = paper.kind === "sheet"
      ? "Fits <strong>" + paper.cols + " across × " + paper.rows + " down = " + perPage + "</strong> stickers on each A4 sheet."
      : paper.cols > 1
        ? "<strong>" + paper.cols + " stickers</strong> of " + trim(paper.w) + " × " + trim(paper.h) + " mm side by side: each row is " +
          "<strong>" + trim(rowWidth(paper)) + " × " + trim(paper.h) + " mm</strong>. Set that paper size in the printer's preferences."
        : "One sticker of " + trim(paper.w) + " × " + trim(paper.h) + " mm at a time.";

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

    // Pages
    var slots = new Array(skip).fill(null).concat(wanted);
    var pages = [];
    for (var start = 0; start < slots.length; start += perPage) pages.push(slots.slice(start, start + perPage));
    if (pages.length) {  // the last sheet, or the last row of a 2-across roll, is filled with blanks
      var last = pages[pages.length - 1];
      while (last.length < perPage) last.push(undefined);
    }
    var out = document.createDocumentFragment();
    pages.forEach(function (slotsOnPage, p) {
      var page = document.createElement("section");
      page.className = "page";
      page.dataset.caption = paper.kind === "sheet" ? "Sheet " + (p + 1) + " of " + pages.length : "";
      slotsOnPage.forEach(function (id) {
        if (id) return page.appendChild(stickers[id].cloneNode(true));
        var blank = document.createElement("div");
        blank.className = "label empty" + (id === null ? " used" : "");
        page.appendChild(blank);
      });
      out.appendChild(page);
    });
    pagesBox.innerHTML = "";
    pagesBox.appendChild(out);

    // Summary and print button
    var count = wanted.length;
    var where = paper.kind === "sheet" ? " on " + plural(pages.length, "A4 sheet") : " from the label printer";
    $("summary").innerHTML = count ? "<strong>" + plural(count, "sticker") + "</strong>" + where : "Nothing to print — every count is 0.";
    $("print-text").textContent = count ? "Print " + plural(count, "sticker") : "Nothing to print";
    $("print-button").disabled = !count;

    drawSheetMap(paper, skip);
    fitPreview(paper);
    $("too-small").hidden = !Array.prototype.some.call(
      pagesBox.querySelectorAll(".label:not(.empty)"),
      function (label, n) { return n < perPage + items.length && label.scrollHeight > label.clientHeight + 1; });
    remember(mode);
  }

  // The address bar always holds the current settings; this browser keeps the paper choice.
  function remember(mode) {
    var params = new URLSearchParams();
    params.set("ids", form.elements.ids.value);
    params.set("layout", checked("layout"));
    if (checked("layout") === "custom") {
      params.set("cw", field("cw").value);
      params.set("ch", field("ch").value);
      params.set("ckind", checked("ckind"));
      if (checked("ckind") === "roll") {
        params.set("across", field("across").value);
        params.set("gap", field("gap").value);
      }
    }
    if (checked("turn") && checked("turn") !== "0") params.set("turn", checked("turn"));
    params.set("mode", mode);
    params.set("copies", field("copies").value);
    if (mode === "each") items.forEach(function (item) { params.set("q_" + item.id, field("q_" + item.id).value); });
    form.querySelectorAll("[data-hide]").forEach(function (box) { if (!box.checked) params.set(box.name, "0"); });
    if (checked("text") === "big") params.set("text", "big");
    var skip = form.querySelector("[name=skip]").value;
    if (skip !== "0") params.set("skip", skip);
    try { history.replaceState(null, "", "?" + params.toString()); } catch (e) { /* not important */ }

    var prefs = {};
    PREF_FIELDS.forEach(function (name) {
      var box = form.querySelector("input[type=checkbox][name='" + name + "']");
      prefs[name] = box ? (box.checked ? "1" : "0") : (checked(name) || (field(name) && field(name).value));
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
      else if (radio) radio.checked = true;
      else if (field(name)) field(name).value = value;
    });
  }

  form.addEventListener("click", function (event) {
    var step = event.target.closest("[data-step]");
    if (step) {
      var input = step.parentNode.querySelector("input");
      var value = (parseInt(input.value, 10) || 0) + parseInt(step.dataset.step, 10);
      input.value = Math.min(Math.max(value, parseInt(input.min, 10)), parseInt(input.max, 10));
      return render();
    }
    var slot = event.target.closest("[data-slot]");
    if (slot) {
      form.querySelector("[name=skip]").value = slot.dataset.slot;
      return render();
    }
    if (event.target.closest("#skip-reset")) {
      form.querySelector("[name=skip]").value = 0;
      return render();
    }
  });
  form.addEventListener("input", render);
  form.addEventListener("change", function (event) {
    // Tidy a typed number once the user leaves the box (e.g. 0 copies becomes 1).
    if (event.target.type === "number" && event.target.value !== "") {
      event.target.value = trim(number(event.target, parseFloat(event.target.min)));
    }
    if (event.target.name === "layout") form.querySelector("[name=skip]").value = 0;
    render();
  });
  form.addEventListener("submit", function (event) { event.preventDefault(); render(); });
  $("print-button").addEventListener("click", function () { window.print(); });
  window.addEventListener("resize", function () { fitPreview(layout()); });

  restorePrefs();
  render();
})();

/* Product search boxes outside the POS: matches pop up while typing, like the POS
   (inventory:product_search, same search as sales:pos_search). Any
   <input data-product-search="..."> gets the list:
        data-product-search="open"  a pick opens the product's page
        data-product-search="code"  a pick puts the product's SKU in the box and submits its form
   ↑/↓ then Enter or a click picks; Esc closes. Enter without choosing submits the form as
   before, so a USB barcode scanner (types fast, then Enter) is not caught here. */
(function () {
  "use strict";

  var script = document.currentScript;
  var searchUrl = script && script.dataset.searchUrl;
  if (!searchUrl) return;

  var esc = function (s) { var d = document.createElement("div"); d.textContent = s == null ? "" : s; return d.innerHTML; };

  function enhance(input, n) {
    var host = input.parentElement;
    host.classList.add("ps-host");
    var list = document.createElement("ul");
    list.className = "ps-list";
    list.id = "ps-list-" + n;
    list.setAttribute("role", "listbox");
    list.hidden = true;
    host.appendChild(list);
    input.setAttribute("role", "combobox");
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-expanded", "false");
    input.setAttribute("aria-controls", list.id);
    input.autocomplete = "off";

    var results = [], active = -1, timer = null, asked = "";
    var words = function () { return input.value.trim().split(/\s+/).filter(Boolean); };
    var mark = function (text) {  // bold the typed words in the name (split first, so & etc. stay escaped)
      var typed = words().map(function (w) { return w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); });
      if (!typed.length) return esc(text);
      return String(text).split(new RegExp("(" + typed.join("|") + ")", "ig")).map(function (part, k) {
        return k % 2 ? "<b>" + esc(part) + "</b>" : esc(part);
      }).join("");
    };
    var close = function () {
      list.hidden = true; list.innerHTML = ""; active = -1;
      input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant");
    };
    var highlight = function (i) {
      var rows = list.querySelectorAll("[role=option]");
      rows.forEach(function (r, k) { r.classList.toggle("ps-active", k === i); r.setAttribute("aria-selected", k === i ? "true" : "false"); });
      active = i;
      if (rows[i]) { input.setAttribute("aria-activedescendant", rows[i].id); rows[i].scrollIntoView({ block: "nearest" }); }
    };
    var render = function () {
      if (!results.length) {
        list.innerHTML = "<li class=\"ps-none\">No product matches “" + esc(input.value.trim()) + "”. Press Enter to search anyway.</li>";
      } else {
        list.innerHTML = results.map(function (p, i) {
          return "<li role=\"option\" id=\"" + list.id + "-" + i + "\" data-i=\"" + i + "\" class=\"ps-row\">" +
            "<span class=\"ps-text\"><span class=\"ps-name\">" + mark(p.name) + "</span>" +
            "<span class=\"ps-meta\">" + esc(p.sku) + (p.vendor_code ? " · SKU " + esc(p.vendor_code) : "") + (p.brand ? " · " + esc(p.brand) : "") + " · " +
            "<span class=\"" + (p.in_stock ? "ps-ok" : "ps-bad") + "\">Stock " + esc(p.stock) + " " + esc(p.unit) + "</span></span></span>" +
            "<span class=\"ps-price\">Rs " + esc(p.price) + "</span></li>";
        }).join("");
      }
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
      active = -1;
    };
    var lookUp = function () {
      var text = words().join(" ");
      if (!text) { close(); return; }
      if (text === asked) return;
      asked = text;
      fetch(searchUrl + "?q=" + encodeURIComponent(text), { credentials: "same-origin" })
        .then(function (r) { return r.ok && !r.redirected ? r.json() : null; })
        .then(function (body) {
          if (!body || body.q !== words().join(" ")) return;  // typed on meanwhile
          results = body.results;
          render();
        })
        .catch(function () {});
    };
    var pick = function (i) {
      var p = results[i];
      if (!p) return;
      close();
      if (input.dataset.productSearch === "code" && input.form) {
        input.value = p.sku;
        asked = p.sku;
        input.form.submit();
      } else {
        location.href = p.url;
      }
    };

    input.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(lookUp, 150); });
    input.addEventListener("focus", function () {
      if (input.value.trim() && list.innerHTML) { list.hidden = false; input.setAttribute("aria-expanded", "true"); }
    });
    input.addEventListener("keydown", function (event) {
      var count = results.length;
      if (event.key === "ArrowDown" && !list.hidden && count) { event.preventDefault(); highlight((active + 1) % count); }
      else if (event.key === "ArrowUp" && !list.hidden && count) { event.preventDefault(); highlight(active <= 0 ? count - 1 : active - 1); }
      else if (event.key === "Escape" && !list.hidden) { event.preventDefault(); close(); }
      else if (event.key === "Enter") {
        if (!list.hidden && active >= 0) { event.preventDefault(); pick(active); }
        else { clearTimeout(timer); close(); }  // normal search / scanned code
      }
    });
    list.addEventListener("mousedown", function (event) { event.preventDefault(); });  // keep focus in the box
    list.addEventListener("click", function (event) {
      var row = event.target.closest("[data-i]");
      if (row) pick(+row.dataset.i);
    });
    document.addEventListener("click", function (event) { if (!host.contains(event.target)) close(); });
  }

  document.querySelectorAll("input[data-product-search]").forEach(enhance);
})();

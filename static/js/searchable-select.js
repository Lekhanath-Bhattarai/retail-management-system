/* Searchable dropdown (D19). Any <select data-searchable> becomes a type-to-search box;
   the <select> stays in the form (hidden) and is what gets submitted.
   If an element around it has data-add-url, a name that is not in the list can be
   added on the spot: POST name -> {id, name}. Used for Category on the product form.
   Keys: arrows move, Enter picks (never submits the form), Esc closes. */
(function () {
  "use strict";

  var csrfToken = function () {
    var field = document.querySelector("input[name=csrfmiddlewaretoken]");
    return field ? field.value : "";
  };

  function enhance(select) {
    var addBox = select.closest("[data-add-url]");
    var addUrl = addBox ? addBox.dataset.addUrl : null;
    var addLabel = (addBox && addBox.dataset.addLabel) || "item";

    var wrap = document.createElement("div");
    wrap.className = "ss-wrap";
    var input = document.createElement("input");
    input.type = "text";
    input.className = select.className;
    input.autocomplete = "off";
    input.placeholder = select.dataset.placeholder || (addUrl ? "Type to search or add" : "Type to search");
    input.setAttribute("role", "combobox");
    input.setAttribute("aria-expanded", "false");
    var list = document.createElement("ul");
    list.className = "ss-list";
    list.setAttribute("role", "listbox");
    list.hidden = true;
    var note = document.createElement("p");
    note.className = "ss-note";
    note.hidden = true;
    wrap.appendChild(input);
    wrap.appendChild(list);
    wrap.appendChild(note);
    select.insertAdjacentElement("afterend", wrap);
    select.hidden = true;
    select.tabIndex = -1;
    // The browser cannot point at a hidden field, so "required" moves to the visible box.
    input.required = select.required;
    select.required = false;

    var items = [];
    var active = -1;

    function options() {
      return Array.prototype.filter.call(select.options, function (o) { return o.value !== ""; });
    }
    function selectedText() {
      var o = select.options[select.selectedIndex];
      return o && o.value ? o.text : "";
    }
    function say(text, isError) {
      note.textContent = text;
      note.className = "ss-note" + (isError ? " ss-error" : "");
      note.hidden = !text;
    }
    function close() {
      list.hidden = true;
      input.setAttribute("aria-expanded", "false");
    }
    function highlight() {
      Array.prototype.forEach.call(list.children, function (li, i) {
        li.classList.toggle("ss-active", i === active);
        if (i === active) li.scrollIntoView({ block: "nearest" });
      });
    }
    function render() {
      var typed = input.value.trim();
      var q = typed.toLowerCase();
      items = options()
        .filter(function (o) { return !q || o.text.toLowerCase().indexOf(q) !== -1; })
        .map(function (o) { return { label: o.text, value: o.value }; });
      var exact = options().some(function (o) { return o.text.trim().toLowerCase() === q; });
      if (addUrl && typed && !exact) items.push({ label: "+ Add " + addLabel + " “" + typed + "”", add: typed });
      list.innerHTML = "";
      if (!items.length) {
        var empty = document.createElement("li");
        empty.className = "ss-empty";
        empty.textContent = "No match";
        list.appendChild(empty);
      }
      items.forEach(function (item, i) {
        var li = document.createElement("li");
        li.className = "ss-item" + (item.add ? " ss-add" : "");
        li.setAttribute("role", "option");
        li.textContent = item.label;
        li.addEventListener("mousedown", function (event) { event.preventDefault(); choose(i); });
        list.appendChild(li);
      });
      active = items.length ? 0 : -1;
      highlight();
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
    }
    function pick(value, label) {
      select.value = value;
      select.dispatchEvent(new Event("change", { bubbles: true }));
      input.value = label;
      close();
    }
    function choose(i) {
      var item = items[i];
      if (!item) return;
      if (!item.add) { pick(item.value, item.label); say(""); return; }
      say("Adding…");
      var body = new FormData();
      body.append("name", item.add);
      fetch(addUrl, { method: "POST", body: body, credentials: "same-origin", headers: { "X-CSRFToken": csrfToken() } })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); })
        .then(function (res) {
          if (!res.ok) { say(res.body.error || "Could not add it.", true); return; }
          var value = String(res.body.id);
          if (!options().some(function (o) { return o.value === value; })) select.add(new Option(res.body.name, value));
          pick(value, res.body.name);
          say(res.body.created ? "Added “" + res.body.name + "”." : "“" + res.body.name + "” already existed; selected it.");
        })
        .catch(function () { say("Could not reach the server.", true); });
    }

    input.value = selectedText();
    input.addEventListener("focus", function () { input.select(); render(); });
    input.addEventListener("input", function () { say(""); render(); });
    input.addEventListener("keydown", function (event) {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        if (list.hidden) { render(); return; }
        var step = event.key === "ArrowDown" ? 1 : -1;
        active = Math.max(0, Math.min(items.length - 1, active + step));
        highlight();
      } else if (event.key === "Enter") {
        event.preventDefault();  // never submit the whole form from this box
        if (!list.hidden && active >= 0) choose(active);
      } else if (event.key === "Escape") {
        input.value = selectedText();
        close();
      }
    });
    input.addEventListener("blur", function () {
      // Typed an existing name exactly: take it. Otherwise show the real choice again.
      var q = input.value.trim().toLowerCase();
      var match = options().filter(function (o) { return o.text.trim().toLowerCase() === q; })[0];
      if (match) pick(match.value, match.text);
      else if (!q) pick("", "");
      else input.value = selectedText();
      close();
    });
  }

  // Also for forms shown later, in a popup (popup-form.js).
  window.rmsSearchableSelects = function (root) {
    root.querySelectorAll("select[data-searchable]").forEach(enhance);
  };
  window.rmsSearchableSelects(document);
})();

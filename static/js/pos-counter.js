/* POS counter. Loaded by templates/sales/pos_counter.html.
   1. The counter cart is shared by every screen (D21): when another screen changes
      it, the cart panel here refreshes in place (not while you are typing in it).
   2. The cart is the place to adjust the sale (D23): a change to a line's unit,
      quantity, rate or note is saved as soon as you leave the box or press Enter.
   3. Checkout opens a review popup: the items, customer, payment, discount, cash
      received and change; for udharo, what is received now by cash, wallet and bank
      and what stays due. "Confirm Sale" first asks whether the payment has been
      received, then bills. A known phone number shows that customer's name and
      udharo, and fills in the name.
   4. Matching products pop up while typing in the search box; pick one to add it.
   5. Phones: "Scan Items with Camera" keeps the camera open and adds every barcode
      it sees to the cart, with a beep and a buzz. Needs a secure page (https, D22)
      and a browser that reads barcodes (Chrome on Android). */
(function () {
  "use strict";

  document.documentElement.classList.add("pos-js");
  var script = document.currentScript;
  var cartUrl = script.dataset.cartUrl;
  var scanUrl = script.dataset.scanUrl;
  var csrfToken = function () {
    var field = document.querySelector("input[name=csrfmiddlewaretoken]");
    return field ? field.value : "";
  };
  var money = function (n) { return "NPR " + (Math.round(n * 100) / 100).toFixed(2); };
  var panel = function () { return document.getElementById("cart-panel"); };

  // Put a freshly rendered panel in place, keeping the cursor where it was.
  function showPanel(html) {
    var box = document.createElement("template");
    box.innerHTML = html;
    var fresh = box.content.getElementById("cart-panel");
    var current = panel();
    if (!fresh || !current) return;
    var active = document.activeElement, keep = null;
    if (active && current.contains(active) && active.name) {
      var row = active.closest(".pos-line");
      keep = { line: row && row.dataset.line, name: active.name };
    }
    current.replaceWith(fresh);
    if (keep && keep.line) {
      var again = fresh.querySelector(".pos-line[data-line='" + keep.line + "'] [name='" + keep.name + "']");
      if (again) { again.focus(); if (again.select && again.type !== "select-one") again.select(); }
    }
    var count = fresh.dataset.count;
    document.querySelectorAll("[data-checkout]").forEach(function (b) { b.disabled = count === "0"; });
    if (dialog && dialog.open) {  // another screen changed the cart while the popup is open
      var review = fresh.querySelector("#cart-review");
      field("[data-review]").innerHTML = review ? review.innerHTML : "";
      if (count === "0") { errorBox.textContent = "The cart was emptied on another screen."; errorBox.hidden = false; }
    }
    updateTotals();
  }

  // 1. Refresh when another screen changed the cart.
  var busy = false;
  function refreshCart() {
    var current = panel();
    if (!current || busy) return Promise.resolve();
    if (current.contains(document.activeElement) && document.activeElement !== document.body) return Promise.resolve();
    busy = true;
    return fetch(cartUrl + "?since=" + encodeURIComponent(current.dataset.version), { credentials: "same-origin", cache: "no-store" })
      .then(function (r) { return r.status === 200 && !r.redirected ? r.text() : null; })  // 204: unchanged; redirect: logged out
      .then(function (html) { if (html) showPanel(html); })
      .catch(function () {})
      .then(function () { busy = false; });
  }
  setInterval(function () { if (!document.hidden) refreshCart(); }, 1500);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) refreshCart(); });

  // 2. Editing a line: saved on change (leaving the box) or Enter.
  function saveLine(form, action) {
    busy = true;
    return fetch(action || form.action, {
      method: "POST", body: new FormData(form), credentials: "same-origin",
      headers: { "X-CSRFToken": csrfToken(), "X-Requested-With": "pos-counter" },
    })
      .then(function (r) { return r.redirected ? null : r.text(); })
      .then(function (html) { if (html) showPanel(html); else location.reload(); })
      .catch(function () { alert("Could not reach the shop computer. Check the Wi-Fi and try again."); })
      .then(function () { busy = false; });
  }
  document.addEventListener("change", function (event) {
    var input = event.target, form = input.closest(".pos-line");
    if (!form) return;
    var other = form.querySelector(".pos-other");
    if (input.name === "unit") {
      if (input.value === "other") {
        other.hidden = false;
        other.querySelector("[name=unit_name]").focus();
        return;
      }
      other.hidden = true;
    }
    if (input.name === "unit_name" || input.name === "unit_contains") {
      var name = form.querySelector("[name=unit_name]").value.trim();
      var size = form.querySelector("[name=unit_contains]").value.trim();
      if (!name || !size) return;  // wait until both are typed
    }
    saveLine(form);
  });
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (form.classList.contains("pos-line")) {
      event.preventDefault();
      var by = event.submitter;
      saveLine(form, by && by.getAttribute("formaction"));
    } else if (form.dataset.confirm && !confirm(form.dataset.confirm)) {
      event.preventDefault();
    }
  });

  // 3. Checkout popup.
  var section = document.getElementById("checkout");
  var checkoutForm = document.getElementById("checkout-form");
  var dialog = null;
  var field = function (sel) { return checkoutForm.querySelector(sel); };
  var subtotal = function () { var p = panel(); return p ? parseFloat(p.dataset.subtotal) || 0 : 0; };
  var method = function () { var c = field("[name=payment_method]:checked"); return c ? c.value : "CASH"; };
  var discountInput = field("[data-discount]"), percentInput = field("[data-discount-percent]");
  var errorBox = field("[data-checkout-error]"), noteBox = field("[data-checkout-note]");
  var customerDue = null;  // the known customer's udharo before this bill (from the phone lookup)
  var round = function (n) { return Math.round(n * 100) / 100; };
  var amount = function (input) { return Math.max(parseFloat(input.value) || 0, 0); };
  var grandTotal = function () { return round(Math.max(subtotal() - (parseFloat(discountInput.value) || 0), 0)); };
  // Udharo received now, by method (D40): any mix of cash, wallet and bank.
  var paidInputs = function () { return Array.prototype.slice.call(checkoutForm.querySelectorAll("[data-paid-now]")); };
  var paidNow = function () { return round(paidInputs().reduce(function (sum, i) { return sum + amount(i); }, 0)); };
  var methodLabel = { CASH: "Cash", ESEWA: "Wallet", BANK: "Bank / Card" };

  function updateTotals() {
    if (!checkoutForm) return;
    var sub = subtotal(), discount = parseFloat(discountInput.value) || 0;
    var total = grandTotal();
    field("[data-show-subtotal]").textContent = money(sub);
    field("[data-show-discount]").textContent = discount ? "- " + money(discount) : money(0);
    field("[data-show-total]").textContent = money(total);
    var credit = method() === "CREDIT";
    field("[data-phone-hint]").textContent = credit ? "(required for credit)" : "(optional)";
    field("[name=customer_phone]").required = credit;
    field("[data-cash-box]").hidden = method() !== "CASH";
    var received = parseFloat(field("[data-cash-received]").value);
    var change = field("[data-change]"), short = field("[data-short]");
    short.hidden = true;
    change.classList.remove("pos-bad");
    if (isNaN(received)) change.textContent = "—";
    else if (received >= total) change.textContent = money(received - total);
    else {
      change.textContent = money(total - received) + " short";
      change.classList.add("pos-bad");
      field("[data-make-credit]").textContent = "Rest as udharo (" + money(total - received) + ")";
      field("[data-make-discount]").textContent = "Give " + money(total - received) + " as discount";
      short.hidden = false;
    }
    // Udharo: the grand total, what is received now, what stays due, the customer's account after.
    field("[data-credit-box]").hidden = !credit;
    var paid = paidNow(), due = round(Math.max(total - paid, 0));
    var showPaid = field("[data-show-paid]");
    showPaid.textContent = paid > total ? money(paid) + " (more than the total)" : money(paid);
    showPaid.classList.toggle("pos-bad", paid > total);
    field("[data-show-credit-total]").textContent = money(total);
    field("[data-show-due]").textContent = money(due);
    var known = customerDue !== null;
    field("[data-previous-row]").hidden = !known;
    field("[data-after-row]").hidden = !known;
    if (known) {
      field("[data-show-previous]").textContent = money(customerDue);
      field("[data-show-after]").textContent = money(customerDue + due);
    }
  }

  function say(text) {  // a note (not an error) above the confirm button
    noteBox.textContent = text;
    noteBox.hidden = !text;
  }

  function openCheckout() {
    var p = panel();
    if (!p || p.dataset.count === "0") return;
    var review = document.getElementById("cart-review");
    field("[data-review]").innerHTML = review ? review.innerHTML : "";
    var count = +p.dataset.count;
    field("[data-item-count]").textContent = count + (count === 1 ? " item" : " items") + " · review the bill, take the payment, print";
    errorBox.hidden = true;
    say("");
    updateTotals();
    if (dialog && !dialog.open) dialog.showModal();
    field("[name=customer_name]").focus();
  }

  if (section && checkoutForm && window.HTMLDialogElement) {
    dialog = document.createElement("dialog");
    dialog.className = "pos-dialog";
    dialog.setAttribute("aria-labelledby", "checkout-title");
    section.parentNode.insertBefore(dialog, section);
    dialog.appendChild(section);
    var back = field("[data-close-checkout]");
    back.hidden = false;
    back.addEventListener("click", function () { dialog.close(); });
  }
  document.addEventListener("click", function (event) {
    if (event.target.closest("[data-open-checkout]")) {
      event.preventDefault();
      openCheckout();
    }
  });
  if (checkoutForm) {
    checkoutForm.addEventListener("input", function (event) {
      errorBox.hidden = true;  // the person is fixing it
      var sub = subtotal();
      if (event.target === percentInput) {
        var pct = parseFloat(percentInput.value) || 0;
        discountInput.value = String(Math.round(sub * pct) / 100);  // 50, not 50.00
      } else if (event.target === discountInput) {
        var typed = parseFloat(discountInput.value) || 0;
        percentInput.value = sub ? (Math.round(typed / sub * 10000) / 100).toString() : "";
      }
      updateTotals();
    });
    checkoutForm.addEventListener("change", function () { errorBox.hidden = true; updateTotals(); });
    // Cash short: the rest goes on the customer's udharo, the cash taken is received now.
    field("[data-make-credit]").addEventListener("click", function () {
      var received = parseFloat(field("[data-cash-received]").value) || 0;
      field("[name=payment_method][value=CREDIT]").checked = true;
      paidInputs().forEach(function (i) { i.value = i.name === "paid_now_CASH" ? String(round(received)) : "0"; });
      updateTotals();
      var phone = field("[name=customer_phone]");
      if (!phone.value.trim()) phone.focus();
    });
    // Cash short: or let the rest go, added to the discount, so the cash taken pays the bill.
    field("[data-make-discount]").addEventListener("click", function () {
      var sub = subtotal(), shortBy = round(grandTotal() - (parseFloat(field("[data-cash-received]").value) || 0));
      var discount = round((parseFloat(discountInput.value) || 0) + shortBy);
      discountInput.value = String(discount);
      percentInput.value = sub ? (Math.round(discount / sub * 10000) / 100).toString() : "";
      errorBox.hidden = true;
      updateTotals();
      field("[data-checkout]").focus();
    });

    function problemWithBill() {
      var sub = subtotal(), discount = parseFloat(discountInput.value) || 0;
      var total = round(sub - discount), credit = method() === "CREDIT";
      var received = parseFloat(field("[data-cash-received]").value);
      if (!field("[name=customer_name]").value.trim()) return "Enter the customer's name (or keep Walk-in Customer).";
      if (credit && !field("[name=customer_phone]").value.trim()) return "A credit (udharo) bill needs the customer's phone number.";
      if (discount < 0 || discount > sub) return "The discount must be between 0 and the subtotal (" + money(sub) + ").";
      if (method() === "CASH" && !isNaN(received) && received < total) return "Cash received is " + money(total - received) + " less than the total. Take the rest, or press “Rest as udharo” or “Give as discount”.";
      if (credit && paidInputs().some(function (i) { return (parseFloat(i.value) || 0) < 0; })) return "An amount received cannot be below 0.";
      if (credit && paidNow() > total) return "Received now (" + money(paidNow()) + ") is more than the total (" + money(total) + "). Enter only what the shop keeps, and give the change.";
      return "";
    }

    // Before billing: has the money really been received?
    var confirmBox = field("[data-pay-confirm]"), confirmed = false;
    var yesButton = field("[data-confirm-yes]"), noButton = field("[data-confirm-no]");
    var lockButton = function () {
      var button = field("[data-checkout]");
      setTimeout(function () { button.disabled = true; button.textContent = "Saving the bill…"; }, 0);
    };
    function addRow(list, label, value, className) {
      var row = document.createElement("div"), dt = document.createElement("dt"), dd = document.createElement("dd");
      if (className) row.className = className;
      dt.textContent = label;
      dd.textContent = value;
      row.appendChild(dt);
      row.appendChild(dd);
      list.appendChild(row);
    }
    function askReceived() {
      var total = grandTotal(), sum = field("[data-confirm-sum]");
      var name = field("[name=customer_name]").value.trim();
      var title, lead, yes = "Yes, received · Print bill", no = "No · Put on udharo";
      sum.innerHTML = "";
      addRow(sum, "Grand total", money(total), "pos-confirm-total");
      if (method() === "CREDIT") {
        var paid = paidNow(), due = round(total - paid);
        paidInputs().forEach(function (i) {
          if (amount(i) > 0) addRow(sum, "Received in " + methodLabel[i.name.replace("paid_now_", "")], money(amount(i)));
        });
        if (paid === 0) {
          title = "Put the whole bill on udharo?";
          lead = "Nothing is received now. " + money(total) + " goes on " + name + "'s account.";
          yes = "Yes, put on udharo · Print bill";
          no = "";
        } else {
          title = "Has " + money(paid) + " been received?";
          lead = due > 0
            ? "Check the money is in the drawer, the wallet or the bank. The remaining " + money(due) + " goes on " + name + "'s udharo."
            : "Check the money is in the drawer, the wallet or the bank. The bill is paid in full, so nothing goes on udharo.";
          no = "No, not received";
        }
        if (due > 0) addRow(sum, "Remaining on udharo", money(due), "pos-confirm-due");
        if (due > 0 && customerDue !== null) addRow(sum, "Total udharo after this bill", money(customerDue + due));
      } else if (method() === "CASH") {
        var received = parseFloat(field("[data-cash-received]").value);
        title = "Has the cash been received?";
        lead = "Count " + money(total) + " in cash before printing the bill.";
        if (!isNaN(received)) {
          addRow(sum, "Cash received", money(received));
          addRow(sum, "Change to give", money(received - total), "pos-confirm-change");
        }
      } else if (method() === "ESEWA") {
        title = "Has the wallet payment arrived?";
        lead = "Check the wallet app shows " + money(total) + " received from the customer.";
      } else {
        title = "Has the bank / card payment been received?";
        lead = "Check the bank transfer or the card slip shows " + money(total) + ".";
      }
      field("[data-confirm-title]").textContent = title;
      field("[data-confirm-lead]").textContent = lead;
      yesButton.textContent = yes;
      noButton.textContent = no;
      noButton.hidden = !no;
      say("");
      confirmBox.showModal();
      yesButton.focus();
    }
    yesButton.addEventListener("click", function () {
      confirmed = true;
      confirmBox.close();
      if (checkoutForm.requestSubmit) checkoutForm.requestSubmit();
      else { lockButton(); checkoutForm.submit(); }
    });
    // Not received: a paid bill goes on udharo instead; an udharo bill keeps nothing as received now.
    noButton.addEventListener("click", function () {
      confirmBox.close();
      var wasCredit = method() === "CREDIT", phone = field("[name=customer_phone]");
      field("[name=payment_method][value=CREDIT]").checked = true;
      paidInputs().forEach(function (i) { i.value = "0"; });
      updateTotals();
      var next = phone.value.trim() ? "Check it, then confirm again." : "Enter the customer's phone number, then confirm again.";
      say((wasCredit ? "Nothing received now: the whole " : "Changed to Credit (udharo): the whole ") +
        money(grandTotal()) + " goes on the customer's account. " + next);
      (phone.value.trim() ? field("[data-checkout]") : phone).focus();
    });
    field("[data-confirm-back]").addEventListener("click", function () { confirmBox.close(); });

    checkoutForm.addEventListener("submit", function (event) {
      if (confirmed) { lockButton(); return; }  // "Yes, received"
      var problem = problemWithBill();
      if (problem) {
        event.preventDefault();
        errorBox.textContent = problem;
        errorBox.hidden = false;
        return;
      }
      if (confirmBox && confirmBox.showModal) {
        event.preventDefault();
        askReceived();
        return;
      }
      lockButton();
    });
    updateTotals();

    var phoneInput = field("[name=customer_phone]"), nameInput = field("[name=customer_name]");
    var addressInput = field("[name=customer_address]");
    var customerHint = field("[data-customer-hint]"), lookedUp = "", lookupTimer = null;
    function showCustomer(found) {
      customerHint.textContent = "";
      customerDue = found.found ? parseFloat(found.due) || 0 : null;
      updateTotals();
      if (!found.found) { customerHint.hidden = true; return; }
      var due = parseFloat(found.due) || 0;
      var link = document.createElement("a");
      link.href = found.url;
      link.target = "_blank";
      link.textContent = found.name;
      customerHint.appendChild(link);
      customerHint.appendChild(document.createTextNode(due > 0 ? " · " + money(due) + " udharo due" : " · no udharo due"));
      customerHint.classList.toggle("pos-customer-due", due > 0);
      customerHint.hidden = false;
      var typed = nameInput.value.trim();
      if (!typed || typed === "Walk-in Customer") nameInput.value = found.name;
      if (!addressInput.value.trim() && found.address) addressInput.value = found.address;
    }
    function lookUpCustomer() {
      var phone = phoneInput.value.replace(/[\s\-().]/g, "");
      if (phone === lookedUp) return;
      lookedUp = phone;
      if (phone.length < 7) { showCustomer({ found: false }); return; }
      fetch(phoneInput.dataset.customerUrl + "?phone=" + encodeURIComponent(phone), { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : { found: false }; })
        .then(function (found) { if (phone === lookedUp) showCustomer(found); })
        .catch(function () {});
    }
    phoneInput.addEventListener("input", function () {
      clearTimeout(lookupTimer);
      lookupTimer = setTimeout(lookUpCustomer, 300);
    });
  }

  // 4. Matches pop up while typing in the search box. Click one (or a unit button) to add
  //    it; ↑/↓ then Enter does the same; Esc closes. Enter without choosing still searches
  //    or adds a scanned code, so a USB scanner (types fast, then Enter) is not caught here.
  var searchUrl = script.dataset.searchUrl;
  var q = document.getElementById("pos-q");
  var list = document.getElementById("pos-suggest");
  if (q && list && searchUrl) {
    var results = [], active = -1, timer = null, asked = "";
    var esc = function (s) { var d = document.createElement("div"); d.textContent = s == null ? "" : s; return d.innerHTML; };
    var mark = function (text) {  // bold the typed words in the name
      var html = esc(text);
      q.value.trim().split(/\s+/).filter(Boolean).forEach(function (w) {
        html = html.replace(new RegExp("(" + w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "ig"), "<b>$1</b>");
      });
      return html;
    };
    var close = function () { list.hidden = true; list.innerHTML = ""; active = -1; q.setAttribute("aria-expanded", "false"); q.removeAttribute("aria-activedescendant"); };
    var highlight = function (i) {
      var rows = list.querySelectorAll("[role=option]");
      rows.forEach(function (r, n) { r.classList.toggle("pos-suggest-active", n === i); r.setAttribute("aria-selected", n === i ? "true" : "false"); });
      active = i;
      if (rows[i]) { q.setAttribute("aria-activedescendant", rows[i].id); rows[i].scrollIntoView({ block: "nearest" }); }
    };
    var render = function () {
      if (!results.length) {
        list.innerHTML = "<li class=\"pos-suggest-none\">No product matches “" + esc(q.value.trim()) + "”. Press Enter to search anyway.</li>";
      } else {
        list.innerHTML = results.map(function (p, i) {
          var units = [{ label: "+ 1 " + p.unit, price: p.price, pack: "", ok: p.in_stock }].concat(p.packs.map(function (k) {
            return { label: "+ 1 " + k.name + " (" + k.contains + ")", price: k.price, pack: k.id, ok: k.in_stock };
          }));
          return "<li role=\"option\" id=\"pos-suggest-" + i + "\" data-i=\"" + i + "\" class=\"pos-suggest-row" + (p.in_stock ? "" : " pos-suggest-out") + "\">" +
            "<span class=\"pos-suggest-text\"><span class=\"pos-name\">" + mark(p.name) + "</span>" +
            "<span class=\"pos-muted pos-mono\">" + esc(p.sku) + (p.vendor_code ? " · SKU " + esc(p.vendor_code) : "") + (p.brand ? " · " + esc(p.brand) : "") + " · " +
            "<span class=\"" + (p.in_stock ? "pos-ok" : "pos-bad") + "\">Stock " + esc(p.stock) + " " + esc(p.unit) + "</span></span></span>" +
            "<span class=\"pos-add-buttons\">" + units.map(function (u) {
              return "<button type=\"button\" tabindex=\"-1\" class=\"pos-btn pos-btn-add\" data-i=\"" + i + "\" data-pack=\"" + u.pack + "\"" +
                (u.ok ? "" : " disabled") + ">" + esc(u.label) + " · " + esc(u.price) + "</button>";
            }).join("") + "</span></li>";
        }).join("");
      }
      list.hidden = false;
      q.setAttribute("aria-expanded", "true");
      active = -1;
    };
    var lookUp = function () {
      var text = q.value.trim();
      if (!text) { close(); return; }
      if (text === asked) return;
      asked = text;
      fetch(searchUrl + "?q=" + encodeURIComponent(text), { credentials: "same-origin" })
        .then(function (r) { return r.redirected ? null : r.json(); })
        .then(function (body) {
          if (!body || body.q !== q.value.trim().split(/\s+/).join(" ")) return;  // typed on meanwhile
          results = body.results;
          render();
        })
        .catch(function () {});
    };
    var add = function (i, pack) {
      var p = results[i];
      if (!p) return;
      var unit = pack ? p.packs.filter(function (k) { return String(k.id) === String(pack); })[0] : null;
      if (unit ? !unit.in_stock : !p.in_stock) return;
      var body = new FormData();
      body.append("quantity", "1");
      if (pack) body.append("pack", pack);
      fetch(p.add_url, { method: "POST", body: body, credentials: "same-origin", headers: { "X-CSRFToken": csrfToken(), "X-Requested-With": "pos-counter" } })
        .then(function (r) { return r.redirected ? null : r.text(); })
        .then(function (html) { if (html) showPanel(html); else location.reload(); })
        .catch(function () { alert("Could not reach the shop computer. Check the Wi-Fi and try again."); });
      q.value = "";
      asked = "";
      close();
      q.focus();
    };

    q.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(lookUp, 150); });
    q.addEventListener("focus", function () { if (q.value.trim() && list.innerHTML) { list.hidden = false; q.setAttribute("aria-expanded", "true"); } });
    q.addEventListener("keydown", function (event) {
      var count = results.length;
      if (event.key === "ArrowDown" && !list.hidden && count) { event.preventDefault(); highlight((active + 1) % count); }
      else if (event.key === "ArrowUp" && !list.hidden && count) { event.preventDefault(); highlight(active <= 0 ? count - 1 : active - 1); }
      else if (event.key === "Escape" && !list.hidden) { event.preventDefault(); close(); }
      else if (event.key === "Enter") {
        if (!list.hidden && active >= 0) { event.preventDefault(); add(active, ""); }
        else { clearTimeout(timer); close(); }  // normal search / scanned code
      }
    });
    list.addEventListener("mousedown", function (event) { event.preventDefault(); });  // keep focus in the box
    list.addEventListener("click", function (event) {
      var target = event.target.closest("[data-i]");
      if (!target) return;
      add(+target.dataset.i, target.dataset.pack || "");
    });
    document.addEventListener("click", function (event) { if (!event.target.closest(".pos-q-wrap")) close(); });
  }

  // 5. Live camera scanning on phones.
  var button = document.querySelector("[data-live-scan]");
  var setupHint = document.querySelector("[data-live-scan-setup]");
  if (!button) return;
  var canLive = "BarcodeDetector" in window && window.isSecureContext && navigator.mediaDevices;
  if (!canLive) {
    // Chrome on Android hides the barcode reader on plain http pages: point to the one-time setup.
    if (setupHint && !window.isSecureContext && /Android/i.test(navigator.userAgent)) setupHint.hidden = false;
    return;
  }
  BarcodeDetector.getSupportedFormats().then(function (formats) {
    if (!formats.length) return;
    button.hidden = false;
    button.addEventListener("click", function () { openScanner(formats); });
  }).catch(function () {});

  var audio = null;
  function beep(ok) {
    try {
      audio = audio || new (window.AudioContext || window.webkitAudioContext)();
      var tone = audio.createOscillator(), volume = audio.createGain();
      tone.frequency.value = ok ? 1000 : 220;
      volume.gain.value = 0.15;
      tone.connect(volume).connect(audio.destination);
      tone.start();
      tone.stop(audio.currentTime + (ok ? 0.12 : 0.35));
    } catch (e) { /* no sound is fine */ }
    if (navigator.vibrate) navigator.vibrate(ok ? 60 : [80, 60, 80]);
  }

  function openScanner(formats) {
    var scanDialog = document.createElement("dialog");
    scanDialog.className = "bc-dialog";
    scanDialog.innerHTML = "<h2>Scan items into the cart</h2><video playsinline muted></video>" +
      "<p data-status style=\"margin:.25rem 0;font-weight:600;min-height:1.5em\">Starting camera…</p>" +
      "<p class=\"bc-muted\" data-total style=\"margin:0 0 .75rem\"></p>" +
      "<div class=\"bc-actions\"><button class=\"bc-btn bc-btn-primary\" type=\"button\" data-done>Done</button></div>";
    document.body.appendChild(scanDialog);
    var video = scanDialog.querySelector("video");
    var status = scanDialog.querySelector("[data-status]");
    var total = scanDialog.querySelector("[data-total]");
    var detector = new BarcodeDetector({ formats: formats });
    var stream = null, timer = null, sending = false;
    var lastCode = "", lastSeen = 0;

    var say = function (text, color) { status.textContent = text; status.style.color = color || ""; };
    var stop = function () {
      if (timer) clearTimeout(timer);
      if (stream) stream.getTracks().forEach(function (t) { t.stop(); });
      scanDialog.remove();
      refreshCart();
    };
    scanDialog.addEventListener("close", stop);
    scanDialog.querySelector("[data-done]").addEventListener("click", function () { scanDialog.close(); });
    scanDialog.showModal();
    beep(true);  // unlocks sound on phones: it must start from a tap

    function send(code) {
      sending = true;
      var body = new FormData();
      body.append("code", code);
      fetch(scanUrl, { method: "POST", body: body, credentials: "same-origin", headers: { "X-CSRFToken": csrfToken() } })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); })
        .then(function (res) {
          var b = res.body;
          if (!res.ok) { beep(false); say("✗ " + (b.error || "Not added."), "#b91c1c"); return; }
          beep(true);
          say("✓ " + b.name + " — " + b.quantity + " " + b.unit + " in cart", "#047857");
          if (b.low_stock) say("✓ " + b.name + " — " + b.quantity + " " + b.unit + " in cart (more than in stock!)", "#b45309");
          total.textContent = b.count + " item" + (b.count === 1 ? "" : "s") + " · NPR " + b.total;
          refreshCart();
        })
        .catch(function () { beep(false); say("✗ Could not reach the shop computer.", "#b91c1c"); })
        .then(function () { sending = false; });
    }

    function look() {
      detector.detect(video).then(function (codes) {
        var now = Date.now();
        if (codes.length) {
          var code = codes[0].rawValue;
          // The same box held in front of the camera counts once. Take it away
          // for a moment and scan it again to add another.
          if (code === lastCode && now - lastSeen < 1200) {
            lastSeen = now;
          } else if (!sending) {  // while one is being added, a new code waits for the next look
            lastCode = code;
            lastSeen = now;
            send(code);
          }
        }
        timer = setTimeout(look, 120);
      }).catch(function () { timer = setTimeout(look, 400); });
    }

    navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false })
      .then(function (s) { stream = s; video.srcObject = s; return video.play(); })
      .then(function () { say("Point the camera at a barcode."); look(); })
      .catch(function () { say("The camera could not start. Allow the camera for this site and try again.", "#b91c1c"); });
  }
})();

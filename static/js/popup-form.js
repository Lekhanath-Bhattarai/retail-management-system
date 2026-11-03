/* Edit and Adjust Stock in a popup over the page, instead of going to another page.
   Any <a data-popup href="..."> opens that page's form in a <dialog>: the view sends the
   form alone when asked with "X-Popup: 1" (inventory/views.py _popup). Saving posts the
   form the same way; mistakes come back into the popup, a success (204) reloads this page,
   which then shows the message and the new numbers. Anything unexpected (no permission,
   signed out, no connection) simply opens the normal page, as without this script.
   Inside the form, [data-popup-close] (Cancel) closes the popup. Esc closes it too. */
(function () {
  "use strict";

  var dialog, body, current;

  function build() {
    dialog = document.createElement("dialog");
    dialog.className = "pp-dialog";
    dialog.setAttribute("aria-label", "Form");
    var close = document.createElement("button");
    close.type = "button";
    close.className = "pp-close";
    close.setAttribute("aria-label", "Close");
    close.innerHTML = "&times;";
    close.addEventListener("click", function () { dialog.close(); });
    body = document.createElement("div");
    body.className = "pp-body";
    dialog.appendChild(close);
    dialog.appendChild(body);
    dialog.addEventListener("close", function () { body.innerHTML = ""; current = null; });
    body.addEventListener("click", function (event) {
      if (event.target.closest("[data-popup-close]")) {
        event.preventDefault();
        dialog.close();
      }
    });
    body.addEventListener("submit", function (event) {
      var form = event.target, url = current;
      event.preventDefault();
      var button = form.querySelector("button[type=submit]");
      if (button) button.disabled = true;
      send(url, { method: "POST", body: new FormData(form) }, function () {
        form.action = url;  // could not do it here: post it the normal way
        form.submit();
      });
    });
    document.body.appendChild(dialog);
  }

  function show(html) {
    body.innerHTML = html;
    if (window.rmsSearchableSelects) window.rmsSearchableSelects(body);
    if (window.rmsBarcodeInputs) window.rmsBarcodeInputs(body);
    var title = body.querySelector("h1");
    if (title) dialog.setAttribute("aria-label", title.textContent.trim());
    if (!dialog.open) dialog.showModal();
    var error = body.querySelector(".errorlist");
    var field = (error && error.closest("div") && error.closest("div").querySelector("input, select, textarea")) ||
      body.querySelector("input:not([type=hidden]):not([disabled]), select, textarea");
    if (field) field.focus();
  }

  function send(url, options, fallback) {
    options.headers = { "X-Popup": "1" };
    options.credentials = "same-origin";
    fetch(url, options).then(function (r) {
      if (r.status === 204) { location.reload(); return; }
      if (!r.ok || r.redirected) { fallback(); return; }
      return r.text().then(show);
    }).catch(fallback);
  }

  document.addEventListener("click", function (event) {
    var link = event.target.closest("a[data-popup]");
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return;
    event.preventDefault();
    if (!dialog) build();
    current = link.href;
    send(current, { method: "GET" }, function () { location.href = link.href; });
  });
})();

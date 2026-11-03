/* Small changes in a popup over the page, like the POS checkout, instead of another page.

   1. <a data-popup href="...">: that page's form opens in the popup. The page is fetched
      with "X-Popup: 1" and its [data-popup-body] is shown (with any message). Saving posts
      the same way: mistakes come back into the popup; when it is done the server answers
      204 (core.middleware.PopupMiddleware) and this page reloads, showing the message and
      the new numbers. data-popup="go" goes to the saved thing instead (a new product).
      data-popup-wide: a wider popup whose fields stay side by side (product form,
      Adjust Stock). Anything unexpected opens the normal page.
   2. <div id="x" data-popup-section="Title">: a form on the page itself. It is hidden and
      its <button data-popup-open="x" hidden> is shown; the button opens it in the popup.
      It posts the normal way. A section with mistakes in it (.errorlist, or
      data-popup-start) opens by itself.
   3. <form data-popup-confirm="Delete {name}?">: asks first, in a small popup.
      {field} is replaced by what is typed in that field (empty: its placeholder). data-popup-yes="Delete" names
      the button, data-popup-danger makes it red.
   4. window.rmsTell("...") shows a message with OK, instead of the browser's alert().
   Inside a popup, [data-popup-close] (Cancel) closes it; so do × and Esc.
   Without this script every form simply shows and works on its page. */
(function () {
  "use strict";

  // Like the checkout: the title and Cancel on top, the form below.
  function makeDialog(className) {
    var dialog = document.createElement("dialog");
    dialog.className = className;
    var head = document.createElement("div");
    head.className = "pp-head";
    var title = document.createElement("h2");
    title.className = "pp-title";
    var close = document.createElement("button");
    close.type = "button";
    close.className = "pp-back";
    close.textContent = "Cancel";
    close.addEventListener("click", function () { dialog.close(); });
    head.appendChild(title);
    head.appendChild(close);
    var body = document.createElement("div");
    body.className = "pp-body";
    dialog.appendChild(head);
    dialog.appendChild(body);
    document.body.appendChild(dialog);
    return { dialog: dialog, title: title, body: body };
  }

  var popup = makeDialog("pp-dialog");
  var ask = makeDialog("pp-dialog pp-ask");
  var state = null;  // {url, go} for a fetched form, {section, home} for a form from the page

  // Empty the popup; a form from the page goes back to its place, hidden.
  function reset() {
    if (state && state.section) {
      state.home.parentNode.insertBefore(state.section, state.home);
      state.home.remove();
      state.section.hidden = true;
    }
    popup.body.innerHTML = "";
    state = null;
  }
  popup.dialog.addEventListener("close", reset);
  ask.dialog.addEventListener("click", function (event) {
    if (event.target === ask.dialog) ask.dialog.close();  // a click outside: no
  });
  document.addEventListener("click", function (event) {
    if (event.target.closest(".pp-body [data-popup-close]")) {
      event.preventDefault();
      event.target.closest("dialog").close();
    }
  });

  // The form's own heading becomes the popup's title.
  function showPopup(fallback) {
    var heading = popup.body.querySelector("h1, h2");
    var label = (heading && heading.textContent.trim()) || fallback || "";
    if (heading) heading.classList.add("pp-moved");
    popup.title.textContent = label;
    popup.dialog.setAttribute("aria-label", label || "Form");
    popup.dialog.classList.toggle("pp-wide", !!(state && state.wide));
    if (window.rmsSearchableSelects) window.rmsSearchableSelects(popup.body);
    if (window.rmsBarcodeInputs) window.rmsBarcodeInputs(popup.body);
    if (!popup.dialog.open) popup.dialog.showModal();
    var error = popup.body.querySelector(".errorlist");
    var box = error && error.parentElement;
    var field = (box && box.querySelector("input:not([type=hidden]), select, textarea")) ||
      popup.body.querySelector("input:not([type=hidden]):not([disabled]):not([readonly]), select, textarea");
    if (field) field.focus();
  }

  // --- 1. A form fetched from its own page ---------------------------------------------

  function fromPage(html) {
    var page = new DOMParser().parseFromString(html, "text/html");
    var body = page.querySelector("[data-popup-body]");
    if (!body) return null;
    var notes = page.querySelector("[data-popup-messages]");
    return (notes ? notes.outerHTML : "") + body.innerHTML;
  }

  function send(url, options, fallback) {
    options.headers = { "X-Popup": "1" };
    options.credentials = "same-origin";
    fetch(url, options).then(function (r) {
      if (r.status === 204) {
        var target = r.headers.get("X-Popup-Go");
        if (options.method === "POST" && state && state.go && target) location.href = target;
        else location.reload();
        return;
      }
      if (!r.ok || r.redirected) { fallback(); return; }
      return r.text().then(function (html) {
        var found = fromPage(html);
        if (found === null) { fallback(); return; }
        popup.body.innerHTML = found;
        showPopup();
      });
    }).catch(fallback);
  }

  document.addEventListener("click", function (event) {
    var link = event.target.closest("a[data-popup]");
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return;
    event.preventDefault();
    reset();
    state = { url: link.href, go: link.dataset.popup === "go", wide: link.hasAttribute("data-popup-wide") };
    send(link.href, { method: "GET" }, function () { location.href = link.href; });
  });

  // --- 3. Asking first, then 1. posting a fetched form -----------------------------------

  function question(form) {
    return form.dataset.popupConfirm.replace(/\{(\w+)\}/g, function (all, name) {
      var field = form.elements[name];
      return field ? field.value || field.placeholder || all : all;  // empty: what it stands for
    });
  }

  // The small popup: a title, a sentence, and Cancel + the button (or OK alone).
  function smallPopup(title, sentence, button, kind, then) {
    ask.body.innerHTML = "";
    var text = document.createElement("p");
    text.className = "pp-question";
    text.textContent = sentence;
    var actions = document.createElement("div");
    actions.className = "pp-actions";
    if (then) {
      var no = document.createElement("button");
      no.type = "button";
      no.className = "pp-btn pp-btn-no";
      no.textContent = "Cancel";
      no.addEventListener("click", function () { ask.dialog.close(); });
      actions.appendChild(no);
    }
    var yes = document.createElement("button");
    yes.type = "button";
    yes.className = "pp-btn pp-btn-" + kind;
    yes.textContent = button;
    yes.addEventListener("click", function () {
      ask.dialog.close();
      if (then) then();
    });
    actions.appendChild(yes);
    ask.body.appendChild(text);
    ask.body.appendChild(actions);
    ask.title.textContent = title;
    ask.dialog.setAttribute("aria-label", sentence);
    if (!ask.dialog.open) ask.dialog.showModal();
    yes.focus();
  }

  function confirmFirst(form, submitter) {
    smallPopup("Please confirm", question(form), form.dataset.popupYes || "Yes",
      form.hasAttribute("data-popup-danger") ? "danger" : "yes", function () {
        form.dataset.popupAsked = "1";
        if (submitter) form.requestSubmit(submitter); else form.requestSubmit();
      });
  }

  // Instead of the browser's alert() box: window.rmsTell("Could not reach ...").
  window.rmsTell = function (sentence) { smallPopup("Please note", sentence, "OK", "yes"); };

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (form.dataset.popupConfirm && !form.dataset.popupAsked) {
      event.preventDefault();
      confirmFirst(form, event.submitter);
      return;
    }
    delete form.dataset.popupAsked;
    if (!state || !state.url || !popup.body.contains(form) || event.defaultPrevented) return;
    event.preventDefault();
    var url = form.getAttribute("action") ? form.action : state.url;
    var button = event.submitter || form.querySelector("button[type=submit]");
    var data = new FormData(form, event.submitter || undefined);
    if (button) button.disabled = true;
    send(url, { method: "POST", body: data }, function () {
      form.action = url;  // could not do it here: post it the normal way
      form.submit();
    });
  });

  // --- 2. A form from this page --------------------------------------------------------

  function openSection(section) {
    reset();
    var home = document.createComment("popup");
    section.parentNode.insertBefore(home, section);
    popup.body.appendChild(section);
    section.hidden = false;
    state = { section: section, home: home, wide: section.hasAttribute("data-popup-wide") };
    showPopup(section.dataset.popupSection);
  }

  document.querySelectorAll("[data-popup-section]").forEach(function (section) {
    section.hidden = true;
    document.querySelectorAll('[data-popup-open="' + section.id + '"]').forEach(function (button) {
      button.hidden = false;
      button.addEventListener("click", function () { openSection(section); });
    });
  });
  var start = document.querySelector("[data-popup-section][data-popup-start], [data-popup-section] .errorlist");
  if (start) openSection(start.closest("[data-popup-section]"));
})();

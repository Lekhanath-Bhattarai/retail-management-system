/* Amount and quantity boxes (D45). Loaded by templates/base.html.
   Every <input type="number">, also those that arrive later (popups, the POS cart),
   becomes a plain text box made for typing numbers:
   - no up/down arrows; the mouse wheel and the arrow keys never change the value;
   - only digits and one decimal point (a minus only where min allows it), with at most
     the decimals its step allows: step 0.01 = 2 (money), 0.001 or "any" = 3 (quantity);
   - an exact number shows without decimals: 50.00 is shown as 50, 12.500 as 12.5;
   - min and max still stop the form, with a plain message;
   - the whole value is selected on focus, so typing replaces it.
   The server checks everything again (core/numbers.py). Without this script the boxes
   stay ordinary number boxes. */
(function () {
  "use strict";

  function decimalsFor(input) {
    var step = input.getAttribute("step");
    if (!step || step === "any") return step ? 3 : 0;
    var dot = step.indexOf(".");
    return dot < 0 ? 0 : step.length - dot - 1;
  }

  // While typing: drop what is not part of a number, keep one point and the allowed decimals.
  function tidy(text, input) {
    var minus = input.dataset.numNegative === "1" && text.trim().charAt(0) === "-";
    var places = +input.dataset.numDecimals;
    text = text.replace(/[^\d.]/g, "");
    var dot = text.indexOf(".");
    if (dot >= 0) {
      var part = text.slice(dot + 1).replace(/\./g, "").slice(0, places);
      text = text.slice(0, dot) + (places ? "." + part : "");
    }
    return (minus ? "-" : "") + text;
  }

  // Leaving the box: 050.50 -> 50.5, 12.000 -> 12, "." -> "".
  function plain(text) {
    var minus = text.charAt(0) === "-";
    var digits = minus ? text.slice(1) : text;
    if (!/\d/.test(digits)) return minus ? "-" : "";
    var parts = digits.split(".");
    var whole = parts[0].replace(/^0+(?=\d)/, "") || "0";
    var part = (parts[1] || "").replace(/0+$/, "");
    var out = whole + (part ? "." + part : "");
    return minus && out !== "0" ? "-" + out : out;
  }

  function check(input) {
    var value = parseFloat(input.value), message = "";
    var min = parseFloat(input.dataset.numMin), max = parseFloat(input.dataset.numMax);
    if (input.value !== "" && input.value !== "-") {
      if (isNaN(value)) message = "Enter a number.";
      else if (!isNaN(min) && value < min) message = "Enter " + plain(input.dataset.numMin) + " or more.";
      else if (!isNaN(max) && value > max) message = "Enter " + plain(input.dataset.numMax) + " or less.";
    }
    input.setCustomValidity(message);
  }

  function convert(input) {
    var min = input.getAttribute("min"), max = input.getAttribute("max");
    input.dataset.numDecimals = decimalsFor(input);
    input.dataset.numNegative = min === null || parseFloat(min) < 0 ? "1" : "0";
    if (min !== null) input.dataset.numMin = min;
    if (max !== null) input.dataset.numMax = max;
    var value = input.value;
    input.removeAttribute("min");
    input.removeAttribute("max");
    input.removeAttribute("step");
    input.type = "text";
    input.inputMode = input.dataset.numDecimals === "0" ? "numeric" : "decimal";
    input.autocomplete = "off";
    input.spellcheck = false;
    input.classList.add("num-input");
    input.value = value ? plain(tidy(value, input)) : "";
    check(input);
  }

  function convertIn(node) {
    if (node.nodeType !== 1) return;
    if (node.matches("input[type=number]")) convert(node);
    else node.querySelectorAll("input[type=number]").forEach(convert);
  }

  // Capture: runs before the page's own listeners, so they see the tidy value.
  document.addEventListener("input", function (event) {
    var input = event.target;
    if (!input.classList || !input.classList.contains("num-input")) return;
    var typed = input.value, clean = tidy(typed, input);
    if (clean !== typed) {
      var caret = Math.max((input.selectionStart || 0) - (typed.length - clean.length), 0);
      input.value = clean;
      input.setSelectionRange(caret, caret);
    }
    check(input);
  }, true);
  document.addEventListener("change", function (event) {
    var input = event.target;
    if (!input.classList || !input.classList.contains("num-input")) return;
    var shown = plain(input.value);
    input.value = shown === "-" ? "" : shown;
    check(input);
  }, true);

  // Select the value on focus; the click that focused the box must not undo it.
  var justFocused = null;
  document.addEventListener("focusin", function (event) {
    var input = event.target;
    if (!input.classList || !input.classList.contains("num-input")) return;
    justFocused = input;
    setTimeout(function () { if (document.activeElement === input) input.select(); }, 0);
  });
  document.addEventListener("mouseup", function (event) {
    if (justFocused && event.target === justFocused) event.preventDefault();
    justFocused = null;
  });

  convertIn(document.body);
  new MutationObserver(function (changes) {
    changes.forEach(function (change) { change.addedNodes.forEach(convertIn); });
  }).observe(document.body, { childList: true, subtree: true });
})();

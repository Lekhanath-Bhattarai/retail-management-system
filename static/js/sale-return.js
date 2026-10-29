/* Return / Replace form (templates/sales/sale_return.html, D31).
   Each item's "What happens to it" offers only the choices for the kind picked
   (good / damaged for a return, claim / write off for a replacement), and the
   refund box shows only for a return. The server checks everything again. */
(function () {
  "use strict";

  var form = document.querySelector("[data-return-form]");
  if (!form) return;

  function kind() {
    var picked = form.querySelector("[name=kind]:checked");
    return picked ? picked.value : "RETURN";
  }

  function update() {
    var now = kind();
    form.querySelectorAll("[data-condition]").forEach(function (select) {
      var keep = select.selectedOptions[0] && select.selectedOptions[0].dataset.for === now;
      Array.prototype.forEach.call(select.options, function (option) {
        option.hidden = option.disabled = option.dataset.for !== now;
      });
      if (!keep) {
        var first = Array.prototype.find.call(select.options, function (o) { return o.dataset.for === now; });
        if (first) select.value = first.value;
      }
    });
    form.querySelector("[data-refund-box]").hidden = now !== "RETURN";
  }

  form.addEventListener("change", function (event) {
    if (event.target.name === "kind") update();
  });
  form.addEventListener("submit", function (event) {
    var button = form.querySelector("[data-confirm]");
    if (button && !confirm(button.dataset.confirm)) event.preventDefault();
  });
  update();
})();

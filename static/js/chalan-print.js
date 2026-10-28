// Prints the chalani bill right after checkout (D25): the POS sends ?print=1.
// The flag is removed from the address, so a reload does not print again.
(function () {
    var url = new URL(window.location.href);
    if (url.searchParams.get("print") !== "1") return;
    url.searchParams.delete("print");
    window.history.replaceState(null, "", url.pathname + url.search + url.hash);
    window.addEventListener("load", function () { window.print(); });
})();

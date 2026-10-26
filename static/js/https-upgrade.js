/* Phones that installed the shop certificate switch to the secure (https) address by
   themselves (D22): only there may the camera scan barcodes live. A phone without the
   certificate cannot reach it, so it simply stays on http. This PC's own window
   (127.0.0.1) is secure already and never switches. Loaded by base.html. */
(function () {
  "use strict";
  var port = document.currentScript.dataset.httpsPort;
  var host = location.hostname;
  if (!port || location.protocol !== "http:" || host === "localhost" || host === "127.0.0.1") return;
  var origin = "https://" + host + (port === "443" ? "" : ":" + port);
  var controller = window.AbortController ? new AbortController() : null;
  setTimeout(function () { if (controller) controller.abort(); }, 4000);
  fetch(origin + "/manifest.webmanifest", { mode: "no-cors", cache: "no-store", signal: controller ? controller.signal : undefined })
    .then(function () { location.replace(origin + location.pathname + location.search + location.hash); })
    .catch(function () { /* certificate not installed: stay on http */ });
})();

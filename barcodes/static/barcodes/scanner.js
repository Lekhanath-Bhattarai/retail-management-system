/* Barcode scanning in the browser. Loaded by templates/barcodes/_assets.html.

   1. Any <input data-barcode-scan> gets a camera button next to it.
      - Live scanning wherever the page may use the camera (https, or localhost on the
        counter PC): the browser reads the barcode itself where it can (Chrome on Mac and
        Android), elsewhere (Windows, iPhone) the camera sends a frame to the server a few
        times a second and the server reads it. Either way no button is pressed.
      - Without camera access (plain http on shop Wi-Fi, no shop certificate on the phone):
        take or choose a photo; the server reads the barcode, or the printed text.
      What happens with the result depends on the attribute's value:
        data-barcode-scan="submit"  (default) put the code in the box and submit its form
        data-barcode-scan="open"    go to the product's page (BARCODES["DETAIL_URL"])
        data-barcode-scan="fill"    only put the code in the box (e.g. a product form's barcode field)
      Optional data-photo-target="#id": where to list close matches when a photo has no barcode.
      Before the default action an event "barcode:scanned" fires on the input
      (detail: {code, product}); call event.preventDefault() to handle it yourself.
   A USB barcode scanner needs none of this: it types the code and presses Enter. */
(function () {
  "use strict";

  var script = document.currentScript;
  var urls = {
    photoFind: script && script.dataset.photoFind,
    frameFind: script && script.dataset.frameFind
  };

  var csrfToken = function () {
    var field = document.querySelector("input[name=csrfmiddlewaretoken]");
    if (field) return field.value;
    var cookie = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return cookie ? decodeURIComponent(cookie[1]) : "";
  };
  var cameraAllowed = window.isSecureContext && navigator.mediaDevices && navigator.mediaDevices.getUserMedia;
  var liveScan = "BarcodeDetector" in window && cameraAllowed;
  var liveFormats = liveScan ? BarcodeDetector.getSupportedFormats().catch(function () { return []; }) : Promise.resolve([]);
  var escapeHtml = function (s) { var d = document.createElement("div"); d.textContent = s == null ? "" : s; return d.innerHTML; };
  var CAMERA_ICON = "<svg width=\"18\" height=\"18\" viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" " +
    "stroke-linecap=\"round\" stroke-linejoin=\"round\" aria-hidden=\"true\"><path d=\"M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z\"/>" +
    "<circle cx=\"12\" cy=\"13\" r=\"3\"/></svg>";

  function toast(text, kind) {
    var box = document.getElementById("bc-toast");
    if (!box) {
      box = document.createElement("div");
      box.id = "bc-toast";
      box.setAttribute("role", "status");
      document.body.appendChild(box);
    }
    box.className = "bc-toast" + (kind ? " bc-toast-" + kind : "");
    box.textContent = text;
    box.hidden = false;
    clearTimeout(box._timer);
    if (kind !== "busy") box._timer = setTimeout(function () { box.hidden = true; }, 5000);
  }

  function postPhoto(url, fields) {
    var body = new FormData();
    Object.keys(fields).forEach(function (k) { body.append(k, fields[k]); });
    return fetch(url, { method: "POST", body: body, credentials: "same-origin", headers: { "X-CSRFToken": csrfToken() } })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); });
  }

  // A code was scanned (live) or found in a photo: let the page handle it, else the default action.
  function deliver(input, code, product) {
    var action = input.dataset.barcodeScan || "submit";
    var event = new CustomEvent("barcode:scanned", { bubbles: true, cancelable: true, detail: { code: code, product: product || null } });
    if (!input.dispatchEvent(event)) return;
    if (action === "open" && product && product.url) { location.href = product.url; return; }
    input.value = code;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    if (action !== "fill" && input.form) input.form.requestSubmit();
  }

  function showMatches(input, results) {
    var target = input.dataset.photoTarget && document.querySelector(input.dataset.photoTarget);
    if (!target) return;
    if (!results.length) { target.innerHTML = ""; return; }
    target.innerHTML = "<p class=\"bc-muted\">Products matching the text on the photo:</p><ul class=\"bc-results\">" +
      results.map(function (p, i) {
        var label = escapeHtml(p.name) + (p.code ? " <span class=\"bc-muted\">(" + escapeHtml(p.code) + ")</span>" : "");
        return "<li><button type=\"button\" class=\"bc-link\" data-index=\"" + i + "\">" + label + "</button></li>";
      }).join("") + "</ul>";
    target.querySelectorAll("[data-index]").forEach(function (button) {
      button.addEventListener("click", function () {
        var p = results[+button.dataset.index];
        deliver(input, p.barcode || p.code, p);
      });
    });
  }

  function findByPhoto(input, file) {
    toast("Reading photo…", "busy");
    postPhoto(urls.photoFind, { photo: file }).then(function (res) {
      var body = res.body;
      if (!res.ok) { toast(body.error || "The photo could not be read.", "error"); return; }
      if (body.match) {
        toast("Found " + body.match.name, "ok");
        deliver(input, body.barcode, body.match);
        return;
      }
      if (body.barcode && input.dataset.barcodeScan === "fill") {
        toast("Barcode " + body.barcode + " read.", "ok");
        deliver(input, body.barcode, null);
        return;
      }
      showMatches(input, body.results || []);
      if (body.barcode) toast("Barcode " + body.barcode + " is not in the system yet.", "error");
      else if (body.count) toast("No barcode seen. " + body.count + " product(s) match the text on the photo.", "ok");
      else toast(body.ocr_available === false ? "No barcode found in the photo." : "No barcode or matching text found. Try a closer photo.", "error");
    }).catch(function () { toast("Could not reach the server.", "error"); });
  }

  // Webcam capture for computers (phones use their own camera app through the file
  // picker). Needs a secure page: http://localhost on the counter PC qualifies.
  var touchDevice = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
  var webcamPossible = !touchDevice && cameraAllowed;

  function captureFromWebcam() {
    return new Promise(function (resolve, reject) {
      var dialog = document.createElement("dialog");
      dialog.className = "bc-dialog";
      dialog.innerHTML = "<h2>Take a photo</h2><video playsinline muted></video>" +
        "<p class=\"bc-muted\" data-status>Starting camera…</p>" +
        "<div class=\"bc-actions\"><button class=\"bc-btn bc-btn-primary\" type=\"button\" data-snap disabled>Capture</button>" +
        "<button class=\"bc-btn\" type=\"button\" data-file>Choose a file instead</button>" +
        "<form method=\"dialog\"><button class=\"bc-btn bc-btn-quiet\">Cancel</button></form></div>";
      document.body.appendChild(dialog);
      var video = dialog.querySelector("video");
      var snap = dialog.querySelector("[data-snap]");
      var stream = null, settled = false;
      var finish = function (fn, value) {
        if (settled) return;
        settled = true;
        if (stream) stream.getTracks().forEach(function (t) { t.stop(); });
        if (dialog.open) dialog.close();
        dialog.remove();
        fn(value);
      };
      dialog.addEventListener("close", function () { finish(reject, "cancelled"); });
      dialog.querySelector("[data-file]").addEventListener("click", function () { finish(reject, "file"); });
      snap.addEventListener("click", function () {
        var canvas = document.createElement("canvas");
        canvas.width = video.videoWidth;
        canvas.height = video.videoHeight;
        canvas.getContext("2d").drawImage(video, 0, 0);
        canvas.toBlob(function (blob) {
          finish(resolve, new File([blob], "camera.jpg", { type: "image/jpeg" }));
        }, "image/jpeg", 0.92);
      });
      dialog.showModal();
      navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1920 }, height: { ideal: 1080 } }, audio: false })
        .then(function (s) { stream = s; video.srcObject = s; return video.play(); })
        .then(function () { snap.disabled = false; dialog.querySelector("[data-status]").textContent = "Hold the product or label up to the camera, then press Capture."; })
        .catch(function () { finish(reject, "file"); });
    });
  }

  // Use the webcam on computers that have one; otherwise (or on "Choose a file") the picker.
  function getPhoto(picker, onFile) {
    if (!webcamPossible) { picker.click(); return; }
    captureFromWebcam().then(onFile).catch(function (why) { if (why === "file") picker.click(); });
  }

  // Reading a video frame: the browser's own barcode reader where it has one...
  function browserReader(formats) {
    var detector = new BarcodeDetector({ formats: formats });
    return function (video) {
      return detector.detect(video).then(function (codes) {
        return codes.length ? { code: codes[0].rawValue, product: null } : null;
      });
    };
  }

  // ...otherwise the server's (zxing-cpp): one frame at a time, at most 1920 px wide
  //    (a laptop webcam's small barcode needs the pixels).
  function serverReader(input, status) {
    var canvas = document.createElement("canvas"), missing = "";
    return function (video) {
      var scale = Math.min(1, 1920 / (video.videoWidth || 1920));
      canvas.width = Math.round(video.videoWidth * scale);
      canvas.height = Math.round(video.videoHeight * scale);
      canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
      return new Promise(function (resolve) { canvas.toBlob(resolve, "image/jpeg", 0.85); }).then(function (blob) {
        return postPhoto(urls.frameFind, { photo: new File([blob], "frame.jpg", { type: "image/jpeg" }) });
      }).then(function (res) {
        var body = res.body || {};
        if (body.match) return { code: body.barcode, product: body.match };
        if (body.barcode && input.dataset.barcodeScan === "fill") return { code: body.barcode, product: null };
        if (body.barcode && body.barcode !== missing) {
          missing = body.barcode;  // keep looking: the label may belong to another product
          status.textContent = "Barcode " + body.barcode + " is not in the system. Try another label.";
        }
        return null;
      });
    };
  }

  function scanInto(input, makeReader, usePhoto, pause) {
    var dialog = document.createElement("dialog");
    dialog.className = "bc-dialog";
    dialog.innerHTML = "<h2>Point the camera at a barcode</h2><video playsinline muted></video>" +
      "<p class=\"bc-muted\" data-status>Starting camera…</p>" +
      "<div class=\"bc-actions\"><button class=\"bc-btn bc-btn-primary\" type=\"button\" data-snap disabled>Capture</button>" +
      "<button class=\"bc-btn\" type=\"button\" data-photo>Choose a photo</button>" +
      "<form method=\"dialog\"><button class=\"bc-btn bc-btn-quiet\">Cancel</button></form></div>";
    document.body.appendChild(dialog);
    var video = dialog.querySelector("video");
    var status = dialog.querySelector("[data-status]");
    var snap = dialog.querySelector("[data-snap]");
    var stream = null, timer = null, closed = false;
    var stop = function () {
      closed = true;
      if (timer) clearTimeout(timer);
      if (stream) stream.getTracks().forEach(function (t) { t.stop(); });
      dialog.remove();
    };
    dialog.addEventListener("close", stop);
    dialog.querySelector("[data-photo]").addEventListener("click", function () { dialog.close(); usePhoto(); });
    // Capture: this frame, read by the server with the printed text too (a product
    // without a barcode, or a barcode the live reading misses).
    snap.addEventListener("click", function () {
      var canvas = document.createElement("canvas");
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      canvas.getContext("2d").drawImage(video, 0, 0);
      canvas.toBlob(function (blob) {
        dialog.close();
        findByPhoto(input, new File([blob], "camera.jpg", { type: "image/jpeg" }));
      }, "image/jpeg", 0.92);
    });
    dialog.showModal();
    var read = makeReader(status);
    navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1920 }, height: { ideal: 1080 } }, audio: false }).then(function (s) {
      stream = s;
      if (closed) { stop(); return; }
      video.srcObject = s;
      return video.play();
    }).then(function () {
      if (closed) return;
      snap.disabled = false;
      status.textContent = "Hold the barcode steady in front of the camera: it is read by itself. Or press Capture.";
      var look = function () {
        if (closed) return;
        read(video).then(function (found) {
          if (closed) return;
          if (found) {
            if (navigator.vibrate) navigator.vibrate(80);
            dialog.close();
            deliver(input, found.code, found.product);
          } else {
            timer = setTimeout(look, pause);
          }
        }).catch(function () { if (!closed) timer = setTimeout(look, pause * 2); });
      };
      look();
    }).catch(function () {
      status.textContent = "The camera could not start. Use “Choose a photo”, or a USB scanner.";
    });
  }

  // 1. Camera button on every [data-barcode-scan] input, also in forms shown later (popup-form.js).
  window.rmsBarcodeInputs = function (root) {
    if (!urls.photoFind) return;
    root.querySelectorAll("[data-barcode-scan]").forEach(function (input) {
      var picker = document.createElement("input");
      picker.type = "file";
      picker.accept = "image/*";
      picker.setAttribute("capture", "environment");
      picker.hidden = true;
      picker.addEventListener("change", function () {
        if (picker.files[0]) findByPhoto(input, picker.files[0]);
        picker.value = "";
      });
      var button = document.createElement("button");
      button.type = "button";
      button.className = "bc-btn bc-camera";
      button.title = "Scan a barcode or photograph the product";
      button.setAttribute("aria-label", "Scan with camera or photo");
      button.innerHTML = CAMERA_ICON;
      input.insertAdjacentElement("afterend", button);
      input.insertAdjacentElement("afterend", picker);
      var usePhoto = function () { getPhoto(picker, function (file) { findByPhoto(input, file); }); };
      button.addEventListener("click", function () {
        liveFormats.then(function (formats) {
          if (formats.length) scanInto(input, function () { return browserReader(formats); }, usePhoto, 200);
          else if (cameraAllowed && urls.frameFind) scanInto(input, function (status) { return serverReader(input, status); }, usePhoto, 250);
          else usePhoto();
        });
      });
    });
  };
  window.rmsBarcodeInputs(document);

})();

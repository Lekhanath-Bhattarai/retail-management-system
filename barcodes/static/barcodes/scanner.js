/* Barcode scanning in the browser. Loaded by templates/barcodes/_assets.html.

   1. Any <input data-barcode-scan> gets a button next to it.
      - It is a "Scan" button for the shop's (wireless/USB) barcode scanner, on every device:
        pressing it puts the cursor in the box and waits ("Ready: scan now"); the scanner types
        the code and presses Enter.
      - The camera is in that message, "Use camera instead":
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
   2. A USB scanner works without pressing anything too: a code scanned while the cursor is in
      no box at all goes to the page's first [data-barcode-scan] box. A scanner types far faster
      than a person (a few ms per key), which is how it is told apart from typing.
   3. data-barcode-scan="fill": Enter from the scanner does not submit the whole form (the
      product form); the code stays in the box and the cursor moves to the next field. */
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
  var BARCODE_ICON = "<svg width=\"18\" height=\"18\" viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" " +
    "stroke-linecap=\"round\" aria-hidden=\"true\"><path d=\"M3 5v14M6 5v14M10 5v14M13 5v14M17 5v14M21 5v14\"/></svg>";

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

  // The USB scanner: "Ready" on the box until a code arrives or the cursor leaves it.
  var readyNote = null, readyInput = null;
  function readyForScanner(input, useCamera) {
    if (!readyNote) {
      readyNote = document.createElement("div");
      readyNote.className = "bc-toast bc-ready-note";
      readyNote.setAttribute("role", "status");
      document.body.appendChild(readyNote);
    }
    readyNote.innerHTML = "<strong>Ready: scan the barcode now</strong> with the barcode scanner." +
      " <button type=\"button\" class=\"bc-link\">Use camera instead</button>";
    readyNote.querySelector("button").addEventListener("mousedown", function (event) {
      event.preventDefault();  // the box keeps the cursor until the camera opens
      stopReady(input);
      useCamera();
    });
    readyNote.hidden = false;
    readyInput = input;
    input.classList.add("bc-ready");
    input.value = "";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.focus();
  }
  function stopReady(input) {
    input.classList.remove("bc-ready");
    if (readyNote && readyInput === input) readyNote.hidden = true;
  }

  // Tells scanner bursts from typing: the time between keys, per box or page.
  function burstTracker() {
    var last = 0, fast = 0;
    return {
      key: function () {
        var now = Date.now();
        fast = now - last < 50 ? fast + 1 : 0;
        last = now;
      },
      scanner: function () { return fast >= 3 && Date.now() - last < 100; },
      reset: function () { fast = 0; last = 0; }
    };
  }

  // 1. A button on every [data-barcode-scan] input, also in forms shown later (popup-form.js).
  window.rmsBarcodeInputs = function (root) {
    if (!urls.photoFind) return;
    root.querySelectorAll("[data-barcode-scan]").forEach(function (input) {
      if (input._bcDone) return;
      input._bcDone = true;
      var picker = document.createElement("input");
      picker.type = "file";
      picker.accept = "image/*";
      picker.setAttribute("capture", "environment");
      picker.hidden = true;
      picker.addEventListener("change", function () {
        if (picker.files[0]) findByPhoto(input, picker.files[0]);
        picker.value = "";
      });
      var usePhoto = function () { getPhoto(picker, function (file) { findByPhoto(input, file); }); };
      var useCamera = function () {
        liveFormats.then(function (formats) {
          if (formats.length) scanInto(input, function () { return browserReader(formats); }, usePhoto, 200);
          else if (cameraAllowed && urls.frameFind) scanInto(input, function (status) { return serverReader(input, status); }, usePhoto, 250);
          else usePhoto();
        });
      };
      var button = document.createElement("button");
      button.type = "button";
      button.className = "bc-btn bc-camera";
      // The shop's wireless barcode scanner is the normal way, on every device (owner's
      // choice); the camera is one tap further: "Use camera instead".
      button.title = "Scan with the barcode scanner";
      button.setAttribute("aria-label", "Scan with the barcode scanner");
      button.innerHTML = BARCODE_ICON + "<span>Scan</span>";
      button.addEventListener("click", function () { readyForScanner(input, useCamera); });
      input.insertAdjacentElement("afterend", button);
      input.insertAdjacentElement("afterend", picker);

      var burst = burstTracker();
      input.addEventListener("blur", function () { stopReady(input); });
      input.addEventListener("keydown", function (event) {
        if (event.key !== "Enter") { if (event.key.length === 1) burst.key(); return; }
        var fromScanner = burst.scanner() || input.classList.contains("bc-ready");
        burst.reset();
        if (!fromScanner || !input.value.trim()) return;
        stopReady(input);
        if ((input.dataset.barcodeScan || "submit") !== "fill") return;  // Enter submits, as before
        // "fill": keep the code, do not save the form; go on to the next field.
        event.preventDefault();
        toast("Barcode " + input.value.trim() + " read.", "ok");
        var fields = Array.prototype.filter.call(input.form ? input.form.elements : [], function (f) {
          return !f.disabled && f.type !== "hidden" && !f.hidden && f.offsetParent !== null && f.tagName !== "BUTTON" && f.type !== "file";
        });
        var next = fields[fields.indexOf(input) + 1];
        if (next) next.focus();
      });
    });
  };
  window.rmsBarcodeInputs(document);

  // 2. A scan while the cursor is in no box goes to the page's scan box.
  var typed = "", lastKey = 0;
  var typingPlace = function (el) {
    return el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));
  };
  document.addEventListener("keydown", function (event) {
    if (event.ctrlKey || event.metaKey || event.altKey || typingPlace(event.target)) { typed = ""; return; }
    var now = Date.now(), quick = now - lastKey < 50;
    lastKey = now;
    if (event.key === "Enter") {
      var code = typed;
      typed = "";
      if (!quick || code.length < 4 || document.querySelector("dialog[open]")) return;
      var input = Array.prototype.find.call(document.querySelectorAll("[data-barcode-scan]"), function (el) { return el.offsetParent !== null; });
      if (!input) return;
      event.preventDefault();
      input.focus();
      deliver(input, code, null);
      return;
    }
    if (event.key.length === 1) typed = quick ? typed + event.key : event.key;
  });

})();

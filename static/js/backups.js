// Backups page (D32): follow a running job, and the folder picker.
(function () {
    // While the launcher works, ask every 2 s; reload when it is done. During a
    // restore the server stops and starts again, so failed requests just wait.
    var job = document.querySelector("[data-backup-job]");
    if (job) {
        var poll = function () {
            fetch(job.dataset.statusUrl, { credentials: "same-origin", cache: "no-store" })
                .then(function (r) { return r.ok ? r.json() : null; })
                .then(function (s) {
                    if (s && !s.busy) { window.location.reload(); } else { setTimeout(poll, 2000); }
                })
                .catch(function () { setTimeout(poll, 2000); });
        };
        setTimeout(poll, 2000);
    }

    var picker = document.querySelector("[data-picker]");
    var open = document.querySelector("[data-open-picker]");
    if (!picker || !open) return;
    var list = picker.querySelector("[data-picker-list]");
    var shown = picker.querySelector("[data-picker-path]");
    var value = picker.querySelector("[data-picker-value]");
    var choose = picker.querySelector("[data-picker-choose]");
    var up = picker.querySelector("[data-picker-up]");
    var parent = null;

    function row(text, onClick) {
        var b = document.createElement("button");
        b.type = "button";
        b.className = "block w-full border-b border-slate-200 px-3 py-2 text-left text-sm text-slate-800 hover:bg-slate-50";
        b.textContent = text;
        b.addEventListener("click", onClick);
        list.appendChild(b);
    }

    function load(path) {
        var url = picker.dataset.browseUrl + (path ? "?path=" + encodeURIComponent(path) : "");
        fetch(url, { credentials: "same-origin", cache: "no-store" })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (data.error) { (window.rmsTell || alert)(data.error); return; }
                list.textContent = "";
                parent = data.path ? data.parent : null;
                up.disabled = !data.path;
                shown.textContent = data.path || "Choose where to start";
                value.value = data.path;
                choose.disabled = !data.path;
                data.folders.forEach(function (f) {
                    row("📁 " + f.name, function () { load(f.path); });
                });
                if (!data.folders.length) {
                    var empty = document.createElement("p");
                    empty.className = "px-3 py-2 text-sm text-slate-500";
                    empty.textContent = data.path ? "No folders inside. Use this folder, or go up." : "No drives found.";
                    list.appendChild(empty);
                }
            });
    }

    open.addEventListener("click", function () {
        picker.classList.remove("hidden");
        load("");
    });
    up.addEventListener("click", function () { load(parent || ""); });
})();

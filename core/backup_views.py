"""The Backups page (D32): back up now, extra folders, encrypted cloud copies, restore."""

import datetime as dt
from functools import wraps
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from . import backups as bk
from .backup_crypto import ENCRYPTED_SUFFIX


def owner_required(view):
    """Backups hold every record of the shop: the owner (core.manage_backups) and Super Admin only."""

    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.has_perm("core.manage_backups"):
            messages.error(request, "Only the owner can manage backups.")
            return redirect("inventory:dashboard")
        return view(request, *args, **kwargs)

    return wrapper


def super_admin_required(view):
    """Restoring replaces every record of the shop: Super Admin (the developer) only (D36)."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_superuser:
            messages.error(request, "Restoring a backup is done by the developer. Call them; the backups are safe meanwhile.")
            return redirect("backups")
        return view(request, *args, **kwargs)

    return wrapper


def on_this_computer(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not bk.on_this_computer(request):
            if request.method == "GET" and request.path.endswith(".json"):
                return HttpResponseForbidden("Only on the shop computer.")
            messages.error(request, "This can only be done on the shop computer itself, not from a phone.")
            return redirect("backups")
        return view(request, *args, **kwargs)

    return wrapper


def needs_launcher(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not bk.enabled():
            messages.error(request, "Backups are made by the desktop app. Open the system with it and try again.")
            return redirect("backups")
        return view(request, *args, **kwargs)

    return wrapper


def _folders(last_backup: dict) -> list[dict]:
    copies = {c.get("folder"): c for c in last_backup.get("copies", [])}
    folders = []
    for f in bk.load_settings()["folders"]:
        path = Path(f["path"])
        folders.append({
            "path": f["path"], "encrypt": f.get("encrypt", True), "cloud": bk.is_cloud(path),
            "present": bk.drive_present(path), "last_copy": copies.get(f["path"]),
        })
    return folders


@owner_required
def backups(request):
    if not bk.enabled():
        return render(request, "core/backups.html", {"enabled": False})
    status = bk.status()
    job = status.get("job", {})
    last_backup = status.get("last_backup", {})
    folders = _folders(last_backup)
    chosen = {f["path"] for f in folders}
    suggestions = [
        {"label": label, "path": str(folder / "RMS-backups")}
        for label, folder in bk.cloud_folders()
        if str(folder / "RMS-backups") not in chosen
    ]
    age = bk.newest_backup_age_hours()
    return render(request, "core/backups.html", {
        "enabled": True,
        "local": bk.on_this_computer(request),
        "job": job,
        "busy": bk.busy(),
        "checked": job if job.get("action") == "check" and job.get("state") == "done" else None,
        "last_backup": last_backup,
        "age_hours": age,
        "stale": bk.overdue(age),
        "main_dir": str(bk.backup_dir()),
        "folders": folders,
        "suggestions": suggestions,
        "has_key": bk.has_recovery_key(),
        "backups": bk.restorable_backups()[:60],
    })


@owner_required
def backup_status(request):
    """Polled by the page while a job runs (and while the app restarts after a restore)."""
    status = bk.status()
    return JsonResponse({"busy": bk.busy(), "job": status.get("job", {})})


def _send(request, action: str, **details) -> bool:
    try:
        bk.send_request(action, request.user, **details)
        return True
    except bk.BackupBusy as exc:
        messages.error(request, str(exc))
        return False


@owner_required
@needs_launcher
@require_POST
def backup_now(request):
    if _send(request, "backup"):
        messages.success(request, "Backup started. It takes a few seconds; billing can go on meanwhile.")
    return redirect("backups")


# --- Extra folders -----------------------------------------------------------


@owner_required
@needs_launcher
@on_this_computer
def browse(request):
    """The folder picker: subfolders of `path`, or the drives and cloud folders to start from."""
    path = request.GET.get("path", "")
    if not path:
        return JsonResponse({
            "path": "", "parent": None,
            "folders": [{"name": label, "path": str(folder)} for label, folder in bk.folder_roots()],
        })
    folder = Path(path)
    if not folder.is_absolute() or not folder.is_dir():
        return JsonResponse({"error": "That folder does not exist."}, status=400)
    parent = folder.parent if folder.parent != folder else None
    return JsonResponse({
        "path": str(folder), "parent": str(parent) if parent else "",
        "folders": [{"name": d.name, "path": str(d)} for d in bk.subfolders(folder)],
    })


@owner_required
@needs_launcher
@on_this_computer
@require_POST
def folder_add(request):
    path = request.POST.get("path", "").strip()
    encrypt = request.POST.get("encrypt") == "on"
    folder = Path(path)
    main = bk.backup_dir()
    if not path or not folder.is_absolute():
        messages.error(request, "Choose a folder.")
    elif folder == main or main in folder.parents:
        messages.error(request, "That is the main backup folder already. Choose a folder on another drive or in the cloud.")
    elif not bk.drive_present(folder) or not (folder.is_dir() or folder.parent.is_dir()):
        messages.error(request, "That folder cannot be reached. Is the drive plugged in?")
    else:
        data = bk.load_settings()
        if any(f["path"] == str(folder) for f in data["folders"]):
            messages.warning(request, "That folder is already in the list.")
            return redirect("backups")
        data["folders"].append({"path": str(folder), "encrypt": encrypt})
        bk.save_settings(data)
        if encrypt and not bk.has_recovery_key():
            bk.make_recovery_key()
            messages.success(request, f"Added {folder}. A recovery key was made for the encrypted copies: print this sheet now.")
            return redirect("backup_recovery_sheet")
        messages.success(request, f"Added {folder}. Every backup is now copied there too.")
    return redirect("backups")


@owner_required
@needs_launcher
@require_POST
def folder_remove(request):
    path = request.POST.get("path", "")
    data = bk.load_settings()
    data["folders"] = [f for f in data["folders"] if f["path"] != path]
    bk.save_settings(data)
    messages.success(request, f"{path} removed from the list. Copies already there are left as they are.")
    return redirect("backups")


@owner_required
@needs_launcher
@on_this_computer
@require_POST
def folder_encrypt(request):
    path = request.POST.get("path", "")
    encrypt = request.POST.get("encrypt") == "on"
    data = bk.load_settings()
    for f in data["folders"]:
        if f["path"] == path:
            f["encrypt"] = encrypt
    bk.save_settings(data)
    if encrypt and not bk.has_recovery_key():
        bk.make_recovery_key()
        messages.success(request, "Copies there are now encrypted. A recovery key was made: print this sheet now.")
        return redirect("backup_recovery_sheet")
    messages.success(request, f"Copies in {path} are now {'encrypted' if encrypt else 'NOT encrypted'}.")
    return redirect("backups")


# --- Recovery key ------------------------------------------------------------


@owner_required
@needs_launcher
@on_this_computer
def recovery_sheet(request):
    """Printable: without this key an encrypted copy cannot be restored, by anyone."""
    if request.method == "POST":
        bk.make_recovery_key()
    if not bk.has_recovery_key():
        messages.error(request, "No recovery key has been made yet.")
        return redirect("backups")
    return render(request, "core/recovery_sheet.html", {
        "recovery_key": bk.recovery_key(), "made": dt.datetime.fromtimestamp(bk.key_file().stat().st_mtime),
    })


# --- Restore -----------------------------------------------------------------


def _save_upload(upload) -> Path | None:
    name = Path(upload.name).name
    encrypted = name.endswith(".dump" + ENCRYPTED_SUFFIX)
    if not (encrypted or name.endswith(".dump")):
        return None
    folder = bk.uploads_dir()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    if not bk.BACKUP_NAME.match(name) or target.exists():
        stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        target = folder / f"rms_uploaded_{stamp}.dump{ENCRYPTED_SUFFIX if encrypted else ''}"
    with open(target, "wb") as f:
        for chunk in upload.chunks():
            f.write(chunk)
    return target


@owner_required
@super_admin_required
@needs_launcher
@on_this_computer
@require_POST
def restore_check(request):
    """Step 1: the launcher restores the file into a separate database and checks it. Nothing changes yet."""
    if request.FILES.get("upload"):
        source = _save_upload(request.FILES["upload"])
        if source is None:
            messages.error(request, "That is not a backup of this system (it should end in .dump or .dump.enc).")
            return redirect("backups")
    else:
        source = request.POST.get("file", "")
        if source not in {b["path"] for b in bk.restorable_backups()}:
            messages.error(request, "Choose a backup from the list.")
            return redirect("backups")
    details = {"file": str(source)}
    if request.POST.get("key", "").strip():
        details["key"] = request.POST["key"].strip()  # read once by the launcher, then the file is deleted
    if _send(request, "check", **details):
        messages.success(request, f"Checking {Path(source).name}. This takes up to a minute.")
    return redirect("backups")


@owner_required
@super_admin_required
@needs_launcher
@on_this_computer
@require_POST
def restore_confirm(request):
    """Step 2: swap it in. The current database is kept under another name, never deleted."""
    job = bk.status().get("job", {})
    if job.get("action") != "check" or job.get("state") != "done" or job.get("id") != request.POST.get("check_id"):
        messages.error(request, "Check the backup first, then restore it.")
    elif request.POST.get("confirm", "").strip() != "RESTORE":
        messages.error(request, "Type RESTORE in capital letters to confirm.")
    elif not request.user.check_password(request.POST.get("password", "")):
        messages.error(request, "That is not your password.")
    elif _send(request, "restore", check_id=job["id"]):
        messages.success(request, "Restoring. The system restarts by itself in about a minute; this page then reloads.")
    return redirect("backups")


@owner_required
@super_admin_required
@needs_launcher
@require_POST
def restore_discard(request):
    if _send(request, "discard"):
        messages.success(request, "Cancelled. Nothing was changed.")
    return redirect("backups")

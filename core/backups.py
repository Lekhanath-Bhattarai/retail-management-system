"""
The Backups page's side of backups (D32).

The desktop launcher makes every backup and restore: it holds the database
owner's password and PostgreSQL's tools, which the running app (the limited
rms_app role) must not have. The page asks it through small files in the
launcher's run folder and shows what it answered:

    backup_request.json   written here, taken and deleted by the launcher
    backup_status.json    written by the launcher: the job in progress or last
                          finished, and the last backup with its copies
    backup_settings.json  the extra folders chosen here (and whether copies
                          there are encrypted), read by the launcher at every backup
"""

import datetime as dt
import json
import os
import re
import string
import uuid
from pathlib import Path

from django.conf import settings

from .backup_crypto import ENCRYPTED_SUFFIX, new_recovery_key

BACKUP_NAME = re.compile(r"^rms_.+_(\d{4}-\d{2}-\d{2}_\d{6})\.dump(\.enc)?$")
WINDOWS = os.name == "nt"
# The launcher backs up at start when the newest is over 24 h old; a little
# slack, so the warning does not flash while that backup runs.
OVERDUE_HOURS = 26


class BackupBusy(Exception):
    """The launcher is still working on an earlier request."""


def enabled() -> bool:
    """False when the server was started without the launcher (development): nothing would answer."""
    return bool(settings.BACKUP_CONTROL_DIR and settings.BACKUP_DIR)


def backup_dir() -> Path:
    return Path(settings.BACKUP_DIR)


def _control(name: str) -> Path:
    return Path(settings.BACKUP_CONTROL_DIR) / name


def read_json(path: Path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, data) -> None:
    """Whole file or nothing: the launcher may read it at any moment."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(partial, path)


# --- Status and requests -----------------------------------------------------


def status() -> dict:
    return read_json(_control("backup_status.json"), {})


def busy() -> bool:
    return _control("backup_request.json").exists() or status().get("job", {}).get("state") == "running"


def send_request(action: str, user, **details) -> str:
    """Hand a job to the launcher; it starts within a few seconds."""
    if busy():
        raise BackupBusy("The previous backup job is still running. Wait for it to finish.")
    request_id = uuid.uuid4().hex
    write_json(_control("backup_request.json"), {
        "id": request_id, "action": action, "by": user.get_username(),
        "at": dt.datetime.now().isoformat(timespec="seconds"), **details,
    })
    return request_id


# --- Backup files ------------------------------------------------------------


def backup_files(folder: Path) -> list[dict]:
    """This system's backups in `folder`, newest first."""
    found = []
    try:
        entries = list(Path(folder).iterdir())
    except OSError:
        return []
    for f in entries:
        match = BACKUP_NAME.match(f.name)
        if not match or not f.is_file():
            continue
        found.append({
            "path": str(f), "name": f.name, "folder": str(folder), "size": f.stat().st_size,
            "made": dt.datetime.strptime(match.group(1), "%Y-%m-%d_%H%M%S"),
            "encrypted": f.name.endswith(ENCRYPTED_SUFFIX),
        })
    return sorted(found, key=lambda b: b["made"], reverse=True)


def restorable_backups() -> list[dict]:
    """Every backup the owner may restore: the main folder, uploads, and the chosen folders."""
    folders = [backup_dir(), uploads_dir(), *(Path(f["path"]) for f in load_settings()["folders"])]
    found, seen = [], set()
    for folder in folders:
        for b in backup_files(folder):
            if b["path"] not in seen:
                seen.add(b["path"])
                found.append(b)
    return sorted(found, key=lambda b: b["made"], reverse=True)


def uploads_dir() -> Path:
    """Backup files brought on a USB stick or downloaded from Drive, uploaded on the page."""
    return backup_dir() / "uploaded"


def overdue(age_hours: float | None) -> bool:
    return age_hours is None or age_hours > OVERDUE_HOURS


def newest_backup_age_hours() -> float | None:
    files = backup_files(backup_dir())
    if not files:
        return None
    return (dt.datetime.now() - files[0]["made"]).total_seconds() / 3600


# --- Extra folders -----------------------------------------------------------


def load_settings() -> dict:
    data = read_json(Path(settings.BACKUP_SETTINGS_FILE), {}) if settings.BACKUP_SETTINGS_FILE else {}
    folders = [f for f in data.get("folders", []) if isinstance(f, dict) and f.get("path")]
    return {"folders": folders}


def save_settings(data: dict) -> None:
    write_json(Path(settings.BACKUP_SETTINGS_FILE), data)


def drive_present(folder: Path) -> bool:
    """A USB drive may be unplugged: E:\\ on Windows, /Volumes/<name> on a Mac (as the launcher checks)."""
    if WINDOWS or folder.parts[:2] != ("/", "Volumes") or len(folder.parts) < 3:
        return bool(folder.anchor) and Path(folder.anchor).exists()
    return os.path.ismount(Path(*folder.parts[:3]).resolve())


def cloud_folders() -> list[tuple[str, Path]]:
    """
    Google Drive and OneDrive folders on this computer. Their own apps upload
    whatever is put in them; this system only writes files there (D32).
    """
    found = []
    home = Path.home()
    if WINDOWS:
        for var, label in (("OneDriveConsumer", "OneDrive"), ("OneDriveCommercial", "OneDrive (work)"), ("OneDrive", "OneDrive")):
            if os.environ.get(var):
                found.append((label, Path(os.environ[var])))
        for letter in string.ascii_uppercase[2:]:
            if Path(f"{letter}:\\My Drive").is_dir():
                found.append(("Google Drive", Path(f"{letter}:\\My Drive")))
        if (home / "Google Drive").is_dir():
            found.append(("Google Drive", home / "Google Drive"))
    else:
        cloud = home / "Library" / "CloudStorage"
        for folder in sorted(cloud.glob("OneDrive*")):
            found.append(("OneDrive", folder))
        for folder in sorted(cloud.glob("GoogleDrive*")):
            found.append(("Google Drive", folder / "My Drive" if (folder / "My Drive").is_dir() else folder))
    unique, seen = [], set()
    for label, folder in found:
        if folder.is_dir() and str(folder) not in seen:
            seen.add(str(folder))
            unique.append((label, folder))
    return unique


def is_cloud(folder: Path) -> bool:
    folder = str(folder)
    return any(folder == str(c) or folder.startswith(str(c) + os.sep) for _, c in cloud_folders())


def folder_roots() -> list[tuple[str, Path]]:
    """Where the folder picker starts: drives (USB ones included), home, cloud folders."""
    roots = []
    if WINDOWS:
        roots += [(f"{d}:\\ drive", Path(f"{d}:\\")) for d in string.ascii_uppercase if Path(f"{d}:\\").exists()]
    else:
        roots.append(("Home folder", Path.home()))
        try:
            roots += [(f"{v.name} (drive)", v) for v in sorted(Path("/Volumes").iterdir()) if os.path.ismount(v) and v.resolve() != Path("/")]
        except OSError:
            pass
    roots += [(label, folder) for label, folder in cloud_folders()]
    return roots


def subfolders(folder: Path) -> list[Path]:
    try:
        return sorted(
            (d for d in Path(folder).iterdir() if d.is_dir() and not d.name.startswith((".", "$"))),
            key=lambda d: d.name.lower(),
        )
    except OSError:
        return []


# --- Recovery key ------------------------------------------------------------


def key_file() -> Path:
    return Path(settings.BACKUP_KEY_FILE)


def has_recovery_key() -> bool:
    return bool(settings.BACKUP_KEY_FILE) and key_file().exists()


def recovery_key() -> str:
    return key_file().read_text(encoding="utf-8").strip()


def make_recovery_key() -> str:
    """
    Made once and never replaced from the page: every encrypted copy needs the
    key it was made with, so a new key would make the old copies unreadable.
    """
    if has_recovery_key():
        return recovery_key()
    path = key_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    key = new_recovery_key()
    # Exclusive create: two clicks cannot make two different keys.
    with open(path, "x", encoding="utf-8") as f:
        f.write(key + "\n")
    if not WINDOWS:
        path.chmod(0o600)
    return key


def on_this_computer(request) -> bool:
    """Folder picking, the recovery key and restores only from the shop PC itself, not a phone on the Wi-Fi."""
    return request.META.get("REMOTE_ADDR") in ("127.0.0.1", "::1")

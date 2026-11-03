"""Maintenance (D36): Super Admin only. What is installed, the integrity check on demand, recent log lines."""

from collections import deque

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import connection
from django.shortcuts import redirect, render

from .integrity import verify_all

LOG_LINES = 60


def _release() -> str:
    path = settings.BASE_DIR / "RELEASE.txt"
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return "Development copy (no RELEASE.txt)"


def _log_tail(name: str) -> list[str]:
    try:
        with open(settings.LOG_DIR / name, encoding="utf-8", errors="replace") as f:
            return list(deque(f, maxlen=LOG_LINES))
    except OSError:
        return []


def _database() -> dict:
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database(), version(), pg_size_pretty(pg_database_size(current_database()))")
        name, version, size = cursor.fetchone()
    return {"name": name, "version": version.split(",")[0], "size": size}


@login_required
def maintenance(request):
    if not request.user.is_superuser:
        messages.error(request, "You do not have permission to do that. Ask a manager.")
        return redirect("inventory:dashboard")
    report = verify_all() if request.method == "POST" else None
    if report is not None:
        if report.ok:
            messages.success(request, "Integrity check passed: every record, chain, stock balance and bill number is consistent.")
        else:
            messages.error(request, f"Integrity check found {len(report.problems)} problem(s). See the list below.")
    return render(request, "core/maintenance.html", {
        "release": _release(),
        "database": _database(),
        "debug": settings.DEBUG,
        "report": report,
        "log_lines": _log_tail("rms.log"),
    })

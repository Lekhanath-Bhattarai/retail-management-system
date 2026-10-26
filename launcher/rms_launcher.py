"""
Retail Management System desktop launcher (builds into RetailManagement.exe).

Double-click:
    1. start PostgreSQL if it is not running
    2. apply migrations, collect static files, make sure the fiscal year exists
    3. start the app server (Waitress) as the limited rms_app database role
    4. open the app in its own Chrome window (Edge if Chrome is missing)

Close the window:
    5. stop the app server
    6. run the integrity check
    7. back up the database (verified, with retention), copy to extra folders
    8. stop PostgreSQL (only if this launcher started it)

A second double-click while it runs just opens another window.
Standard library only, so the exe stays small; Django runs in the project's
own virtual environment. Settings: rms_launcher.json next to the exe.
"""

import ctypes
import datetime as dt
import json
import logging
import msvcrt
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import MISSING, dataclass, field, fields
from pathlib import Path

APP_TITLE = "Retail Management System"
CONFIG_NAME = "rms_launcher.json"
NO_WINDOW = subprocess.CREATE_NO_WINDOW

log = logging.getLogger("launcher")


# --- Configuration -----------------------------------------------------------


def exe_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


@dataclass
class Config:
    project_dir: Path
    postgres_bin: Path
    postgres_data: Path
    manage_postgres: bool = True
    host: str = "127.0.0.1"
    port: int = 80
    fallback_port: int = 8765  # used when another program holds `port`; 0 = none
    backup_dir: Path = Path(r"C:\RMS\backups")
    extra_backup_dirs: list[Path] = field(default_factory=list)
    browser: str = ""
    kiosk_printing: bool = False
    keep_daily_days: int = 30
    keep_monthly_days: int = 730
    backup_every_hours: float = 2
    # Phones on the shop Wi-Fi may open the system (D18). This PC's own window
    # always uses `host`; the server additionally listens on the network.
    mobile_access: bool = False
    # https for phones (D22): the live camera scanner needs it. Only with mobile_access.
    https_port: int = 443
    https_fallback_port: int = 8443  # 0 = none
    tls_dir: Path = Path("secrets/tls")  # relative to the exe: the shop certificate

    @property
    def listen_host(self) -> str:
        return "0.0.0.0" if self.mobile_access else self.host

    @property
    def url(self) -> str:
        return f"http://{self.host}/" if self.port == 80 else f"http://{self.host}:{self.port}/"

    @property
    def python(self) -> Path:
        return self.project_dir / ".venv" / "Scripts" / "python.exe"

    @property
    def run_dir(self) -> Path:
        return self.project_dir / "logs"


def load_config() -> Config:
    base = exe_dir()
    path = base / CONFIG_NAME
    if not path.exists():
        raise LauncherError(f"Settings file not found:\n{path}\n\nCopy rms_launcher.example.json there and edit it.")
    raw = json.loads(path.read_text(encoding="utf-8"))

    def p(value) -> Path:
        value = Path(os.path.expandvars(value))
        return value if value.is_absolute() else (base / value).resolve()

    # Defaults live in one place: the Config fields above.
    defaults = {f.name: f.default for f in fields(Config) if f.default is not MISSING}

    def get(name, kind):
        return kind(raw.get(name, defaults[name]))

    return Config(
        project_dir=p(raw.get("project_dir", "..")),
        postgres_bin=p(raw["postgres_bin"]),
        postgres_data=p(raw["postgres_data"]),
        manage_postgres=get("manage_postgres", bool),
        host=get("host", str),
        port=get("port", int),
        fallback_port=get("fallback_port", int),
        backup_dir=p(raw.get("backup_dir", defaults["backup_dir"])),
        extra_backup_dirs=[p(d) for d in raw.get("extra_backup_dirs", [])],
        browser=get("browser", str),
        kiosk_printing=get("kiosk_printing", bool),
        keep_daily_days=get("keep_daily_days", int),
        keep_monthly_days=get("keep_monthly_days", int),
        backup_every_hours=get("backup_every_hours", float),
        mobile_access=get("mobile_access", bool),
        https_port=get("https_port", int),
        https_fallback_port=get("https_fallback_port", int),
        tls_dir=p(raw.get("tls_dir", str(defaults["tls_dir"]))),
    )


def read_dotenv(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


class LauncherError(Exception):
    """A problem to show the user in a message box."""


# --- Small helpers -----------------------------------------------------------


def message(text: str, kind: str = "info") -> None:
    icon = {"info": 0x40, "warning": 0x30, "error": 0x10}[kind]
    ctypes.windll.user32.MessageBoxW(None, text, APP_TITLE, icon | 0x40000)  # MB_TOPMOST


LOG_MAX_BYTES = 5 * 1024 * 1024  # a log file past this starts fresh at the next start
LOG_KEEP = 3  # older files kept: launcher.log.1 (newest) .. launcher.log.3
OUTPUT_LOG_CHARS = 4000  # longer program output is cut in launcher.log


def rotate_log(path: Path, max_bytes: int = LOG_MAX_BYTES, keep: int = LOG_KEEP) -> None:
    """
    Keep a log file from growing forever: past max_bytes it becomes name.1 and
    the older ones move up; the oldest is deleted. A file still open by another
    process cannot be renamed on Windows; it is then left for the next start.
    """
    try:
        if not path.exists() or path.stat().st_size < max_bytes:
            return
        old = lambda n: path.with_name(f"{path.name}.{n}")  # noqa: E731
        old(keep).unlink(missing_ok=True)
        for n in range(keep - 1, 0, -1):
            if old(n).exists():
                old(n).replace(old(n + 1))
        path.replace(old(1))
    except OSError:
        pass


def _clip(text: str) -> str:
    text = text.strip()
    return text if len(text) <= OUTPUT_LOG_CHARS else f"{text[:OUTPUT_LOG_CHARS]} ... ({len(text) - OUTPUT_LOG_CHARS} more characters)"


def run(args, *, env=None, cwd=None, timeout=600, log_output=True) -> subprocess.CompletedProcess:
    log.info("run: %s", " ".join(str(a) for a in args))
    result = subprocess.run(
        [str(a) for a in args], env=env, cwd=cwd, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=timeout, creationflags=NO_WINDOW,
    )
    if log_output and result.stdout.strip():
        log.info("stdout: %s", _clip(result.stdout))
    if result.stderr.strip():
        log.info("stderr: %s", _clip(result.stderr))
    return result


def port_in_use(host: str, port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def pick_port(host: str, port: int, fallback: int) -> int:
    """
    `port` if free, else `fallback`. Port 80 gives phones an address without a
    number; if another program holds it, the system keeps working on the
    fallback (D18).
    """
    if not port_in_use(host, port):
        return port
    if fallback and not port_in_use(host, fallback):
        log.warning("port %s is used by another program; using %s", port, fallback)
        return fallback
    raise LauncherError(f"Port {port} is used by another program. Close it or change 'port' in {CONFIG_NAME}.")


def http_ready(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "accounts/login/", timeout=2) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError):
        return False


def wait_until(check, timeout: float, interval: float = 0.5) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(interval)
    return False


def kill_tree(pid: int) -> None:
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)


def is_python_process(pid: int) -> bool:
    out = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
        capture_output=True, text=True, creationflags=NO_WINDOW,
    ).stdout.lower()
    return "python" in out


# --- The launcher ------------------------------------------------------------


class Launcher:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.env_file = read_dotenv(cfg.project_dir / ".env")
        self.started_postgres = False
        self.last_backup = time.monotonic()
        self.server: subprocess.Popen | None = None
        self.server_log = None
        self.https_port = 0  # 0 = no https this session
        self.state_file = cfg.run_dir / "launcher_state.json"
        self.profile_dir = cfg.run_dir / "browser-profile"

    # Environment for Django processes. Values here override .env.
    def django_env(self, *, as_app: bool) -> dict[str, str]:
        env = dict(os.environ)
        env.pop("PYTHONHOME", None)
        env.pop("PYTHONPATH", None)
        if as_app and self.env_file.get("DB_APP_USER"):
            env["DB_USER"] = self.env_file["DB_APP_USER"]
            env["DB_PASSWORD"] = self.env_file.get("DB_APP_PASSWORD", "")
            env["RMS_MOBILE_ACCESS"] = "1" if self.cfg.mobile_access else "0"
            env["RMS_HTTP_PORT"] = str(self.cfg.port)
            env["RMS_HTTPS_PORT"] = str(self.https_port)
            env["RMS_TLS_DIR"] = str(self.cfg.tls_dir)
        else:
            env["DB_USER"] = self.env_file["DB_USER"]
            env["DB_PASSWORD"] = self.env_file["DB_PASSWORD"]
        return env

    def manage(self, *args, timeout=600) -> subprocess.CompletedProcess:
        return run(
            [self.cfg.python, "manage.py", *args],
            env=self.django_env(as_app=False), cwd=self.cfg.project_dir, timeout=timeout,
        )

    # --- PostgreSQL ---

    def pg(self, tool: str) -> Path:
        return self.cfg.postgres_bin / f"{tool}.exe"

    def postgres_running(self) -> bool:
        result = run([self.pg("pg_isready"), "-h", "localhost", "-p", self.env_file.get("DB_PORT", "5432")], timeout=15)
        return result.returncode == 0

    def start_postgres(self) -> None:
        if self.postgres_running():
            log.info("PostgreSQL already running")
            return
        if not self.cfg.manage_postgres:
            raise LauncherError("The database server is not running. Start the PostgreSQL service and try again.")
        port = self.env_file.get("DB_PORT", "5432")
        rotate_log(self.cfg.run_dir / "postgres.log")  # the database is stopped: the file is free
        args = [
            self.pg("pg_ctl"), "start", "-w", "-t", "60", "-D", self.cfg.postgres_data,
            "-l", self.cfg.run_dir / "postgres.log", "-o", f"-p {port} -c listen_addresses=localhost",
        ]
        log.info("run: %s", " ".join(str(a) for a in args))
        # No output pipes: the server process pg_ctl leaves running would inherit
        # them and this call would never return. Its log goes to postgres.log.
        result = subprocess.run(
            [str(a) for a in args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=90, creationflags=NO_WINDOW,
        )
        if result.returncode != 0 or not wait_until(self.postgres_running, 30):
            raise LauncherError("The database could not start. See logs\\postgres.log.")
        self.started_postgres = True

    def stop_postgres(self) -> None:
        if not self.started_postgres:
            return
        result = run([self.pg("pg_ctl"), "stop", "-w", "-t", "60", "-m", "fast", "-D", self.cfg.postgres_data], timeout=90)
        if result.returncode != 0:
            raise LauncherError("The database did not stop cleanly. It will recover on next start.")

    # --- App server ---

    def stop_stale_server(self) -> None:
        """A previous launcher crashed and left its server running."""
        try:
            pid = json.loads(self.state_file.read_text(encoding="utf-8"))["server_pid"]
        except (OSError, ValueError, KeyError):
            return
        if is_python_process(pid):
            log.warning("stopping leftover server pid %s", pid)
            kill_tree(pid)
        self.state_file.unlink(missing_ok=True)

    def prepare(self) -> None:
        for args in (["migrate", "--noinput"], ["collectstatic", "--noinput"], ["ensure_fiscal_year", "--next"]):
            result = self.manage(*args)
            if result.returncode != 0:
                raise LauncherError(f"Setup step '{args[0]}' failed. See logs\\launcher.log.")

    def pick_https_port(self) -> int:
        """https for phones, or 0: without it the shop still works (no live camera scanner)."""
        if not (self.cfg.mobile_access and self.cfg.https_port):
            return 0
        try:
            return pick_port(self.cfg.host, self.cfg.https_port, self.cfg.https_fallback_port)
        except LauncherError:
            log.warning("ports %s and %s are in use; phones get no https", self.cfg.https_port, self.cfg.https_fallback_port)
            return 0

    def start_server(self) -> None:
        self.cfg.port = pick_port(self.cfg.host, self.cfg.port, self.cfg.fallback_port)
        self.https_port = self.pick_https_port()
        rotate_log(self.cfg.run_dir / "server.log")
        self.server_log = open(self.cfg.run_dir / "server.log", "a", encoding="utf-8")
        args = [str(self.cfg.python), "-m", "core.serve", f"--listen={self.cfg.listen_host}:{self.cfg.port}"]
        if self.https_port:
            args += [f"--https={self.cfg.listen_host}:{self.https_port}", f"--tls-dir={self.cfg.tls_dir}"]
        self.server = subprocess.Popen(
            args, cwd=self.cfg.project_dir, env=self.django_env(as_app=True),
            stdout=self.server_log, stderr=subprocess.STDOUT, creationflags=NO_WINDOW,
        )
        self.state_file.write_text(json.dumps({"server_pid": self.server.pid, "port": self.cfg.port}), encoding="utf-8")
        if not wait_until(lambda: http_ready(self.cfg.url) or self.server.poll() is not None, 60):
            raise LauncherError("The app server did not start in time. See logs\\server.log.")
        if self.server.poll() is not None:
            raise LauncherError("The app server stopped during start. See logs\\server.log.")
        log.info("server ready at %s (pid %s)", self.cfg.url, self.server.pid)

    def stop_server(self) -> None:
        if self.server and self.server.poll() is None:
            kill_tree(self.server.pid)
            try:
                self.server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                log.error("server did not stop")
        self.state_file.unlink(missing_ok=True)
        if self.server_log:
            self.server_log.close()
            self.server_log = None

    # --- Browser window ---

    def browser_exe(self) -> Path:
        candidates = [self.cfg.browser] if self.cfg.browser else []
        candidates += [
            rf"{os.environ.get('ProgramFiles', '')}\Google\Chrome\Application\chrome.exe",
            rf"{os.environ.get('ProgramFiles(x86)', '')}\Google\Chrome\Application\chrome.exe",
            rf"{os.environ.get('LOCALAPPDATA', '')}\Google\Chrome\Application\chrome.exe",
            rf"{os.environ.get('ProgramFiles(x86)', '')}\Microsoft\Edge\Application\msedge.exe",
        ]
        for c in candidates:
            if c and Path(c).exists():
                return Path(c)
        raise LauncherError("Google Chrome (or Microsoft Edge) was not found.")

    def open_window(self) -> subprocess.Popen:
        # A dedicated profile makes this a separate browser process, so we can
        # tell when the app window closes, and keeps the user's normal Chrome
        # untouched.
        args = [
            str(self.browser_exe()), f"--app={self.cfg.url}", f"--user-data-dir={self.profile_dir}",
            "--no-first-run", "--no-default-browser-check", "--start-maximized",
            "--disable-features=Translate", "--disable-background-mode",
            "--disk-cache-size=52428800",  # the window's page cache stays under 50 MB
        ]
        if self.cfg.kiosk_printing:
            args.append("--kiosk-printing")
        log.info("opening window: %s", args[0])
        return subprocess.Popen(args)

    def profile_browser_pids(self) -> list[int]:
        """Browser processes using this app's profile (Chrome may hand a window to one)."""
        profile = str(self.profile_dir).replace("'", "''")
        script = (
            "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe' or Name='msedge.exe'\" | "
            f"Where-Object {{ $_.CommandLine -like '*{profile}*' }} | ForEach-Object {{ $_.ProcessId }}"
        )
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, creationflags=NO_WINDOW,
        ).stdout
        return [int(x) for x in out.split() if x.isdigit()]

    def close_leftover_windows(self) -> None:
        for pid in self.profile_browser_pids():
            log.warning("closing leftover app window pid %s", pid)
            kill_tree(pid)

    def window_open(self, browser: subprocess.Popen) -> bool:
        if browser.poll() is None:
            return True
        return bool(self.profile_browser_pids())

    def backup_quietly(self, reason: str) -> None:
        """Backup while the app is in use (pg_dump reads a consistent snapshot)."""
        log.info("backup: %s", reason)
        try:
            self.backup()
        except LauncherError as exc:
            log.error("%s", exc)
            message(f"{exc}\n\nThe shop system keeps running; the next backup will try again.", "warning")
        self.last_backup = time.monotonic()

    def wait_for_window_closed(self, browser: subprocess.Popen) -> None:
        restarts = 0
        self.last_backup = time.monotonic()
        interval = self.cfg.backup_every_hours * 3600
        while self.window_open(browser):
            time.sleep(1 if browser.poll() is None else 3)
            if interval and time.monotonic() - self.last_backup >= interval:
                self.backup_quietly(f"every {self.cfg.backup_every_hours} h while open")
            if self.server.poll() is not None:
                restarts += 1
                log.error("server stopped unexpectedly (exit %s); restart %s", self.server.returncode, restarts)
                if restarts > 3:
                    message("The app server keeps stopping. Close the window and call support.", "error")
                    while self.window_open(browser):
                        time.sleep(3)
                    return
                self.stop_server()
                self.start_server()

    # --- Backup ---

    def backup(self) -> Path:
        cfg = self.cfg
        cfg.backup_dir.mkdir(parents=True, exist_ok=True)
        db = self.env_file["DB_NAME"]
        stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        final = cfg.backup_dir / f"rms_{db}_{stamp}.dump"
        partial = final.with_suffix(".partial")
        env = dict(os.environ, PGPASSWORD=self.env_file["DB_PASSWORD"])
        result = run([
            self.pg("pg_dump"), "-h", "localhost", "-p", self.env_file.get("DB_PORT", "5432"),
            "-U", self.env_file["DB_USER"], "-d", db, "-F", "c", "-Z", "6", "-f", partial,
        ], env=env, timeout=1800)
        if result.returncode != 0:
            partial.unlink(missing_ok=True)
            raise LauncherError("BACKUP FAILED: pg_dump did not finish. See logs\\launcher.log.")
        # Its output is the whole table of contents: thousands of lines, not worth logging.
        if run([self.pg("pg_restore"), "--list", partial], timeout=300, log_output=False).returncode != 0:
            partial.unlink(missing_ok=True)
            raise LauncherError("BACKUP FAILED: the backup file could not be read back.")
        partial.rename(final)
        log.info("backup written: %s (%s bytes)", final, final.stat().st_size)
        apply_retention(cfg.backup_dir, cfg.keep_daily_days, cfg.keep_monthly_days)

        for extra in cfg.extra_backup_dirs:
            if not extra.anchor or not Path(extra.anchor).exists():
                log.info("extra backup folder not available (drive missing): %s", extra)
                continue
            try:
                extra.mkdir(parents=True, exist_ok=True)
                shutil.copy2(final, extra / final.name)
                apply_retention(extra, cfg.keep_daily_days, cfg.keep_monthly_days)
                log.info("backup copied to %s", extra)
            except OSError:
                log.exception("could not copy backup to %s", extra)
        return final

    # --- Main flow ---

    def run(self) -> None:
        problems = []
        try:
            self.stop_stale_server()
            self.close_leftover_windows()
            self.start_postgres()
            self.prepare()
            age = newest_backup_age_hours(self.cfg.backup_dir) if self.cfg.backup_dir.exists() else None
            if age is None or age > 24:
                # Last session ended without its closing backup (power cut, PC switched off).
                self.backup_quietly("no backup in the last 24 h")
            self.start_server()
            self.wait_for_window_closed(self.open_window())
        except LauncherError as exc:
            log.error("%s", exc)
            problems.append(str(exc))
        except Exception as exc:  # noqa: BLE001 - keep going so the backup still runs
            log.exception("unexpected launcher error")
            problems.append(f"Unexpected error: {exc}")
        finally:
            self.stop_server()
            if self.postgres_running():
                integrity = self.manage("verify_integrity", timeout=1800)
                if integrity.returncode != 0:
                    problems.append("INTEGRITY CHECK FAILED. The backup was still taken. Do not delete old backups; call support.")
                try:
                    self.backup()
                except LauncherError as exc:
                    problems.append(str(exc))
            try:
                self.stop_postgres()
            except LauncherError as exc:
                problems.append(str(exc))
        if problems:
            message("\n\n".join(problems), "error")


def backup_stamp(f: Path) -> dt.datetime | None:
    try:
        return dt.datetime.strptime("_".join(f.stem.split("_")[-2:]), "%Y-%m-%d_%H%M%S")
    except ValueError:
        return None


def backups_to_keep(stamps: list[dt.datetime], now: dt.datetime, keep_daily_days: int, keep_monthly_days: int) -> set:
    """
    Every backup from the last 2 days; the newest backup of each day for
    `keep_daily_days`; the first of each month for `keep_monthly_days`; the
    first of every year forever; and always the newest one.
    """
    stamps = sorted(stamps)
    if not stamps:
        return set()
    keep = {s for s in stamps if (now - s).days < 2} | {stamps[-1]}
    newest_of_day, first_of_month, first_of_year = {}, {}, {}
    for s in stamps:
        newest_of_day[s.date()] = s
        first_of_month.setdefault((s.year, s.month), s)
        first_of_year.setdefault(s.year, s)
    keep.update(s for s in newest_of_day.values() if (now - s).days <= keep_daily_days)
    keep.update(s for s in first_of_month.values() if (now - s).days <= keep_monthly_days)
    keep.update(first_of_year.values())
    return keep


def apply_retention(folder: Path, keep_daily_days: int, keep_monthly_days: int) -> None:
    dated = {s: f for f in folder.glob("rms_*.dump") if (s := backup_stamp(f))}
    keep = backups_to_keep(list(dated), dt.datetime.now(), keep_daily_days, keep_monthly_days)
    for stamp, f in sorted(dated.items()):
        if stamp not in keep:
            log.info("retention: deleting old backup %s", f.name)
            f.unlink(missing_ok=True)


def newest_backup_age_hours(folder: Path) -> float | None:
    stamps = [s for f in folder.glob("rms_*.dump") if (s := backup_stamp(f))]
    if not stamps:
        return None
    return (dt.datetime.now() - max(stamps)).total_seconds() / 3600


def main() -> None:
    try:
        cfg = load_config()
    except LauncherError as exc:
        message(str(exc), "error")
        return
    cfg.run_dir.mkdir(parents=True, exist_ok=True)
    rotate_log(cfg.run_dir / "launcher.log")  # skipped while another launcher has it open
    logging.basicConfig(
        filename=cfg.run_dir / "launcher.log", level=logging.INFO, encoding="utf-8",
        format="%(asctime)s %(levelname)s %(message)s",
    )

    # Only one launcher manages the server; a second click just opens a window.
    lock = open(cfg.run_dir / "launcher.lock", "a+")
    lock.seek(0)
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        log.info("launcher already running; opening another window")
        launcher = Launcher(cfg)
        try:  # the running launcher may have moved to the fallback port
            cfg.port = int(json.loads(launcher.state_file.read_text(encoding="utf-8"))["port"])
        except (OSError, ValueError, KeyError):
            pass
        if wait_until(lambda: http_ready(cfg.url), 90):
            launcher.open_window()
        else:
            message("The system is starting or closing (backup in progress). Try again in a moment.", "warning")
        return

    try:
        log.info("=== launcher start ===")
        Launcher(cfg).run()
        log.info("=== launcher exit ===")
    finally:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        lock.close()


if __name__ == "__main__":
    main()

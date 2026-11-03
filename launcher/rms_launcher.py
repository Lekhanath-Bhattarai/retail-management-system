"""
Retail Management System desktop launcher (builds into RetailManagement.exe on
Windows; on a Mac, scripts/mac/make_app.sh wraps it in "Retail Management.app").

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

While open, it also does what the Backups page asks (D32): back up now, check a
backup in a separate database, restore it, through backup_request.json and
backup_status.json in the run folder.

A second double-click while it runs just opens another window.
Standard library only, so the exe stays small; Django runs in the project's
own virtual environment. Settings: rms_launcher.json next to the exe (on a Mac:
in the folder RMS_LAUNCHER_DIR names, set by the app bundle).
"""

import datetime as dt
import json
import logging
import os
import re
import select
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import MISSING, dataclass, field, fields
from pathlib import Path

WINDOWS = os.name == "nt"
if WINDOWS:
    import ctypes
    import msvcrt
else:
    import fcntl
    import signal

APP_TITLE = "Retail Management System"
ENCRYPTED = ".enc"  # an encrypted copy: rms_<db>_<stamp>.dump.enc (core/backup_crypto.py)
CONFIG_NAME = "rms_launcher.json"
NO_WINDOW = subprocess.CREATE_NO_WINDOW if WINDOWS else 0

log = logging.getLogger("launcher")


# --- Configuration -----------------------------------------------------------


def exe_dir() -> Path:
    if os.environ.get("RMS_LAUNCHER_DIR"):
        return Path(os.environ["RMS_LAUNCHER_DIR"]).resolve()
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
    backup_dir: Path = Path(r"C:\RMS\backups") if WINDOWS else Path.home() / "RMS" / "backups"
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
    # Backups page (D32), relative to the exe: the folders the owner added there,
    # and the recovery key for encrypted copies (made by the page, printed once).
    backup_settings: Path = Path("backup_settings.json")
    recovery_key_file: Path = Path("secrets/backup-recovery-key.txt")

    @property
    def listen_host(self) -> str:
        return "0.0.0.0" if self.mobile_access else self.host

    @property
    def url(self) -> str:
        return f"http://{self.host}/" if self.port == 80 else f"http://{self.host}:{self.port}/"

    @property
    def python(self) -> Path:
        if WINDOWS:
            return self.project_dir / ".venv" / "Scripts" / "python.exe"
        return self.project_dir / ".venv" / "bin" / "python"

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
        backup_settings=p(raw.get("backup_settings", str(defaults["backup_settings"]))),
        recovery_key_file=p(raw.get("recovery_key_file", str(defaults["recovery_key_file"]))),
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
    if WINDOWS:
        icon = {"info": 0x40, "warning": 0x30, "error": 0x10}[kind]
        ctypes.windll.user32.MessageBoxW(None, text, APP_TITLE, icon | 0x40000)  # MB_TOPMOST
        return
    icon = {"info": "note", "warning": "caution", "error": "stop"}[kind]
    # The text goes in as an argument, so quotes in it cannot break the script.
    script = f'on run argv\ndisplay dialog (item 1 of argv) with title (item 2 of argv) buttons {{"OK"}} default button 1 with icon {icon}\nend run'
    try:
        subprocess.run(["osascript", "-e", script, text, APP_TITLE], capture_output=True)
    except OSError:
        print(text, file=sys.stderr)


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


def can_listen(host: str, port: int) -> bool:
    """
    macOS lets a normal user take a port below 1024 only on all addresses
    (0.0.0.0), not on 127.0.0.1. Windows has no such rule.
    """
    if WINDOWS:
        return True
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # as Waitress does
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def pick_port(host: str, port: int, fallback: int, listen_host: str | None = None) -> int:
    """
    `port` if free, else `fallback`. Port 80 gives phones an address without a
    number; if another program holds it, the system keeps working on the
    fallback (D18). With `listen_host`, a port the server may not open there
    counts as taken.
    """
    def usable(p: int) -> bool:
        return not port_in_use(host, p) and (listen_host is None or can_listen(listen_host, p))

    if usable(port):
        return port
    if fallback and usable(fallback):
        log.warning("port %s is not available (another program, or not allowed); using %s", port, fallback)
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


def child_pids(pid: int) -> list[int]:
    """All processes started by `pid`, their children too (macOS)."""
    out = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout
    children = [int(x) for x in out.split()]
    return children + [grandchild for child in children for grandchild in child_pids(child)]


def kill_tree(pid: int) -> None:
    if WINDOWS:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
        return
    for p in [pid, *child_pids(pid)]:  # listed first: killed children move to a new parent
        try:
            os.kill(p, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def is_python_process(pid: int) -> bool:
    if WINDOWS:
        args = ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"]
    else:
        args = ["ps", "-p", str(pid), "-o", "comm="]
    out = subprocess.run(args, capture_output=True, text=True, creationflags=NO_WINDOW).stdout.lower()
    return "python" in out


def backup_drive_present(folder: Path) -> bool:
    """A USB drive is E:\\ on Windows and /Volumes/<name> on a Mac; it may be unplugged."""
    if WINDOWS or folder.parts[:2] != ("/", "Volumes") or len(folder.parts) < 3:
        return bool(folder.anchor) and Path(folder.anchor).exists()
    return os.path.ismount(Path(*folder.parts[:3]).resolve())  # the startup disk is a link to /


def lock_file(lock) -> None:
    """Raises OSError when another launcher holds the lock."""
    if WINDOWS:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def unlock_file(lock) -> None:
    if WINDOWS:
        msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


class DevToolsPipe:
    """
    Chrome on a Mac keeps running after its last window closes, so the end of
    the browser process does not tell us the app window was closed. Instead we
    ask the browser how many pages it has open, over a private pipe
    (--remote-debugging-pipe: no network port, only this launcher can use it).
    """

    def __init__(self):
        self._to_browser_r, self._to_browser = os.pipe()
        self._from_browser, self._from_browser_w = os.pipe()
        self._buffer = b""
        self._next_id = 0

    def child_setup(self) -> None:
        """Runs in the browser process before it starts: Chrome expects the pipe on fds 3 and 4."""
        read_end = fcntl.fcntl(self._to_browser_r, fcntl.F_DUPFD, 10)
        write_end = fcntl.fcntl(self._from_browser_w, fcntl.F_DUPFD, 10)
        os.dup2(read_end, 3)
        os.dup2(write_end, 4)

    def started(self) -> None:
        os.close(self._to_browser_r)
        os.close(self._from_browser_w)

    def call(self, method: str, timeout: float = 10, **params) -> dict | None:
        """The browser's answer, or None if it did not answer (closed or busy)."""
        self._next_id += 1
        request_id = self._next_id
        try:
            os.write(self._to_browser, json.dumps({"id": request_id, "method": method, "params": params}).encode() + b"\0")
            deadline = time.monotonic() + timeout
            while True:
                while b"\0" in self._buffer:
                    raw, _, self._buffer = self._buffer.partition(b"\0")
                    answer = json.loads(raw)
                    if answer.get("id") == request_id:
                        return answer.get("result")
                left = deadline - time.monotonic()
                if left <= 0 or not select.select([self._from_browser], [], [], left)[0]:
                    return None
                data = os.read(self._from_browser, 65536)
                if not data:
                    return None
                self._buffer += data
        except (OSError, ValueError):
            return None

    def page_count(self) -> int | None:
        result = self.call("Target.getTargets")
        if result is None:
            return None
        return sum(1 for t in result.get("targetInfos", []) if t.get("type") == "page")

    def close(self) -> None:
        for fd in (self._to_browser, self._from_browser):
            try:
                os.close(fd)
            except OSError:
                pass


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
        self.devtools: DevToolsPipe | None = None  # Mac only
        self.no_pages_seen = 0
        # Backups page (D32)
        self.request_file = cfg.run_dir / "backup_request.json"
        self.status_file = cfg.run_dir / "backup_status.json"
        self.checked: dict | None = None  # the backup restored into a separate database, waiting for "Restore"

    # Environment for Django processes. Values here override .env.
    def django_env(self, *, as_app: bool) -> dict[str, str]:
        env = dict(os.environ)
        env.pop("PYTHONHOME", None)
        env.pop("PYTHONPATH", None)
        env["RMS_BACKUP_DIR"] = str(self.cfg.backup_dir)
        env["RMS_BACKUP_CONTROL_DIR"] = str(self.cfg.run_dir)
        env["RMS_BACKUP_SETTINGS"] = str(self.cfg.backup_settings)
        env["RMS_BACKUP_KEY_FILE"] = str(self.cfg.recovery_key_file)
        if as_app:
            # Phones follow rms_launcher.json, also on a dev PC whose .env has no limited role.
            env["RMS_MOBILE_ACCESS"] = "1" if self.cfg.mobile_access else "0"
            env["RMS_HTTP_PORT"] = str(self.cfg.port)
            env["RMS_HTTPS_PORT"] = str(self.https_port)
            env["RMS_TLS_DIR"] = str(self.cfg.tls_dir)
        if as_app and self.env_file.get("DB_APP_USER"):
            env["DB_USER"] = self.env_file["DB_APP_USER"]
            env["DB_PASSWORD"] = self.env_file.get("DB_APP_PASSWORD", "")
        else:
            env["DB_USER"] = self.env_file["DB_USER"]
            env["DB_PASSWORD"] = self.env_file["DB_PASSWORD"]
        return env

    def manage(self, *args, timeout=600, **extra_env) -> subprocess.CompletedProcess:
        return run(
            [self.cfg.python, "manage.py", *args],
            env={**self.django_env(as_app=False), **extra_env}, cwd=self.cfg.project_dir, timeout=timeout,
        )

    # --- PostgreSQL ---

    def pg(self, tool: str) -> Path:
        return self.cfg.postgres_bin / (f"{tool}.exe" if WINDOWS else tool)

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
            raise LauncherError(f"The database could not start. See {Path('logs', 'postgres.log')}.")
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
                raise LauncherError(f"Setup step '{args[0]}' failed. See {Path('logs', 'launcher.log')}.")

    def pick_https_port(self) -> int:
        """https for phones, or 0: without it the shop still works (no live camera scanner)."""
        if not (self.cfg.mobile_access and self.cfg.https_port):
            return 0
        try:
            return pick_port(self.cfg.host, self.cfg.https_port, self.cfg.https_fallback_port, self.cfg.listen_host)
        except LauncherError:
            log.warning("ports %s and %s are in use; phones get no https", self.cfg.https_port, self.cfg.https_fallback_port)
            return 0

    def start_server(self) -> None:
        self.cfg.port = pick_port(self.cfg.host, self.cfg.port, self.cfg.fallback_port, self.cfg.listen_host)
        self.https_port = self.pick_https_port()
        rotate_log(self.cfg.run_dir / "server.log")
        self.server_log = open(self.cfg.run_dir / "server.log", "a", encoding="utf-8")
        args = [str(self.cfg.python), "-m", "core.serve", f"--listen={self.cfg.listen_host}:{self.cfg.port}"]
        if self.https_port:
            args += [f"--https={self.cfg.listen_host}:{self.https_port}", f"--tls-dir={self.cfg.tls_dir}"]
        self.server = subprocess.Popen(
            args, cwd=self.cfg.project_dir, env=self.django_env(as_app=True), stdin=subprocess.DEVNULL,
            stdout=self.server_log, stderr=subprocess.STDOUT, creationflags=NO_WINDOW,
        )
        self.state_file.write_text(json.dumps({"server_pid": self.server.pid, "port": self.cfg.port}), encoding="utf-8")
        if not wait_until(lambda: http_ready(self.cfg.url) or self.server.poll() is not None, 60):
            raise LauncherError(f"The app server did not start in time. See {Path('logs', 'server.log')}.")
        if self.server.poll() is not None:
            raise LauncherError(f"The app server stopped during start. See {Path('logs', 'server.log')}.")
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
        if WINDOWS:
            candidates += [
                rf"{os.environ.get('ProgramFiles', '')}\Google\Chrome\Application\chrome.exe",
                rf"{os.environ.get('ProgramFiles(x86)', '')}\Google\Chrome\Application\chrome.exe",
                rf"{os.environ.get('LOCALAPPDATA', '')}\Google\Chrome\Application\chrome.exe",
                rf"{os.environ.get('ProgramFiles(x86)', '')}\Microsoft\Edge\Application\msedge.exe",
            ]
        else:
            for apps in (Path("/Applications"), Path.home() / "Applications"):
                candidates += [
                    str(apps / "Google Chrome.app" / "Contents" / "MacOS" / "Google Chrome"),
                    str(apps / "Microsoft Edge.app" / "Contents" / "MacOS" / "Microsoft Edge"),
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
        if WINDOWS:
            return subprocess.Popen(args)
        if self.devtools:
            self.devtools.close()
        self.devtools = DevToolsPipe()
        self.no_pages_seen = 0
        browser = subprocess.Popen(
            [*args, "--remote-debugging-pipe"], preexec_fn=self.devtools.child_setup, close_fds=False,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.devtools.started()
        return browser

    def close_browser(self, browser: subprocess.Popen) -> None:
        """Mac: the window is closed but Chrome is still running; quit it."""
        if WINDOWS or browser.poll() is not None:
            return
        if self.devtools:
            self.devtools.call("Browser.close", timeout=5)
        try:
            browser.wait(timeout=15)
        except subprocess.TimeoutExpired:
            kill_tree(browser.pid)
        if self.devtools:
            self.devtools.close()
            self.devtools = None

    def profile_browser_pids(self) -> list[int]:
        """Browser processes using this app's profile (Chrome may hand a window to one)."""
        if not WINDOWS:
            out = subprocess.run(["pgrep", "-f", "--", re.escape(str(self.profile_dir))], capture_output=True, text=True).stdout
            return [int(x) for x in out.split() if x.isdigit()]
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
        if not WINDOWS:
            if browser.poll() is not None:
                return False
            pages = self.devtools.page_count() if self.devtools else None
            # No answer means busy (a print dialog, a long page): still open.
            # Three checks in a row without pages, so a window that is still opening counts as open.
            self.no_pages_seen = self.no_pages_seen + 1 if pages == 0 else 0
            return self.no_pages_seen < 3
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
            self.handle_request()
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
            raise LauncherError(f"BACKUP FAILED: pg_dump did not finish. See {Path('logs', 'launcher.log')}.")
        # Its output is the whole table of contents: thousands of lines, not worth logging.
        if run([self.pg("pg_restore"), "--list", partial], timeout=300, log_output=False).returncode != 0:
            partial.unlink(missing_ok=True)
            raise LauncherError("BACKUP FAILED: the backup file could not be read back.")
        partial.rename(final)
        log.info("backup written: %s (%s bytes)", final, final.stat().st_size)
        apply_retention(cfg.backup_dir, cfg.keep_daily_days, cfg.keep_monthly_days)

        copies = []
        for extra, encrypt in self.backup_folders():
            copy = {"folder": str(extra), "ok": False, "encrypted": encrypt}
            copies.append(copy)
            if not backup_drive_present(extra):
                log.info("extra backup folder not available (drive missing): %s", extra)
                copy["message"] = "drive not connected"
                continue
            try:
                extra.mkdir(parents=True, exist_ok=True)
                if encrypt:
                    self.encrypt_copy(final, extra / (final.name + ENCRYPTED))
                else:
                    shutil.copy2(final, extra / final.name)
                apply_retention(extra, cfg.keep_daily_days, cfg.keep_monthly_days)
                log.info("backup copied to %s%s", extra, " (encrypted)" if encrypt else "")
                copy["ok"] = True
            except (OSError, LauncherError) as exc:
                log.exception("could not copy backup to %s", extra)
                copy["message"] = str(exc)
        self.write_status(last_backup={
            "file": final.name, "size": final.stat().st_size,
            "at": dt.datetime.now().isoformat(timespec="seconds"), "copies": copies,
        })
        return final

    def backup_folders(self) -> list[tuple[Path, bool]]:
        """rms_launcher.json's extra_backup_dirs (plain copies), then the folders added on the Backups page."""
        folders = [(d, False) for d in self.cfg.extra_backup_dirs]
        try:
            chosen = json.loads(self.cfg.backup_settings.read_text(encoding="utf-8")).get("folders", [])
        except FileNotFoundError:
            chosen = []
        except (OSError, ValueError):
            log.exception("could not read %s", self.cfg.backup_settings)
            chosen = []
        for f in chosen:
            if isinstance(f, dict) and f.get("path") and Path(f["path"]).is_absolute():
                folders.append((Path(f["path"]), bool(f.get("encrypt", True))))
        unique = {}
        for folder, encrypt in folders:
            unique.setdefault(str(folder), (folder, encrypt))
        return list(unique.values())

    def encrypt_copy(self, dump: Path, target: Path) -> None:
        if not self.cfg.recovery_key_file.exists():
            raise LauncherError("no recovery key on this computer: open Backups and print the recovery sheet")
        result = self.manage("backup_file", "encrypt", dump, target, timeout=1800)
        if result.returncode != 0:
            raise LauncherError(command_error(result) or "encryption failed")

    # --- Backups page requests (D32) ---

    def read_status(self) -> dict:
        try:
            return json.loads(self.status_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def write_status(self, **parts) -> None:
        """Whole file or nothing: the page may read it at any moment."""
        status = {**self.read_status(), **parts}
        partial = self.status_file.with_name(self.status_file.name + ".partial")
        try:
            self.cfg.run_dir.mkdir(parents=True, exist_ok=True)
            partial.write_text(json.dumps(status, indent=2), encoding="utf-8")
            os.replace(partial, self.status_file)
        except OSError:
            log.exception("could not write %s", self.status_file)

    def clear_stale_requests(self) -> None:
        """A request left from a session that ended, a job it never finished, a checked backup's database."""
        self.request_file.unlink(missing_ok=True)
        job = self.read_status().get("job", {})
        if job.get("scratch"):
            try:
                self.psql(f'DROP DATABASE IF EXISTS "{job["scratch"]}"')
            except LauncherError as exc:
                log.error("%s", exc)
        if job.get("state") == "running" or (job.get("action") == "check" and job.get("state") == "done"):
            job.update(state="failed", message="The system closed before this was finished. Nothing was changed; try again.")
            self.write_status(job=job)

    def handle_request(self) -> None:
        try:
            request = json.loads(self.request_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            request = {}
        self.request_file.unlink(missing_ok=True)
        action = request.get("action")
        now = lambda: dt.datetime.now().isoformat(timespec="seconds")  # noqa: E731
        job = {"id": request.get("id", ""), "action": action, "by": request.get("by", ""), "state": "running", "started": now()}
        log.info("Backups page: %s requested by %s", action, job["by"])
        self.write_status(job=job)
        try:
            if action == "backup":
                final = self.backup()
                self.last_backup = time.monotonic()
                job["message"] = f"Backup made: {final.name}"
            elif action == "check":
                self.check_backup(request, job)
            elif action == "restore":
                self.restore(request, job)
            elif action == "discard":
                self.drop_scratch()
                job["message"] = "Cancelled. Nothing was changed."
            else:
                raise LauncherError("Unknown request from the Backups page.")
            job["state"] = "done"
        except LauncherError as exc:
            log.error("%s failed: %s", action, exc)
            job.update(state="failed", message=str(exc))
        except Exception:  # noqa: BLE001 - the shop keeps running; the page shows the failure
            log.exception("%s failed", action)
            job.update(state="failed", message=f"{action} failed unexpectedly. See {Path('logs', 'launcher.log')}.")
        job["finished"] = now()
        self.write_status(job=job)

    def psql(self, sql: str, db: str = "postgres") -> None:
        """As the database owner (it may create, rename and drop its own databases)."""
        env = dict(os.environ, PGPASSWORD=self.env_file["DB_PASSWORD"])
        result = run([
            self.pg("psql"), "-h", "localhost", "-p", self.env_file.get("DB_PORT", "5432"), "-U", self.env_file["DB_USER"],
            "-d", db, "-q", "-v", "ON_ERROR_STOP=1", "-c", sql,
        ], env=env, timeout=300)
        if result.returncode != 0:
            raise LauncherError(f"Database step failed: {command_error(result) or 'see launcher.log'}")

    def drop_scratch(self) -> None:
        if self.checked:
            self.psql(f'DROP DATABASE IF EXISTS "{self.checked["scratch"]}"')
            self.checked = None
        (self.cfg.run_dir / "restore_check.dump").unlink(missing_ok=True)

    def check_backup(self, request: dict, job: dict) -> None:
        """
        Restore the file into a separate database and check it, like
        restore_backup.ps1 does. The live database is not touched.
        """
        self.drop_scratch()
        source = Path(request.get("file", ""))
        if not source.is_file():
            raise LauncherError("The backup file was not found. Is the drive plugged in?")
        job.update(file=str(source), file_name=source.name)
        dump = source
        if source.name.endswith(ENCRYPTED):
            dump = self.cfg.run_dir / "restore_check.dump"
            key = {"RMS_RECOVERY_KEY": request["key"]} if request.get("key") else {}
            result = self.manage("backup_file", "decrypt", source, dump, timeout=1800, **key)
            if result.returncode != 0:
                raise LauncherError(command_error(result) or "The backup could not be decrypted.")

        live = self.env_file["DB_NAME"]
        scratch = f"{live}_restore_{dt.datetime.now():%Y%m%d_%H%M%S}"
        self.psql(f"CREATE DATABASE \"{scratch}\" ENCODING 'UTF8' TEMPLATE template0")
        self.checked = {"id": job["id"], "scratch": scratch, "file": str(source)}
        job["scratch"] = scratch
        env = dict(os.environ, PGPASSWORD=self.env_file["DB_PASSWORD"])
        # Triggers are created after the data is loaded, so rows and hash chains come back
        # exactly as saved. Without the saved owners and grants: a backup from another
        # computer names its roles (rms_owner, rms_app; a Mac's rms_user), which may not
        # exist here. Everything then belongs to this computer's owner role, and the app
        # role gets its privileges as on a fresh install (app_privileges).
        result = run([
            self.pg("pg_restore"), "-h", "localhost", "-p", self.env_file.get("DB_PORT", "5432"),
            "-U", self.env_file["DB_USER"], "-d", scratch, "--exit-on-error", "--single-transaction",
            "--no-owner", "--no-acl", dump,
        ], env=env, timeout=1800)
        (self.cfg.run_dir / "restore_check.dump").unlink(missing_ok=True)
        if result.returncode != 0:
            self.drop_scratch()
            raise LauncherError(f"This backup could not be loaded: {command_error(result) or 'see launcher.log'}")
        if self.env_file.get("DB_APP_USER"):
            self.psql(app_privileges(self.env_file["DB_USER"], self.env_file["DB_APP_USER"]), scratch)
        if self.manage("verify_integrity", timeout=1800, DB_NAME=scratch).returncode != 0:
            self.drop_scratch()
            raise LauncherError("This backup failed the integrity check. Do not use it; try an older one, or call support.")
        summary = self.manage("backup_summary", DB_NAME=scratch)
        try:
            job["summary"] = json.loads(summary.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            job["summary"] = {}

    def restore(self, request: dict, job: dict) -> None:
        """Swap the checked database in. The current one is renamed, never deleted."""
        checked = self.checked
        if not checked or request.get("check_id") != checked["id"]:
            raise LauncherError("Check the backup first, then restore it.")
        live = self.env_file["DB_NAME"]
        kept = f"{live}_before_restore_{dt.datetime.now():%Y%m%d_%H%M%S}"
        self.backup()  # today's data as a file too, in case this restore was a mistake
        self.stop_server()
        try:
            # The server's connections may take a moment to close.
            for attempt in range(10):
                try:
                    self.psql(f'ALTER DATABASE "{live}" RENAME TO "{kept}"')
                    break
                except LauncherError:
                    if attempt == 9:
                        raise
                    time.sleep(1)
            try:
                self.psql(f'ALTER DATABASE "{checked["scratch"]}" RENAME TO "{live}"')
            except LauncherError:
                self.psql(f'ALTER DATABASE "{kept}" RENAME TO "{live}"')
                raise
            self.checked = None
            log.info("restored %s; previous database kept as %s", checked["file"], kept)
            self.prepare()  # an older backup may need the newer tables
        finally:
            self.start_server()
        job["message"] = (
            f"Restored {Path(checked['file']).name}. The data from before the restore is kept "
            f"(database {kept}, and a backup file made just before)."
        )

    # --- Main flow ---

    def run(self) -> None:
        problems = []
        try:
            self.stop_stale_server()
            self.close_leftover_windows()
            self.start_postgres()
            self.clear_stale_requests()
            self.prepare()
            age = newest_backup_age_hours(self.cfg.backup_dir) if self.cfg.backup_dir.exists() else None
            if age is None or age > 24:
                # Last session ended without its closing backup (power cut, PC switched off).
                self.backup_quietly("no backup in the last 24 h")
            self.start_server()
            browser = self.open_window()
            self.wait_for_window_closed(browser)
            self.close_browser(browser)
        except LauncherError as exc:
            log.error("%s", exc)
            problems.append(str(exc))
        except Exception as exc:  # noqa: BLE001 - keep going so the backup still runs
            log.exception("unexpected launcher error")
            problems.append(f"Unexpected error: {exc}")
        finally:
            self.stop_server()
            if self.checked:
                try:
                    self.drop_scratch()
                except LauncherError as exc:
                    log.error("%s", exc)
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


def app_privileges(owner: str, app: str) -> str:
    """
    What scripts/db/create_roles.sql gives the app role on a new database, then
    core_apply_app_privileges() takes away what it must not do (ledger rows are
    insert-only, current_stock is the trigger's): the same rules as a fresh install.
    """
    return (
        f'REVOKE ALL ON SCHEMA public FROM PUBLIC; GRANT USAGE ON SCHEMA public TO "{app}"; '
        f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "{app}"; '
        f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO "{app}"; '
        f'ALTER DEFAULT PRIVILEGES FOR ROLE "{owner}" IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO "{app}"; '
        f'ALTER DEFAULT PRIVILEGES FOR ROLE "{owner}" IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO "{app}"; '
        f"SELECT core_apply_app_privileges('{app}');"
    )


def command_error(result: subprocess.CompletedProcess) -> str:
    """The last line a failed command printed (Django's CommandError: message, psql's ERROR: ...)."""
    lines = [line.strip() for line in (result.stderr or "").splitlines() if line.strip()]
    if not lines:
        return ""
    return re.sub(r"^(CommandError|ERROR|pg_restore: error|psql: error):\s*", "", lines[-1])


def backup_stamp(f: Path) -> dt.datetime | None:
    stem = f.name.removesuffix(ENCRYPTED).removesuffix(".dump")
    try:
        return dt.datetime.strptime("_".join(stem.split("_")[-2:]), "%Y-%m-%d_%H%M%S")
    except ValueError:
        return None


def backup_files(folder: Path) -> list[Path]:
    return [*folder.glob("rms_*.dump"), *folder.glob(f"rms_*.dump{ENCRYPTED}")]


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
    dated = [(s, f) for f in backup_files(folder) if (s := backup_stamp(f))]
    keep = backups_to_keep(list({s for s, _ in dated}), dt.datetime.now(), keep_daily_days, keep_monthly_days)
    for stamp, f in sorted(dated):
        if stamp not in keep:
            log.info("retention: deleting old backup %s", f.name)
            f.unlink(missing_ok=True)


def newest_backup_age_hours(folder: Path) -> float | None:
    stamps = [s for f in backup_files(folder) if (s := backup_stamp(f))]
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
        lock_file(lock)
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
        unlock_file(lock)
        lock.close()


if __name__ == "__main__":
    main()

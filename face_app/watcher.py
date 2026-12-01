"""App lock core: detect protected apps starting, suspend them, then resume or
kill them depending on the face check. No UI here (see gui/watcher_app.py).

Config:  data/watcher.toml   (created with comments on first run)
Log:     data/watcher.log    (rotates at 1 MB, keeps 3 old files)
"""
import ctypes
import json
import logging
import logging.handlers
import os
import sys
import threading
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import psutil

from . import config

CONFIG_FILE = config.BASE_DIR / "data" / "watcher.toml"
LOG_FILE = config.BASE_DIR / "data" / "watcher.log"

log = logging.getLogger("face_app.watcher")

# Programs that must never be locked: Windows itself, or Python (which runs
# this app and App Lock). Ignored if listed, and refused by the app.
SYSTEM_EXES = {
    "explorer.exe", "dwm.exe", "csrss.exe", "winlogon.exe", "wininit.exe", "services.exe",
    "lsass.exe", "smss.exe", "svchost.exe", "conhost.exe", "sihost.exe", "ctfmon.exe",
    "fontdrvhost.exe", "taskhostw.exe", "runtimebroker.exe", "searchhost.exe", "searchapp.exe",
    "startmenuexperiencehost.exe", "shellexperiencehost.exe", "applicationframehost.exe",
    "textinputhost.exe", "lockapp.exe", "logonui.exe", "userinit.exe", "consent.exe",
    "dllhost.exe", "rundll32.exe", "securityhealthsystray.exe", "audiodg.exe",
    "python.exe", "pythonw.exe", "py.exe", "pyw.exe",
}


def is_system_exe(name: str) -> bool:
    return os.path.basename(name).casefold() in SYSTEM_EXES


def render_config(cfg: "WatcherConfig") -> str:
    """The config file text (with comments) for these settings."""
    q = json.dumps   # JSON string escaping is valid TOML basic-string escaping
    apps = "".join(f"    {q(a)},\n" for a in cfg.apps)
    users = ", ".join(q(u) for u in cfg.allowed_users)
    return f"""\
# ---------------------------------------------------------------------------
# Face Detection - App Lock settings
# Edit here or on the app's "App Lock" page. App Lock reloads this file
# automatically when it's saved. Face-check strictness (matches required,
# timeout, threshold) is on the app's Settings page -> Verification.
# ---------------------------------------------------------------------------

# Apps to protect. Use the executable name as shown in
# Task Manager > Details (e.g. "chrome.exe"), or a full path to protect only
# that copy (e.g. 'C:\\Program Files\\App\\app.exe').
apps = [
{apps}]

# Who may open protected apps (names as shown on the People page).
# Empty = anyone who is enrolled.
allowed_users = [{users}]

# After a successful face check, the same app opens again without asking
# for this many minutes (0 = always ask).
remember_minutes = {cfg.remember_minutes:g}

# Require a face check to pause protection or quit App Lock.
require_face_to_quit = {str(cfg.require_face_to_quit).lower()}

# How often to look for newly started apps, in seconds. Lower = the app is
# frozen sooner, but uses slightly more CPU.
poll_interval = {cfg.poll_interval:g}
"""


# ----------------------------------------------------------------- config ---

@dataclass
class WatcherConfig:
    apps: list[str] = field(default_factory=list)
    allowed_users: list[str] = field(default_factory=list)
    remember_minutes: float = 10.0
    require_face_to_quit: bool = True
    poll_interval: float = 0.15

    @property
    def names(self) -> set[str]:
        """Entries without a folder: matched against the process name."""
        return {a.casefold() for a in self.apps if not _is_path(a) and not is_system_exe(a)}

    @property
    def paths(self) -> set[str]:
        """Entries with a folder: matched against the full executable path."""
        return {os.path.normcase(os.path.abspath(a)) for a in self.apps
                if _is_path(a) and not is_system_exe(a)}

    @property
    def ignored(self) -> list[str]:
        """Entries skipped because locking them would break Windows or this app."""
        return [a for a in self.apps if is_system_exe(a)]


def _is_path(entry: str) -> bool:
    return "\\" in entry or "/" in entry


def load_config(path: Path = CONFIG_FILE) -> WatcherConfig:
    """Load the config, creating a commented template on first run.
    Raises ValueError with a readable message if the file is invalid."""
    if not path.exists():
        save_config(WatcherConfig(apps=["notepad.exe"]), path)
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"{path.name}: {e}") from e
    cfg = WatcherConfig()
    try:
        cfg.apps = [str(a).strip() for a in raw.get("apps", []) if str(a).strip()]
        cfg.allowed_users = [str(u).strip() for u in raw.get("allowed_users", []) if str(u).strip()]
        cfg.remember_minutes = max(0.0, float(raw.get("remember_minutes", cfg.remember_minutes)))
        cfg.require_face_to_quit = bool(raw.get("require_face_to_quit", cfg.require_face_to_quit))
        cfg.poll_interval = min(2.0, max(0.05, float(raw.get("poll_interval", cfg.poll_interval))))
    except (TypeError, ValueError) as e:
        raise ValueError(f"{path.name}: {e}") from e
    return cfg


def save_config(cfg: WatcherConfig, path: Path = CONFIG_FILE):
    """Write the config (atomically, so App Lock never reads a half-written file)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(render_config(cfg), encoding="utf-8")
    os.replace(tmp, path)


# --------------------------------------------------------- single instance --
# A named mutex: lives exactly as long as the App Lock process, and is visible
# from non-admin processes even when App Lock runs as administrator.
_MUTEX_NAME = "Local\\FaceDetection.AppLock"
_ERROR_ACCESS_DENIED, _ERROR_ALREADY_EXISTS = 5, 183
_mutex = None


def _kernel32():
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    k32.OpenMutexW.restype = wintypes.HANDLE
    k32.OpenMutexW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    return k32


def claim_single_instance() -> bool:
    """Call once in the App Lock process. False if App Lock is already running."""
    global _mutex
    if sys.platform != "win32":
        return True
    k32 = _kernel32()
    handle = k32.CreateMutexW(None, False, _MUTEX_NAME)
    err = ctypes.get_last_error()
    if not handle or err == _ERROR_ALREADY_EXISTS:
        if handle:
            k32.CloseHandle(handle)
        return False
    _mutex = handle             # keep it open for the life of the process
    return True


def is_watcher_running() -> bool:
    if sys.platform != "win32":
        return False
    k32 = _kernel32()
    handle = k32.OpenMutexW(0x00100000, False, _MUTEX_NAME)   # SYNCHRONIZE
    if handle:
        k32.CloseHandle(handle)
        return True
    return ctypes.get_last_error() == _ERROR_ACCESS_DENIED     # exists, owned by admin


def setup_logging():
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s",
                                           "%Y-%m-%d %H:%M:%S"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)


# ------------------------------------------------------------------ guard ---

@dataclass
class Pending:
    """A protected app waiting for a face check (all its processes suspended)."""
    key: str
    display: str
    exe: str | None
    pids: set[int] = field(default_factory=set)
    since: float = field(default_factory=time.time)


class AppGuard:
    """Thread-safe. `scan()` runs on the monitor thread; approve/deny on the UI."""

    def __init__(self, cfg: WatcherConfig):
        self._lock = threading.RLock()
        self.cfg = cfg
        self.enabled = True
        self.approved: dict[str, float] = {}       # key -> expiry time
        self.pending: dict[str, Pending] = {}
        self._own_pid = os.getpid()
        self._known: set[int] = set(psutil.pids())  # apps already running stay untouched
        self._log_already_running()

    # --- configuration -----------------------------------------------------
    def set_config(self, cfg: WatcherConfig):
        with self._lock:
            self.cfg = cfg
            self.approved = {k: v for k, v in self.approved.items() if self._key_in_config(k)}

    def _key_in_config(self, key):
        return key in self.cfg.names or key in self.cfg.paths

    def _log_already_running(self):
        running = {}
        for p in psutil.process_iter(["name"]):
            key = self._match(p, p.info["name"] or "")
            if key:
                running[key] = running.get(key, 0) + 1
        for key, n in running.items():
            log.info("ALREADY RUNNING  %s (%d process%s) - not locked", key, n, "es" if n > 1 else "")

    # --- detection ---------------------------------------------------------
    def _match(self, proc: psutil.Process, name: str) -> str | None:
        """Return the config key this process matches, or None."""
        cfg = self.cfg
        if name.casefold() in cfg.names:
            return name.casefold()
        if cfg.paths:
            try:
                exe = os.path.normcase(proc.exe())
            except (psutil.Error, OSError):
                return None
            if exe in cfg.paths:
                return exe
        return None

    def scan(self) -> list[str]:
        """Check for newly started processes. Suspends protected ones and
        returns the keys of apps that now need a face check."""
        current = set(psutil.pids())
        new = current - self._known
        self._known = current
        needs_check = []
        for pid in sorted(new):          # lower pid first: usually the parent
            key = self._consider(pid)
            if key:
                needs_check.append(key)
        return needs_check

    def _consider(self, pid: int) -> str | None:
        if pid == self._own_pid:
            return None
        try:
            proc = psutil.Process(pid)
            name = proc.name()
        except psutil.Error:
            return None                  # already gone
        with self._lock:
            if not self.enabled:
                return None
            key = self._match(proc, name)
            if not key:
                return None

            if key in self.pending:      # another process of an app being checked
                if self._suspend(proc, key):
                    self.pending[key].pids.add(pid)
                return None

            if self.approved.get(key, 0) > time.time():
                return None              # approved recently

            if self._child_of_running_instance(proc, name, key):
                return None              # e.g. a new Chrome tab process

            if not self._suspend(proc, key):
                return None
            try:
                exe = proc.exe()
            except psutil.Error:
                exe = None
            display = Path(key).stem.replace("_", " ").title()
            self.pending[key] = Pending(key, display, exe, {pid})
            log.info("LOCKED     %s (pid %d) - waiting for face check", key, pid)
            return key

    def _child_of_running_instance(self, proc, name, key) -> bool:
        """Apps like browsers start helper processes with the same name. If the
        parent is the same app and it's already running (not waiting for a
        check), the user already got past the lock, so don't ask again."""
        try:
            parent = proc.parent()
            if parent is None or parent.name().casefold() != name.casefold():
                return False
        except psutil.Error:
            return False
        pending = self.pending.get(key)
        return not (pending and parent.pid in pending.pids)

    def _suspend(self, proc, key) -> bool:
        try:
            proc.suspend()
            return True
        except psutil.AccessDenied:
            log.warning("CAN'T LOCK %s (pid %d): access denied. "
                        "Run the watcher as administrator to protect this app.", key, proc.pid)
        except psutil.NoSuchProcess:
            pass
        return False

    # --- decisions ---------------------------------------------------------
    def approve(self, key: str, user: str, seconds: float):
        with self._lock:
            pending = self.pending.pop(key, None)
            if not pending:
                return
            for pid in pending.pids:
                try:
                    psutil.Process(pid).resume()
                except psutil.Error:
                    pass
            if self.cfg.remember_minutes > 0:
                self.approved[key] = time.time() + self.cfg.remember_minutes * 60
            log.info("UNLOCKED   %s for %s in %.1fs (%d process%s resumed; remembered for %g min)",
                     key, user, seconds, len(pending.pids), "es" if len(pending.pids) > 1 else "",
                     self.cfg.remember_minutes)

    def deny(self, key: str, reason: str):
        with self._lock:
            pending = self.pending.pop(key, None)
            if not pending:
                return
            killed = 0
            for pid in pending.pids:
                try:
                    proc = psutil.Process(pid)
                    for child in proc.children(recursive=True):
                        child.kill()
                    proc.kill()
                    killed += 1
                except psutil.Error:
                    pass
            log.warning("BLOCKED    %s: %s (%d process%s killed)", key, reason,
                        killed, "es" if killed != 1 else "")

    def deny_all(self, reason: str):
        with self._lock:
            for key in list(self.pending):
                self.deny(key, reason)

    def is_pending(self, key) -> bool:
        with self._lock:
            return key in self.pending

    def get_pending(self, key) -> Pending | None:
        with self._lock:
            return self.pending.get(key)

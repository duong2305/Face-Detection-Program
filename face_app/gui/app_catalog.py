"""Find apps the user may want to protect:
installed apps (Start-menu shortcuts) and apps that have a window open now."""
import ctypes
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

import psutil
from PySide6.QtCore import QFileInfo
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QFileIconProvider

from ..watcher import is_system_exe
from . import theme
from .theme import Glyph, glyph_icon

_SKIP_SHORTCUTS = ("uninstall", "unins0", "readme", "release notes", "website",
                   "documentation", "manual", "license")


@dataclass
class AppInfo:
    name: str                 # display name, e.g. "Google Chrome"
    exe: str                  # file name used for locking, e.g. "chrome.exe"
    path: str | None = None   # full path, if known (for the icon)
    running: bool = False

    @property
    def key(self):
        return self.exe.casefold()


def _start_menu_dirs():
    for var in ("ProgramData", "APPDATA"):
        base = os.environ.get(var)
        if base:
            yield Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def _squirrel_target(update_exe: Path, app_name: str) -> str | None:
    """Discord/Slack-style apps: the shortcut runs Update.exe, which starts
    app-<version>/<Name>.exe. Return that real app instead."""
    found = sorted(update_exe.parent.glob(f"app-*/{app_name}.exe"))
    return str(found[-1]) if found else None


def installed_apps() -> dict[str, AppInfo]:
    windir = os.path.normcase(os.environ.get("WINDIR", r"C:\Windows"))
    apps: dict[str, AppInfo] = {}
    for folder in _start_menu_dirs():
        if not folder.is_dir():
            continue
        for lnk in folder.rglob("*.lnk"):
            name = lnk.stem
            if any(w in name.casefold() for w in _SKIP_SHORTCUTS):
                continue
            target = QFileInfo(str(lnk)).symLinkTarget()   # Qt resolves .lnk on Windows
            if not target.lower().endswith(".exe"):
                continue
            if Path(target).name.casefold() == "update.exe":
                target = _squirrel_target(Path(target), name)
                if not target:
                    continue
            if not os.path.exists(target) or os.path.normcase(target).startswith(windir):
                continue
            exe = os.path.basename(target)
            if is_system_exe(exe) or "unins" in exe.casefold():
                continue
            apps.setdefault(exe.casefold(), AppInfo(name, exe, target))
    return apps


def windowed_apps() -> dict[str, AppInfo]:
    """Processes that currently show a normal top-level window."""
    if sys.platform != "win32":
        return {}
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    pids: set[int] = set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def on_window(hwnd, _):
        if (user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0
                and not user32.GetWindow(hwnd, 4)):                 # 4 = GW_OWNER
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            pids.add(pid.value)
        return True

    user32.EnumWindows(on_window, 0)
    apps: dict[str, AppInfo] = {}
    for pid in pids - {os.getpid()}:
        try:
            proc = psutil.Process(pid)
            exe, path = proc.name(), proc.exe()
        except psutil.Error:
            continue
        if not is_system_exe(exe):
            apps.setdefault(exe.casefold(), AppInfo(Path(exe).stem, exe, path, True))
    return apps


def all_apps() -> list[AppInfo]:
    apps = installed_apps()
    for key, info in windowed_apps().items():
        if key in apps:
            apps[key].running = True
        else:
            apps[key] = info
    return sorted(apps.values(), key=lambda a: a.name.casefold())


def find_path(exe: str, known: dict[str, AppInfo] | None = None) -> str | None:
    """Best-effort full path for an exe name (for showing its icon)."""
    if os.path.isabs(exe):
        return exe if os.path.exists(exe) else None
    if known and exe.casefold() in known:
        return known[exe.casefold()].path
    on_path = shutil.which(exe)                      # e.g. notepad.exe in C:\Windows
    if on_path:
        return on_path
    for proc in psutil.process_iter(["name"]):
        if (proc.info["name"] or "").casefold() == exe.casefold():
            try:
                return proc.exe()
            except psutil.Error:
                pass
    return None


_icons = QFileIconProvider() if sys.platform == "win32" else None


def icon_for(path: str | None) -> QIcon:
    if path and _icons and os.path.exists(path):
        icon = _icons.icon(QFileInfo(path))
        if not icon.isNull():
            return icon
    return glyph_icon(Glyph.APPS, theme.MUTED, size=32)

"""App Lock: a system-tray watcher.

Start:  pythonw app.py --watch      (no console window)

When a protected app starts it is suspended immediately, a face check pops
up, and the app is resumed (verified) or killed (failed / timed out /
cancelled). Approved apps are remembered for `remember_minutes`.
"""
import atexit
import ctypes
import os
import subprocess
import sys

from PySide6.QtCore import QFileInfo, QFileSystemWatcher, QObject, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QCursor, QFont
from PySide6.QtWidgets import (QApplication, QFileIconProvider, QMenu, QMessageBox,
                               QSystemTrayIcon)

from .. import config
from ..database import FaceDatabase
from ..engine import FaceEngine, models_present
from ..watcher import (CONFIG_FILE, LOG_FILE, AppGuard, WatcherConfig, claim_single_instance,
                       load_config, log, setup_logging)
from . import theme
from .verify_dialog import VerifyDialog

APP_TITLE = "Face Detection App Lock"


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


class MonitorThread(QThread):
    """Polls for new processes; the guard suspends protected ones."""
    needs_check = Signal(str)

    def __init__(self, guard: AppGuard):
        super().__init__()
        self.guard = guard
        self._running = True

    def stop(self):
        self._running = False
        self.wait(3000)

    def run(self):
        while self._running:
            try:
                for key in self.guard.scan():
                    self.needs_check.emit(key)
            except Exception:
                log.exception("Process scan failed")
            self.msleep(int(self.guard.cfg.poll_interval * 1000))


class WatcherApp(QObject):
    def __init__(self, app: QApplication, engine, db, cfg: WatcherConfig):
        super().__init__()
        self.app, self.engine, self.db = app, engine, db
        self.guard = AppGuard(cfg)
        self.queue: list[str] = []
        self.dialog: VerifyDialog | None = None

        self._build_tray()
        self.files = QFileSystemWatcher([str(CONFIG_FILE)], self)
        self.files.fileChanged.connect(lambda _: QTimer.singleShot(400, self.reload_config))

        self.monitor = MonitorThread(self.guard)
        self.monitor.needs_check.connect(self.enqueue)
        self.monitor.start()

        log.info("WATCHER STARTED  admin=%s  protecting: %s  remember=%g min",
                 "yes" if is_admin() else "NO", ", ".join(cfg.apps) or "(nothing)",
                 cfg.remember_minutes)
        if not is_admin():
            log.warning("Not running as administrator: apps started as admin can't be locked.")
        self._warn_ignored(cfg)
        if not db.people:
            self.notify("Nobody is enrolled",
                        "Protected apps will be blocked until you train a face in the app.", warn=True)
        else:
            self.notify("App Lock is on", self._summary())

    # ----------------------------------------------------------------- tray --
    def _build_tray(self):
        self.tray = QSystemTrayIcon(theme.app_icon(), self)
        menu = QMenu()
        self.header = QAction(menu)
        self.header.setEnabled(False)
        menu.addAction(self.header)
        menu.addSeparator()
        self.pause_action = QAction("Pause protection", menu, checkable=True)
        self.pause_action.triggered.connect(self._toggle_pause)
        menu.addAction(self.pause_action)
        menu.addAction("Edit protected apps…", self._edit_config)
        menu.addAction("Open log", lambda: os.startfile(LOG_FILE))
        menu.addAction("Open Face Detection", self._open_main_app)
        menu.addSeparator()
        menu.addAction("Quit App Lock", self._request_quit)
        self.menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_clicked)
        self._update_header()
        self.tray.show()

    def _tray_clicked(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.menu.popup(QCursor.pos())

    def _summary(self) -> str:
        apps = self.guard.cfg.apps
        if not apps:
            return "No apps are protected yet. Use “Edit protected apps…”."
        shown = ", ".join(apps[:4]) + (f" +{len(apps) - 4} more" if len(apps) > 4 else "")
        return f"Protecting {len(apps)} app{'s' if len(apps) != 1 else ''}: {shown}"

    def _update_header(self):
        n = len(self.guard.cfg.apps)
        state = "paused" if not self.guard.enabled else f"protecting {n} app{'s' if n != 1 else ''}"
        self.header.setText(f"App Lock: {state}")
        self.tray.setToolTip(f"{APP_TITLE}\n{state.capitalize()}")

    def notify(self, title, text, warn=False):
        icon = QSystemTrayIcon.MessageIcon.Warning if warn else QSystemTrayIcon.MessageIcon.Information
        self.tray.showMessage(title, text, icon, 4000)

    # --------------------------------------------------------- face checks --
    def enqueue(self, key: str):
        if key not in self.queue:
            self.queue.append(key)
        self._next()

    def _next(self):
        if self.dialog is not None:
            return
        while self.queue:
            key = self.queue.pop(0)
            pending = self.guard.get_pending(key)
            if not pending:
                continue                  # process already exited
            config.load()                 # pick up Settings changes (threshold, frames, timeout)
            self.db.reload()              # and newly trained people
            problem = self._cannot_verify()
            if problem:
                self.guard.deny(key, problem)
                self.notify(f"{pending.display} was blocked", problem.capitalize() + ".", warn=True)
                continue
            log.info("FACE CHECK %s", key)
            icon = QFileIconProvider().icon(QFileInfo(pending.exe)) if pending.exe else None
            self._show_dialog(f"Unlock {pending.display}", "Look at the camera to open this app.",
                              icon, "Don't open",
                              lambda name, reason, secs, k=key, p=pending: self._app_checked(k, p, name, reason, secs))
            return

    def _cannot_verify(self) -> str | None:
        if not self.db.people:
            return "nobody is enrolled"
        allowed = {u.casefold() for u in self.guard.cfg.allowed_users}
        if allowed and not any(n.casefold() in allowed for n in self.db.people):
            return "none of the allowed users are enrolled"
        return None

    def _show_dialog(self, title, subtitle, icon, cancel_text, on_done):
        dlg = VerifyDialog(self.engine, self.db, title, subtitle, icon,
                           self.guard.cfg.allowed_users, cancel_text)
        dlg.checked.connect(on_done)
        dlg.closed.connect(self._dialog_closed)
        self.dialog = dlg
        dlg.start()

    def _dialog_closed(self):
        self.dialog = None
        QTimer.singleShot(0, self._next)

    def _app_checked(self, key, pending, name, reason, seconds):
        if name:
            self.guard.approve(key, name, seconds)
            self.notify(f"{pending.display} unlocked", f"Welcome, {name}.")
        else:
            self.guard.deny(key, reason)
            self.notify(f"{pending.display} was blocked", f"Face check failed: {reason}.", warn=True)

    # ------------------------------------------------- owner-only actions --
    def _with_face(self, title, action):
        """Run `action` only after a successful face check (if configured)."""
        if not self.guard.cfg.require_face_to_quit:
            action()
            return
        if self.dialog is not None:
            self.notify("Face check in progress", "Finish the current face check first.")
            return
        config.load()
        self.db.reload()
        if self._cannot_verify():
            action()                      # nobody to verify against: don't trap the user
            return

        def done(name, reason, _secs):
            if name:
                log.info("OWNER OK   %s verified to: %s", name, title.lower())
                action()
            else:
                log.warning("OWNER FAIL %s refused (%s)", title.lower(), reason)
        self._show_dialog(title, "Verify it's you to continue.", theme.app_icon(), "Cancel", done)

    def _toggle_pause(self, checked):
        self.pause_action.setChecked(not checked)          # only change after verification
        if checked:
            self._with_face("Pause App Lock", lambda: self._set_paused(True))
        else:
            self._set_paused(False)

    def _set_paused(self, paused):
        self.guard.enabled = not paused
        self.pause_action.setChecked(paused)
        self._update_header()
        log.info("PROTECTION %s", "PAUSED" if paused else "RESUMED")
        self.notify("App Lock paused" if paused else "App Lock resumed",
                    "Protected apps open without a face check." if paused else self._summary(),
                    warn=paused)

    def _request_quit(self):
        self._with_face("Quit App Lock", self.quit)

    def quit(self):
        self.monitor.stop()
        self.guard.deny_all("App Lock was closed")
        log.info("WATCHER STOPPED")
        self.tray.hide()
        self.app.quit()

    # -------------------------------------------------------------- config --
    def reload_config(self):
        if str(CONFIG_FILE) not in self.files.files() and CONFIG_FILE.exists():
            self.files.addPath(str(CONFIG_FILE))   # editors often replace the file
        try:
            cfg = load_config()
        except ValueError as e:
            log.error("CONFIG ERROR %s (keeping previous settings)", e)
            self.notify("Config file has an error", f"{e}\n\nThe previous settings are still in use.", warn=True)
            return
        if cfg == self.guard.cfg:
            return
        self.guard.set_config(cfg)
        self._update_header()
        log.info("CONFIG RELOADED  protecting: %s  remember=%g min",
                 ", ".join(cfg.apps) or "(nothing)", cfg.remember_minutes)
        self._warn_ignored(cfg)
        self.notify("Protected apps updated", self._summary())

    def _warn_ignored(self, cfg):
        if cfg.ignored:
            log.warning("IGNORED    %s: system programs can't be locked", ", ".join(cfg.ignored))

    def _edit_config(self):
        try:
            os.startfile(CONFIG_FILE)
        except OSError:                            # no app associated with .toml
            subprocess.Popen(["notepad.exe", str(CONFIG_FILE)])

    def _open_main_app(self):
        exe = sys.executable
        pythonw = os.path.join(os.path.dirname(exe), "pythonw.exe")
        subprocess.Popen([pythonw if os.path.exists(pythonw) else exe,
                          str(config.BASE_DIR / "app.py")], cwd=str(config.BASE_DIR))


def run_watcher() -> int:
    theme.set_app_id("FaceDetection.AppLock")
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setQuitOnLastWindowClosed(False)          # closing a face-check popup must not quit
    app.setStyle("Fusion")
    app.setWindowIcon(theme.app_icon())
    app.setFont(QFont("Segoe UI", 10))
    theme.apply_palette(app)
    setup_logging()

    if not claim_single_instance():
        log.info("Another App Lock is already running; exiting.")
        return 0

    if not models_present():
        from .window import _download_models
        if not _download_models(app):
            return 1
    try:
        cfg = load_config()
    except ValueError as e:
        log.error("CONFIG ERROR %s", e)
        QMessageBox.critical(None, APP_TITLE, f"The config file has an error:\n\n{e}\n\n{CONFIG_FILE}")
        return 1

    watcher = WatcherApp(app, FaceEngine(), FaceDatabase(), cfg)
    # Never leave apps frozen: if we exit unexpectedly, block what's pending.
    atexit.register(lambda: watcher.guard.deny_all("App Lock exited"))
    return app.exec()

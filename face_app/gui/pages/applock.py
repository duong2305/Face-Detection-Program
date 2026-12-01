"""App Lock page: choose protected apps, options, start App Lock, start at sign-in."""
import os
import subprocess
import sys

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QMessageBox,
                               QPlainTextEdit, QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from ... import config
from ...watcher import (CONFIG_FILE, LOG_FILE, WatcherConfig, is_system_exe, is_watcher_running,
                        load_config, save_config)
from .. import theme
from ..app_catalog import all_apps, find_path, icon_for
from ..app_picker import AppPickerDialog
from ..theme import Glyph, glyph_pixmap
from ..verify_dialog import VerifyDialog
from ..widgets import Card, PageHeader, Pill, ToggleSwitch, label, make_button
from ..workers import TaskWorker
from .base import Page
from .settings import SettingsSection

TASK_NAME = "Face Detection App Lock"
INSTALL_SCRIPT = config.BASE_DIR / "scripts" / "install_app_lock_task.ps1"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def pythonw() -> str:
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return exe if os.path.exists(exe) else sys.executable


def startup_task_exists() -> bool | None:
    try:
        r = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME], capture_output=True,
                           creationflags=NO_WINDOW, timeout=15)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return None


def run_install_script_as_admin(*args: str) -> int:
    """Runs the install script elevated (Windows shows its admin prompt) and waits."""
    def q(s):                                   # PowerShell single-quote escaping
        return str(s).replace("'", "''")
    inner = (f'-NoProfile -ExecutionPolicy Bypass -File "{q(INSTALL_SCRIPT)}" '
             f'-Python "{q(pythonw())}" ' + " ".join(args))
    command = (f"$p = Start-Process powershell -Verb RunAs -Wait -PassThru -WindowStyle Hidden "
               f"-ArgumentList '{inner}'; exit $p.ExitCode")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", command],
                       capture_output=True, creationflags=NO_WINDOW)
    return r.returncode


def read_log_tail(lines=12) -> str:
    try:
        with open(LOG_FILE, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 6000))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return ""
    return "\n".join(text.splitlines()[-lines:])


class AppRow(QFrame):
    def __init__(self, name, exe, path, on_remove, note=None):
        super().__init__()
        self.setObjectName("AppRow")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 8, 10, 8)
        row.setSpacing(12)
        icon = QLabel()
        icon.setPixmap(icon_for(path).pixmap(QSize(28, 28)))
        row.addWidget(icon)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(label(name, "H2"))
        sub = label(exe if not note else f"{exe}  ·  {note}", "Muted")
        if note:
            sub.setStyleSheet(f"color: {theme.WARNING};")
        col.addWidget(sub)
        row.addLayout(col, 1)
        remove = make_button("Remove", Glyph.DELETE, "ghost")
        remove.clicked.connect(on_remove)
        row.addWidget(remove)


class AppLockPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.cfg: WatcherConfig | None = None
        self.catalog = None                 # {exe casefold: AppInfo}, loaded in background
        self.unlocked = False
        self._running = False
        self._log_mtime = None
        self._workers = []

        self.pill = Pill("Checking…")
        self.root.addWidget(PageHeader("App Lock", "Chosen apps only open after a face check.",
                                       [self.pill]))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        self.col = QVBoxLayout(content)
        self.col.setContentsMargins(0, 0, 8, 0)
        self.col.setSpacing(16)
        self._build_banners()
        self._build_status()
        self._build_apps()
        self._build_options()
        self._build_log()
        self.col.addStretch()
        scroll.setWidget(content)
        self.root.addWidget(scroll, 1)

        self._save_timer = QTimer(self, singleShot=True, interval=500, timeout=self._save)
        self._poll = QTimer(self, interval=2000, timeout=self._refresh_live)

    # ============================================================ layout ==
    def _build_banners(self):
        self.lock_banner = QFrame()
        self.lock_banner.setObjectName("Banner")
        row = QHBoxLayout(self.lock_banner)
        row.setContentsMargins(20, 16, 20, 16)
        row.setSpacing(14)
        icon = QLabel()
        icon.setPixmap(glyph_pixmap(Glyph.LOCK, "#8fb4ff", 26))
        row.addWidget(icon)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(label("Editing is locked while App Lock is running", "H2"))
        text.addWidget(label("Verify your face to change protected apps or options.", "Muted"))
        row.addLayout(text, 1)
        unlock = make_button("Verify to edit", Glyph.UNLOCK, "primary")
        unlock.clicked.connect(self._verify_to_edit)
        row.addWidget(unlock)
        self.col.addWidget(self.lock_banner)

        self.error_banner = QFrame()
        self.error_banner.setObjectName("ErrorBanner")
        row = QHBoxLayout(self.error_banner)
        row.setContentsMargins(20, 16, 20, 16)
        self.error_text = label("", wrap=True)
        row.addWidget(self.error_text, 1)
        open_btn = make_button("Open file")
        open_btn.clicked.connect(lambda: os.startfile(CONFIG_FILE))
        reset = make_button("Reset to defaults", variant="danger")
        reset.clicked.connect(self._reset_config)
        row.addWidget(open_btn)
        row.addWidget(reset)
        self.col.addWidget(self.error_banner)

    def _build_status(self):
        card = SettingsSection("Status")
        self.run_text = label("", "Muted", wrap=True)
        self.start_btn = make_button("Start App Lock", Glyph.PLAY, "primary")
        self.start_btn.clicked.connect(self._start_watcher)
        self.stop_hint = label("Pause or quit it from\nthe tray icon.", "Muted")
        self.stop_hint.setAlignment(Qt.AlignmentFlag.AlignRight)
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.start_btn)
        lay.addWidget(self.stop_hint)
        card.add_row("App Lock", "", box)
        card.grid.itemAtPosition(card.grid.rowCount() - 1, 0).layout().addWidget(self.run_text)

        self.boot_text = label("Checking…", "Muted", wrap=True)
        self.boot_btn = make_button("Turn on…", Glyph.POWER)
        self.boot_btn.clicked.connect(self._toggle_startup)
        card.add_row("Start at sign-in", "", self.boot_btn)
        card.grid.itemAtPosition(card.grid.rowCount() - 1, 0).layout().addWidget(self.boot_text)
        self.col.addWidget(card)

    def _build_apps(self):
        self.apps_card = Card(margins=22, spacing=10)
        head = QHBoxLayout()
        head.addWidget(label("Protected apps", "H2"))
        self.apps_count = label("", "Muted")
        head.addWidget(self.apps_count)
        head.addStretch()
        self.add_btn = make_button("Add apps…", Glyph.ADD, "primary")
        self.add_btn.clicked.connect(self._add_apps)
        head.addWidget(self.add_btn)
        self.apps_card.body.addLayout(head)
        self.apps_list = QVBoxLayout()
        self.apps_list.setSpacing(2)
        self.apps_card.body.addLayout(self.apps_list)
        self.col.addWidget(self.apps_card)

    def _build_options(self):
        self.options = SettingsSection("Options")
        self.users_box = QWidget()
        self.users_layout = QHBoxLayout(self.users_box)
        self.users_layout.setContentsMargins(0, 0, 0, 0)
        self.users_layout.setSpacing(16)
        self.options.add_row("Who can unlock", "Tick people to allow only them. "
                             "None ticked = anyone who is enrolled.", self.users_box)
        self.remember = QSpinBox()
        self.remember.setRange(0, 240)
        self.remember.setSuffix(" min")
        self.remember.setFixedWidth(110)
        self.remember.valueChanged.connect(self._option_changed)
        self.options.add_row("Remember approval for", "An app you unlocked opens again without "
                             "asking for this long. 0 = ask every time.", self.remember)
        self.face_to_quit = ToggleSwitch()
        self.face_to_quit.toggled.connect(self._option_changed)
        self.options.add_row("Face check to pause or quit",
                             "Stops others from simply turning App Lock off from the tray.",
                             self.face_to_quit)
        strict = make_button("Open Settings", Glyph.SETTINGS, "ghost")
        strict.clicked.connect(lambda: self.ctx.go("settings"))
        self.strict_hint = label("", "Muted", wrap=True)
        self.options.add_row("Face check strictness", "", strict)
        self.options.grid.itemAtPosition(self.options.grid.rowCount() - 1, 0).layout().addWidget(self.strict_hint)
        self.col.addWidget(self.options)

    def _build_log(self):
        card = Card(margins=22, spacing=10)
        head = QHBoxLayout()
        head.addWidget(label("Recent activity", "H2"))
        head.addStretch()
        open_log = make_button("Open full log", Glyph.HISTORY, "ghost")
        open_log.clicked.connect(lambda: LOG_FILE.exists() and os.startfile(LOG_FILE))
        head.addWidget(open_log)
        card.body.addLayout(head)
        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("Log")
        self.log_view.setReadOnly(True)
        self.log_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.log_view.setFixedHeight(200)
        card.body.addWidget(self.log_view)
        self.col.addWidget(card)

    # ============================================================== data ==
    def _load(self):
        try:
            self.cfg = load_config()
            self.error_banner.hide()
        except ValueError as e:
            self.cfg = None
            self.error_text.setText(f"<b>The App Lock config file has an error.</b><br>{e}")
            self.error_banner.show()
        self._render_apps()
        self._render_options()

    def _render_apps(self):
        while self.apps_list.count():
            w = self.apps_list.takeAt(0).widget()
            if w:
                w.deleteLater()
        apps = self.cfg.apps if self.cfg else []
        n = len(apps)
        self.apps_count.setText(f"· {n} app{'s' if n != 1 else ''}" if n else "")
        if not apps:
            self.apps_list.addWidget(label("No apps are protected yet. Click “Add apps…” to choose some.",
                                           "Muted"))
            return
        for entry in apps:
            info = self.catalog.get(entry.casefold()) if self.catalog else None
            name = info.name if info else os.path.splitext(os.path.basename(entry))[0].title()
            note = "ignored: system program" if is_system_exe(entry) else None
            path = info.path if info else find_path(entry)
            self.apps_list.addWidget(AppRow(name, entry, path, lambda _=False, e=entry: self._remove(e), note))

    def _render_options(self):
        cfg = self.cfg or WatcherConfig()
        for w in (self.remember, self.face_to_quit):
            w.blockSignals(True)
        self.remember.setValue(int(round(cfg.remember_minutes)))
        self.face_to_quit.setChecked(cfg.require_face_to_quit)
        for w in (self.remember, self.face_to_quit):
            w.blockSignals(False)

        while self.users_layout.count():
            w = self.users_layout.takeAt(0).widget()
            if w:
                w.deleteLater()
        allowed = {u.casefold() for u in cfg.allowed_users}
        people = sorted(self.ctx.db.people)
        if not people:
            self.users_layout.addWidget(label("Nobody is enrolled yet.", "Muted"))
        for name in people:
            box = QCheckBox(name)
            box.setChecked(name.casefold() in allowed)
            box.toggled.connect(self._option_changed)
            self.users_layout.addWidget(box)
        for missing in [u for u in cfg.allowed_users if u.casefold() not in {p.casefold() for p in people}]:
            box = QCheckBox(f"{missing} (not enrolled)")
            box.setProperty("user", missing)
            box.setChecked(True)
            box.toggled.connect(self._option_changed)
            self.users_layout.addWidget(box)
        self.users_layout.addStretch()
        self.strict_hint.setText(f"Now: {config.VERIFY_FRAMES} matches in a row within "
                                 f"{config.VERIFY_TIMEOUT:g} s, threshold {config.MATCH_THRESHOLD:.0%}.")

    def _option_changed(self, *_):
        if not self.cfg:
            return
        users = []
        for i in range(self.users_layout.count()):
            w = self.users_layout.itemAt(i).widget()
            if isinstance(w, QCheckBox) and w.isChecked():
                users.append(w.property("user") or w.text())
        self.cfg.allowed_users = users
        self.cfg.remember_minutes = float(self.remember.value())
        self.cfg.require_face_to_quit = self.face_to_quit.isChecked()
        self._save_timer.start()

    def _save(self):
        if not self.cfg:
            return
        try:
            save_config(self.cfg)
        except OSError as e:
            QMessageBox.warning(self, "App Lock", f"Couldn't save the App Lock settings:\n{e}")
            return
        self.ctx.status.emit("App Lock settings saved" + (" and applied" if self._running else ""))

    def _remove(self, entry):
        if not self.cfg:
            return
        self.cfg.apps = [a for a in self.cfg.apps if a != entry]
        self._save()
        self._render_apps()

    def _add_apps(self):
        if not self.cfg:
            return
        protected = {a.casefold() for a in self.cfg.apps}
        dlg = AppPickerDialog(self, protected, list(self.catalog.values()) if self.catalog else None)
        if self.catalog is None:                      # still scanning: fill in when ready
            self._catalog_ready_cb = dlg.set_catalog
        accepted = dlg.exec()
        self._catalog_ready_cb = None
        if not accepted:
            return
        chosen = [a for a in dlg.selected() if a.key not in protected]
        if not chosen:
            return
        if self.catalog is not None:
            for a in chosen:
                self.catalog.setdefault(a.key, a)
        self.cfg.apps += [a.exe for a in chosen]
        self._save()
        self._render_apps()
        self.ctx.status.emit(f"Protected {', '.join(a.name for a in chosen)}")

    def _reset_config(self):
        if QMessageBox.question(self, "Reset App Lock settings",
                                "Replace the config file with the defaults (protects only Notepad)?") \
                == QMessageBox.StandardButton.Yes:
            save_config(WatcherConfig(apps=["notepad.exe"]))
            self._load()

    def _scan_catalog(self):
        worker = TaskWorker(lambda: {a.key: a for a in all_apps()}, parent=self)
        worker.done.connect(self._catalog_ready)
        worker.finished.connect(lambda: self._workers.remove(worker))
        self._workers.append(worker)
        worker.start()

    def _catalog_ready(self, catalog):
        self.catalog = catalog
        if getattr(self, "_catalog_ready_cb", None):
            self._catalog_ready_cb(list(catalog.values()))
            self._catalog_ready_cb = None
        self._render_apps()                            # nicer names + icons

    # ===================================================== live status ==
    def _refresh_live(self):
        self._running = is_watcher_running()
        self.pill.set("● Running" if self._running else "Not running", "live" if self._running else None)
        self.run_text.setText("Running in the tray: protected apps need your face to open."
                              if self._running else
                              "Not running: protected apps open normally.")
        self.start_btn.setVisible(not self._running)
        self.stop_hint.setVisible(self._running)
        self._apply_gate()
        try:
            mtime = LOG_FILE.stat().st_mtime
        except OSError:
            mtime = None
        if mtime != self._log_mtime:
            self._log_mtime = mtime
            self.log_view.setPlainText(read_log_tail() or "Nothing yet. Events appear here once App Lock runs.")
            self.log_view.verticalScrollBar().setValue(self.log_view.verticalScrollBar().maximum())

    def _gate_needed(self) -> bool:
        return (self._running and not self.unlocked and self.cfg is not None
                and self.cfg.require_face_to_quit and bool(self.ctx.db.people))

    def _apply_gate(self):
        locked = self._gate_needed()
        self.lock_banner.setVisible(locked)
        editable = not locked and self.cfg is not None
        self.apps_card.setEnabled(editable)
        self.options.setEnabled(editable)

    def _verify_to_edit(self):
        config.load()
        self.ctx.db.reload()
        dlg = VerifyDialog(self.ctx.engine, self.ctx.db, "Edit App Lock settings",
                           "Verify it's you to change protected apps.", theme.app_icon(),
                           self.cfg.allowed_users if self.cfg else None, "Cancel")
        dlg.checked.connect(self._verified)
        dlg.start()

    def _verified(self, name, reason, _secs):
        if name:
            self.unlocked = True
            self._apply_gate()
            self.ctx.status.emit(f"Verified as {name}. You can edit App Lock until you leave this page.")
        else:
            self.ctx.status.emit(f"Not verified ({reason}).")

    def _start_watcher(self):
        if not self.ctx.db.people and QMessageBox.question(
                self, "Nobody is enrolled",
                "Nobody is enrolled yet, so every protected app would be blocked.\n\nStart anyway?") \
                != QMessageBox.StandardButton.Yes:
            return
        subprocess.Popen([pythonw(), str(config.BASE_DIR / "app.py"), "--watch"],
                         cwd=str(config.BASE_DIR),
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                         | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        self.start_btn.setEnabled(False)
        self.pill.set("Starting…", "busy")
        QTimer.singleShot(2500, lambda: (self.start_btn.setEnabled(True), self._refresh_live()))

    # ------------------------------------------------------- sign-in task --
    def _refresh_startup(self):
        self.boot_btn.setEnabled(False)
        worker = TaskWorker(startup_task_exists, parent=self)
        worker.done.connect(self._show_startup)
        worker.finished.connect(lambda: self._workers.remove(worker))
        self._workers.append(worker)
        worker.start()

    def _show_startup(self, exists):
        self._task_exists = exists
        self.boot_btn.setEnabled(True)
        if exists is None:
            self.boot_text.setText("Couldn't check Task Scheduler.")
            self.boot_btn.setText("Turn on…")
        elif exists:
            self.boot_text.setText("On: starts as administrator when you sign in to Windows.")
            self.boot_btn.setText("Turn off…")
        else:
            self.boot_text.setText("Off. Turn on to start App Lock as administrator every time "
                                   "you sign in (Windows asks for admin permission once).")
            self.boot_btn.setText("Turn on…")

    def _toggle_startup(self):
        turning_off = bool(getattr(self, "_task_exists", False))
        if turning_off:
            if QMessageBox.question(self, "Start at sign-in",
                                    "Remove the startup task? If App Lock was started by it, "
                                    "it will also stop now.") != QMessageBox.StandardButton.Yes:
                return
            args = ("-Uninstall",)
        else:
            args = () if is_watcher_running() else ("-StartNow",)
        self.boot_btn.setEnabled(False)
        self.boot_text.setText("Waiting for the Windows admin prompt…")
        worker = TaskWorker(run_install_script_as_admin, *args, parent=self)
        worker.done.connect(lambda code: self._startup_done(code, turning_off))
        worker.finished.connect(lambda: self._workers.remove(worker))
        self._workers.append(worker)
        worker.start()

    def _startup_done(self, code, turning_off):
        if code != 0:
            self.ctx.status.emit("Start at sign-in wasn't changed (cancelled or failed).")
        else:
            self.ctx.status.emit("Startup task removed." if turning_off else
                                 "App Lock will now start at sign-in.")
        self._refresh_startup()
        QTimer.singleShot(1500, self._refresh_live)

    # ============================================================== page ==
    def on_enter(self, **_):
        config.load()
        self.unlocked = False
        self._load()
        self._log_mtime = None
        self._refresh_live()
        self._poll.start()
        if self.catalog is None:
            self._scan_catalog()
        self._refresh_startup()

    def on_leave(self):
        self._poll.stop()
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._save()
        self.unlocked = False

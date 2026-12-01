"""Main window: sidebar navigation + stacked pages + status bar."""
import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel,
                               QMainWindow, QMessageBox, QProgressDialog, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from ..database import FaceDatabase
from ..engine import FaceEngine, ensure_models, models_present
from . import theme
from .pages import (AppContext, AppLockPage, HomePage, PeoplePage, RecognizePage,
                    SettingsPage, TrainPage)
from .theme import Glyph, glyph_icon
from .widgets import label
from .workers import TaskWorker

APP_NAME = "Face Detection"
VERSION = "1.0"

NAV = [  # key, label, glyph, page class
    ("home", "Home", Glyph.HOME, HomePage),
    ("recognize", "Recognize", Glyph.VIDEO, RecognizePage),
    ("train", "Train", Glyph.CAMERA, TrainPage),
    ("people", "People", Glyph.PEOPLE, PeoplePage),
    ("applock", "App Lock", Glyph.LOCK, AppLockPage),
    ("settings", "Settings", Glyph.SETTINGS, SettingsPage),
]


class MainWindow(QMainWindow):
    def __init__(self, engine, db):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(theme.app_icon())
        self.setMinimumSize(1080, 700)
        self.resize(1280, 800)

        self.ctx = AppContext(engine, db)
        self.ctx.navigate.connect(self.navigate)
        self.ctx.status.connect(lambda msg: self.statusBar().showMessage(msg, 6000))
        self.ctx.people_changed.connect(self._update_counts)

        root = QWidget()
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_sidebar())
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.pages = {}
        for key, _, _, cls in NAV:
            page = cls(self.ctx)
            self.pages[key] = page
            self.stack.addWidget(page)

        self.counts = QLabel()
        self.statusBar().addPermanentWidget(self.counts)
        self.statusBar().setSizeGripEnabled(False)
        self._update_counts()
        self._current = None
        self.navigate("home", {})

    def _build_sidebar(self):
        bar = QFrame()
        bar.setObjectName("Sidebar")
        bar.setFixedWidth(232)
        col = QVBoxLayout(bar)
        col.setContentsMargins(16, 20, 16, 16)
        col.setSpacing(4)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(theme.app_icon().pixmap(QSize(34, 34)))
        brand.addWidget(logo)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label(APP_NAME, "Brand"))
        names.addWidget(label("Recognition studio", "Muted"))
        brand.addLayout(names, 1)
        col.addLayout(brand)
        col.addSpacing(24)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons = {}
        for key, text, glyph, _ in NAV:
            btn = QPushButton(f"  {text}")
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.setIcon(glyph_icon(glyph, theme.MUTED, theme.ACCENT, 18))
            btn.setIconSize(QSize(18, 18))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self.navigate(k, {}))
            self.nav_group.addButton(btn)
            self.nav_buttons[key] = btn
            if key == "settings":
                col.addStretch()
            col.addWidget(btn)

        col.addSpacing(8)
        col.addWidget(label(f"Version {VERSION} · runs fully offline", "Muted"))
        return bar

    def navigate(self, key, options):
        if key == self._current and not options:
            return
        if self._current:
            self.pages[self._current].on_leave()
        self._current = key
        self.nav_buttons[key].setChecked(True)
        self.stack.setCurrentWidget(self.pages[key])
        self.pages[key].on_enter(**options)

    def _update_counts(self):
        db = self.ctx.db
        n = len(db.people)
        self.counts.setText(f"{n} {'person' if n == 1 else 'people'} · {db.total_samples()} samples")

    def showEvent(self, e):
        super().showEvent(e)
        theme.dark_title_bar(self)

    def closeEvent(self, e):
        if self._current:
            self.pages[self._current].on_leave()
        super().closeEvent(e)


def _download_models(app) -> bool:
    """First run only: download the face models with a progress dialog."""
    dlg = QProgressDialog("Downloading face models (about 38 MB)…\nThis only happens once.",
                          None, 0, 0)
    dlg.setWindowTitle(APP_NAME)
    dlg.setWindowIcon(theme.app_icon())
    dlg.setMinimumWidth(380)
    dlg.setWindowModality(Qt.WindowModality.ApplicationModal)
    error = []
    worker = TaskWorker(ensure_models, lambda text: None)
    worker.failed.connect(error.append)
    worker.finished.connect(dlg.close)
    worker.start()
    dlg.exec()
    worker.wait()
    if error or not models_present():
        QMessageBox.critical(None, APP_NAME,
                             "Couldn't download the face models. Check your internet connection "
                             f"and try again.\n\n{error[0] if error else ''}")
        return False
    return True


def run() -> int:
    theme.set_app_id()
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    app.setWindowIcon(theme.app_icon())
    app.setFont(QFont("Segoe UI", 10))
    theme.apply_palette(app)

    if not models_present() and not _download_models(app):
        return 1

    window = MainWindow(FaceEngine(), FaceDatabase())
    window.show()
    return app.exec()

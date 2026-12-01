"""Always-on-top face check popup used by the App Lock watcher."""
import time

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

from .. import config
from . import theme
from .widgets import VideoView, label, make_button
from .workers import VerifyWorker


class StreakDots(QWidget):
    """●●●○○ - how many consecutive matching frames so far."""

    def __init__(self):
        super().__init__()
        self.required, self.streak = config.VERIFY_FRAMES, 0
        self.setFixedHeight(16)

    def set(self, streak, required):
        self.streak, self.required = streak, required
        self.update()

    def sizeHint(self):
        return QSize(self.required * 20, 16)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(self.required):
            p.setBrush(QColor(theme.SUCCESS if i < self.streak else "#2c3443"))
            p.drawEllipse(QRectF(i * 20 + 2, 2, 12, 12))
        p.end()


class VerifyDialog(QDialog):
    """Emits `checked(name | None, reason, seconds)` exactly once, then closes
    and emits `closed`."""

    checked = Signal(object, str, float)
    closed = Signal()

    def __init__(self, engine, db, title, subtitle, icon: QIcon | None = None,
                 allowed_users=None, cancel_text="Cancel"):
        super().__init__(None)
        self.setWindowTitle("Face check")
        self.setWindowIcon(theme.app_icon())
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.WindowTitleHint | Qt.WindowType.WindowCloseButtonHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFixedWidth(540)
        self._done = False
        self._timeout = config.VERIFY_TIMEOUT

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 22)
        root.setSpacing(14)

        head = QHBoxLayout()
        head.setSpacing(14)
        icon_label = QLabel()
        icon_label.setPixmap((icon or theme.app_icon()).pixmap(QSize(44, 44)))
        head.addWidget(icon_label)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(label(title, "H2"))
        titles.addWidget(label(subtitle, "Muted"))
        head.addLayout(titles, 1)
        root.addLayout(head)

        self.view = VideoView("Starting camera…")
        self.view.setMinimumWidth(490)
        self.view.setFixedHeight(310)
        root.addWidget(self.view)

        row = QHBoxLayout()
        self.dots = StreakDots()
        row.addWidget(self.dots)
        self.status = label("Starting camera…", "Muted")
        row.addWidget(self.status, 1)
        root.addLayout(row)

        self.time_bar = QProgressBar()
        self.time_bar.setTextVisible(False)
        self.time_bar.setRange(0, 1000)
        self.time_bar.setValue(1000)
        root.addWidget(self.time_bar)

        buttons = QHBoxLayout()
        self.time_label = label("", "Muted")
        buttons.addWidget(self.time_label, 1)
        self.cancel_btn = make_button(cancel_text, variant="danger")
        self.cancel_btn.clicked.connect(lambda: self._finish(None, "cancelled by user"))
        buttons.addWidget(self.cancel_btn)
        root.addLayout(buttons)

        self.worker = VerifyWorker(engine, db, allowed_users, self._timeout, parent=self)
        self.worker.frame.connect(self.view.set_image)
        self.worker.camera_ready.connect(self._camera_ready)
        self.worker.progress.connect(self._on_progress)
        self.worker.result.connect(self._finish)
        self._tick = QTimer(self, interval=100, timeout=self._update_time)
        self._t0 = None                    # when the camera started (countdown begins)
        self._opened = time.time()

    def start(self):
        self._opened = time.time()
        self.time_label.setText("Waiting for the camera…")
        self.show()
        theme.dark_title_bar(self)
        self.raise_()
        self.activateWindow()
        self.worker.start()

    def _camera_ready(self):
        """The countdown only starts once the camera actually shows a picture."""
        if self._done:
            return
        self._t0 = time.time()
        self.status.setText("Look at the camera.")
        self._update_time()
        self._tick.start()

    def _update_time(self):
        left = max(0.0, self._timeout - (time.time() - self._t0))
        self.time_bar.setValue(int(1000 * left / self._timeout) if self._timeout else 0)
        self.time_label.setText(f"{left:.0f} s left")

    def _on_progress(self, streak, required, text):
        if not self._done:
            self.dots.set(streak, required)
            self.status.setText(text)

    def _finish(self, name, reason):
        if self._done:
            return
        self._done = True
        self._tick.stop()
        # Camera running: wait briefly so it's released. Still opening: don't freeze.
        self.worker.stop(wait=self._t0 is not None)
        seconds = time.time() - (self._t0 or self._opened)
        self.cancel_btn.setEnabled(False)
        if name:
            self.dots.set(self.dots.required, self.dots.required)
            self._show_result(f"✓  Welcome, {name}", theme.SUCCESS)
        else:
            self._show_result(f"✗  Not verified ({reason})", theme.DANGER)
        self.checked.emit(name, reason, seconds)
        QTimer.singleShot(700 if name else 1400, self.close)

    def _show_result(self, text, color):
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {color}; font-weight: 600;")
        self.time_bar.setProperty("state", "done" if color == theme.SUCCESS else "")
        theme.repolish(self.time_bar)

    def closeEvent(self, e):
        if not self._done:                 # closing the window = cancel
            self._finish(None, "cancelled by user")
            e.ignore()                     # stay open briefly to show the result
            return
        super().closeEvent(e)
        if e.isAccepted():
            self.closed.emit()

    def reject(self):
        # Esc key while checking = cancel. QDialog also calls reject() while
        # closing, so once finished let it close normally.
        if not self._done:
            self._finish(None, "cancelled by user")
        else:
            super().reject()

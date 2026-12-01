from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDoubleSpinBox, QGridLayout, QHBoxLayout, QMessageBox, QScrollArea,
                               QSlider, QSpinBox, QVBoxLayout, QWidget)

from ... import config
from ..theme import Glyph
from ..widgets import Card, PageHeader, ToggleSwitch, label, make_button
from .base import Page


class PercentSlider(QWidget):
    def __init__(self, lo, hi):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(lo, hi)
        self.slider.setMinimumWidth(240)
        self.value_label = label("", "H2")
        self.value_label.setFixedWidth(52)
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.slider.valueChanged.connect(lambda v: self.value_label.setText(f"{v}%"))
        row.addWidget(self.slider, 1)
        row.addWidget(self.value_label)

    def value(self) -> float:
        return self.slider.value() / 100

    def set_value(self, v: float):
        self.slider.setValue(round(v * 100))
        self.value_label.setText(f"{self.slider.value()}%")


class SettingsSection(Card):
    def __init__(self, title, subtitle=""):
        super().__init__(margins=22, spacing=14)
        self.body.addWidget(label(title, "H2"))
        if subtitle:
            self.body.addWidget(label(subtitle, "Muted", wrap=True))
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(24)
        self.grid.setVerticalSpacing(16)
        self.grid.setColumnStretch(1, 1)
        self.body.addLayout(self.grid)

    def add_row(self, title, hint, widget):
        r = self.grid.rowCount()
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label(title))
        if hint:
            col.addWidget(label(hint, "Muted", wrap=True))
        self.grid.addLayout(col, r, 0)
        align = Qt.AlignmentFlag.AlignVCenter
        if not isinstance(widget, PercentSlider):
            align |= Qt.AlignmentFlag.AlignRight
        self.grid.addWidget(widget, r, 1, align)


class SettingsPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.root.addWidget(PageHeader("Settings", "Changes apply right away after you save."))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        col = QVBoxLayout(content)
        col.setContentsMargins(0, 0, 8, 0)
        col.setSpacing(16)

        rec = SettingsSection("Recognition")
        self.threshold = PercentSlider(25, 80)
        rec.add_row("Match threshold",
                    "How similar a face must be to count as a match. Higher is stricter: fewer "
                    "wrong matches, but more “Unknown”. Use 50%+ before unlocking anything.",
                    self.threshold)
        self.det_score = PercentSlider(50, 95)
        rec.add_row("Face detection confidence",
                    "Lower finds more faces (including blurry or side-on), but may find false faces.",
                    self.det_score)
        col.addWidget(rec)

        cam = SettingsSection("Camera")
        self.camera = QSpinBox()
        self.camera.setRange(0, 9)
        self.camera.setFixedWidth(100)
        cam.add_row("Camera number", "0 is usually the built-in webcam. Try 1 for an external one.", self.camera)
        self.mirror = ToggleSwitch()
        cam.add_row("Mirror the camera", "Show the picture like a mirror.", self.mirror)
        self.samples = QSpinBox()
        self.samples.setRange(5, 100)
        self.samples.setFixedWidth(100)
        cam.add_row("Live training samples", "How many samples one live capture collects.", self.samples)
        self.interval = QDoubleSpinBox()
        self.interval.setRange(0.1, 2.0)
        self.interval.setSingleStep(0.05)
        self.interval.setSuffix(" s")
        self.interval.setFixedWidth(100)
        cam.add_row("Time between samples", "Longer gives more varied samples.", self.interval)
        col.addWidget(cam)

        ver = SettingsSection("Verification",
                              "Used by App Lock (pythonw app.py --watch) and “python main.py verify”. "
                              "Protected apps are listed in data/watcher.toml.")
        self.frames = QSpinBox()
        self.frames.setRange(1, 60)
        self.frames.setFixedWidth(100)
        ver.add_row("Frames required", "Consecutive matching frames before someone is verified.", self.frames)
        self.timeout = QDoubleSpinBox()
        self.timeout.setRange(5, 120)
        self.timeout.setSuffix(" s")
        self.timeout.setFixedWidth(100)
        ver.add_row("Time to verify", "How long to look for your face. Counts from when the "
                    "camera picture appears, so camera start-up time isn't included.", self.timeout)
        col.addWidget(ver)

        storage = SettingsSection("Storage", "Face data is stored only on this computer.")
        folder_btn = make_button("Open data folder", Glyph.FOLDER)
        folder_btn.clicked.connect(lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(config.DATA_DIR.parent))))
        storage.add_row("Location", str(config.DATA_DIR.parent), folder_btn)
        col.addWidget(storage)
        col.addStretch()

        scroll.setWidget(content)
        self.root.addWidget(scroll, 1)

        buttons = QHBoxLayout()
        reset = make_button("Reset to defaults", Glyph.REFRESH, "ghost")
        reset.clicked.connect(self.reset)
        save = make_button("Save changes", Glyph.SAVE, "primary")
        save.clicked.connect(self.save)
        buttons.addStretch()
        buttons.addWidget(reset)
        buttons.addWidget(save)
        self.root.addLayout(buttons)

    def load(self, values):
        self.threshold.set_value(values["MATCH_THRESHOLD"])
        self.det_score.set_value(values["DETECTION_SCORE"])
        self.camera.setValue(values["CAMERA_INDEX"])
        self.mirror.setChecked(values["MIRROR_CAMERA"])
        self.samples.setValue(values["LIVE_SAMPLES"])
        self.interval.setValue(values["CAPTURE_INTERVAL"])
        self.frames.setValue(values["VERIFY_FRAMES"])
        self.timeout.setValue(values["VERIFY_TIMEOUT"])

    def values(self) -> dict:
        return {
            "MATCH_THRESHOLD": self.threshold.value(),
            "DETECTION_SCORE": self.det_score.value(),
            "CAMERA_INDEX": self.camera.value(),
            "MIRROR_CAMERA": self.mirror.isChecked(),
            "LIVE_SAMPLES": self.samples.value(),
            "CAPTURE_INTERVAL": round(self.interval.value(), 2),
            "VERIFY_FRAMES": self.frames.value(),
            "VERIFY_TIMEOUT": self.timeout.value(),
        }

    def save(self):
        try:
            config.save(self.values())
        except OSError as e:
            QMessageBox.warning(self, "Settings", f"Couldn't save settings:\n{e}")
            return
        self.ctx.status.emit("Settings saved")

    def reset(self):
        self.load(config.DEFAULTS)
        self.ctx.status.emit("Defaults restored. Press Save changes to keep them.")

    def on_enter(self, **_):
        self.load(config.current())

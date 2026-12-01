from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QMessageBox, QVBoxLayout

from ... import config
from ...recognize import annotate
from ...utils import imread, shrink
from ..theme import Glyph
from ..widgets import (Card, DetectionList, Divider, PageHeader, Pill, VideoView,
                       label, make_button, set_button, to_qimage)
from ..workers import CameraWorker
from .base import Page

IMAGE_FILTER = "Images (*.jpg *.jpeg *.png *.bmp *.webp *.tif *.tiff)"


class RecognizePage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.worker: CameraWorker | None = None
        self.pill = Pill("Camera off")
        self.root.addWidget(PageHeader("Live Recognition",
                                       "See who the camera recognizes in real time.", [self.pill]))

        body = QHBoxLayout()
        body.setSpacing(20)

        left = QVBoxLayout()
        left.setSpacing(14)
        self.view = VideoView("Camera is off — press Start camera")
        left.addWidget(self.view, 1)
        controls = QHBoxLayout()
        self.toggle_btn = make_button("Start camera", Glyph.PLAY, "primary")
        self.toggle_btn.clicked.connect(self.toggle_camera)
        self.photo_btn = make_button("Check a photo…", Glyph.PHOTO)
        self.photo_btn.clicked.connect(self.check_photo)
        controls.addWidget(self.toggle_btn)
        controls.addWidget(self.photo_btn)
        controls.addStretch()
        left.addLayout(controls)
        body.addLayout(left, 1)

        side = Card()
        side.setFixedWidth(300)
        side.body.addWidget(label("In view", "H2"))
        self.detections = DetectionList()
        side.body.addWidget(self.detections, 1)
        side.body.addWidget(Divider())
        self.info = label("", "Muted", wrap=True)
        side.body.addWidget(self.info)
        body.addWidget(side)

        self.root.addLayout(body, 1)

    # ------------------------------------------------------------ camera --
    def toggle_camera(self):
        if self.worker:
            self.stop_camera()
        else:
            self.start_camera()

    def start_camera(self):
        if self.worker:
            return
        self.detections.clear()
        self.view.clear("Starting camera…")
        self.pill.set("Starting…", "busy")
        self.worker = CameraWorker(self.ctx.engine, self.ctx.db, "recognize", parent=self)
        self.worker.frame.connect(self._on_frame)
        self.worker.detections.connect(self._on_detections)
        self.worker.failed.connect(self._camera_failed)
        self._live = False
        self.worker.start()
        set_button(self.toggle_btn, "Stop camera", Glyph.STOP, "danger")

    # Frames may still be queued after Stop; ignore anything from an old worker.
    def _on_frame(self, image):
        if self.worker is None or self.sender() is not self.worker:
            return
        self.view.set_image(image)
        if not self._live:
            self._live = True
            self.pill.set("● Live", "live")

    def _on_detections(self, results):
        if self.worker is not None and self.sender() is self.worker:
            self.detections.update_results(results)

    def stop_camera(self, placeholder="Camera is off — press Start camera"):
        if self.worker:
            self.worker.stop()
            self.worker.deleteLater()
            self.worker = None
        self.view.clear(placeholder)
        self.detections.clear()
        self.pill.set("Camera off")
        set_button(self.toggle_btn, "Start camera", Glyph.PLAY, "primary")

    def _camera_failed(self, message):
        self.stop_camera("Camera unavailable")
        self.pill.set("Camera error", "warn")
        QMessageBox.warning(self, "Camera", message)

    # ------------------------------------------------------------- photo --
    def check_photo(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a photo to check", "", IMAGE_FILTER)
        if not path:
            return
        self.stop_camera()
        img = imread(path)
        if img is None:
            QMessageBox.warning(self, "Photo", "This file couldn't be opened as an image.")
            return
        img = shrink(img)
        results = annotate(self.ctx.engine, self.ctx.db, img)
        self.view.set_image(to_qimage(img))
        self.detections.update_results([(n, s) for _, n, s in results])
        self.pill.set("Photo", "busy")
        found = ", ".join(n or "Unknown" for _, n, _ in results) or "no faces"
        self.ctx.status.emit(f"Photo checked: {found}")

    # ------------------------------------------------------------- page ---
    def on_enter(self, autostart=False, **_):
        n = len(self.ctx.db.people)
        self.info.setText(
            f"{n} {'person' if n == 1 else 'people'} enrolled · match threshold "
            f"{config.MATCH_THRESHOLD:.0%}" if n else
            "Nobody is enrolled yet, so every face will show as Unknown. Go to Train first.")
        if autostart:
            self.start_camera()

    def on_leave(self):
        self.stop_camera()

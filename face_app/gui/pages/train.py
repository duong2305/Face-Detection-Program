from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImageReader, QPainter, QPixmap
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QListView, QListWidget,
                               QListWidgetItem, QMessageBox, QProgressBar, QTabWidget,
                               QVBoxLayout, QWidget)

from ... import config
from ...database import validate_name
from ...utils import expand_image_paths
from .. import theme
from ..theme import Glyph, glyph_icon, glyph_pixmap
from ..widgets import (Card, Divider, PageHeader, VideoView, label, make_button,
                       rounded_pixmap, set_button)
from ..workers import CameraWorker, PhotoWorker
from .base import Page
from .people import avatar_for

IMAGE_FILTER = "Images (*.jpg *.jpeg *.png *.bmp *.webp *.tif *.tiff)"
PATH_ROLE = Qt.ItemDataRole.UserRole
STATE_ROLE = Qt.ItemDataRole.UserRole + 1     # None = pending, True/False = processed
THUMB_ROLE = Qt.ItemDataRole.UserRole + 2     # original thumbnail (without badge)
THUMB = 104
IDENTITY_CHECK_AT = 3   # live capture: compare with enrolled people after this many samples


def load_thumbnail(path: str) -> QPixmap:
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid():
        reader.setScaledSize(size.scaled(QSize(THUMB * 2, THUMB * 2),
                                         Qt.AspectRatioMode.KeepAspectRatioByExpanding))
    img = reader.read()
    if img.isNull():
        return glyph_pixmap(Glyph.PHOTO, theme.MUTED, THUMB)
    return rounded_pixmap(img, THUMB, 12)


def with_badge(pm: QPixmap, ok: bool) -> QPixmap:
    out = QPixmap(pm)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    d = 30
    r = QRectF(out.width() / out.devicePixelRatio() - d - 4, out.height() / out.devicePixelRatio() - d - 4, d, d)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(theme.SUCCESS if ok else theme.DANGER))
    p.drawEllipse(r)
    p.drawPixmap(r.adjusted(6, 6, -6, -6).toRect(),
                 glyph_pixmap(Glyph.CHECK if ok else Glyph.CANCEL, "white", 18))
    p.end()
    return out


class PhotoList(QListWidget):
    """Thumbnail grid that accepts dropped files and folders."""
    files_dropped = Signal(list)

    def __init__(self):
        super().__init__()
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setIconSize(QSize(THUMB, THUMB))
        self.setGridSize(QSize(THUMB + 28, THUMB + 44))
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.setWordWrap(True)
        self.setUniformItemSizes(True)
        self.setAcceptDrops(True)
        self.setDragEnabled(False)

    def dragEnterEvent(self, e):
        e.acceptProposedAction() if e.mimeData().hasUrls() else e.ignore()

    def dragMoveEvent(self, e):
        e.acceptProposedAction() if e.mimeData().hasUrls() else e.ignore()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.files_dropped.emit(paths)
            e.acceptProposedAction()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.count():
            return
        p = QPainter(self.viewport())
        vw, vh = self.viewport().width(), self.viewport().height()
        p.drawPixmap(vw // 2 - 24, vh // 2 - 48, glyph_pixmap(Glyph.PHOTO, "#3a4355", 48))
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(0, vh / 2 + 10, vw, 22), Qt.AlignmentFlag.AlignCenter,
                   "Drop photos or a folder here")
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(0, vh / 2 + 34, vw, 22), Qt.AlignmentFlag.AlignCenter,
                   "or use the buttons below · one clear face per photo works best")
        p.end()


class TrainPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.worker: CameraWorker | None = None
        self.photo_worker: PhotoWorker | None = None

        self.root.addWidget(PageHeader("Train a Face",
                                       "Add face samples for a person from the camera or from photos."))

        # --- person picker
        person = Card(margins=18)
        row = QHBoxLayout()
        row.setSpacing(14)
        row.addWidget(label("Person", "H2"))
        self.name_box = QComboBox()
        self.name_box.setEditable(True)
        self.name_box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.name_box.setMinimumWidth(300)
        self.name_box.lineEdit().setPlaceholderText("Type a new name or pick someone")
        row.addWidget(self.name_box)
        row.addWidget(label("Pick an existing person to add more samples, or type a new name.", "Muted", wrap=True), 1)
        person.body.addLayout(row)
        self.root.addWidget(person)

        # --- tabs
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._build_live_tab(), glyph_icon(Glyph.CAMERA, theme.MUTED, size=16), "Live camera")
        self.tabs.addTab(self._build_photo_tab(), glyph_icon(Glyph.PHOTO, theme.MUTED, size=16), "From photos")
        self.root.addWidget(self.tabs, 1)

    # ================================================================ live ==
    def _build_live_tab(self):
        tab = QWidget()
        lay = QHBoxLayout(tab)
        lay.setContentsMargins(0, 16, 0, 0)
        lay.setSpacing(20)
        self.view = VideoView("Press Start capture to open the camera")
        lay.addWidget(self.view, 1)

        side = Card()
        side.setFixedWidth(320)
        side.body.addWidget(label("Live capture", "H2"))
        for i, step in enumerate(["Sit about an arm's length from the camera in good light.",
                                  "Press Start capture and look at the camera.",
                                  "Slowly turn your head a little left, right, up and down."], 1):
            side.body.addWidget(label(f"{i}.  {step}", "Muted", wrap=True))
        side.body.addWidget(Divider())
        self.count_label = label("0 / 0", "BigCount")
        side.body.addWidget(self.count_label)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        side.body.addWidget(self.progress)
        self.live_status = label("Ready.", "Muted", wrap=True)
        side.body.addWidget(self.live_status)
        side.body.addStretch()
        self.capture_btn = make_button("Start capture", Glyph.PLAY, "primary")
        self.capture_btn.clicked.connect(self.toggle_capture)
        side.body.addWidget(self.capture_btn)
        self.test_btn = make_button("Test recognition now", Glyph.VIDEO)
        self.test_btn.clicked.connect(lambda: self.ctx.go("recognize", autostart=True))
        self.test_btn.hide()
        side.body.addWidget(self.test_btn)
        lay.addWidget(side)
        self._reset_live()
        return tab

    def _reset_live(self):
        target = config.LIVE_SAMPLES
        self.count_label.setText(f"0 / {target}")
        self.progress.setRange(0, target)
        self.progress.setValue(0)
        self.progress.setProperty("state", "")
        theme.repolish(self.progress)

    def _name(self) -> str | None:
        try:
            name = self.ctx.db.resolve_name(validate_name(self.name_box.currentText()))
            self.name_box.setEditText(name)
            return name
        except ValueError as e:
            QMessageBox.warning(self, "Name needed", f"Please enter the person's name first.\n\n{e}")
            self.name_box.setFocus()
            return None

    def toggle_capture(self):
        if self.worker:
            self.stop_capture(ask_to_save=True)
        else:
            self.start_capture()

    def start_capture(self):
        name = self._name()
        if not name:
            return
        self._capture_name = name
        self._identity_checked = False
        self._asking = False
        self._done_while_asking = None
        self._reset_live()
        self.test_btn.hide()
        self._set_status("Starting camera…", theme.MUTED)
        self.view.clear("Starting camera…")
        self.worker = CameraWorker(self.ctx.engine, self.ctx.db, "enroll",
                                   target=config.LIVE_SAMPLES, parent=self)
        self.worker.frame.connect(self._on_frame)
        self.worker.progress.connect(self._on_progress)
        self.worker.enroll_done.connect(self._on_enroll_done)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()
        self._lock(True)
        set_button(self.capture_btn, "Stop", Glyph.STOP, "danger")

    def _from_current(self):
        return self.worker is not None and self.sender() is self.worker

    def _on_frame(self, image):
        if self._from_current():
            self.view.set_image(image)

    def _on_progress(self, count, target, message, good):
        if not self._from_current():
            return
        self.count_label.setText(f"{count} / {target}")
        self.progress.setValue(count)
        if not self._asking:
            self._set_status(message, theme.SUCCESS if good else theme.WARNING)
        if not self._identity_checked and count >= IDENTITY_CHECK_AT:
            self._check_identity_live()

    def _check_identity_live(self):
        """Pause capture and ask if the face already belongs to someone enrolled."""
        self._identity_checked = True
        worker = self.worker
        found = self.ctx.db.find_existing(list(worker.session.embeddings), exclude=self._capture_name)
        if not found:
            return
        worker.paused = True
        self._asking = True
        self._set_status(f"Paused: this face looks like {found[0]}.", theme.WARNING)
        choice = self._ask_existing(found[0], found[1], self._capture_name, live=True)
        self._asking = False
        if self.worker is not worker:      # capture was stopped while the dialog was open
            return
        if choice is None:
            self._finish_worker()
            self._reset_live()
            self._set_status("Capture cancelled. Nothing was saved.", theme.MUTED)
            return
        if choice == "existing":
            self._capture_name = found[0]
            self.name_box.setEditText(found[0])
        self._set_status(f"Adding samples to {self._capture_name}. Keep moving your head slowly.",
                         theme.SUCCESS)
        if self._done_while_asking is not None:
            session, self._done_while_asking = self._done_while_asking, None
            self._finish_worker()
            self._save(session)
            return
        worker.paused = False

    def _on_enroll_done(self, session):
        if not self._from_current():
            return
        if self._asking:                    # finish after the user answers
            self._done_while_asking = session
            return
        self._finish_worker()
        self._save(session)

    def _on_failed(self, message):
        if not self._from_current():
            return
        self._finish_worker("Camera unavailable")
        self._set_status(message, theme.DANGER)
        QMessageBox.warning(self, "Camera", message)

    def stop_capture(self, ask_to_save=False):
        if not self.worker:
            return
        session = self.worker.session
        self._finish_worker()
        count = session.count if session else 0
        if ask_to_save and count >= 3 and QMessageBox.question(
                self, "Save samples?",
                f"{count} sample(s) were captured for {self._capture_name}. Save them?") \
                == QMessageBox.StandardButton.Yes:
            self._save(session)
        else:
            self._reset_live()
            self._set_status("Capture stopped. Nothing was saved.", theme.MUTED)

    def _finish_worker(self, placeholder="Press Start capture to open the camera"):
        if self.worker:
            self.worker.stop()
            self.worker.deleteLater()
            self.worker = None
        self.view.clear(placeholder)
        self._lock(False)
        set_button(self.capture_btn, "Start capture", Glyph.PLAY, "primary")

    def _save(self, session):
        name = self._capture_name
        self.ctx.db.add(name, session.embeddings, session.crops)
        self.progress.setProperty("state", "done")
        theme.repolish(self.progress)
        self._set_status(f"✓  Saved {session.count} samples for {name}.", theme.SUCCESS)
        self.test_btn.show()
        self.ctx.people_changed.emit()
        self.ctx.status.emit(f"Saved {session.count} live samples for {name}")

    def _ask_existing(self, existing: str, score: float, typed: str, live=False) -> str | None:
        """Returns 'existing' (add to the matched person), 'new' (keep typed name) or None."""
        db = self.ctx.db
        n = len(db.people.get(existing, ()))
        box = QMessageBox(self)
        box.setWindowTitle("Already enrolled?")
        box.setIconPixmap(avatar_for(db.avatar_path(existing)).scaled(
            84, 84, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        typed_exists = typed in db.people
        headline = (f"This face looks like {existing}, not {typed}" if typed_exists
                    else f"This face looks like {existing}")
        box.setText(f"<span style='font-size:13pt; font-weight:600'>{headline}</span>")
        box.setInformativeText(
            f"It matches {existing}'s saved samples ({score:.0%} match). "
            f"{existing} is already enrolled with {n} sample{'s' if n != 1 else ''}.<br><br>"
            f"If this is the same person, add the new samples to {existing}. "
            f"More samples make recognition more accurate."
            + ("<br><br><span style='color:#8b94a7'>Capture is paused until you choose.</span>"
               if live else ""))
        add = box.addButton(f"Add to {existing}", QMessageBox.ButtonRole.AcceptRole)
        add.setProperty("variant", "primary")
        theme.repolish(add)
        keep = box.addButton(f"Add to {typed} anyway" if typed_exists else f"Save as new “{typed}”",
                             QMessageBox.ButtonRole.ActionRole)
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(add)
        box.setEscapeButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        return "existing" if clicked is add else "new" if clicked is keep else None

    def _set_status(self, text, color):
        self.live_status.setText(text)
        self.live_status.setStyleSheet(f"color: {color};")

    def _lock(self, busy: bool):
        self.name_box.setEnabled(not busy)
        self.tabs.tabBar().setEnabled(not busy)

    # ============================================================== photos ==
    def _build_photo_tab(self):
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(0, 16, 0, 0)
        lay.setSpacing(14)
        self.photos = PhotoList()
        self.photos.files_dropped.connect(self.add_paths)
        self.photos.itemSelectionChanged.connect(self._update_photo_buttons)
        lay.addWidget(self.photos, 1)

        row = QHBoxLayout()
        row.setSpacing(10)
        add = make_button("Add photos…", Glyph.ADD)
        add.clicked.connect(self._pick_files)
        folder = make_button("Add folder…", Glyph.FOLDER)
        folder.clicked.connect(self._pick_folder)
        self.remove_btn = make_button("Remove", Glyph.DELETE, "ghost")
        self.remove_btn.clicked.connect(self._remove_selected)
        self.clear_btn = make_button("Clear all", variant="ghost")
        self.clear_btn.clicked.connect(self._clear)
        for b in (add, folder, self.remove_btn, self.clear_btn):
            row.addWidget(b)
        row.addStretch()
        self.photo_summary = label("", "Muted")
        row.addWidget(self.photo_summary)
        self.train_btn = make_button("Train", Glyph.CHECK, "primary")
        self.train_btn.clicked.connect(self.train_photos)
        row.addWidget(self.train_btn)
        lay.addLayout(row)
        self._update_photo_buttons()
        return tab

    def _pick_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Choose photos", "", IMAGE_FILTER)
        self.add_paths(files)

    def _pick_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose a folder of photos")
        if folder:
            self.add_paths([folder])

    def add_paths(self, paths):
        existing = {self.photos.item(i).data(PATH_ROLE) for i in range(self.photos.count())}
        added = 0
        for f in expand_image_paths(paths):
            path = str(f)
            if path in existing:
                continue
            existing.add(path)
            item = QListWidgetItem(QPixmap(load_thumbnail(path)), _elide(f.name))
            item.setData(PATH_ROLE, path)
            item.setData(STATE_ROLE, None)
            item.setData(THUMB_ROLE, item.icon().pixmap(QSize(THUMB, THUMB)))
            item.setToolTip(path)
            self.photos.addItem(item)
            added += 1
        if paths and not added:
            self.ctx.status.emit("No new image files found there.")
        self.photo_summary.setText("")
        self._update_photo_buttons()

    def _pending(self):
        return [self.photos.item(i) for i in range(self.photos.count())
                if self.photos.item(i).data(STATE_ROLE) is None]

    def _update_photo_buttons(self):
        busy = self.photo_worker is not None
        n = len(self._pending())
        self.train_btn.setText(f"Train with {n} photo{'s' if n != 1 else ''}" if n else "Train")
        self.train_btn.setEnabled(n > 0 and not busy)
        self.remove_btn.setEnabled(bool(self.photos.selectedItems()) and not busy)
        self.clear_btn.setEnabled(self.photos.count() > 0 and not busy)

    def _remove_selected(self):
        for item in self.photos.selectedItems():
            self.photos.takeItem(self.photos.row(item))
        self._update_photo_buttons()

    def _clear(self):
        self.photos.clear()
        self.photo_summary.setText("")
        self._update_photo_buttons()

    def train_photos(self):
        name = self._name()
        if not name:
            return
        items = self._pending()
        self._photo_name, self._photo_items = name, items
        self.photo_worker = PhotoWorker(self.ctx.engine, [i.data(PATH_ROLE) for i in items], parent=self)
        self.photo_worker.result.connect(self._on_photo_result)
        self.photo_worker.finished_all.connect(self._on_photos_done)
        self.photo_worker.start()
        self.name_box.setEnabled(False)
        self.tabs.tabBar().setEnabled(False)
        self.photo_summary.setText(f"Processing 0 / {len(items)}…")
        self._update_photo_buttons()

    def _on_photo_result(self, index, result):
        item = self._photo_items[index]
        item.setData(STATE_ROLE, result.ok)
        item.setIcon(with_badge(item.icon().pixmap(QSize(THUMB, THUMB)), result.ok))
        item.setToolTip(f"{item.data(PATH_ROLE)}\n{result.message}")
        self.photo_summary.setText(f"Processing {index + 1} / {len(self._photo_items)}…")

    def _on_photos_done(self, results):
        good = [r for r in results if r.ok]
        name = self._photo_name
        self.photo_worker.deleteLater()
        self.photo_worker = None
        self.name_box.setEnabled(True)
        self.tabs.tabBar().setEnabled(True)

        found = self.ctx.db.find_existing([r.embedding for r in good], exclude=name)
        if found:
            choice = self._ask_existing(found[0], found[1], name)
            if choice is None:
                for item in self._photo_items:      # back to "not trained yet"
                    item.setData(STATE_ROLE, None)
                    item.setIcon(QIcon(item.data(THUMB_ROLE)))
                    item.setToolTip(item.data(PATH_ROLE))
                self.photo_summary.setText("Cancelled. Nothing was saved.")
                self.photo_summary.setStyleSheet("")
                self._update_photo_buttons()
                return
            if choice == "existing":
                name = found[0]
                self.name_box.setEditText(name)

        self.ctx.db.add(name, [r.embedding for r in good], [r.crop for r in good])
        skipped = len(results) - len(good)
        text = f"✓  Added {len(good)} photo{'s' if len(good) != 1 else ''} for {name}"
        if skipped:
            text += f" · {skipped} skipped (hover the red ones to see why)"
        self.photo_summary.setText(text)
        self.photo_summary.setStyleSheet(f"color: {theme.SUCCESS if good else theme.WARNING};")
        self._update_photo_buttons()
        if good:
            self.ctx.people_changed.emit()
            self.ctx.status.emit(f"Added {len(good)} photo samples for {name}")

    # ================================================================ page ==
    def refresh_names(self):
        text = self.name_box.currentText()
        self.name_box.blockSignals(True)
        self.name_box.clear()
        self.name_box.addItems(sorted(self.ctx.db.people))
        self.name_box.setCurrentIndex(-1)
        self.name_box.setEditText(text)
        self.name_box.blockSignals(False)

    def on_enter(self, name=None, **_):
        self.refresh_names()
        if name:
            self.name_box.setEditText(name)
        if not self.worker:
            self._reset_live()

    def on_leave(self):
        if self.worker:
            self.stop_capture()


def _elide(name: str, n=18) -> str:
    return name if len(name) <= n else name[: n - 1] + "…"

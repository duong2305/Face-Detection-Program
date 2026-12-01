from PySide6.QtCore import QRectF, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QImageReader, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QListView, QListWidget, QListWidgetItem, QMenu, QMessageBox

from .. import theme
from ..theme import Glyph, glyph_icon, glyph_pixmap
from ..widgets import PageHeader, make_button, rounded_pixmap
from .base import Page

AVATAR = 120
NAME_ROLE = Qt.ItemDataRole.UserRole


def avatar_for(path) -> QPixmap:
    if path:
        reader = QImageReader(str(path))
        img = reader.read()
        if not img.isNull():
            return rounded_pixmap(img, AVATAR, 20)
    pm = QPixmap(AVATAR, AVATAR)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(theme.SURFACE_2))
    p.drawRoundedRect(QRectF(0, 0, AVATAR, AVATAR), 20, 20)
    p.drawPixmap(AVATAR // 2 - 24, AVATAR // 2 - 24, glyph_pixmap(Glyph.CONTACT, theme.MUTED, 48))
    p.end()
    return pm


class PeopleGrid(QListWidget):
    def __init__(self):
        super().__init__()
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setIconSize(QSize(AVATAR, AVATAR))
        self.setGridSize(QSize(AVATAR + 48, AVATAR + 64))
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setWordWrap(True)
        self.setSpacing(6)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.count():
            return
        p = QPainter(self.viewport())
        vw, vh = self.viewport().width(), self.viewport().height()
        p.drawPixmap(vw // 2 - 24, vh // 2 - 48, glyph_pixmap(Glyph.PEOPLE, "#3a4355", 48))
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(0, vh / 2 + 10, vw, 22), Qt.AlignmentFlag.AlignCenter, "Nobody is enrolled yet")
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(0, vh / 2 + 34, vw, 22), Qt.AlignmentFlag.AlignCenter,
                   "Use “Train a face” to add the first person")
        p.end()


class PeoplePage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        refresh = make_button("Refresh", Glyph.REFRESH, "ghost")
        refresh.clicked.connect(self.refresh)
        new = make_button("Train a face", Glyph.ADD, "primary")
        new.clicked.connect(lambda: ctx.go("train"))
        self.header = PageHeader("People", "", [refresh, new])
        self.root.addWidget(self.header)

        self.grid = PeopleGrid()
        self.grid.itemSelectionChanged.connect(self._update_buttons)
        self.grid.itemDoubleClicked.connect(lambda _: self.add_samples())
        self.grid.customContextMenuRequested.connect(self._context_menu)
        self.root.addWidget(self.grid, 1)

        row = QHBoxLayout()
        self.add_btn = make_button("Add samples", Glyph.ADD)
        self.add_btn.clicked.connect(self.add_samples)
        self.folder_btn = make_button("Open folder", Glyph.FOLDER)
        self.folder_btn.clicked.connect(self.open_folder)
        self.delete_btn = make_button("Delete", Glyph.DELETE, "danger")
        self.delete_btn.clicked.connect(self.delete)
        for b in (self.add_btn, self.folder_btn):
            row.addWidget(b)
        row.addStretch()
        row.addWidget(self.delete_btn)
        self.root.addLayout(row)
        self._update_buttons()

    def refresh(self):
        db = self.ctx.db
        db.reload()
        selected = self._selected()
        self.grid.clear()
        for name, count in db.summary().items():
            item = QListWidgetItem(avatar_for(db.avatar_path(name)),
                                   f"{name}\n{count} sample{'s' if count != 1 else ''}")
            item.setData(NAME_ROLE, name)
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            self.grid.addItem(item)
            if name == selected:
                item.setSelected(True)
        n = len(db.people)
        self.header.subtitle.setText(
            f"{n} {'person' if n == 1 else 'people'} · {db.total_samples()} face samples"
            if n else "Nobody is enrolled yet.")
        self._update_buttons()

    def _selected(self) -> str | None:
        items = self.grid.selectedItems()
        return items[0].data(NAME_ROLE) if items else None

    def _update_buttons(self):
        has = self._selected() is not None
        for b in (self.add_btn, self.folder_btn, self.delete_btn):
            b.setEnabled(has)

    def _context_menu(self, pos):
        item = self.grid.itemAt(pos)
        if not item:
            return
        item.setSelected(True)
        menu = QMenu(self)
        menu.addAction(glyph_icon(Glyph.ADD, size=16), "Add samples", self.add_samples)
        menu.addAction(glyph_icon(Glyph.FOLDER, size=16), "Open folder", self.open_folder)
        menu.addSeparator()
        menu.addAction(glyph_icon(Glyph.DELETE, "#f87171", size=16), "Delete…", self.delete)
        menu.exec(self.grid.viewport().mapToGlobal(pos))

    def add_samples(self):
        if name := self._selected():
            self.ctx.go("train", name=name)

    def open_folder(self):
        if name := self._selected():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.ctx.db.folder(name))))

    def delete(self):
        name = self._selected()
        if not name:
            return
        box = QMessageBox(QMessageBox.Icon.Warning, "Delete person",
                          f"Delete {name} and all of their face samples?\n\nThis can't be undone.",
                          QMessageBox.StandardButton.Cancel, self)
        delete = box.addButton("Delete", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if box.clickedButton() is delete:
            self.ctx.db.delete(name)
            self.refresh()
            self.ctx.people_changed.emit()
            self.ctx.status.emit(f"Deleted {name}")

    def on_enter(self, **_):
        self.refresh()

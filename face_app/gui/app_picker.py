"""'Add apps to protect' dialog: pick from installed / open apps, or browse."""
import os
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QTabBar, QVBoxLayout)

from ..watcher import is_system_exe
from . import theme
from .app_catalog import AppInfo, icon_for
from .theme import Glyph, glyph_icon
from .widgets import label, make_button

INFO_ROLE = Qt.ItemDataRole.UserRole


class AppPickerDialog(QDialog):
    def __init__(self, parent, protected: set[str], catalog: list[AppInfo] | None):
        super().__init__(parent)
        self.setWindowTitle("Add apps to protect")
        self.setWindowIcon(theme.app_icon())
        self.resize(600, 660)
        self.protected = protected            # casefolded exe names already on the list

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)
        root.addWidget(label("Add apps to protect", "H2"))
        root.addWidget(label("Tick the apps that should only open after a face check.", "Muted"))

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search apps…")
        self.search.addAction(glyph_icon(Glyph.SEARCH, theme.MUTED, size=16),
                              QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self._filter)
        root.addWidget(self.search)

        self.tabs = QTabBar()
        self.tabs.setDrawBase(False)
        self.tabs.addTab("All apps")
        self.tabs.addTab("Open now")
        self.tabs.currentChanged.connect(self._filter)
        root.addWidget(self.tabs)

        self.list = QListWidget()
        self.list.setIconSize(QSize(28, 28))
        self.list.setSpacing(1)
        self.list.itemChanged.connect(self._update_button)
        self.list.itemClicked.connect(self._toggle_on_click)
        root.addWidget(self.list, 1)
        self.empty = label("Finding your apps…", "Muted")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.empty)

        buttons = QHBoxLayout()
        browse = make_button("Browse for .exe…", Glyph.FOLDER, "ghost")
        browse.clicked.connect(self._browse)
        buttons.addWidget(browse)
        buttons.addStretch()
        cancel = make_button("Cancel")
        cancel.clicked.connect(self.reject)
        self.add_btn = make_button("Add", Glyph.ADD, "primary")
        self.add_btn.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(self.add_btn)
        root.addLayout(buttons)

        if catalog is not None:
            self.set_catalog(catalog)
        self._update_button()

    # ------------------------------------------------------------ items --
    def set_catalog(self, catalog: list[AppInfo]):
        self.list.blockSignals(True)
        for app in catalog:
            self._add_item(app)
        self.list.blockSignals(False)
        self._filter()

    def _add_item(self, app: AppInfo, checked=False, top=False) -> QListWidgetItem:
        already = app.key in self.protected
        extra = "  ·  open now" if app.running else ""
        extra += "  ·  already protected" if already else ""
        item = QListWidgetItem(icon_for(app.path), f"{app.name}\n{app.exe}{extra}")
        item.setData(INFO_ROLE, app)
        item.setSizeHint(QSize(0, 52))
        # Not ItemIsUserCheckable: _toggle_on_click does the ticking, so a click on the
        # small box and a click on the row behave the same (no double toggle).
        if already:
            item.setFlags(Qt.ItemFlag.NoItemFlags)                   # shown greyed, ticked
            item.setCheckState(Qt.CheckState.Checked)
        else:
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        if top:
            self.list.insertItem(0, item)
        else:
            self.list.addItem(item)
        return item

    def _items(self):
        return [self.list.item(i) for i in range(self.list.count())]

    def _toggle_on_click(self, item):
        """Clicking anywhere on the row ticks it, not just the small box."""
        if item.flags() & Qt.ItemFlag.ItemIsEnabled:
            item.setCheckState(Qt.CheckState.Unchecked if item.checkState() == Qt.CheckState.Checked
                               else Qt.CheckState.Checked)

    def _filter(self, *_):
        text = self.search.text().strip().casefold()
        only_open = self.tabs.currentIndex() == 1
        visible = 0
        for item in self._items():
            app: AppInfo = item.data(INFO_ROLE)
            show = (not text or text in app.name.casefold() or text in app.exe.casefold()) \
                and (not only_open or app.running)
            item.setHidden(not show)
            visible += show
        if self.list.count() == 0:
            return
        self.empty.setText("No apps match." if not visible else "")
        self.empty.setVisible(not visible)

    def _update_button(self, *_):
        n = len(self.selected())
        self.add_btn.setText(f"Add {n} app{'s' if n != 1 else ''}" if n else "Add")
        self.add_btn.setEnabled(n > 0)

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a program", os.environ.get("ProgramFiles", ""),
                                              "Programs (*.exe)")
        if not path:
            return
        path = os.path.normpath(path)
        exe = os.path.basename(path)
        if is_system_exe(exe):
            QMessageBox.warning(self, "Can't protect this",
                                f"{exe} is part of Windows or runs this app, so locking it "
                                "could break your PC. Choose a different program.")
            return
        for item in self._items():                       # already in the list: just tick it
            if item.data(INFO_ROLE).key == exe.casefold():
                if item.flags() & Qt.ItemFlag.ItemIsEnabled:
                    item.setCheckState(Qt.CheckState.Checked)
                item.setHidden(False)
                self.list.scrollToItem(item)
                return
        self._add_item(AppInfo(Path(exe).stem, exe, path), checked=True, top=True)
        self.list.scrollToTop()
        self.empty.hide()
        self._update_button()

    def selected(self) -> list[AppInfo]:
        return [i.data(INFO_ROLE) for i in self._items()
                if i.checkState() == Qt.CheckState.Checked and i.flags() & Qt.ItemFlag.ItemIsEnabled]

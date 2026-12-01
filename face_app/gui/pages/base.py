from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget


class AppContext(QObject):
    """Shared state + app-wide signals passed to every page."""

    people_changed = Signal()
    navigate = Signal(str, dict)   # page key, options for on_enter()
    status = Signal(str)           # status-bar message

    def __init__(self, engine, db):
        super().__init__()
        self.engine = engine
        self.db = db

    def go(self, page: str, **options):
        self.navigate.emit(page, options)


class Page(QWidget):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(32, 28, 32, 24)
        self.root.setSpacing(20)

    def on_enter(self, **options):
        """Called when the page becomes visible."""

    def on_leave(self):
        """Called when navigating away (stop cameras here)."""

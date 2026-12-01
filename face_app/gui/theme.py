"""Colors, stylesheet, icons and Windows window-chrome helpers."""
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QIcon, QLinearGradient,
                           QPainter, QPainterPath, QPalette, QPen, QPixmap)

BG = "#0f1218"
SURFACE = "#171b23"
SURFACE_2 = "#1e2430"
BORDER = "#262d3a"
TEXT = "#e7e9ee"
MUTED = "#8b94a7"
ACCENT = "#4f8cff"
ACCENT_HOVER = "#6b9fff"
SELECTED = "#1f2a44"
SUCCESS = "#22c55e"
DANGER = "#ef4444"
WARNING = "#f59e0b"

# Segoe Fluent Icons / Segoe MDL2 Assets code points (built into Windows 10/11)
class Glyph:
    HOME = 0xE80F
    VIDEO = 0xE714
    CAMERA = 0xE722
    CONTACT = 0xE77B
    PEOPLE = 0xE716
    SETTINGS = 0xE713
    ADD = 0xE710
    DELETE = 0xE74D
    PHOTO = 0xEB9F
    FOLDER = 0xE8B7
    PLAY = 0xE768
    STOP = 0xE71A
    REFRESH = 0xE72C
    SAVE = 0xE74E
    CHECK = 0xE73E
    CANCEL = 0xE711
    SHIELD = 0xEA18
    INFO = 0xE946
    LOCK = 0xE72E
    UNLOCK = 0xE785
    APPS = 0xE71D
    SEARCH = 0xE721
    POWER = 0xE7E8
    HISTORY = 0xE81C


def _icon_family():
    families = set(QFontDatabase.families())
    for name in ("Segoe Fluent Icons", "Segoe MDL2 Assets"):
        if name in families:
            return name
    return None


def glyph_pixmap(code: int, color=TEXT, size=20, scale=2) -> QPixmap:
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.GlobalColor.transparent)
    family = _icon_family()
    if family:
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(family)
        font.setPixelSize(int(size * scale * 0.8))
        p.setFont(font)
        p.setPen(QColor(color))
        p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, chr(code))
        p.end()
    pm.setDevicePixelRatio(scale)
    return pm


def glyph_icon(code: int, color=TEXT, active_color=None, size=20) -> QIcon:
    icon = QIcon()
    icon.addPixmap(glyph_pixmap(code, color, size), QIcon.Mode.Normal, QIcon.State.Off)
    icon.addPixmap(glyph_pixmap(code, active_color or color, size), QIcon.Mode.Normal, QIcon.State.On)
    icon.addPixmap(glyph_pixmap(code, "#59627a", size), QIcon.Mode.Disabled, QIcon.State.Off)
    return icon


def app_icon() -> QIcon:
    """Rounded accent tile with face-scan brackets, drawn in code."""
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0, 0, size, size)
        grad = QLinearGradient(0, 0, size, size)
        grad.setColorAt(0, QColor("#5b9bff"))
        grad.setColorAt(1, QColor("#3b5bdb"))
        path = QPainterPath()
        path.addRoundedRect(r, size * 0.22, size * 0.22)
        p.fillPath(path, grad)
        pen = QPen(QColor("white"), max(1.5, size * 0.07))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        m, c = size * 0.22, size * 0.16
        for x, y, dx, dy in [(m, m, 1, 1), (size - m, m, -1, 1),
                             (m, size - m, 1, -1), (size - m, size - m, -1, -1)]:
            p.drawLine(int(x), int(y), int(x + dx * c), int(y))
            p.drawLine(int(x), int(y), int(x), int(y + dy * c))
        # simple face: head + shoulders
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(size * 0.40, size * 0.33, size * 0.20, size * 0.20))
        p.drawPie(QRectF(size * 0.32, size * 0.56, size * 0.36, size * 0.30), 0, 180 * 16)
        p.end()
        icon.addPixmap(pm)
    return icon


def apply_palette(app):
    pal = QPalette()
    roles = {
        QPalette.ColorRole.Window: BG, QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: SURFACE_2, QPalette.ColorRole.AlternateBase: SURFACE,
        QPalette.ColorRole.Text: TEXT, QPalette.ColorRole.Button: SURFACE_2,
        QPalette.ColorRole.ButtonText: TEXT, QPalette.ColorRole.Highlight: ACCENT,
        QPalette.ColorRole.HighlightedText: "#ffffff", QPalette.ColorRole.ToolTipBase: SURFACE_2,
        QPalette.ColorRole.ToolTipText: TEXT, QPalette.ColorRole.PlaceholderText: MUTED,
        QPalette.ColorRole.Link: ACCENT,
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor("#59627a"))
    app.setPalette(pal)
    app.setStyleSheet(STYLESHEET + _arrow_styles())


def _arrow_styles() -> str:
    """Stylesheets can only draw arrows from image files, so render chevrons
    from the icon font into a temp folder and point the stylesheet at them."""
    folder = Path(tempfile.gettempdir()) / "face_app_ui"
    folder.mkdir(exist_ok=True)
    files = {}
    for name, code, color in (("up", 0xE70E, MUTED), ("down", 0xE70D, MUTED), ("check", 0xE73E, "white")):
        for scale, suffix in ((1, ""), (2, "@2x")):
            pm = glyph_pixmap(code, color, 10, scale)
            pm.setDevicePixelRatio(1)
            pm.save(str(folder / f"{name}{suffix}.png"))
        files[name] = (folder / f"{name}.png").as_posix()
    return f"""
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator, QListWidget::indicator {{
    width: 16px; height: 16px; border-radius: 4px; border: 1px solid #3a4355; background: {SURFACE_2}; }}
QCheckBox::indicator:hover, QListWidget::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked, QListWidget::indicator:checked {{
    background: {ACCENT}; border-color: {ACCENT}; image: url({files['check']}); }}
QCheckBox::indicator:disabled, QListWidget::indicator:disabled {{ background: #232a36; border-color: #2c3443; }}
QCheckBox::indicator:checked:disabled, QListWidget::indicator:checked:disabled {{ background: #2a3550; }}
QSpinBox, QDoubleSpinBox {{ padding-right: 26px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border; subcontrol-position: top right;
    width: 24px; border: none; background: transparent; margin: 3px 3px 0 0; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border; subcontrol-position: bottom right;
    width: 24px; border: none; background: transparent; margin: 0 3px 3px 0; }}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{ background: #2c3443; border-radius: 4px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({files['up']}); width: 10px; height: 10px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({files['down']}); width: 10px; height: 10px; }}
QComboBox {{ padding-right: 30px; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right;
    width: 30px; border: none; background: transparent; }}
QComboBox::down-arrow {{ image: url({files['down']}); width: 11px; height: 11px; }}
"""


def dark_title_bar(widget):
    """Dark Windows title bar matching the app background (Win 10 1809+/11)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        hwnd = int(widget.winId())
        dwm = ctypes.windll.dwmapi
        on = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (new, old)
            if dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(on), ctypes.sizeof(on)) == 0:
                break
        c = QColor(SURFACE)
        colorref = ctypes.c_int(c.red() | (c.green() << 8) | (c.blue() << 16))
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(colorref), ctypes.sizeof(colorref))  # caption color (Win 11)
    except Exception:
        pass


def set_app_id(app_id="FaceDetection.Studio"):
    """Lets Windows show our icon (not Python's) on the taskbar."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        except Exception:
            pass


def repolish(widget):
    widget.style().unpolish(widget)
    widget.style().polish(widget)


STYLESHEET = f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif; font-size: 10pt; }}
QMainWindow {{ background: {BG}; }}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px; }}

#Sidebar {{ background: {SURFACE}; border-right: 1px solid {BORDER}; }}
QLabel#Brand {{ font-size: 12.5pt; font-weight: 600; }}
QPushButton#NavButton {{
    background: transparent; border: none; border-radius: 8px;
    padding: 10px 14px; text-align: left; color: {MUTED}; font-size: 10.5pt;
}}
QPushButton#NavButton:hover {{ background: {SURFACE_2}; color: {TEXT}; }}
QPushButton#NavButton:checked {{ background: {SELECTED}; color: {TEXT}; font-weight: 600; }}

QLabel#H1 {{ font-size: 19pt; font-weight: 600; }}
QLabel#H2 {{ font-size: 12pt; font-weight: 600; }}
QLabel#Muted {{ color: {MUTED}; }}
QLabel:disabled {{ color: #59627a; }}
QLabel#Muted:disabled {{ color: #454d5f; }}
QLabel#StatValue {{ font-size: 22pt; font-weight: 600; }}
QLabel#BigCount {{ font-size: 26pt; font-weight: 600; }}

QFrame#Card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 14px; }}
QFrame#Divider {{ background: {BORDER}; max-height: 1px; border: none; }}

QLabel#Pill {{ border-radius: 11px; padding: 3px 12px; font-size: 9pt; font-weight: 600;
              background: #232a36; color: {MUTED}; }}
QLabel#Pill[state="live"] {{ background: #12301f; color: #4ade80; }}
QLabel#Pill[state="busy"] {{ background: #1c2a4a; color: #8fb4ff; }}
QLabel#Pill[state="warn"] {{ background: #3a2a10; color: #fbbf24; }}

QPushButton {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 8px 16px; color: {TEXT};
}}
QPushButton:hover {{ background: #252c3a; border-color: #343d4f; }}
QPushButton:pressed {{ background: #1a2029; }}
QPushButton:disabled {{ color: #59627a; background: #161a22; border-color: #1f2530; }}
QPushButton[variant="primary"] {{ background: {ACCENT}; border-color: {ACCENT}; color: white; font-weight: 600; }}
QPushButton[variant="primary"]:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton[variant="primary"]:disabled {{ background: #26314a; border-color: #26314a; color: #7d8bb0; }}
QPushButton[variant="danger"] {{ background: transparent; border-color: #5b2a2a; color: #f87171; }}
QPushButton[variant="danger"]:hover {{ background: #3a1d1d; }}
QPushButton[variant="danger"]:disabled {{ border-color: #1f2530; color: #59627a; }}
QPushButton[variant="ghost"] {{ background: transparent; border-color: transparent; color: {MUTED}; }}
QPushButton[variant="ghost"]:hover {{ background: {SURFACE_2}; color: {TEXT}; }}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 7px 10px; selection-background-color: {ACCENT}; color: {TEXT};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; outline: 0; padding: 4px;
    selection-background-color: {SELECTED};
}}

QSlider::groove:horizontal {{ height: 6px; background: {SURFACE_2}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: white; width: 16px; height: 16px; margin: -5px 0; border-radius: 8px; }}

QProgressBar {{ background: {SURFACE_2}; border: none; border-radius: 5px; max-height: 10px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 5px; }}
QProgressBar[state="done"]::chunk {{ background: {SUCCESS}; }}

QTabWidget::pane {{ border: none; top: 0; }}
QTabBar {{ qproperty-drawBase: 0; }}
QTabBar::tab {{
    background: transparent; color: {MUTED}; padding: 8px 18px; margin-right: 6px;
    border: none; border-bottom: 2px solid transparent; font-size: 10.5pt;
}}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; font-weight: 600; }}
QTabBar::tab:hover {{ color: {TEXT}; }}

QListWidget {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; padding: 8px; outline: 0; }}
QListWidget::item {{ border-radius: 10px; padding: 6px; color: {TEXT}; }}
QListWidget::item:hover {{ background: {SURFACE_2}; }}
QListWidget::item:selected {{ background: {SELECTED}; color: {TEXT}; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #2c3443; border-radius: 3px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #2c3443; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

QMenu {{ background: {SURFACE_2}; border: 1px solid {BORDER}; padding: 6px; }}
QMenu::item {{ padding: 7px 22px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {SELECTED}; }}

QStatusBar {{ background: {SURFACE}; border-top: 1px solid {BORDER}; color: {MUTED}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {MUTED}; padding: 0 8px; }}

QMessageBox, QDialog, QProgressDialog {{ background: {SURFACE}; }}

QPlainTextEdit#Log {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 10px; padding: 8px;
    font-family: "Cascadia Mono", Consolas, monospace; font-size: 9pt; color: {MUTED};
}}
QFrame#AppRow {{ background: transparent; border-radius: 10px; }}
QFrame#AppRow:hover {{ background: {SURFACE_2}; }}
QFrame#Banner {{ background: #1c2a4a; border: 1px solid #2c4a8a; border-radius: 14px; }}
QFrame#ErrorBanner {{ background: #3a1d1d; border: 1px solid #5b2a2a; border-radius: 14px; }}
"""

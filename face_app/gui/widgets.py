"""Reusable UI building blocks."""
import cv2
from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from . import theme
from .theme import Glyph, glyph_icon, glyph_pixmap


def to_qimage(bgr) -> QImage:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    h, w, _ = rgb.shape
    return QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


def rounded_pixmap(source: QPixmap | QImage, size: int, radius: float | None = None) -> QPixmap:
    if isinstance(source, QImage):
        source = QPixmap.fromImage(source)
    src = source.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation)
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), radius or size * 0.18, radius or size * 0.18)
    p.setClipPath(path)
    p.drawPixmap((size - src.width()) // 2, (size - src.height()) // 2, src)
    p.end()
    return out


def make_button(text="", glyph=None, variant=None, tooltip=None) -> QPushButton:
    btn = QPushButton(text)
    if variant:
        btn.setProperty("variant", variant)
    if glyph:
        color = "white" if variant == "primary" else ("#f87171" if variant == "danger" else theme.TEXT)
        btn.setIcon(glyph_icon(glyph, color, size=16))
        btn.setIconSize(QSize(16, 16))
    if tooltip:
        btn.setToolTip(tooltip)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


def set_button(btn: QPushButton, text, glyph, variant):
    """Change a button's text/icon/variant in place (e.g. Start <-> Stop)."""
    btn.setText(text)
    btn.setProperty("variant", variant)
    color = "white" if variant == "primary" else ("#f87171" if variant == "danger" else theme.TEXT)
    btn.setIcon(glyph_icon(glyph, color, size=16))
    theme.repolish(btn)


def label(text="", name=None, wrap=False) -> QLabel:
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    lbl.setWordWrap(wrap)
    return lbl


class Card(QFrame):
    def __init__(self, parent=None, margins=20, spacing=12):
        super().__init__(parent)
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(margins, margins, margins, margins)
        self.body.setSpacing(spacing)


class Divider(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("Divider")
        self.setFixedHeight(1)


class Pill(QLabel):
    def __init__(self, text="", state=None):
        super().__init__(text)
        self.setObjectName("Pill")
        self.set(text, state)

    def set(self, text, state=None):
        self.setText(text)
        self.setProperty("state", state or "")
        theme.repolish(self)


class PageHeader(QWidget):
    def __init__(self, title, subtitle="", right: list[QWidget] = ()):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label(title, "H1"))
        self.subtitle = label(subtitle, "Muted")
        col.addWidget(self.subtitle)
        row.addLayout(col, 1)
        for w in right:
            row.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)


class StatCard(Card):
    def __init__(self, glyph, caption, color=theme.ACCENT):
        super().__init__(margins=18, spacing=6)
        top = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(glyph_pixmap(glyph, color, 22))
        top.addWidget(icon)
        top.addStretch()
        self.body.addLayout(top)
        self.value = label("–", "StatValue")
        self.body.addWidget(self.value)
        self.body.addWidget(label(caption, "Muted"))

    def set_value(self, text):
        self.value.setText(str(text))


class VideoView(QWidget):
    """Shows camera frames / photos scaled to fit, with a placeholder when empty."""

    def __init__(self, placeholder="Camera is off", glyph=Glyph.VIDEO):
        super().__init__()
        self._image: QImage | None = None
        self._placeholder = placeholder
        self._glyph = glyph
        self.setMinimumSize(360, 270)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self):
        return QSize(720, 480)

    def set_image(self, image: QImage):
        self._image = image
        self.update()

    def clear(self, placeholder=None):
        self._image = None
        if placeholder:
            self._placeholder = placeholder
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 14, 14)
        p.fillPath(path, QColor("#0b0d12"))
        p.setClipPath(path)
        if self._image is not None and not self._image.isNull():
            img = self._image.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
            p.drawImage((self.width() - img.width()) // 2, (self.height() - img.height()) // 2, img)
        else:
            pm = glyph_pixmap(self._glyph, "#3a4355", 48)
            cx, cy = self.width() / 2, self.height() / 2
            p.drawPixmap(int(cx - 24), int(cy - 44), pm)
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(0, cy + 14, self.width(), 24), Qt.AlignmentFlag.AlignCenter, self._placeholder)
        p.setClipping(False)
        p.setPen(QColor(theme.BORDER))
        p.drawPath(path)
        p.end()


class ToggleSwitch(QCheckBox):
    """iOS/Windows-style on/off switch."""

    def __init__(self, text=""):
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pos = 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def _animate(self, on):
        self._anim.stop()
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def get_knob(self):
        return self._pos

    def set_knob(self, v):
        self._pos = v
        self.update()

    knob = Property(float, get_knob, set_knob)

    def setChecked(self, on):
        super().setChecked(on)
        self._anim.stop()
        self.set_knob(1.0 if on else 0.0)

    def sizeHint(self):
        return QSize(46 + (self.fontMetrics().horizontalAdvance(self.text()) + 10 if self.text() else 0), 26)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.35)
        track = QRectF(1, 3, 42, 22)
        off, on = QColor("#2c3443"), QColor(theme.ACCENT)
        color = QColor(
            int(off.red() + (on.red() - off.red()) * self._pos),
            int(off.green() + (on.green() - off.green()) * self._pos),
            int(off.blue() + (on.blue() - off.blue()) * self._pos))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(track, 11, 11)
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(4 + self._pos * 20, 6, 16, 16))
        if self.text():
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(54, 0, self.width() - 54, self.height()),
                       Qt.AlignmentFlag.AlignVCenter, self.text())
        p.end()


class DetectionRow(QFrame):
    def __init__(self):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 6)
        self.dot = QLabel()
        self.dot.setFixedSize(10, 10)
        lay.addWidget(self.dot)
        col = QVBoxLayout()
        col.setSpacing(4)
        top = QHBoxLayout()
        self.name = label("", "H2")
        self.score = label("", "Muted")
        top.addWidget(self.name, 1)
        top.addWidget(self.score)
        col.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 100)
        self.bar.setFixedHeight(6)
        col.addWidget(self.bar)
        lay.addLayout(col, 1)

    def set(self, name, score):
        color = theme.SUCCESS if name else theme.DANGER
        self.dot.setStyleSheet(f"background:{color}; border-radius:5px;")
        self.name.setText(name or "Unknown")
        self.score.setText(f"{max(score, 0):.0%} match")
        self.bar.setValue(int(max(0, min(1, score)) * 100))
        self.bar.setStyleSheet(f"QProgressBar::chunk {{ background: {color}; border-radius: 3px; }}")


class DetectionList(QWidget):
    """List of faces currently in view; rows are reused to avoid flicker."""

    def __init__(self, empty_text="No faces in view"):
        super().__init__()
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(4)
        self._empty = label(empty_text, "Muted")
        self._lay.addWidget(self._empty)
        self._rows: list[DetectionRow] = []
        self._lay.addStretch()
        self._last = None

    def update_results(self, results):
        """results: list of (name or None, score)."""
        key = [(n, round(s, 2)) for n, s in results]
        if key == self._last:
            return
        self._last = key
        while len(self._rows) < len(results):
            row = DetectionRow()
            self._rows.append(row)
            self._lay.insertWidget(len(self._rows), row)
        for row, (name, score) in zip(self._rows, results):
            row.set(name, score)
            row.show()
        for row in self._rows[len(results):]:
            row.hide()
        self._empty.setVisible(not results)

    def clear(self):
        self.update_results([])


class FlowRow(QHBoxLayout):
    def __init__(self, *widgets, stretch_at=None, spacing=10):
        super().__init__()
        self.setSpacing(spacing)
        for i, w in enumerate(widgets):
            if i == stretch_at:
                self.addStretch()
            self.addWidget(w)
        if stretch_at is not None and stretch_at >= len(widgets):
            self.addStretch()

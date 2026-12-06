"""Overview tiles: one fact, one number and the maintenance action that acts on it."""
from PySide6.QtCore import Qt, QRectF, QSize
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from installer.ui.controls import tint
from installer.ui.theme import Card, button, colors, column, label, row, set_role, theme


class IconChip(QWidget):
    """A pale-blue rounded square holding an accent glyph; repaints with the theme."""
    def __init__(self, name, size=30):
        super().__init__()
        self.name = name
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        current = theme()
        if current is None:
            return
        c = colors()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(c["tint"]))
        painter.drawRoundedRect(QRectF(self.rect()), 7, 7)
        glyph = round(self.width() * .56)
        pixmap = current.icon(self.name).pixmap(QSize(glyph, glyph), self.devicePixelRatioF())
        offset = (self.width() - glyph) / 2
        painter.drawPixmap(QRectF(offset, offset, glyph, glyph).topLeft(), tint(pixmap, QColor(c["accent_text"])))


class MetricTile(Card):
    def __init__(self, title, icon, action_text, action_icon, callback):
        super().__init__()
        self.setMinimumWidth(150)
        body = column(self, 16, 0)
        body.setContentsMargins(16, 14, 12, 8)
        self.title = label(title, "caption", role="secondary", selectable=False)
        body.addWidget(row(IconChip(icon), self.title, None, spacing=10))
        body.addSpacing(8)
        self.value = label("–", "metric", selectable=False)
        self.unit = label("", "caption", role="secondary", selectable=False)
        figures = row(self.value, self.unit, None, spacing=6)
        figures.layout().setAlignment(self.unit, Qt.AlignmentFlag.AlignBottom)
        self.unit.setContentsMargins(0, 0, 0, 4)
        body.addWidget(figures)
        body.addStretch()
        body.addSpacing(6)
        self.action = button(action_text, callback, icon=action_icon, compact=True, subtle=True)
        self.action.setProperty("accent", True)
        self.action.setProperty("flush", True)
        self.action.setContentAlignment(Qt.AlignmentFlag.AlignLeft)
        body.addWidget(row(self.action, None))

    def set_value(self, value, unit="", role=None):
        self.value.setText(value)
        self.unit.setText(unit)
        self.unit.setVisible(bool(unit))
        set_role(self.value, role)

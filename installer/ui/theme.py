"""Flat Fluent design tokens and helpers; appearance never rebuilds services.

One sky-blue accent, solid surfaces and hairline borders. No gradients: every
fill is a single colour so light, dark and high-DPI renders stay crisp.
"""
from __future__ import annotations

import ctypes
import os

from PySide6.QtCore import Qt, QSize, QRectF, QPointF
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QVBoxLayout, QHBoxLayout, QWidget

FONT = "Microsoft YaHei UI"
MONO = "Cascadia Mono"

# Light blue is the base: a pale blue canvas, white cards and a sky-blue accent.
# accent_fill is one step deeper than accent so white button text meets WCAG AA.
PALETTES = {
    "light": dict(
        bg="#F4F8FC", surface="#FFFFFF", subtle="#F8FAFD", hover="#EEF4FB", pressed="#E3ECF6",
        tint="#E8F2FC", tint_strong="#D6E8FA", border="#DCE6F0", divider="#E8EEF5", control="#7D8DA1",
        text="#1F2D3D", secondary="#5F7085", tertiary="#8A98A9",
        accent="#1E88E5", accent_text="#1565C0", accent_fill="#1976D2", accent_fill_hover="#1565C0",
        accent_fill_pressed="#0F5AAE", on_accent="#FFFFFF",
        success="#157A45", success_bg="#E4F4EA", warning="#8F5B00", warning_bg="#FDF1DC",
        error="#C4314B", error_bg="#FCE8EB", dot="#D13438", shadow="#1F3A5C", log="#F9FBFE",
    ),
    "dark": dict(
        bg="#14191F", surface="#1D232A", subtle="#20272F", hover="#262E37", pressed="#2D3640",
        tint="#183251", tint_strong="#1F3F66", border="#2D3640", divider="#262E37", control="#6B7B8E",
        text="#E7EDF4", secondary="#A3B0BF", tertiary="#6F7D8D",
        accent="#4BA3F0", accent_text="#7FBEF7", accent_fill="#4BA3F0", accent_fill_hover="#64B1F4",
        accent_fill_pressed="#3A92DE", on_accent="#0A1B2C",
        success="#6BD49B", success_bg="#163426", warning="#EDBE6A", warning_bg="#392D15",
        error="#F2899A", error_bg="#3E1D25", dot="#E5484D", shadow="#000000", log="#161C22",
    ),
}
THEMES = ("light", "dark")

# Fluent type ramp in points (Windows 96 DPI: 1pt = 1.333px).
TYPE = {
    "title": (15, QFont.Weight.DemiBold),     # 20px dialog titles and brand
    "section": (11, QFont.Weight.DemiBold),   # 15px card headings
    "metric": (17, QFont.Weight.DemiBold),    # 23px dashboard numbers
    "body": (10, QFont.Weight.Normal),        # 13px body
    "strong": (10, QFont.Weight.DemiBold),
    "caption": (9, QFont.Weight.Normal),      # 12px meta text
}
RADIUS = 8          # cards and dialogs
CONTROL_RADIUS = 6  # buttons, inputs and list rows
PILL_TONES = ("accent", "success", "warning", "error", "neutral")


class Theme:
    def __init__(self, settings, base):
        self.settings, self.base = settings, base
        self.mode, self.colors = "light", PALETTES["light"]
        self._icons = {}

    def apply(self):
        mode = self.settings.value["theme"]
        if mode == "system":
            mode = "dark" if QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"
        self.mode = mode if mode in PALETTES else "light"
        self.colors = PALETTES[self.mode]
        c, app = self.colors, QApplication.instance()
        app.setProperty("managerTheme", self)
        palette = app.palette()
        for role, color in ((QPalette.ColorRole.Window, c["bg"]), (QPalette.ColorRole.Base, c["surface"]), (QPalette.ColorRole.AlternateBase, c["subtle"]),
                            (QPalette.ColorRole.Text, c["text"]), (QPalette.ColorRole.WindowText, c["text"]), (QPalette.ColorRole.ButtonText, c["text"]),
                            (QPalette.ColorRole.Button, c["surface"]), (QPalette.ColorRole.Highlight, c["accent"]), (QPalette.ColorRole.HighlightedText, c["on_accent"]),
                            (QPalette.ColorRole.PlaceholderText, c["tertiary"]), (QPalette.ColorRole.ToolTipBase, c["surface"]), (QPalette.ColorRole.ToolTipText, c["text"])):
            palette.setColor(role, QColor(color))
        app.setPalette(palette)
        app.setFont(QFont(FONT, 10))
        pills = "\n".join(
            f"QLabel[pill='{tone}'] {{ background: {c[background]}; color: {c[foreground]}; border-radius: 10px; padding: 0px 9px; }}"
            for tone, background, foreground in (("accent", "tint", "accent_text"), ("success", "success_bg", "success"), ("warning", "warning_bg", "warning"),
                                                 ("error", "error_bg", "error"), ("neutral", "hover", "secondary")))
        app.setStyleSheet(f"""
QWidget {{ color: {c['text']}; font-family: '{FONT}'; }}
QMainWindow, QDialog {{ background: {c['bg']}; }}
QLabel {{ background: transparent; border: none; }}
QLabel[role='secondary'] {{ color: {c['secondary']}; }}
QLabel[role='tertiary'] {{ color: {c['tertiary']}; }}
QLabel[role='accent'] {{ color: {c['accent_text']}; }}
QLabel[role='success'] {{ color: {c['success']}; }}
QLabel[role='warning'] {{ color: {c['warning']}; }}
QLabel[role='error'] {{ color: {c['error']}; }}
{pills}
QLabel[stepValue='true'] {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: {CONTROL_RADIUS}px; padding: 0px 10px; }}
QFrame[divider='true'] {{ background: {c['divider']}; border: none; }}
QFrame[notice='warning'] {{ background: {c['warning_bg']}; border: 1px solid {c['warning_bg']}; border-radius: {CONTROL_RADIUS}px; }}
QFrame[notice='error'] {{ background: {c['error_bg']}; border: 1px solid {c['error_bg']}; border-radius: {CONTROL_RADIUS}px; }}
QFrame[notice='accent'] {{ background: {c['tint']}; border: 1px solid {c['tint']}; border-radius: {CONTROL_RADIUS}px; }}
QFrame#dialog-footer {{ background: {c['subtle']}; border: none; border-top: 1px solid {c['divider']}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px 2px 2px 0px; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 3px; min-height: 32px; margin: 0px 2px; }}
QScrollBar::handle:vertical:hover {{ background: {c['control']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0px 2px 2px 2px; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 3px; min-width: 32px; margin: 2px 0px; }}
QScrollBar::handle:horizontal:hover {{ background: {c['control']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0px; height: 0px; }}
QAbstractScrollArea::corner {{ background: transparent; border: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QLineEdit {{ background: {c['surface']}; border: 1px solid {c['border']}; border-bottom: 1px solid {c['control']}; border-radius: {CONTROL_RADIUS}px; padding: 0px 10px; min-height: 32px; selection-background-color: {c['accent']}; selection-color: {c['on_accent']}; }}
QLineEdit:hover {{ background: {c['subtle']}; }}
QLineEdit:focus {{ background: {c['surface']}; border: 1px solid {c['border']}; border-bottom: 2px solid {c['accent']}; }}
QLineEdit:disabled, QLineEdit:read-only {{ background: {c['subtle']}; color: {c['secondary']}; border-bottom: 1px solid {c['border']}; }}
QComboBox {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: {CONTROL_RADIUS}px; padding: 0px 34px 0px 11px; min-height: 32px; }}
QComboBox:hover {{ background: {c['subtle']}; }}
QComboBox:focus {{ border: 1px solid {c['accent']}; }}
QComboBox:disabled {{ color: {c['tertiary']}; background: {c['subtle']}; }}
QComboBox::drop-down {{ border: none; width: 0px; }}
QComboBox::down-arrow {{ image: none; width: 0px; height: 0px; }}
QComboBox QAbstractItemView {{ background: {c['surface']}; selection-background-color: {c['tint']}; selection-color: {c['text']}; border: 1px solid {c['border']}; }}
QPlainTextEdit, QTextBrowser {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: {CONTROL_RADIUS}px; padding: 8px; selection-background-color: {c['accent']}; selection-color: {c['on_accent']}; }}
QPlainTextEdit[details='true'] {{ background: {c['subtle']}; font-family: '{MONO}'; }}
QProgressBar {{ background: {c['divider']}; border: none; border-radius: 2px; min-height: 4px; max-height: 4px; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 2px; }}
QTabWidget::pane {{ border: none; background: transparent; top: -1px; }}
QTabBar {{ qproperty-drawBase: 0; }}
QTabBar::tab {{ padding: 8px 2px 9px 2px; margin-right: 22px; background: transparent; color: {c['secondary']}; border: none; border-bottom: 3px solid transparent; }}
QTabBar::tab:hover {{ color: {c['text']}; }}
QTabBar::tab:selected {{ color: {c['text']}; font-weight: 600; border-bottom: 3px solid {c['accent']}; }}
QToolTip {{ color: {c['text']}; background: {c['surface']}; border: 1px solid {c['border']}; padding: 6px 8px; }}
QMenu {{ background: {c['surface']}; border: 1px solid {c['border']}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 4px; }}
QMenu::item:selected {{ background: {c['hover']}; color: {c['text']}; }}
""")
        for widget in app.topLevelWidgets():
            widget.update()
            backdrop(widget, self.mode == "dark")

    def icon(self, name):
        variant = "dark" if self.mode == "dark" else "light"
        key = (name, variant)
        if key not in self._icons:
            path = self.base / "installer/resources/icons" / f"{name}-{variant}.png"
            self._icons[key] = QIcon(str(path)) if path.is_file() else QIcon(drawn_icon(name))
        return self._icons[key]

    @property
    def appearance(self):
        return self.settings.value["appearance"]


def theme():
    app = QApplication.instance()
    return app.property("managerTheme") if app else None


def colors():
    current = theme()
    return current.colors if current else PALETTES["light"]


def alpha(value, opacity):
    color = QColor(value)
    color.setAlpha(max(0, min(255, round(opacity))))
    return color


def drawn_icon(name):
    """Glyphs missing from the vendored Fluent subset, drawn as 24-unit strokes on a 72px mask."""
    pixmap = QPixmap(72, 72)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(3, 3)
    pen = QPen(QColor("#212121"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    if name == "appearance":
        path = QPainterPath()
        path.moveTo(12, 3.5)
        path.cubicTo(7.3, 3.5, 3.5, 7.3, 3.5, 12)
        path.cubicTo(3.5, 16.7, 7.3, 20.5, 12, 20.5)
        path.cubicTo(13.3, 20.5, 13.9, 19.6, 13.4, 18.5)
        path.cubicTo(12.8, 17.2, 13.6, 15.8, 15.1, 15.8)
        path.lineTo(16.8, 15.8)
        path.cubicTo(18.9, 15.8, 20.5, 14.2, 20.5, 12.1)
        path.cubicTo(20.5, 7.4, 16.7, 3.5, 12, 3.5)
        painter.drawPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#212121"))
        for x, y in ((8, 10.5), (11, 7.5), (15.2, 8.2), (8.6, 14.6)):
            painter.drawEllipse(QPointF(x, y), 1.25, 1.25)
    elif name == "apps":
        for x, y in ((4, 4), (13.5, 4), (4, 13.5), (13.5, 13.5)):
            painter.drawRoundedRect(QRectF(x, y, 6.5, 6.5), 1.6, 1.6)
    elif name == "skill":
        painter.drawRoundedRect(QRectF(5, 3.5, 14, 17), 2.2, 2.2)
        for y in (8.5, 12, 15.5):
            painter.drawLine(QPointF(8.5, y), QPointF(15.5 if y < 15 else 12.5, y))
    elif name == "plug":
        painter.drawLine(QPointF(9, 3.5), QPointF(9, 7.5))
        painter.drawLine(QPointF(15, 3.5), QPointF(15, 7.5))
        path = QPainterPath()
        path.moveTo(6, 7.5)
        path.lineTo(18, 7.5)
        path.lineTo(18, 11)
        path.cubicTo(18, 14.3, 15.3, 17, 12, 17)
        path.cubicTo(8.7, 17, 6, 14.3, 6, 11)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(QPointF(12, 17), QPointF(12, 20.5))
    painter.end()
    return pixmap


def paint_surface(painter, rect, *, radius=RADIUS, fill=None, border=None, width=1.0):
    """One solid fill and a hairline border, aligned to the pixel grid."""
    c = colors()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(c[fill] if fill in c else fill or c["surface"]))
    painter.setPen(QPen(QColor(c[border] if border in c else border or c["border"]), width) if border != "none" else Qt.PenStyle.NoPen)
    painter.drawRoundedRect(QRectF(rect).adjusted(width / 2, width / 2, -width / 2, -width / 2), radius, radius)


def paint_shadow(painter, rect, radius, depth=6):
    """A soft flyout elevation made of stacked translucent outlines, not a gradient fill."""
    c = colors()
    painter.setPen(Qt.PenStyle.NoPen)
    strength = 5 if theme() is None or theme().mode != "dark" else 22
    for step in range(depth, 0, -1):
        painter.setBrush(alpha(c["shadow"], strength * (depth - step + 1) / depth))
        painter.drawRoundedRect(QRectF(rect).adjusted(-step, -step + 2, step, step + 2), radius + step, radius + step)


class Card(QFrame):
    """A flat surface. tone: surface (white card), subtle (inset), selected (accent tint) or plain."""

    def __init__(self, parent=None, *, tone="surface", radius=RADIUS):
        super().__init__(parent)
        self.setProperty("tone", tone)
        self.setProperty("cornerRadius", radius)
        self.setFrameShape(QFrame.Shape.NoFrame)

    def paintEvent(self, event):
        tone = self.property("tone") or "surface"
        if tone == "plain":
            return
        selected = bool(self.property("selected")) or tone == "selected"
        painter = QPainter(self)
        paint_surface(painter, self.rect(), radius=float(self.property("cornerRadius") or 0),
                      fill="tint" if selected else "subtle" if tone == "subtle" else "surface",
                      border="accent" if selected else "divider" if tone == "subtle" else "border")


class Flyout(QFrame):
    """Popup surface with a hairline border and a small elevation shadow."""
    MARGIN = 8

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(self.MARGIN, self.MARGIN, -self.MARGIN, -self.MARGIN)
        paint_shadow(painter, rect, RADIUS)
        paint_surface(painter, rect, radius=RADIUS)


def label(text, kind="body", *, role=None, wrap=False, selectable=True):
    item = QLabel(text)
    size, weight = TYPE[kind]
    item.setFont(QFont(FONT, size, weight))
    item.setTextFormat(Qt.TextFormat.PlainText)
    if role:
        item.setProperty("role", role)
    item.setWordWrap(wrap)
    item.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse if selectable else Qt.TextInteractionFlag.NoTextInteraction)
    return item


def pill(text, tone="neutral"):
    item = label(text, "caption", selectable=False)
    item.setProperty("pill", tone if tone in PILL_TONES else "neutral")
    item.setFixedHeight(22)
    item.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return item


def set_pill(item, text, tone):
    item.setText(text)
    if item.property("pill") != tone:
        item.setProperty("pill", tone)
        item.style().unpolish(item)
        item.style().polish(item)


def set_role(item, role):
    if item.property("role") != role:
        item.setProperty("role", role)
        item.style().unpolish(item)
        item.style().polish(item)


def divider(vertical=False):
    line = QFrame()
    line.setProperty("divider", True)
    line.setFixedWidth(1) if vertical else line.setFixedHeight(1)
    return line


class NoticeBar(QFrame):
    """An inline Fluent info bar for persistent conditions; reads like a label."""
    def __init__(self, text, tone="warning"):
        super().__init__()
        self.setProperty("notice", tone)
        body = QHBoxLayout(self)
        body.setContentsMargins(14, 10, 14, 10)
        self.message = label(text, role=tone, wrap=True)
        body.addWidget(self.message, 1)

    def text(self):
        return self.message.text()

    def setText(self, text):
        self.message.setText(text)


def notice(text, tone="warning"):
    return NoticeBar(text, tone)


def button(text, callback=None, *, icon=None, primary=False, compact=False, subtle=False):
    from installer.ui.button import Button
    item = Button(text, tone="primary" if primary else "subtle" if subtle else "neutral", compact=compact)
    item.setProperty("primary", primary)
    item.setProperty("compact", compact)
    if icon:
        item.setProperty("iconName", icon)
        item.setIcon(theme().icon(icon))
        item.setIconSize(QSize(16, 16))
    if callback:
        item.clicked.connect(lambda checked=False: callback())
    return item


def column(widget, margin=20, spacing=12):
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(spacing)
    return layout


def row(*items, spacing=8):
    widget, layout = QWidget(), QHBoxLayout()
    widget.setLayout(layout)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)
    for item in items:
        layout.addStretch() if item is None else layout.addWidget(item)
    return widget


def colorref(value):
    color = QColor(value)
    return color.red() | color.green() << 8 | color.blue() << 16


def backdrop(window, dark=False):
    """Match the native caption bar to the canvas so the window reads as one surface."""
    if os.name != "nt" or not window.isVisible():
        return
    try:
        from ctypes import wintypes
        dwm = ctypes.WinDLL("dwmapi")
        dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        c = PALETTES["dark" if dark else "light"]
        # 20 immersive dark mode, 33 rounded corners, 35 caption colour, 36 caption text colour.
        for attr, value in ((20, int(dark)), (33, 2), (35, colorref(c["bg"])), (36, colorref(c["text"]))):
            data = ctypes.c_int(value)
            dwm.DwmSetWindowAttribute(int(window.winId()), attr, ctypes.byref(data), ctypes.sizeof(data))
    except OSError:
        pass


def application():
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setApplicationName("Actilo")
    app.setOrganizationName("Jia001me")
    return app

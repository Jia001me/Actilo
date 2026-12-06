"""Native QPushButton semantics with a flat Fluent skin.

Tones: primary (solid accent), neutral (card button) and subtle (no chrome until hover).
Activation follows native rules: mouse/touch release inside, Space/Enter on key release,
no repeats, disabled and loading states block every route.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QEvent, QSize, QRectF, QPointF, QTimer, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QAccessible, QAccessibleEvent, QMouseEvent
from PySide6.QtWidgets import QPushButton

from installer.i18n import tr
from installer.ui.theme import CONTROL_RADIUS, PALETTES, theme

MOTION_MS, PRESS_MS = 120, 70


def mix(first, second, amount):
    a, b = QColor(first), QColor(second)
    amount = max(0.0, min(1.0, amount))
    return QColor(round(a.red() + (b.red() - a.red()) * amount), round(a.green() + (b.green() - a.green()) * amount),
                  round(a.blue() + (b.blue() - a.blue()) * amount), round(a.alpha() + (b.alpha() - a.alpha()) * amount))


class Button(QPushButton):
    def __init__(self, text="", parent=None, *, tone="neutral", compact=False):
        if tone not in {"neutral", "primary", "subtle"}:
            raise ValueError("Invalid button tone")
        super().__init__(text, parent)
        self.tone, self.compact = tone, compact
        self._hover = self._press = 0.0
        self._keyboard_focus = self._enter_held = self._loading = False
        self._requested_enabled, self._progress = True, None
        self._reduce_motion = None
        self._angle = 0
        self._touch_id = None
        self._saved_description = ""
        self._icon_cache = None
        self.content_alignment = Qt.AlignmentFlag.AlignHCenter
        self.notification_dot = False
        self.setAutoDefault(False)
        self.setAutoRepeat(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents)
        self.setMinimumSize(32, self.base_height())
        self.hover_animation = self.animation("_hover")
        self.press_animation = self.animation("_press")
        self.pressed.connect(lambda: self.animate(self.press_animation, 1.0, PRESS_MS))
        self.released.connect(lambda: self.animate(self.press_animation, 0.0, MOTION_MS))
        self.spinner = QTimer(self)
        self.spinner.setInterval(40)
        self.spinner.timeout.connect(self.advance_spinner)

    def base_height(self):
        return 32 if self.compact else 36

    @property
    def reduced_motion(self):
        current = theme()
        return self._reduce_motion if self._reduce_motion is not None else bool(current and current.appearance["reduce_motion"])

    def setReducedMotion(self, value):
        self._reduce_motion = value
        self.refresh_appearance()

    def refresh_appearance(self):
        if self.reduced_motion:
            for animation, name in ((self.hover_animation, "_hover"), (self.press_animation, "_press")):
                if animation.state() == QVariantAnimation.State.Running:
                    final = animation.endValue()
                    animation.stop()
                    setattr(self, name, float(final))
        self._icon_cache = None
        self.sync_spinner()
        self.update()

    def animation(self, field):
        animation = QVariantAnimation(self)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        def update(value):
            setattr(self, field, float(value))
            self.update()
        animation.valueChanged.connect(update)
        return animation

    def animate(self, animation, value, duration):
        field = "_hover" if animation is self.hover_animation else "_press"
        animation.stop()
        animation.setStartValue(getattr(self, field))
        animation.setEndValue(value)
        animation.setDuration(0 if self.reduced_motion else duration)
        animation.start()

    def inset(self):
        if self.property("flush"):
            return 6
        if self.content_alignment & Qt.AlignmentFlag.AlignLeft:
            return 12 if self.compact else 14
        return 12 if self.compact else 18

    def sizeHint(self):
        height = max(self.base_height(), self.fontMetrics().height() + 14)
        icon = self.iconSize().width() + 8 if not self.icon().isNull() else 0
        extra = 22 if self.notification_dot or self.property("expander") else 0
        text = self.fontMetrics().horizontalAdvance(self.text())
        return QSize(max(height if not text else 56, text + 2 + icon + self.inset() * 2 + 4 + extra), height)

    def minimumSizeHint(self):
        return self.sizeHint()

    def setContentAlignment(self, alignment):
        self.content_alignment = alignment
        self.update()

    def setNotificationDot(self, visible):
        self.notification_dot = bool(visible)
        self.update()

    def hitButton(self, point):
        return self.rect().contains(point)

    def enterEvent(self, event):
        if self.isEnabled():
            self.animate(self.hover_animation, 1.0, MOTION_MS)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.animate(self.hover_animation, 0.0, MOTION_MS)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        self._keyboard_focus = False
        super().mousePressEvent(event)

    def event(self, event):
        kind = event.type()
        if kind == QEvent.Type.WindowDeactivate and hasattr(self, "press_animation"):
            self._enter_held = False
            self._touch_id = None
            self.setDown(False)
            self.animate(self.press_animation, 0.0, MOTION_MS)
        if kind in {QEvent.Type.TouchBegin, QEvent.Type.TouchUpdate, QEvent.Type.TouchEnd, QEvent.Type.TouchCancel} and hasattr(self, "_touch_id"):
            if kind == QEvent.Type.TouchCancel:
                self._touch_id = None
                self.setDown(False)
                self.animate(self.press_animation, 0.0, MOTION_MS)
                event.accept()
                return True
            if kind == QEvent.Type.TouchBegin:
                if not self.isEnabled() or not event.points():
                    return False
                self._touch_id = event.points()[0].id()
                self._keyboard_focus = False
            point = next((item for item in event.points() if item.id() == self._touch_id), None)
            if point is not None and self.isEnabled():
                mouse_type = QEvent.Type.MouseButtonPress if kind == QEvent.Type.TouchBegin else QEvent.Type.MouseButtonRelease if kind == QEvent.Type.TouchEnd else QEvent.Type.MouseMove
                mouse = QMouseEvent(mouse_type, point.position(), point.globalPosition(), Qt.MouseButton.LeftButton if mouse_type != QEvent.Type.MouseMove else Qt.MouseButton.NoButton, Qt.MouseButton.NoButton if kind == QEvent.Type.TouchEnd else Qt.MouseButton.LeftButton, event.modifiers())
                if kind == QEvent.Type.TouchBegin:
                    super().mousePressEvent(mouse)
                elif kind == QEvent.Type.TouchEnd:
                    super().mouseReleaseEvent(mouse)
                    self._touch_id = None
                else:
                    super().mouseMoveEvent(mouse)
            event.accept()
            return True
        return super().event(event)

    def focusInEvent(self, event):
        self._keyboard_focus = event.reason() in {Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason, Qt.FocusReason.ShortcutFocusReason}
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        self._keyboard_focus = self._enter_held = False
        self.setDown(False)
        self.animate(self.press_animation, 0.0, MOTION_MS)
        super().focusOutEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space and event.isAutoRepeat():
            event.accept()
            return
        if event.key() in {Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter} and self.isEnabled():
            self._keyboard_focus = True
            self.update()
        if event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter}:
            if self.isEnabled() and not event.isAutoRepeat():
                self._enter_held = True
                self.setDown(True)
                self.pressed.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space and event.isAutoRepeat():
            event.accept()
            return
        if event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter}:
            if not event.isAutoRepeat():
                activate = self._enter_held and self.isEnabled()
                self._enter_held = False
                self.setDown(False)
                if activate:
                    self.click()
                self.animate(self.press_animation, 0.0, MOTION_MS)
            event.accept()
            return
        super().keyReleaseEvent(event)

    def setEnabled(self, enabled):
        self._requested_enabled = bool(enabled)
        super().setEnabled(bool(enabled) and not getattr(self, "_loading", False))

    def setDisabled(self, disabled):
        self.setEnabled(not disabled)

    def setLoading(self, loading, *, progress=None):
        loading = bool(loading)
        if loading and not self._loading:
            self._saved_description = self.accessibleDescription()
        self._loading = loading
        self._progress = None if progress is None else max(0.0, min(1.0, float(progress)))
        super().setEnabled(self._requested_enabled and not loading)
        self.setAccessibleDescription((tr("Working", "処理中") + (f"，{self._progress:.0%}" if self._progress is not None else "")) if loading else self._saved_description)
        QAccessible.updateAccessibility(QAccessibleEvent(self, QAccessible.Event.DescriptionChanged))
        self.sync_spinner()
        self.update()

    def sync_spinner(self):
        self.spinner.start() if self._loading and self.isVisible() and not self.reduced_motion and self._progress is None else self.spinner.stop()

    def advance_spinner(self):
        if not self.window().isMinimized():
            self._angle = (self._angle + 18) % 360
            self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self.sync_spinner()

    def hideEvent(self, event):
        self.spinner.stop()
        super().hideEvent(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange and not self.isEnabled() and hasattr(self, "press_animation"):
            self._enter_held = False
            self._touch_id = None
            self.setDown(False)
            for animation in (self.hover_animation, self.press_animation):
                animation.stop()
            self._hover = self._press = 0.0
            self.update()

    def visual_state(self):
        return self._hover, self._press, self._keyboard_focus and self.hasFocus()

    def tinted_icon(self, icon_size, color, ratio):
        key = (self.icon().cacheKey(), icon_size, ratio, color.name())
        if self._icon_cache is None or self._icon_cache[0] != key:
            pixmap = self.icon().pixmap(QSize(icon_size, icon_size), ratio)
            tinted = QPixmap(pixmap.size())
            # Set DPR before painting the mask, so it is rasterized exactly once.
            tinted.setDevicePixelRatio(pixmap.devicePixelRatio())
            tinted.fill(Qt.GlobalColor.transparent)
            ink = QPainter(tinted)
            ink.drawPixmap(0, 0, pixmap)
            ink.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            ink.fillRect(tinted.rect(), color)
            ink.end()
            self._icon_cache = (key, tinted)
        return self._icon_cache[1]

    def palette_colors(self):
        current = theme()
        c = current.colors if current else PALETTES["light"]
        hover, press, _ = self.visual_state()
        active = self.isEnabled() or self._loading
        selected = self.isCheckable() and self.isChecked() and not self.property("expander")
        if not active:
            hover = press = 0.0
        if self.tone == "primary":
            if not active:
                return QColor(c["pressed"]), QColor(c["pressed"]), QColor(c["tertiary"])
            fill = mix(mix(c["accent_fill"], c["accent_fill_hover"], hover), c["accent_fill_pressed"], press)
            return fill, fill, QColor(c["on_accent"])
        if self.tone == "subtle":
            base = c["tint"] if selected else QColor(0, 0, 0, 0)
            fill = mix(mix(base, c["tint_strong"] if selected else c["hover"], hover), c["pressed"], press)
            text = c["accent_text"] if selected or self.property("accent") else c["text"]
            return fill, QColor(0, 0, 0, 0), QColor(text if active else c["tertiary"])
        if not active:
            return QColor(c["subtle"]), QColor(c["divider"]), QColor(c["tertiary"])
        fill = mix(mix(c["surface"], c["hover"], hover), c["pressed"], press)
        return fill, QColor(c["border"]), QColor(c["text"] if press < .5 else c["secondary"])

    def paintEvent(self, event):
        current = theme()
        c = current.colors if current else PALETTES["light"]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        _, _, focus = self.visual_state()
        fill, border, color = self.palette_colors()
        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        painter.setBrush(fill)
        painter.setPen(QPen(border, 1) if border.alpha() else Qt.PenStyle.NoPen)
        painter.drawRoundedRect(rect.adjusted(.5, .5, -.5, -.5), CONTROL_RADIUS, CONTROL_RADIUS)
        if focus:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(c["accent"]), 2))
            painter.drawRoundedRect(rect.adjusted(-.5, -.5, .5, .5), CONTROL_RADIUS + 1, CONTROL_RADIUS + 1)
        aligned_left = bool(self.content_alignment & Qt.AlignmentFlag.AlignLeft)
        expander = bool(self.property("expander"))
        trailing = 22 if self.notification_dot or expander else 0
        inset = self.inset()
        painter.setFont(self.font())
        icon_size = min(self.iconSize().width(), round(rect.height() * .5)) if not self.icon().isNull() else 16 if self._loading else 0
        available = max(0, round(rect.width() - inset * 2 - trailing - (icon_size + 8 if icon_size else 0)))
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, available + 2)
        width = self.fontMetrics().horizontalAdvance(text) + (icon_size + 8 if icon_size and text else icon_size)
        x = rect.left() + inset if aligned_left else rect.center().x() - width / 2
        if icon_size:
            target = QRectF(x, rect.center().y() - icon_size / 2, icon_size, icon_size)
            if self._loading:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(color, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawArc(target.adjusted(1, 1, -1, -1), -self._angle * 16, round((self._progress * 360 if self._progress is not None else 250) * 16))
            else:
                icon_color = QColor(c["accent_text"]) if self.tone != "primary" and self.isEnabled() and not self.property("plainIcon") else color
                painter.drawPixmap(target.topLeft(), self.tinted_icon(icon_size, icon_color, self.devicePixelRatioF()))
            x += icon_size + (8 if text else 0)
        if text:
            painter.setPen(color)
            painter.drawText(QRectF(x, rect.top(), self.fontMetrics().horizontalAdvance(text) + 2, rect.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        if expander:
            cx, cy = rect.right() - 16, rect.center().y()
            path = QPainterPath()
            flip = -1 if self.isChecked() else 1
            path.moveTo(cx - 4.5, cy - 2.2 * flip)
            path.lineTo(cx, cy + 2.2 * flip)
            path.lineTo(cx + 4.5, cy - 2.2 * flip)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(c["secondary"]), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPath(path)
        if self.notification_dot:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(c["dot"]))
            painter.drawEllipse(QPointF(rect.right() - 14, rect.center().y()), 3.5, 3.5)

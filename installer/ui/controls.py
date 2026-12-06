"""Flat Fluent selection controls with native semantics and quiet keyboard focus."""
from collections.abc import Callable

from PySide6.QtCore import Qt, QRectF, QSize, QPoint, QPointF, QEvent, QTimer, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPaintEvent, QPalette, QPixmap
from PySide6.QtWidgets import QAbstractButton, QApplication, QCheckBox, QComboBox, QListView, QSizePolicy, QFrame, QVBoxLayout, QStyledItemDelegate, QStyle, QLabel

from installer.ui.theme import Flyout, colors, theme


def tint(pixmap, color):
    result = QPixmap(pixmap.size())
    result.setDevicePixelRatio(pixmap.devicePixelRatio())
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.drawPixmap(0, 0, pixmap)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(result.rect(), color)
    painter.end()
    return result


def check_path(rect, partial=False):
    path = QPainterPath()
    if partial:
        path.moveTo(rect.left() + rect.width() * .28, rect.center().y())
        path.lineTo(rect.right() - rect.width() * .28, rect.center().y())
    else:
        path.moveTo(rect.left() + rect.width() * .26, rect.top() + rect.height() * .52)
        path.lineTo(rect.left() + rect.width() * .43, rect.top() + rect.height() * .69)
        path.lineTo(rect.left() + rect.width() * .75, rect.top() + rect.height() * .34)
    return path


class NavigationButton(QAbstractButton):
    """Text and icon only, with identical rendering in every pointer state."""
    def __init__(self, text: str, callback: Callable, icon: QIcon) -> None:
        super().__init__()
        self.setText(text)
        self.setIcon(icon)
        self.setIconSize(QSize(16, 16))
        self.setProperty("transparent", True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.clicked.connect(callback)
        self._keyboard_focus = False

    def focusInEvent(self, event):
        # Only keyboard navigation draws the underline; window activation does not.
        self._keyboard_focus = event.reason() in {Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason, Qt.FocusReason.ShortcutFocusReason}
        super().focusInEvent(event)

    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 44, 36)

    def paintEvent(self, event: QPaintEvent) -> None:
        current = theme()
        color = QColor(current.colors["text" if self.isEnabled() else "tertiary"]) if current else self.palette().color(QPalette.ColorRole.ButtonText)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        icon = self.icon().pixmap(self.iconSize(), self.devicePixelRatioF())
        painter.drawPixmap(QPoint(10, (self.height() - 16) // 2), tint(icon, QColor(current.colors["secondary"]) if current else color))
        painter.setPen(color)
        painter.setFont(self.font())
        rect = self.rect().adjusted(34, 0, -10, 0)
        painter.drawText(rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
        if self.hasFocus() and self._keyboard_focus:
            painter.setPen(QPen(QColor(current.colors["accent"]) if current else color, 2))
            y = (self.height() + self.fontMetrics().height()) // 2 + 2
            painter.drawLine(rect.left(), y, rect.left() + self.fontMetrics().horizontalAdvance(self.text()), y)


class ChoiceDelegate(QStyledItemDelegate):
    """Own every row state so the platform palette cannot turn hover text white."""
    def sizeHint(self, option, index):
        return QSize(120, 36)

    def paint(self, painter, option, index):
        c = colors()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(option.rect).adjusted(0, 1, 0, -1)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        enabled = bool(index.flags() & Qt.ItemFlag.ItemIsEnabled)
        if selected or hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(c["hover"] if hovered and not selected else c["tint"]))
            painter.drawRoundedRect(rect, 4, 4)
        if selected:
            painter.setBrush(QColor(c["accent"]))
            painter.drawRoundedRect(QRectF(rect.left(), rect.center().y() - 8, 3, 16), 1.5, 1.5)
        painter.setFont(option.font)
        painter.setPen(QColor(c["text"] if enabled else c["tertiary"]))
        text = option.fontMetrics.elidedText(str(index.data() or ""), Qt.TextElideMode.ElideRight, int(rect.width()) - 28)
        painter.drawText(rect.adjusted(14, 0, -12, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        painter.restore()


class ChoicePopup(Flyout):
    def __init__(self, owner):
        super().__init__(owner, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.owner = owner
        self.setObjectName("choice-popup")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.list = QListView(self)
        self.list.setObjectName("choice-list")
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setMouseTracking(True)
        self.list.setUniformItemSizes(True)
        self.list.setSpacing(1)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.list.setItemDelegate(ChoiceDelegate(self.list))
        self.list.setStyleSheet("QListView#choice-list { background: transparent; border: none; padding: 0; outline: none; }")
        self.list.clicked.connect(self.choose)
        self.list.installEventFilter(self)
        layout = QVBoxLayout(self)
        inset = self.MARGIN + 4
        layout.setContentsMargins(inset, inset, inset, inset)
        layout.addWidget(self.list)

    def choose(self, index):
        if index.isValid() and index.flags() & Qt.ItemFlag.ItemIsEnabled:
            self.owner.setCurrentIndex(index.row())
            self.owner.activated.emit(index.row())
            self.owner.hidePopup()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress:
            if event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space}:
                self.choose(self.list.currentIndex())
                return True
            if event.key() in {Qt.Key.Key_Escape, Qt.Key.Key_Tab, Qt.Key.Key_Backtab}:
                self.owner.hidePopup()
                return True
        return super().eventFilter(obj, event)


class ChoiceBox(QComboBox):
    """Fluent drop-down: rounded flyout, no native scroller strips, wheel never changes the choice."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.popup = ChoicePopup(self)
        self._trigger_dismiss = False
        QApplication.instance().installEventFilter(self)
        self.setMinimumHeight(34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMaxVisibleItems(8)

    def paintEvent(self, event):
        super().paintEvent(event)
        c = colors()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() - 18, self.height() / 2
        path = QPainterPath()
        path.moveTo(cx - 4.5, cy - 2)
        path.lineTo(cx, cy + 2.5)
        path.lineTo(cx + 4.5, cy - 2)
        painter.setPen(QPen(QColor(c["secondary" if self.isEnabled() else "tertiary"]), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(path)

    def showPopup(self):
        if self._trigger_dismiss:
            self._trigger_dismiss = False
            return
        if self.popup.isVisible():
            self.hidePopup()
            return
        if not self.isEnabled() or not self.count():
            return
        view = self.popup.list
        view.setModel(self.model())
        view.setModelColumn(self.modelColumn())
        view.setRootIndex(self.rootModelIndex())
        view.setCurrentIndex(self.model().index(self.currentIndex(), self.modelColumn(), self.rootModelIndex()))
        screen = self.screen().availableGeometry()
        margin = self.popup.MARGIN
        width = min(screen.width() - 12, max(self.width(), self.sizeHint().width()) + margin * 2)
        height = min(screen.height() - 12, 8 + margin * 2 + min(self.count(), self.maxVisibleItems()) * 38)
        origin = self.mapToGlobal(QPoint(-margin, self.height() + 4 - margin))
        if origin.y() + height > screen.bottom():
            origin.setY(self.mapToGlobal(QPoint()).y() - height - 4 + margin)
        origin.setX(max(screen.left() + 2, min(origin.x(), screen.right() - width - 2)))
        origin.setY(max(screen.top() + 2, min(origin.y(), screen.bottom() - height - 2)))
        self.popup.setGeometry(origin.x(), origin.y(), width, height)
        self.popup.show()
        view.scrollTo(view.currentIndex())
        view.setFocus(Qt.FocusReason.PopupFocusReason)

    def hidePopup(self):
        self.popup.hide()
        super().hidePopup()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            if self.popup.isVisible() and self.rect().contains(self.mapFromGlobal(event.globalPosition().toPoint())):
                self._trigger_dismiss = True
                self.hidePopup()
                QTimer.singleShot(0, self.clear_trigger_dismiss)
        return super().eventFilter(watched, event)

    def clear_trigger_dismiss(self):
        self._trigger_dismiss = False

    def wheelEvent(self, event):
        event.ignore()


class StepValue(QLabel):
    """Display a number without allowing text selection or direct editing."""
    def __init__(self):
        super().__init__()
        self._value, self._minimum, self._maximum = 0, 0, 99
        self.setProperty("stepValue", True)
        self.setFixedHeight(32)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)

    def setRange(self, minimum, maximum):
        self._minimum, self._maximum = minimum, maximum
        self.setValue(self._value)

    def setValue(self, value):
        self._value = min(self._maximum, max(self._minimum, value))
        self.setText(str(self._value))

    def value(self):
        return self._value

    def stepDown(self):
        self.setValue(self._value - 1)

    def stepUp(self):
        self.setValue(self._value + 1)

    def wheelEvent(self, event):
        event.ignore()


class CheckBox(QCheckBox):
    """Fluent check box. The `installed` property marks a fixed, already-completed item."""
    INDICATOR = 18

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(36)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self._keyboard_focus = False

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 44, max(36, self.fontMetrics().height() + 16))

    def minimumSizeHint(self):
        return QSize(72, self.sizeHint().height())

    def hitButton(self, point):
        return self.rect().contains(point)

    def focusInEvent(self, event):
        self._keyboard_focus = event.reason() in {Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason, Qt.FocusReason.ShortcutFocusReason, Qt.FocusReason.OtherFocusReason}
        super().focusInEvent(event)

    def mousePressEvent(self, event):
        self._keyboard_focus = False
        super().mousePressEvent(event)

    def paintEvent(self, event):
        current = theme()
        if current is None:
            return super().paintEvent(event)
        c = current.colors
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = self.INDICATOR
        box = QRectF(4.5, (self.height() - size) / 2 + .5, size - 1, size - 1)
        checked = self.checkState() != Qt.CheckState.Unchecked
        installed = bool(self.property("installed"))
        hovered = self.underMouse() and self.isEnabled()
        if installed:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(c["tint_strong"]))
            painter.drawRoundedRect(box, 4, 4)
            mark, mark_color = check_path(box), QColor(c["accent_text"])
        elif checked and self.isEnabled():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(c["accent_fill_hover" if hovered else "accent"]))
            painter.drawRoundedRect(box, 4, 4)
            mark, mark_color = check_path(box, self.checkState() == Qt.CheckState.PartiallyChecked), QColor(c["on_accent"] if current.mode == "light" else "#FFFFFF")
        else:
            painter.setPen(QPen(QColor(c["control"] if self.isEnabled() else c["border"]), 1))
            painter.setBrush(QColor(c["hover"] if hovered else c["surface"] if self.isEnabled() else c["subtle"]))
            painter.drawRoundedRect(box, 4, 4)
            mark = check_path(box) if checked else None
            mark_color = QColor(c["tertiary"])
        if mark is not None:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(mark_color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPath(mark)
        if self.hasFocus() and self._keyboard_focus:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(c["accent"]), 2))
            painter.drawRoundedRect(box.adjusted(-3, -3, 3, 3), 6, 6)
        text = QRectF(box.right() + 11, 0, max(0, self.width() - box.right() - 15), self.height())
        painter.setFont(self.font())
        painter.setPen(QColor(c["text"] if self.isEnabled() else c["secondary"]))
        painter.drawText(text, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, int(text.width())))


class Switch(QCheckBox):
    """Fluent toggle switch: label on the left, 40x20 track on the right, native check-box semantics."""
    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(36)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        font = self.font()
        font.setWeight(QFont.Weight.DemiBold)
        self.setFont(font)
        self._knob = 1.0 if self.isChecked() else 0.0
        self._keyboard_focus = False
        self.motion = QVariantAnimation(self)
        self.motion.setDuration(140)
        self.motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.motion.valueChanged.connect(self._move)
        self.toggled.connect(self._toggled)

    def _move(self, value):
        self._knob = float(value)
        self.update()

    def _toggled(self, checked):
        current = theme()
        self.motion.stop()
        if not self.isVisible() or current is None or current.appearance["reduce_motion"]:
            self._move(1.0 if checked else 0.0)
            return
        self.motion.setStartValue(self._knob)
        self.motion.setEndValue(1.0 if checked else 0.0)
        self.motion.start()

    def focusInEvent(self, event):
        self._keyboard_focus = event.reason() in {Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason, Qt.FocusReason.ShortcutFocusReason}
        super().focusInEvent(event)

    def mousePressEvent(self, event):
        self._keyboard_focus = False
        super().mousePressEvent(event)

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 72, 36)

    def minimumSizeHint(self):
        return QSize(96, 36)

    def hitButton(self, point):
        return self.rect().contains(point)

    def paintEvent(self, event):
        current = theme()
        if current is None:
            return super().paintEvent(event)
        c = current.colors
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(self.width() - 44.5, (self.height() - 20) / 2 + .5, 40, 19)
        on = self._knob
        hovered = self.underMouse() and self.isEnabled()
        if self.isChecked():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(c["accent_fill_hover" if hovered else "accent"] if self.isEnabled() else c["border"]))
        else:
            painter.setPen(QPen(QColor(c["control"] if self.isEnabled() else c["border"]), 1))
            painter.setBrush(QColor(c["hover"] if hovered else c["surface"]))
        painter.drawRoundedRect(track, 9.5, 9.5)
        radius = 5.5 if hovered else 5
        x = track.left() + 10 + (track.width() - 20) * on
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FFFFFF" if self.isChecked() else c["secondary"]))
        painter.drawEllipse(QPointF(x, track.center().y()), radius, radius)
        if self.hasFocus() and self._keyboard_focus:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(c["accent"]), 2))
            painter.drawRoundedRect(track.adjusted(-3, -3, 3, 3), 12.5, 12.5)
        painter.setFont(self.font())
        painter.setPen(QColor(c["text"] if self.isEnabled() else c["secondary"]))
        text = QRectF(0, 0, max(0, track.left() - 14), self.height())
        painter.drawText(text, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, int(text.width())))

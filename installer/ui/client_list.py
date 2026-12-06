"""Every coding client in one visible list: check to select, status pill on the right.

Selection always goes through SelectionModel, so keyboard, row click, select-all and
refresh obey the same eligibility. Installed clients stay visible but cannot be chosen.
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QWidget

from installer.i18n import tr
from installer.models import IntegrationStatus
from installer.ui.controls import CheckBox
from installer.ui.theme import CONTROL_RADIUS, button, column, label, paint_surface, pill, row, set_pill

HIDDEN = {"opencode"}


def status_tone(state):
    if state.receipt_valid:
        return "success"
    if state.install_eligible:
        return "accent"
    if state.status in {IntegrationStatus.PARTIAL, IntegrationStatus.BROKEN}:
        return "warning"
    return "neutral"


class ClientRow(QFrame):
    """A full-width hit target; the check box owns semantics, the row owns hover and selection."""
    def __init__(self, checkbox, status):
        super().__init__()
        self.checkbox, self.status = checkbox, status
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFixedHeight(44)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 10, 0)
        layout.setSpacing(8)
        layout.addWidget(checkbox, 1)
        layout.addWidget(status)

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        event.accept()  # Claim the press so the release toggles this row.

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.checkbox.isEnabled() and self.rect().contains(event.position().toPoint()):
            self.checkbox.click()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        selected = bool(self.property("selected"))
        hovered = self.underMouse() and self.checkbox.isEnabled()
        if not selected and not hovered:
            return
        painter = QPainter(self)
        paint_surface(painter, self.rect(), radius=CONTROL_RADIUS, fill="tint" if selected else "hover", border="none")


class ClientList(QWidget):
    def __init__(self, parent, model, on_change):
        super().__init__(parent)
        self.model, self.on_change = model, on_change
        self.checks, self.entries, self.statuses = {}, {}, {}
        body = column(self, 0, 0)
        self.select_all_button = button(tr("Select all", "すべて選択"), self.select_all, compact=True, subtle=True)
        self.select_all_button.setProperty("accent", True)
        self.select_all_button.setAccessibleName(tr("Select all available clients", "インストール可能なクライアントをすべて選択"))
        self.clear_button = button(tr("Clear", "解除"), self.clear_selection, compact=True, subtle=True)
        self.clear_button.setAccessibleName(tr("Clear selection", "選択を解除"))
        self.tools = row(self.select_all_button, self.clear_button, spacing=2)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.content = QWidget()
        self.items = column(self.content, 0, 2)
        self.placeholder = label(tr("Detecting clients…", "クライアントを検出しています…"), "caption", role="secondary", selectable=False)
        self.placeholder.setContentsMargins(10, 10, 10, 10)
        self.items.addWidget(self.placeholder)
        self.items.addStretch()
        self.scroll.setWidget(self.content)
        body.addWidget(self.scroll, 1)
        self.setAccessibleName(tr("Select one or more available clients", "インストール可能なクライアントを選択してください"))

    def visible_keys(self):
        return [key for key in self.model.states if key not in HIDDEN]

    def build(self):
        for entry in self.entries.values():
            self.items.removeWidget(entry)
            entry.deleteLater()
        self.checks, self.entries, self.statuses = {}, {}, {}
        for index, key in enumerate(self.visible_keys()):
            state = self.model.states[key]
            checkbox = CheckBox(state.display_name)
            checkbox.toggled.connect(lambda checked, k=key: self.choose(k, checked))
            status = pill(state.label, status_tone(state))
            entry = ClientRow(checkbox, status)
            self.items.insertWidget(index, entry)
            self.checks[key], self.entries[key], self.statuses[key] = checkbox, entry, status
        self.placeholder.setVisible(not self.checks)

    def refresh(self):
        if list(self.checks) != self.visible_keys():
            self.build()
        count = len(self.model.selected)
        eligible = any(state.install_eligible for key, state in self.model.states.items() if key not in HIDDEN)
        self.clear_button.setEnabled(bool(count))
        self.select_all_button.setEnabled(eligible and count < sum(state.install_eligible for state in self.model.states.values()))
        for key, checkbox in self.checks.items():
            state = self.model.states.get(key)
            checkbox.blockSignals(True)
            checkbox.setChecked(key in self.model.selected)
            checkbox.setEnabled(bool(state and state.install_eligible))
            checkbox.setProperty("installed", bool(state and state.receipt_valid))
            checkbox.setAccessibleDescription(tr("Installed", "インストール済み") if state and state.receipt_valid else state.label if state else "")
            checkbox.update()
            checkbox.blockSignals(False)
            entry = self.entries[key]
            entry.setProperty("selected", checkbox.isChecked())
            entry.setCursor(Qt.CursorShape.PointingHandCursor if checkbox.isEnabled() else Qt.CursorShape.ArrowCursor)
            entry.update()
            if state:
                set_pill(self.statuses[key], state.label, status_tone(state))

    def choose(self, key, checked):
        self.model.choose(key, checked)
        self.refresh()
        self.on_change()

    def select_all(self):
        self.model.select_all()
        self.refresh()
        self.on_change()

    def clear_selection(self):
        self.model.clear_selection()
        self.refresh()
        self.on_change()

"""Keep the manager panels and the docked actions usable as the viewport changes."""
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QBoxLayout, QGridLayout, QVBoxLayout, QWidget

from installer.ui.theme import Card, label, row

LIST_WIDTH = 300
ACTION_HEIGHT = 68


class ActionBar(QWidget):
    def __init__(self, summary, uninstall, install):
        super().__init__()
        self.summary = summary
        self.buttons = (uninstall, install)
        self.button_row = row(None, *self.buttons, spacing=8)
        self.body = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self.body.setContentsMargins(18, 8, 14, 8)
        self.body.setSpacing(8)
        self.body.addWidget(summary)
        self.body.addWidget(self.button_row, 1)

    def _button_width(self):
        return sum(button.sizeHint().width() for button in self.buttons) + self.button_row.layout().spacing()

    def wide_width(self):
        margins = self.body.contentsMargins()
        return self.summary.sizeHint().width() + self.body.spacing() + self._button_width() + margins.left() + margins.right()

    def fit(self, width, compact):
        margins = self.body.contentsMargins()
        stack = width - margins.left() - margins.right() < self._button_width()
        horizontal, vertical = QBoxLayout.Direction.LeftToRight, QBoxLayout.Direction.TopToBottom
        self.body.setDirection(vertical if compact else horizontal)
        self.button_row.layout().setDirection(vertical if stack else horizontal)


class FixedPanel(Card):
    def __init__(self, parent, key, title, content, *, trailing=None, card=True, heading=True):
        super().__init__(parent, tone="surface" if card else "plain")
        self.setObjectName("panel-" + key)
        self.setWindowTitle(title)
        self.content = content
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.heading = label(title, "section", selectable=False)
        self.header = row(self.heading, None, *([trailing] if trailing else []))
        self.header.layout().setContentsMargins(18, 14, 12, 6)
        self.header.setVisible(heading)
        body.addWidget(self.header)
        body.addWidget(content, 1)


class Workspace(QWidget):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setObjectName("fixed-workspace")
        self.panels = {}
        self.compact = None
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(16, 4, 16, 16)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(12)
        self.grid.setColumnStretch(1, 1)
        self.grid.setRowStretch(0, 1)

    def add(self, key, title, content, **options):
        if key == "targets":
            panel = FixedPanel(self, key, title, content, **options)
            panel.setFixedWidth(LIST_WIDTH)
            self.grid.addWidget(panel, 0, 0, 2, 1)
        elif key == "maintenance":
            panel = FixedPanel(self, key, title, content, card=False, heading=False, **options)
            self.grid.addWidget(panel, 0, 1)
        elif key == "actions":
            panel = FixedPanel(self, key, title, content, heading=False, **options)
            panel.setMinimumHeight(ACTION_HEIGHT)
            self.owner.footer_host.layout().addWidget(panel)
            self.owner.footer_host.show()
        else:
            raise ValueError("Unknown workspace panel")
        self.panels[key] = panel
        return panel

    def reset(self):
        for panel in self.panels.values():
            panel.show()
        self.grid.activate()

    def load(self, _saved):
        # Old dock positions, floating windows and hidden edges are retired.
        self.reset()

    def snapshot(self):
        return {"schema": 2, "mode": "fixed"}

    def follow_viewport(self, viewport):
        viewport.installEventFilter(self)
        self.fit(viewport.width())

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize:
            self.fit(event.size().width())
        return super().eventFilter(watched, event)

    def fit(self, width):
        targets, maintenance, actions = (self.panels[key] for key in ("targets", "maintenance", "actions"))
        margins = self.grid.contentsMargins()
        inner_width = width - margins.left() - margins.right()
        left_column = LIST_WIDTH + self.grid.horizontalSpacing()
        right_width = max(maintenance.minimumSizeHint().width(), actions.content.wide_width())
        compact = width < 900 or inner_width < left_column + right_width
        inset = 0 if compact else left_column
        actions.content.fit(inner_width - inset, compact)
        if self.compact == compact:
            return
        self.compact = compact
        self.owner.footer_host.layout().setContentsMargins(margins.left() + inset, 0, margins.right(), 14)
        self.grid.removeWidget(targets)
        self.grid.removeWidget(maintenance)
        targets.setMinimumWidth(0 if compact else LIST_WIDTH)
        targets.setMaximumWidth(16777215 if compact else LIST_WIDTH)
        targets.setFixedHeight(236) if compact else (targets.setMinimumHeight(0), targets.setMaximumHeight(16777215))
        if compact:
            self.grid.addWidget(targets, 0, 0, 1, 2)
            self.grid.addWidget(maintenance, 1, 0, 1, 2)
        else:
            self.grid.addWidget(targets, 0, 0)
            self.grid.addWidget(maintenance, 0, 1)
        self.grid.setRowStretch(0, 0 if compact else 1)
        self.grid.setRowStretch(1, 1 if compact else 0)
        maintenance.content.setMinimumHeight(maintenance.content.layout().minimumSize().height())

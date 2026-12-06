"""Fixed manager panels; window resizing never changes their placement.

Wide: the client list fills the left column; overview and log fill the right
column above a slim action bar. Narrow (< 900px): everything stacks and the
action bar docks to the bottom of the window.
"""
from PySide6.QtWidgets import QGridLayout, QVBoxLayout, QWidget

from installer.ui.theme import Card, label, row

LIST_WIDTH = 300
ACTION_HEIGHT = 68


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
            panel.setFixedHeight(ACTION_HEIGHT)
            self.grid.addWidget(panel, 1, 1)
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

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if len(self.panels) != 3:
            return
        compact = self.width() < 900
        if self.compact == compact:
            return
        self.compact = compact
        targets, maintenance, actions = (self.panels[key] for key in ("targets", "maintenance", "actions"))
        for panel in self.panels.values():
            self.grid.removeWidget(panel)
        targets.setMinimumWidth(0 if compact else LIST_WIDTH)
        targets.setMaximumWidth(16777215 if compact else LIST_WIDTH)
        targets.setFixedHeight(236) if compact else (targets.setMinimumHeight(0), targets.setMaximumHeight(16777215))
        host = self.owner.footer_host
        if compact:
            host.layout().addWidget(actions)
            host.show()
            self.grid.addWidget(targets, 0, 0, 1, 2)
            self.grid.addWidget(maintenance, 1, 0, 1, 2)
        else:
            host.layout().removeWidget(actions)
            host.hide()
            self.grid.addWidget(targets, 0, 0, 2, 1)
            self.grid.addWidget(maintenance, 0, 1)
            self.grid.addWidget(actions, 1, 1)
        self.grid.setRowStretch(0, 0 if compact else 1)
        self.grid.setRowStretch(1, 1 if compact else 0)
        maintenance.content.setMinimumHeight(maintenance.content.layout().minimumSize().height())

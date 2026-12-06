"""Bounded batch rendering, preserving user scroll intent and semantic colors."""
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QApplication, QFrame, QPlainTextEdit

from installer.i18n import tr
from installer.ui.theme import CONTROL_RADIUS, MONO, PALETTES, theme

BACKGROUNDS = {"blue": PALETTES["light"]["log"], "dark": PALETTES["dark"]["log"]}
LIGHT_TONES = ["#3D5A78", "#157A45", "#8F5B00", "#C4314B"]
DARK_TONES = ["#B7C8DB", "#6BD49B", "#EDBE6A", "#F2899A"]


class LogView(QPlainTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMaximumBlockCount(1500)
        self.setFrameShape(QFrame.Shape.NoFrame)
        font = QFont(MONO)
        font.setPointSizeF(9.5)
        self.setFont(font)
        self.setPlaceholderText(tr("Ready. Select clients to install or check an existing integration.", "準備完了。インストールするクライアントを選ぶか、既存の連携を確認してください。"))
        self.apply_appearance()

    def apply_appearance(self):
        value = theme().appearance
        background = value["log_background"]
        color = value["log_custom_color"] if background == "custom" else BACKGROUNDS.get(background, BACKGROUNDS["blue"])
        channels = QColor(color).getRgbF()[:3]
        linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
        luminance = sum(weight * value for weight, value in zip((0.2126, 0.7152, 0.0722), linear))
        dark = luminance < 0.179
        self.levels = ["INFO", "SUCCESS", "WARNING", "ERROR"]
        self.tones = DARK_TONES if dark else LIGHT_TONES
        if background == "custom":
            self.tones = ["#FFFFFF" if dark else "#000000"] * 4
        edge = PALETTES["dark" if dark else "light"]["divider"]
        selection = PALETTES["dark" if dark else "light"]["tint_strong"]
        self.setStyleSheet(f"QPlainTextEdit {{ background: {color}; color: {self.tones[0]}; border: 1px solid {edge}; border-radius: {CONTROL_RADIUS}px; padding: 10px 12px; selection-background-color: {selection}; selection-color: {self.tones[0]}; }}")
        block = self.document().begin()
        while block.isValid():
            cursor = QTextCursor(block)
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(self.tones[max(0, min(3, block.userState()))]))
            cursor.setCharFormat(fmt)
            block = block.next()

    def append(self, event):
        self.append_rows([event])

    def append_rows(self, rows):
        scroll = self.verticalScrollBar()
        at_end = scroll.maximum() - scroll.value() < 12
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.beginEditBlock()
        for event in rows:
            level = self.levels.index(event.get("level")) if event.get("level") in self.levels else 0
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(self.tones[level]))
            if not self.document().isEmpty():
                cursor.insertBlock()
            text = f"{event['time_iso'][11:19]}  {self.levels[level]:<7}  {event['message']}"
            if event.get("target_id"):
                text += f"  · {event['target_id']}"
            if event.get("error_code"):
                text += f"  [{event['error_code']}]"
            cursor.insertText(text, fmt)
            cursor.block().setUserState(level)
        cursor.endEditBlock()
        if at_end:
            scroll.setValue(scroll.maximum())

    def copy_all(self):
        QApplication.clipboard().setText(self.toPlainText())

"""Ordered settings sheets with explicit commits and readable recovery history."""
from __future__ import annotations

import copy
import sys
import webbrowser
from html import escape
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QPoint, QRectF, QTimer, QObject, QRunnable, QThreadPool, Signal, Slot
from PySide6.QtGui import QColor, QPainter, QPen
from shiboken6 import isValid
from PySide6.QtWidgets import QColorDialog, QDialog, QFileDialog, QLineEdit, QProgressBar, QTabWidget, QTextBrowser, QWidget

from installer.i18n import language, tr
from installer.settings import ENV_KEYS
from installer.detection import find_client_in_folder
from installer.models import Presence
from installer.storage import check_path
from installer.ui.controls import Switch, StepValue
from installer.ui.controls import ChoiceBox as QComboBox
from installer.ui.dialogs import CLIENT_NAMES, Detail, Diagnostics, Preview, Targets
from installer.ui.overview import IconChip
from installer.ui.theme import Card, Flyout, button, colors, column, divider, label, pill, row
from installer.updates import UpdateService, start_update
from actilo.product import REPOSITORY

MENU = (
    ((tr("Appearance", "外観"), "appearance"), (tr("Advanced", "詳細設定"), "settings")),
    ((tr("Operation approvals", "操作の承認"), "shield"),),
    ((tr("Configuration and recovery", "設定と復元"), "restore"), (tr("Installation paths", "インストール先"), "folder")),
    ((tr("Check for updates", "更新を確認"), "update"), (tr("Logs and diagnostics", "ログと診断"), "document")),
)


class SettingsHub(QDialog):
    "A Fluent menu flyout anchored under the Settings navigation item."
    def __init__(self, owner):
        super().__init__(owner, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.owner = owner
        self.setWindowTitle(tr("Settings", "設定"))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        frame = Flyout(self)
        column(self, 0, 0).addWidget(frame)
        body = column(frame, Flyout.MARGIN + 4, 2)
        actions = {tr("Appearance", "外観"): lambda: Appearance(owner), tr("Advanced", "詳細設定"): lambda: Preferences(owner), tr("Operation approvals", "操作の承認"): owner.open_operator, tr("Configuration and recovery", "設定と復元"): lambda: Backups(owner),
                   tr("Installation paths", "インストール先"): lambda: Preferences(owner, paths=True), tr("Check for updates", "更新を確認"): lambda: Updates(owner), tr("Logs and diagnostics", "ログと診断"): lambda: Diagnostics(owner)}
        self.names = []
        self.controls = {}
        for index, group in enumerate(MENU):
            if index:
                body.addSpacing(3)
                body.addWidget(divider())
                body.addSpacing(3)
            for name, icon in group:
                self.names.append(name)
                control = button(name, lambda invoke=actions[name]: (self.close(), invoke()), icon=icon, compact=True, subtle=True)
                control.setMinimumWidth(212)
                control.setFixedHeight(36)
                control.setContentAlignment(Qt.AlignmentFlag.AlignLeft)
                self.controls[name] = control
                body.addWidget(control)
        owner.release_checked.connect(self.release_hint)
        self.release_hint(owner.update_release)
        self.approval_hint(owner.pending_approvals)
        owner.approvals_changed.connect(self.approval_hint)
        self.adjustSize()
        bounds = owner.screen().availableGeometry()
        anchor = owner.settings_button
        point = anchor.mapToGlobal(QPoint(anchor.width() + Flyout.MARGIN, anchor.height() + 2 - Flyout.MARGIN))
        point.setX(point.x() - self.width())
        self.move(max(bounds.left(), min(point.x(), bounds.right() - self.width())), max(bounds.top(), min(point.y(), bounds.bottom() - self.height())))
        owner.dialogs.append(self)
        self.finished.connect(lambda _: owner.dialogs.remove(self) if self in owner.dialogs else None)
        self.show()

    def release_hint(self, release):
        if not isValid(self):
            return
        control = self.controls[tr("Check for updates", "更新を確認")]
        available = bool(release and release.get("available"))
        control.setNotificationDot(available)
        control.setAccessibleDescription(tr("An update is available", "新しいバージョンがあります") if available else "")

    def approval_hint(self, count):
        if not isValid(self):
            return
        control = self.controls[tr("Operation approvals", "操作の承認")]
        control.setEnabled(self.owner.approval_store is not None)
        control.setNotificationDot(count > 0)
        control.setAccessibleDescription(tr("Pending operations: {0}", "承認待ちの操作 {0} 件", count) if count else tr("Set the default approval mode", "承認の既定の動作を設定"))


class ColorSwatch(QWidget):
    """The chosen log colour as a rounded chip followed by its hex code."""
    def __init__(self, value):
        super().__init__()
        self.value = value
        self.setFixedSize(104, 28)
        self.setAccessibleName(tr("Custom log color", "ログのカスタム色"))

    def set_color(self, value):
        self.value = value
        self.setAccessibleDescription(value.upper())
        self.update()

    def text(self):
        return self.value.upper()

    def paintEvent(self, event):
        c = colors()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(c["border"]), 1))
        painter.setBrush(QColor(self.value))
        painter.drawRoundedRect(QRectF(.5, 4.5, 19, 19), 5, 5)
        painter.setPen(QColor(c["secondary"]))
        painter.setFont(self.font())
        painter.drawText(QRectF(28, 0, self.width() - 28, self.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.value.upper())


def setting_row(layout, icon, title, *controls):
    """One Fluent settings card: glyph, title, then the control on the right."""
    item = Card()
    body = column(item, 0, 0)
    body.setContentsMargins(16, 10, 14, 10)
    content = row(IconChip(icon, 32), label(title, "strong", selectable=False), None, *controls, spacing=12)
    content.setMinimumHeight(40)
    body.addWidget(content)
    layout.addWidget(item)
    return item


class Appearance(Detail):
    def __init__(self, owner):
        super().__init__(owner, tr("Appearance", "外観"), (620, 440))
        self.draft = copy.deepcopy(owner.settings.value)
        body = self.scroll()
        body.setSpacing(6)
        self.controls = {}
        for key, title, icon, values in (("theme", tr("Application theme", "アプリのテーマ"), "appearance", [(tr("Light", "ライト"), "light"), (tr("Dark", "ダーク"), "dark"), (tr("System", "システムに合わせる"), "system")]),
                                         ("log_background", tr("Log background", "ログ背景"), "document", [(tr("Light", "ライト"), "blue"), (tr("Dark", "ダーク"), "dark"), (tr("Custom color", "カスタム色"), "custom")])):
            choice = QComboBox()
            for text, value in values:
                choice.addItem(text, value)
            current = owner.settings.value["theme"] if key == "theme" else owner.settings.value["appearance"][key]
            choice.setCurrentIndex(max(0, choice.findData(current)))
            choice.setFixedWidth(200)
            self.controls[key] = choice
            setting_row(body, icon, title, choice)
        self.swatch = ColorSwatch(self.draft["appearance"]["log_custom_color"])
        self.color_button = button(tr("Choose a color…", "色を選択…"), self.choose_color, compact=True)
        setting_row(body, "appearance", tr("Custom log color", "ログのカスタム色"), self.swatch, self.color_button)
        self.reduced = Switch(tr("Reduce motion", "アニメーションを減らす"))
        self.reduced.setChecked(owner.settings.value["appearance"]["reduce_motion"])
        motion = Card()
        motion_body = column(motion, 0, 0)
        motion_body.setContentsMargins(16, 10, 14, 10)
        motion_body.addWidget(row(IconChip("refresh", 32), self.reduced, spacing=12))
        body.addWidget(motion)
        body.addStretch()
        self.notice = label("", "caption", role="error", wrap=True)
        self.body.addWidget(self.notice)
        self.actions(None, button(tr("Cancel", "キャンセル"), self.close), button(tr("Done", "完了"), self.save, primary=True))

    def choose_color(self):
        color = QColorDialog.getColor(QColor(self.draft["appearance"]["log_custom_color"]), self, tr("Log background color", "ログの背景色"))
        if color.isValid():
            self.draft["appearance"]["log_custom_color"] = color.name()
            self.swatch.set_color(color.name())
            choice = self.controls["log_background"]
            choice.blockSignals(True)
            choice.setCurrentIndex(choice.findData("custom"))
            choice.blockSignals(False)

    def save(self, *_):
        if not hasattr(self, "reduced"):
            return
        try:
            value = copy.deepcopy(self.owner.settings.value)
            value["theme"] = self.controls["theme"].currentData()
            value["appearance"].update(log_background=self.controls["log_background"].currentData(), log_custom_color=self.draft["appearance"]["log_custom_color"], reduce_motion=self.reduced.isChecked())
            self.owner.settings.save(value)
            self.owner.apply_appearance()
            self.close()
        except Exception as exc:
            self.notice.setText(str(exc))

def paths(owner):
    value = {tr("Shared runtime", "共有ランタイム"): str(owner.service.backend.executable)}
    for key, details in owner.settings.path_details().items():
        state = owner.selection.states.get(key)
        value[state.display_name if state else key] = details
    return Preview(owner, tr("Actual installation paths", "実際のインストール先"), value)


class DetectionSignals(QObject):
    finished = Signal(object)


class PathDetection(QRunnable):
    """Read-only filesystem discovery, independent of installer transactions."""
    def __init__(self, discovery, profiles, entries):
        super().__init__()
        self.discovery, self.profiles, self.entries = discovery, profiles, entries
        self.signals = DetectionSignals()

    def run(self):
        results = {}
        for key, (generation, original) in sorted(self.entries.items(), key=lambda item: not item[1][1]):
            try:
                profile = self.profiles[key[4:]]
                if original:
                    self.discovery.overrides[profile.id] = original
                presence, found = self.discovery.detect(profile)
                if presence == Presence.DETECTED and found:
                    path = check_path(Path(found))
                    path = find_client_in_folder(path, profile.id) if path.is_dir() else path
                    if not path.is_file():
                        raise ValueError(tr("Executable path does not exist", "実行ファイルのパスが見つかりません"))
                    results[key] = (generation, original, str(path.resolve()), tr("Detected · ", "検出済み · ") + path.name)
                else:
                    results[key] = (generation, original, None, tr("Unavailable path", "使用できないパス") if original else tr("Client not detected", "クライアントが検出されませんでした"))
            except (OSError, ValueError, RuntimeError) as exc:
                results[key] = (generation, original, None, str(exc))
            self.signals.finished.emit({key: results[key]})


class Preferences(Detail):
    def __init__(self, owner, paths=False):
        self.paths_mode = paths
        super().__init__(owner, tr("Installation paths", "インストール先") if paths else tr("Advanced", "詳細設定"), (760, 720))
        body = self.scroll()
        body.setSpacing(12)
        self.fields = {}
        self.folder_notices = {}
        self.detection_generations = {}
        value = owner.settings.value

        def section(title, trailing=None):
            item = Card()
            stack = column(item, 0, 0)
            stack.setContentsMargins(18, 12, 18, 8)
            heading = label(title, "section", selectable=False)
            stack.addWidget(row(heading, None, *([trailing] if trailing else [])))
            stack.addSpacing(6)
            body.addWidget(item)
            return stack

        def field(stack, key, title, initial, limits=None):
            control = StepValue() if limits else QLineEdit(str(initial))
            control.setAccessibleName(title)
            if stack.count() > 2:
                stack.addWidget(divider())
            if limits:
                control.setRange(*limits)
                control.setValue(initial)
                control.setFixedWidth(100)
                control.setAlignment(Qt.AlignmentFlag.AlignCenter)
                minus = button("−", control.stepDown, compact=True)
                plus = button("+", control.stepUp, compact=True)
                for item, verb in ((minus, tr("Decrease", "減らす")), (plus, tr("Increase", "増やす"))):
                    item.setFixedSize(34, 34)
                    item.setAccessibleName(verb + title)
                line = row(label(title, selectable=False), None, minus, control, plus, spacing=6)
                line.setMinimumHeight(52)
                stack.addWidget(line)
            else:
                block = QWidget()
                group = column(block, 0, 6)
                group.setContentsMargins(0, 10, 0, 12)
                group.addWidget(label(title, "strong", selectable=False))
                control.setPlaceholderText(tr("Auto-detect", "自動検出") if key.startswith("exe:") else tr("Default folder", "既定のフォルダー"))
                if key.startswith("exe:"):
                    picker = button(tr("Add folder", "フォルダーを追加"), lambda k=key: self.browse(k), icon="folder", compact=True)
                    picker.setAccessibleName(tr("Add folder · ", "フォルダーを追加 · ") + title)
                    group.addWidget(row(control, picker))
                    notice = label("", "caption", role="secondary", wrap=True)
                    notice.hide()
                    group.addWidget(notice)
                    self.folder_notices[key] = notice
                else:
                    group.addWidget(control)
                stack.addWidget(block)
            self.fields[key] = control

        if paths:
            storage = section(tr("Shared data", "共有データ"))
            field(storage, "data_dir", tr("Shared data folder (backups, logs, receipts and runtime)", "共有データフォルダー (バックアップ、ログ、連携記録、ランタイム)"), value["data_dir"])
            self.fields["data_dir"].setEnabled(owner.settings.portable_data is None)
            overrides = section(tr("Client directory variables", "クライアントフォルダーの変数"))
            for key in sorted(ENV_KEYS):
                field(overrides, key, key, value["environment_overrides"].get(key, ""))
        else:
            connection = section(tr("Connection and logs", "接続とログ"))
            for key, title, limits in (("health_timeout", tr("Connection check timeout (seconds)", "接続確認のタイムアウト (秒)"), (5, 180)), ("log_retention_days", tr("Log retention (days)", "ログの保存日数"), (1, 365)), ("log_max_mb", tr("Log storage limit (MB)", "ログ容量の上限 (MB)"), (5, 500))):
                field(connection, key, title, value[key], limits)
            self.detect_button = button(tr("Detect", "検出"), self.detect_paths, icon="search", compact=True)
            self.detect_button.setAccessibleName(tr("Detect paths for all clients", "すべてのクライアントのパスを検出"))
            clients = section(tr("Client executable paths", "クライアントの実行ファイルのパス"), self.detect_button)
            for key, profile in owner.service.backend.clients.items():
                name = owner.selection.states[key].display_name if key in owner.selection.states else tr("Codex desktop", "Codex デスクトップ") if key == "codex" else profile.name
                field(clients, "exe:" + key, name, value["client_executables"].get(key, ""))
            QTimer.singleShot(0, self.detect_paths)
        body.addStretch()
        extra = [button(tr("Show actual paths", "実際のパスを表示"), lambda: globals()["paths"](owner), icon="folder")] if paths else []
        self.actions(button(tr("Reset this page", "このページを既定に戻す"), lambda: self.save(True)), *extra, None, button(tr("Cancel", "キャンセル"), self.close), button(tr("Save", "保存"), self.save, primary=True))

    def browse(self, key):
        if self.owner.busy:
            return
        current = Path(self.fields[key].text()) if self.fields[key].text() else self.owner.settings.home
        path = QFileDialog.getExistingDirectory(self, tr("Select the client's installation folder", "クライアントのインストール先を選択"), str(current.parent if current.is_file() else current))
        if path:
            try:
                folder = check_path(Path(path)).resolve()
                if not folder.is_dir():
                    raise ValueError(tr("Choose an existing folder", "存在するフォルダーを選択してください"))
                self.detection_generations[key] = self.detection_generations.get(key, 0) + 1
                self.fields[key].setText(str(folder))
                self.folder_notices[key].setText(tr("Folder selected. Choose Detect to look for the executable.", "フォルダーを選択しました。「検出」を押すと実行ファイルを検索できます。"))
            except (OSError, ValueError, RuntimeError) as exc:
                self.folder_notices[key].setText(str(exc))
            self.folder_notices[key].show()

    def detect_paths(self):
        if self.paths_mode:
            return
        entries = {}
        for key in self.folder_notices:
            generation = self.detection_generations.get(key, 0) + 1
            self.detection_generations[key] = generation
            entries[key] = (generation, self.fields[key].text().strip())
            self.folder_notices[key].setText(tr("Detecting…", "検出しています…"))
            self.folder_notices[key].show()
        task = PathDetection(self.owner.settings.discovery(), dict(self.owner.service.backend.clients), entries)
        task.signals.finished.connect(self.detected)
        QThreadPool.globalInstance().start(task)

    @Slot(object)
    def detected(self, results):
        for key, (generation, original, path, notice) in results.items():
            if generation != self.detection_generations.get(key) or self.fields[key].text().strip() != original:
                continue
            if path and not original:
                self.fields[key].setText(path)
            self.folder_notices[key].setText(notice)

    def save(self, reset=False):
        owner = self.owner
        if owner.busy:
            owner.error(tr("Task in progress", "タスクを実行中です"), tr("Wait for the current maintenance task to finish before saving settings.", "実行中のメンテナンス処理が終わってから設定を保存してください。"))
            return
        try:
            previous = owner.settings.value
            updated = copy.deepcopy(previous)
            for key, control in self.fields.items():
                if key in ENV_KEYS:
                    updated["environment_overrides"][key] = "" if reset else control.text().strip()
                elif key.startswith("exe:"):
                    path = "" if reset else control.text().strip()
                    if path:
                        target = check_path(Path(path))
                        if target.is_dir():
                            find_client_in_folder(target, key[4:])
                        elif not target.is_file():
                            raise ValueError(tr("Executable path does not exist: ", "実行ファイルのパスが見つかりません: ") + path)
                    updated["client_executables"][key[4:]] = path
                else:
                    updated[key] = owner.settings.defaults[key] if reset else control.value() if isinstance(control, StepValue) else control.text().strip()
            owner.settings.save(updated)
            structural = any(updated[key] != previous[key] for key in ("data_dir", "environment_overrides"))
            discovery_changed = updated["client_executables"] != previous["client_executables"]
            if structural:
                owner.reload_service()
            else:
                owner.service.health.timeout = updated["health_timeout"]
                owner.service.log.retention_days = updated["log_retention_days"]
                owner.service.log.max_bytes = updated["log_max_mb"] * 1048576
                if discovery_changed:
                    owner.service.detector.discovery = owner.settings.discovery()
            self.close()
            if structural or discovery_changed:
                owner.scan()
        except Exception as exc:
            owner.error(tr("Settings were not saved", "設定を保存できませんでした"), str(exc))


class Backups(Detail):
    def __init__(self, owner):
        super().__init__(owner, tr("Configuration and recovery", "設定と復元"), (760, 600))
        body = self.scroll()
        body.setSpacing(8)
        records = [item for item in owner.service.backups() if not item.get("batch_id")]
        operations = {"install": tr("Pre-installation backup", "インストール前のバックアップ"), "install_batch": tr("Pre-installation backup", "インストール前のバックアップ"), "backup": tr("Manual backup", "手動バックアップ"), "upgrade": tr("Pre-upgrade backup", "更新前のバックアップ"), "uninstall": tr("Pre-uninstall backup", "アンインストール前のバックアップ"), "repair": tr("Pre-repair backup", "修復前のバックアップ"), "restore": tr("Pre-restore backup", "復元前のバックアップ"), "adopt": tr("Pre-integration backup", "連携前のバックアップ")}
        states = {"committed": tr("Restorable", "復元可能"), "prepared": tr("Restore pending", "復元待ち"), "writing": tr("Restore pending", "復元待ち"), "recovery_required": tr("Check required", "要確認"), "rolled_back": tr("Undone", "取り消し済み")}
        for record in records[:100]:
            item = Card()
            stack = column(item, 0, 6)
            stack.setContentsMargins(18, 14, 14, 14)
            keys = record.get("profiles") or [record["profile_id"]]
            name = "、".join(CLIENT_NAMES.get(key, key) for key in keys)
            tone = "success" if record["state"] == "committed" else "warning" if record["state"] in {"prepared", "writing", "recovery_required"} else "neutral"
            title = row(label(name, "strong", wrap=True), pill(states.get(record["state"], tr("Check required", "要確認")), tone), None)
            when = datetime.fromtimestamp(record.get("time") or 0).strftime("%Y-%m-%d  %H:%M")
            metadata = label(operations.get(record["operation"], tr("Configuration backups", "設定のバックアップ")) + "  ·  " + when, "caption", role="secondary")
            if len(keys) > 1:
                stack.addWidget(title)
                stack.addWidget(metadata)
                choice = QComboBox()
                for key in keys:
                    choice.addItem(CLIENT_NAMES.get(key, key), key)
                stack.addWidget(row(choice, None, button(tr("Restore configuration…", "設定を復元…"), lambda item=record, selected=choice: self.preview(item, selected.currentData()), compact=True)))
            else:
                details = QWidget()
                text = column(details, 0, 4)
                text.addWidget(title)
                text.addWidget(metadata)
                stack.addWidget(row(details, None, button(tr("Restore configuration…", "設定を復元…"), lambda item=record, key=keys[0]: self.preview(item, key), compact=True)))
            body.addWidget(item)
        if not records:
            empty = Card(tone="subtle")
            column(empty, 24, 0).addWidget(label(tr(
                "No backups yet. Backups are created before installation, removal and repair. You can also create one manually.",
                "バックアップはまだありません。インストール、解除、修復の前に自動で作成されます。手動で作成することもできます。",
            ), role="secondary", wrap=True))
            body.addWidget(empty)
        body.addStretch()
        self.actions(button(tr("Create configuration backup", "設定のバックアップを作成"), lambda: Targets(owner, "backup"), icon="backup"), None, button(tr("Close", "閉じる"), self.close))

    def preview(self, item, key):
        owner = self.owner
        if owner.busy:
            return
        if item["state"] in {"prepared", "writing", "recovery_required"}:
            def recover():
                conflicts = owner.service.recover(item["id"])
                return [{"id": item["profile_id"], "ok": not conflicts, "message": tr("Transaction recovered", "処理を復元しました") if not conflicts else tr("Files are in use or were changed by the user. See technical details.", "ファイルが使用中または変更されています。技術情報を確認してください。"), "conflicts": conflicts}]
            from installer.ui.dialogs import Results
            view = {tr("Restore targets", "復元対象"): "、".join(CLIENT_NAMES.get(target, target) for target in (item.get("profiles") or [key])), tr("What will be restored", "復元内容"): tr("Undo the files and settings written by the interrupted operation", "中断した操作で書き込まれたファイルと設定を元に戻します"), tr("How it works", "処理方法"): tr("Later personal changes will be kept. Files that cannot be restored will be listed.", "インストール後の個人設定は保持し、復元できないファイルを一覧に表示します。")}
            Preview(owner, tr("Recover interrupted operation", "中断した操作を復元"), view, lambda: owner.run(recover, lambda results: Results(owner, tr("Recovery result", "復元結果"), results)))
        else:
            owner.run(lambda: owner.service.preview_restore(item["id"], key), lambda plan: Preview(owner, tr("Preview configuration restore", "設定復元のプレビュー"), plan, lambda: owner.run(lambda: owner.service.restore(item["id"], plan["digest"], key))), rescan=False)


class Updates(Detail):
    def __init__(self, owner):
        super().__init__(owner, tr("Check for updates", "更新を確認"), (640, 500))
        self.updater = UpdateService(owner.service.backend.data, owner.version, portable=owner.settings.portable_data is not None)
        self.release = None
        self.pending_release = None
        item = Card()
        status = column(item, 0, 4)
        status.setContentsMargins(18, 16, 18, 16)
        text = QWidget()
        lines = column(text, 0, 4)
        lines.addWidget(label(f"Actilo  ·  {owner.version}", "caption", role="secondary"))
        self.notice = label(tr("Checking for updates…", "更新を確認しています…"), "section", wrap=True)
        lines.addWidget(self.notice)
        lines.addWidget(label(tr("An update automatically synchronizes installed Skill and MCP integrations.", "更新時にインストール済みの Skill と MCP を自動で同期します。"), "caption", role="secondary", wrap=True))
        status.addWidget(row(IconChip("update", 40), text, spacing=14))
        self.body.addWidget(item)
        self.bar = QProgressBar()
        self.bar.setRange(0, 10000)
        self.bar.setTextVisible(False)
        self.bar.hide()
        self.body.addWidget(self.bar)
        owner.progress.valueChanged.connect(self.bar.setValue)
        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(False)
        self.notes.setMinimumHeight(120)
        self.notes.hide()
        self.body.addWidget(self.notes, 1)
        self.body.addStretch()
        self.check_button = button(tr("Check for updates", "更新を確認"), self.check, icon="refresh")
        self.download_button = button(tr("Update and sync", "更新して同期"), self.download, primary=True)
        self.download_button.setEnabled(False)
        self.actions(self.check_button, None, button(tr("Close", "閉じる"), self.close), self.download_button)
        owner.operation_changed.connect(self.controls)
        owner.release_checked.connect(self.checked)
        if owner.update_release:
            self.checked(owner.update_release)
        else:
            self.check()

    def controls(self, *_):
        self.check_button.setEnabled(not self.owner.busy and not self.owner.release_checking)
        if not self.owner.busy:
            self.bar.hide()
        self.download_button.setVisible(bool(self.release and self.release["available"]))
        self.download_button.setEnabled(bool(self.release and self.release["available"]) and not self.owner.busy)
        self.download_button.setText(tr("Download from GitHub", "GitHub からダウンロード") if self.release and self.release.get("kind") == "manual" else tr("Update and sync", "更新して同期"))

    def checked(self, release):
        if not isValid(self):
            return
        self.release = release
        self.notice.setText(tr("Version {0} is available", "バージョン {0} が利用できます", release['latest']) if release["available"] else tr("Up to date · Stable release {0}", "最新です · 安定版 {0}", release['latest']))
        self.notes.setPlainText(release.get("notes", ""))
        self.notes.setVisible(bool(release["available"] and release.get("notes")))
        self.controls()

    def check(self):
        if self.owner.release_checking:
            self.notice.setText(tr("Reading release information…", "リリース情報を取得しています…"))
            return
        def checked(release):
            self.owner.update_release = release
            self.owner.release_checked.emit(release)
        self.notice.setText(tr("Reading and verifying release information…", "リリース情報を取得して検証しています…"))
        if self.owner.run(lambda: self.updater.check(progress=self.owner.service.report), checked, rescan=False, title=tr("Reading and verifying release information", "リリース情報を取得して検証しています")):
            self.bar.show()

    def download(self):
        if not self.release or not self.release.get("available") or self.owner.busy:
            return
        if self.release.get("kind") == "manual":
            from actilo.product import RELEASES
            webbrowser.open(RELEASES)
            return
        self.pending_release = copy.deepcopy(self.release)
        release = self.pending_release
        if self.owner.run(lambda: self.updater.download(release, progress=self.owner.service.report), self.downloaded, rescan=False, title=tr("Downloading the update", "更新をダウンロードしています")):
            self.bar.show()

    def downloaded(self, path):
        owner, release = self.owner, self.pending_release or self.release
        if not getattr(sys, "frozen", False):
            Preview(owner, tr("Update download verified", "更新ファイルを検証しました"), {tr("File", "ファイル"): str(path), tr("Mode", "モード"): tr("Running from source", "ソースから実行中")})
            return
        if owner.busy:
            return
        if release.get("kind") == "installer":
            def work():
                return self.updater.launch_installer(path, release, Path(sys.executable))
        else:
            def work():
                location, nonce = self.updater.prepare(path, release, Path(sys.executable))
                return start_update(location, nonce)
        owner.run(work, lambda _: owner.close(), rescan=False, title=tr("Verifying and launching the update", "更新を検証して起動しています"))


POLICIES = (
    (tr("About", "概要"), "about.html"),
    (tr("Usage policy", "利用方針"), "usage.html"),
    (tr("Privacy policy", "プライバシーポリシー"), "privacy.html"),
    (tr("License", "ライセンス"), "license.html"),
    (tr("Third-party notices", "第三者のライセンス"), "third-party.html"),
    (tr("AI disclaimer", "AI 利用時の免責事項"), "ai-disclaimer.html"),
)


class About(Detail):
    def __init__(self, owner):
        super().__init__(owner, tr("About Actilo", "Actilo について"), (940, 740))
        self.body.addWidget(label("Actilo · " + owner.version, "caption", role="secondary"))
        from installer.release_notes import show_release_notes
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.body.addWidget(self.tabs, 1)
        self.documents = {}
        for title, filename in POLICIES:
            box = QTextBrowser()
            box.setAccessibleName(title)
            box.setOpenExternalLinks(False)
            box.setOpenLinks(False)
            directory = owner.base / "installer/resources/legal"
            if language() == "ja":
                directory /= "ja"
            content = (directory / filename).read_text(encoding="utf-8")
            box.setHtml(content.replace("{{VERSION}}", escape(owner.version)))
            box.anchorClicked.connect(self.open_reference)
            self.documents[title] = box
            self.tabs.addTab(box, title)
        self.actions(button(tr("Project homepage", "プロジェクトのホームページ"), lambda: webbrowser.open(REPOSITORY), icon="link"), button(tr("What's new", "今回の更新"), lambda: show_release_notes(owner), icon="document"), None, button(tr("Close", "閉じる"), self.close))

    def open_reference(self, url):
        notices = {
            "license:mit": (tr("MIT license text", "MIT ライセンスの原文"), "LICENSE.md"),
            "license:qt": (tr("Qt license and rebuild instructions", "Qt のライセンスと再ビルド手順"), "installer/resources/Qt-LICENSES.txt"),
            "license:thirdparty": (tr("Third-party license notices", "第三者のライセンス表示"), "installer/resources/third-party-licenses.txt"),
        }
        if url.toString() in notices:
            title, relative = notices[url.toString()]
            dialog = Detail(self.owner, title, (880, 720))
            text = QTextBrowser()
            text.setPlainText((self.owner.base / relative).read_text(encoding="utf-8"))
            dialog.body.addWidget(text, 1)
            dialog.actions(None, button(tr("Close", "閉じる"), dialog.close))
        elif url.scheme() in {"https", "mailto"}:
            webbrowser.open(url.toString())

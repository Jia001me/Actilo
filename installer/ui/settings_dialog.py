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
    (("外观", "appearance"), ("高级设置", "settings")),
    (("操作审批", "shield"),),
    (("配置与恢复", "restore"), ("安装目录", "folder")),
    (("检查更新", "update"), ("日志与诊断", "document")),
)


class SettingsHub(QDialog):
    """A Fluent menu flyout anchored under the 设置 navigation item."""
    def __init__(self, owner):
        super().__init__(owner, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.owner = owner
        self.setWindowTitle("设置")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        frame = Flyout(self)
        column(self, 0, 0).addWidget(frame)
        body = column(frame, Flyout.MARGIN + 4, 2)
        actions = {"外观": lambda: Appearance(owner), "高级设置": lambda: Preferences(owner), "操作审批": owner.open_operator, "配置与恢复": lambda: Backups(owner),
                   "安装目录": lambda: Preferences(owner, paths=True), "检查更新": lambda: Updates(owner), "日志与诊断": lambda: Diagnostics(owner)}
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
        control = self.controls["检查更新"]
        available = bool(release and release.get("available"))
        control.setNotificationDot(available)
        control.setAccessibleDescription("有新版本可用" if available else "")

    def approval_hint(self, count):
        if not isValid(self):
            return
        control = self.controls["操作审批"]
        control.setEnabled(self.owner.approval_store is not None)
        control.setNotificationDot(count > 0)
        control.setAccessibleDescription(f"{count} 个待审操作" if count else "可提前设置默认审批方式")


class ColorSwatch(QWidget):
    """The chosen log colour as a rounded chip followed by its hex code."""
    def __init__(self, value):
        super().__init__()
        self.value = value
        self.setFixedSize(104, 28)
        self.setAccessibleName("日志自定义颜色")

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
        super().__init__(owner, "外观", (620, 440))
        self.draft = copy.deepcopy(owner.settings.value)
        body = self.scroll()
        body.setSpacing(6)
        self.controls = {}
        for key, title, icon, values in (("theme", "应用主题", "appearance", [("浅色", "light"), ("深色", "dark"), ("跟随系统", "system")]),
                                         ("log_background", "日志背景", "document", [("浅色", "blue"), ("深色", "dark"), ("自定义颜色", "custom")])):
            choice = QComboBox()
            for text, value in values:
                choice.addItem(text, value)
            current = owner.settings.value["theme"] if key == "theme" else owner.settings.value["appearance"][key]
            choice.setCurrentIndex(max(0, choice.findData(current)))
            choice.setFixedWidth(200)
            self.controls[key] = choice
            setting_row(body, icon, title, choice)
        self.swatch = ColorSwatch(self.draft["appearance"]["log_custom_color"])
        self.color_button = button("选择颜色…", self.choose_color, compact=True)
        setting_row(body, "appearance", "日志自定义颜色", self.swatch, self.color_button)
        self.reduced = Switch("减少动画")
        self.reduced.setChecked(owner.settings.value["appearance"]["reduce_motion"])
        motion = Card()
        motion_body = column(motion, 0, 0)
        motion_body.setContentsMargins(16, 10, 14, 10)
        motion_body.addWidget(row(IconChip("refresh", 32), self.reduced, spacing=12))
        body.addWidget(motion)
        body.addStretch()
        self.notice = label("", "caption", role="error", wrap=True)
        self.body.addWidget(self.notice)
        self.actions(None, button("取消", self.close), button("完成", self.save, primary=True))

    def choose_color(self):
        color = QColorDialog.getColor(QColor(self.draft["appearance"]["log_custom_color"]), self, "日志背景颜色")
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
    value = {"共享运行时": str(owner.service.backend.executable)}
    for key, details in owner.settings.path_details().items():
        state = owner.selection.states.get(key)
        value[state.display_name if state else key] = details
    return Preview(owner, "实际安装目录", value)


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
                        raise ValueError("程序路径不存在")
                    results[key] = (generation, original, str(path.resolve()), "已检测 · " + path.name)
                else:
                    results[key] = (generation, original, None, "路径不可用，无法检测" if original else "未安装，无法检测")
            except (OSError, ValueError, RuntimeError) as exc:
                results[key] = (generation, original, None, str(exc))
            self.signals.finished.emit({key: results[key]})


class Preferences(Detail):
    def __init__(self, owner, paths=False):
        self.paths_mode = paths
        super().__init__(owner, "安装目录" if paths else "高级设置", (760, 720))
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
                for item, verb in ((minus, "减少"), (plus, "增加")):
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
                control.setPlaceholderText("自动检测" if key.startswith("exe:") else "默认目录")
                if key.startswith("exe:"):
                    picker = button("添加文件夹", lambda k=key: self.browse(k), icon="folder", compact=True)
                    picker.setAccessibleName("添加文件夹 · " + title)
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
            storage = section("共享数据")
            field(storage, "data_dir", "共享数据目录（备份、日志、收据与运行时）", value["data_dir"])
            self.fields["data_dir"].setEnabled(owner.settings.portable_data is None)
            overrides = section("客户端目录变量")
            for key in sorted(ENV_KEYS):
                field(overrides, key, key, value["environment_overrides"].get(key, ""))
        else:
            connection = section("连接与日志")
            for key, title, limits in (("health_timeout", "连接检查超时（秒）", (5, 180)), ("log_retention_days", "日志保留天数", (1, 365)), ("log_max_mb", "日志总容量上限（MB）", (5, 500))):
                field(connection, key, title, value[key], limits)
            self.detect_button = button("检测", self.detect_paths, icon="search", compact=True)
            self.detect_button.setAccessibleName("检测所有编程端程序路径")
            clients = section("编程端程序路径", self.detect_button)
            for key, profile in owner.service.backend.clients.items():
                name = owner.selection.states[key].display_name if key in owner.selection.states else "Codex 桌面端" if key == "codex" else profile.name
                field(clients, "exe:" + key, name, value["client_executables"].get(key, ""))
            QTimer.singleShot(0, self.detect_paths)
        body.addStretch()
        extra = [button("查看当前实际目录", lambda: globals()["paths"](owner), icon="folder")] if paths else []
        self.actions(button("恢复本页默认", lambda: self.save(True)), *extra, None, button("取消", self.close), button("保存", self.save, primary=True))

    def browse(self, key):
        if self.owner.busy:
            return
        current = Path(self.fields[key].text()) if self.fields[key].text() else self.owner.settings.home
        path = QFileDialog.getExistingDirectory(self, "选择编程端安装文件夹", str(current.parent if current.is_file() else current))
        if path:
            try:
                folder = check_path(Path(path)).resolve()
                if not folder.is_dir():
                    raise ValueError("请选择真实存在的文件夹")
                self.detection_generations[key] = self.detection_generations.get(key, 0) + 1
                self.fields[key].setText(str(folder))
                self.folder_notices[key].setText("已选择文件夹，点击「检测」查找程序")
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
            self.folder_notices[key].setText("正在检测…")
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
            owner.error("任务进行中", "请在当前维护任务结束后保存高级或目录设置。")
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
                            raise ValueError("程序路径不存在：" + path)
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
            owner.error("设置未保存", str(exc))


class Backups(Detail):
    def __init__(self, owner):
        super().__init__(owner, "配置与恢复", (760, 600))
        body = self.scroll()
        body.setSpacing(8)
        records = [item for item in owner.service.backups() if not item.get("batch_id")]
        operations = {"install": "安装前备份", "install_batch": "安装前备份", "backup": "手动备份", "upgrade": "升级前备份", "uninstall": "卸载前备份", "repair": "修复前备份", "restore": "恢复前备份", "adopt": "接入前备份"}
        states = {"committed": "可恢复", "prepared": "待恢复", "writing": "待恢复", "recovery_required": "需检查", "rolled_back": "已撤销"}
        for record in records[:100]:
            item = Card()
            stack = column(item, 0, 6)
            stack.setContentsMargins(18, 14, 14, 14)
            keys = record.get("profiles") or [record["profile_id"]]
            name = "、".join(CLIENT_NAMES.get(key, key) for key in keys)
            tone = "success" if record["state"] == "committed" else "warning" if record["state"] in {"prepared", "writing", "recovery_required"} else "neutral"
            title = row(label(name, "strong", wrap=True), pill(states.get(record["state"], "需检查"), tone), None)
            when = datetime.fromtimestamp(record.get("time") or 0).strftime("%Y-%m-%d  %H:%M")
            metadata = label(operations.get(record["operation"], "配置备份") + "  ·  " + when, "caption", role="secondary")
            if len(keys) > 1:
                stack.addWidget(title)
                stack.addWidget(metadata)
                choice = QComboBox()
                for key in keys:
                    choice.addItem(CLIENT_NAMES.get(key, key), key)
                stack.addWidget(row(choice, None, button("恢复配置…", lambda item=record, selected=choice: self.preview(item, selected.currentData()), compact=True)))
            else:
                details = QWidget()
                text = column(details, 0, 4)
                text.addWidget(title)
                text.addWidget(metadata)
                stack.addWidget(row(details, None, button("恢复配置…", lambda item=record, key=keys[0]: self.preview(item, key), compact=True)))
            body.addWidget(item)
        if not records:
            empty = Card(tone="subtle")
            column(empty, 24, 0).addWidget(label("暂无备份。安装、卸载或修复前会自动创建备份，也可以手动创建。", role="secondary", wrap=True))
            body.addWidget(empty)
        body.addStretch()
        self.actions(button("创建配置备份", lambda: Targets(owner, "backup"), icon="backup"), None, button("关闭", self.close))

    def preview(self, item, key):
        owner = self.owner
        if owner.busy:
            return
        if item["state"] in {"prepared", "writing", "recovery_required"}:
            def recover():
                conflicts = owner.service.recover(item["id"])
                return [{"id": item["profile_id"], "ok": not conflicts, "message": "交易已恢复" if not conflicts else "存在用户修改或文件占用，请查看技术详情", "conflicts": conflicts}]
            from installer.ui.dialogs import Results
            view = {"恢复目标": "、".join(CLIENT_NAMES.get(target, target) for target in (item.get("profiles") or [key])), "恢复内容": "撤回中断操作已写入的文件与配置", "处理方式": "安装后的个人修改会保留，无法恢复的文件会列出"}
            Preview(owner, "恢复中断的操作", view, lambda: owner.run(recover, lambda results: Results(owner, "恢复结果", results)))
        else:
            owner.run(lambda: owner.service.preview_restore(item["id"], key), lambda plan: Preview(owner, "配置恢复预览", plan, lambda: owner.run(lambda: owner.service.restore(item["id"], plan["digest"], key))), rescan=False)


class Updates(Detail):
    def __init__(self, owner):
        super().__init__(owner, "检查更新", (640, 500))
        self.updater = UpdateService(owner.service.backend.data, owner.version, portable=owner.settings.portable_data is not None)
        self.release = None
        self.pending_release = None
        item = Card()
        status = column(item, 0, 4)
        status.setContentsMargins(18, 16, 18, 16)
        text = QWidget()
        lines = column(text, 0, 4)
        lines.addWidget(label(f"Actilo  ·  {owner.version}", "caption", role="secondary"))
        self.notice = label("正在检查更新…", "section", wrap=True)
        lines.addWidget(self.notice)
        lines.addWidget(label("安装新版时，已安装的 Skill 与 MCP 会自动同步。", "caption", role="secondary", wrap=True))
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
        self.check_button = button("检查更新", self.check, icon="refresh")
        self.download_button = button("更新并同步", self.download, primary=True)
        self.download_button.setEnabled(False)
        self.actions(self.check_button, None, button("关闭", self.close), self.download_button)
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
        self.download_button.setText("前往 GitHub 下载" if self.release and self.release.get("kind") == "manual" else "更新并同步")

    def checked(self, release):
        if not isValid(self):
            return
        self.release = release
        self.notice.setText(f"发现新版本 {release['latest']}" if release["available"] else f"当前已是最新版本 · 官方稳定版 {release['latest']}")
        self.notes.setPlainText(release.get("notes", ""))
        self.notes.setVisible(bool(release["available"] and release.get("notes")))
        self.controls()

    def check(self):
        if self.owner.release_checking:
            self.notice.setText("正在读取官方更新信息…")
            return
        def checked(release):
            self.owner.update_release = release
            self.owner.release_checked.emit(release)
        self.notice.setText("正在读取并校验官方版本…")
        if self.owner.run(lambda: self.updater.check(progress=self.owner.service.report), checked, rescan=False, title="正在读取并校验官方版本信息"):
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
        if self.owner.run(lambda: self.updater.download(release, progress=self.owner.service.report), self.downloaded, rescan=False, title="正在下载官方更新"):
            self.bar.show()

    def downloaded(self, path):
        owner, release = self.owner, self.pending_release or self.release
        if not getattr(sys, "frozen", False):
            Preview(owner, "更新下载已校验", {"文件": str(path), "模式": "源码运行"})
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
        owner.run(work, lambda _: owner.close(), rescan=False, title="正在校验并启动更新")


POLICIES = (
    ("关于软件", "about.html"),
    ("使用政策", "usage.html"),
    ("隐私政策", "privacy.html"),
    ("许可证", "license.html"),
    ("第三方声明", "third-party.html"),
    ("AI使用免责声明", "ai-disclaimer.html"),
)


class About(Detail):
    def __init__(self, owner):
        super().__init__(owner, "关于 Actilo", (940, 740))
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
            content = (owner.base / "installer/resources/legal" / filename).read_text(encoding="utf-8")
            box.setHtml(content.replace("{{VERSION}}", escape(owner.version)))
            box.anchorClicked.connect(self.open_reference)
            self.documents[title] = box
            self.tabs.addTab(box, title)
        self.actions(button("项目主页", lambda: webbrowser.open(REPOSITORY), icon="link"), button("本次重大更新 / 更新日志", lambda: show_release_notes(owner), icon="document"), None, button("关闭", self.close))

    def open_reference(self, url):
        notices = {
            "license:mit": ("MIT 许可证原文", "LICENSE.md"),
            "license:qt": ("Qt 许可与重建说明", "installer/resources/Qt-LICENSES.txt"),
            "license:thirdparty": ("第三方许可汇编", "installer/resources/third-party-licenses.txt"),
        }
        if url.toString() in notices:
            title, relative = notices[url.toString()]
            dialog = Detail(self.owner, title, (880, 720))
            text = QTextBrowser()
            text.setPlainText((self.owner.base / relative).read_text(encoding="utf-8"))
            dialog.body.addWidget(text, 1)
            dialog.actions(None, button("关闭", dialog.close))
        elif url.scheme() in {"https", "mailto"}:
            webbrowser.open(url.toString())

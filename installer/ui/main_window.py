"""Qt manager: fixed workspace and one bounded background operation at a time."""
from __future__ import annotations

import json
import queue
import threading
import traceback

from PySide6.QtCore import Qt, QSize, QTimer, QVariantAnimation, QEasingCurve, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QAbstractButton, QLabel, QMainWindow, QWidget, QApplication, QScrollArea, QFrame

from installer.i18n import tr
from installer.diagnostics import EventLog
from installer.health import HealthChecker
from installer.models import SelectionModel, IntegrationStatus, Presence
from installer.operations import InstallerService
from installer.progress import TaskProgress, segment
from installer.ui.log_view import LogView
from installer.ui.controls import NavigationButton
from installer.ui.client_list import ClientList
from installer.ui.overview import MetricTile
from installer.ui.theme import Card, Theme, backdrop, button, column, divider, label, notice, pill, row
from installer.ui.workspace import ActionBar, Workspace
from installer.ui.task_strip import TaskStrip
from actilo.product import NAME


class MainWindow(QMainWindow):
    release_checked = Signal(object)
    approvals_changed = Signal(int)
    operation_changed = Signal(bool)

    def __init__(self, base, settings, executable, *, service=None, approval_store=None, wake_path=None, wake_signal=None, auto_scan=True):
        super().__init__()
        self.base, self.settings, self.source_executable = base, settings, executable
        self.manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
        self.version = self.manifest["version"]
        self.theme = Theme(settings, base)
        self.theme.apply()
        self.events, self.busy, self.selection = queue.Queue(), False, SelectionModel()
        self.close_requested = False
        self.service = service
        self.approval_store, self.wake_path = approval_store, wake_path
        self.wake_signal, self.review_pending = wake_signal, False
        self.operator_window, self.known_requests, self.dialogs = None, set(), []
        self.pending_approvals = 0
        self.update_release = None
        self.install_cancel = None
        self.undo_transaction = None
        self.operator_checking = False
        self.release_checking = False
        self.task_progress = TaskProgress()
        self.reload_service(initial=True)
        mode = tr("Local preview", "ローカルプレビュー") if executable.name.lower() == "actilo-preview.exe" else tr("Portable", "ポータブル版") if settings.portable_data else ""
        self.setWindowTitle(f"{NAME}  v{self.version}" + (" · " + mode if mode else ""))
        self.setWindowIcon(QIcon(str(base / "installer/resources/actilo.ico")))
        available = self.screen().availableGeometry()
        self.resize(min(1120, available.width() - 30), min(780, available.height() - 45))
        self.setMinimumSize(min(680, available.width() - 30), min(520, available.height() - 45))
        root = QWidget()
        self.setCentralWidget(root)
        layout = column(root, 0, 0)
        from installer.ui.settings_dialog import About, SettingsHub
        self.settings_button = NavigationButton(tr("Settings", "設定"), lambda: SettingsHub(self), self.theme.icon("settings"))
        self.about_button = NavigationButton(tr("About", "概要"), lambda: About(self), self.theme.icon("info"))
        self.settings_button.setProperty("iconName", "settings")
        self.about_button.setProperty("iconName", "info")
        brand = QLabel()
        brand.setPixmap(self.windowIcon().pixmap(QSize(26, 26), self.devicePixelRatioF()))
        brand.setFixedSize(26, 26)
        brand.setScaledContents(True)
        title = label(NAME, "title", selectable=False)
        badges = [pill(f"v{self.version}", "accent")] + ([pill(mode, "neutral")] if mode else [])
        self.top_bar = row(brand, title, *badges, None, self.settings_button, self.about_button, spacing=10)
        self.top_bar.layout().setContentsMargins(20, 12, 14, 8)
        layout.addWidget(self.top_bar)
        from actilo.infrastructure.execution_security import require_standard, ExecutionDenied
        try:
            require_standard()
        except ExecutionDenied:
            warning = notice(tr("Actilo is elevated. AI actions are blocked. Restart Actilo and the client as an ordinary user.", "Actilo は昇格しています。AI 操作は実行できません。クライアントと Actilo を通常の権限で起動し直してください。"), "warning")
            holder = QWidget()
            column(holder, 0, 0).setContentsMargins(16, 0, 16, 8)
            holder.layout().addWidget(warning)
            layout.addWidget(holder)
        self.workspace = Workspace(self)
        self.workspace_scroll = QScrollArea()
        self.workspace_scroll.setWidgetResizable(True)
        self.workspace_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.workspace_scroll.setWidget(self.workspace)
        layout.addWidget(self.workspace_scroll, 1)
        self.footer_host = QWidget()
        column(self.footer_host, 0, 0).setContentsMargins(16, 0, 16, 14)
        self.footer_host.hide()
        layout.addWidget(self.footer_host)

        left = QWidget()
        left_body = column(left, 0, 0)
        left_body.setContentsMargins(10, 0, 10, 10)
        self.selector = ClientList(left, self.selection, self.selection_changed)
        left_body.addWidget(self.selector, 1)
        left_body.addSpacing(6)
        left_body.addWidget(divider())
        left_body.addSpacing(6)
        self.paths_button = button(tr("View installation paths", "インストール先を表示"), self.show_paths, icon="folder", subtle=True)
        self.paths_button.setContentAlignment(Qt.AlignmentFlag.AlignLeft)
        left_body.addWidget(self.paths_button)
        self.workspace.add("targets", tr("Clients", "クライアント"), left, trailing=self.selector.tools)

        right = QWidget()
        right.setMinimumSize(510, 300)
        right_body = column(right, 0, 12)
        from installer.ui.dialogs import Targets
        tiles = (("clients", tr("Clients", "クライアント"), "apps", tr("Installation status", "インストール状態"), "search", lambda: self.scan(details=True)),
                 ("mcp", tr("MCP connection", "MCP 接続"), "plug", tr("Verify MCP connection", "MCP 接続を検証"), "link", lambda: Targets(self, "verify")),
                 ("skill", "Skill", "skill", tr("Smart repair", "スマート修復"), "repair", lambda: Targets(self, "repair")))
        self.tiles = {key: MetricTile(title, icon, text, action_icon, callback) for key, title, icon, text, action_icon, callback in tiles}
        self.tiles["clients"].set_value("–", tr("Detecting", "検出中"))
        self.tiles["skill"].set_value("–", tr("Detecting", "検出中"))
        self.tiles["mcp"].set_value(tr("Unverified", "未検証"), role="secondary")
        overview = row(*(self.tiles[key] for key in ("clients", "skill", "mcp")), spacing=12)
        right_body.addWidget(overview)
        self.action_buttons = [self.tiles[key].action for key in ("clients", "mcp", "skill")]
        log_card = Card()
        log_body = column(log_card, 0, 0)
        log_body.setContentsMargins(18, 12, 12, 14)
        self.task_strip = TaskStrip()
        self.progress = self.task_strip.bar
        self.status_label, self.percent_label = self.task_strip.status, self.task_strip.percent
        self.logs = LogView()
        self.undo_button = button(tr("Undo", "取り消す"), self.undo_install, icon="restore", compact=True, subtle=True)
        log_tools = row(self.undo_button, button(tr("Copy", "コピー"), self.logs.copy_all, icon="copy", compact=True, subtle=True), button(tr("Clear log", "ログを消去"), self.logs.clear, icon="delete", compact=True, subtle=True), spacing=2)
        log_body.addWidget(row(label(tr("Installation log", "インストールログ"), "section", selectable=False), None, log_tools))
        log_body.addSpacing(4)
        task_holder = QWidget()
        column(task_holder, 0, 0).setContentsMargins(0, 0, 6, 0)
        task_holder.layout().addWidget(self.task_strip)
        log_body.addWidget(task_holder)
        log_wrap = QWidget()
        column(log_wrap, 0, 0).setContentsMargins(0, 0, 6, 0)
        log_wrap.layout().addWidget(self.logs)
        log_body.addWidget(log_wrap, 1)
        right_body.addWidget(log_card, 1)
        self.workspace.add("maintenance", tr("Setup and maintenance", "セットアップとメンテナンス"), right)

        self.selection_title = label(tr("No clients selected", "クライアントが選択されていません"), "strong", selectable=False)
        self.selection_detail = label(tr("Select clients to install", "インストールするクライアントを選択してください"), "caption", role="secondary", selectable=False)
        summary = QWidget()
        summary_body = column(summary, 0, 1)
        summary_body.addStretch()
        summary_body.addWidget(self.selection_title)
        summary_body.addWidget(self.selection_detail)
        summary_body.addStretch()
        self.install_button = button(tr("Install Skill + MCP", "Skill + MCP をインストール"), self.install, primary=True)
        self.uninstall_button = button(tr("Uninstall Skill + MCP", "Skill + MCP をアンインストール"), lambda: Targets(self, "uninstall"))
        for control in (self.uninstall_button, self.install_button):
            control.ensurePolished()
        footer = ActionBar(summary, self.uninstall_button, self.install_button)
        self.workspace.add("actions", tr("Installation actions", "インストール操作"), footer)
        self.workspace.follow_viewport(self.workspace_scroll.viewport())
        self.progress_animation = QVariantAnimation(self)
        self.progress_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.progress_animation.valueChanged.connect(self._animate_progress)
        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self.poll)
        self.poll_timer.start(250)
        self.operator_timer = QTimer(self)
        self.operator_timer.timeout.connect(self.poll_operator)
        self.operator_timer.start(1500)
        self.scan_timer = QTimer(self)
        self.scan_timer.setSingleShot(True)
        self.scan_timer.timeout.connect(self.startup_sync)
        if auto_scan:
            self.scan_timer.start(150)
            if service is None:
                QTimer.singleShot(2000, self.check_update_hint)
        self.update_controls()
        QTimer.singleShot(0, lambda: self.workspace.load(settings.value.get("layout", {})))
        QApplication.styleHints().colorSchemeChanged.connect(self.system_theme_changed)

    def showEvent(self, event):
        super().showEvent(event)
        backdrop(self, self.theme.mode == "dark")

    def reload_service(self, initial=False):
        if initial and self.service:
            self.service.log.callback = lambda event: self.events.put(("log", event))
            return
        backend = self.settings.backend(self.base / "skills/actilo", self.source_executable)
        value = self.settings.value
        log = EventLog(backend.data, self.settings.home, self.version, emit=lambda event: self.events.put(("log", event)), retention_days=value["log_retention_days"], max_bytes=value["log_max_mb"] * 1048576)
        self.service = InstallerService(backend, self.manifest, discovery=self.settings.discovery(), log=log, health=HealthChecker(self.manifest, value["health_timeout"]))

    def apply_appearance(self):
        from installer.ui.button import Button
        self.theme.apply()
        self.logs.apply_appearance()
        for widget in QApplication.allWidgets():
            if isinstance(widget, Button):
                widget.refresh_appearance()
            if isinstance(widget, QAbstractButton) and widget.property("iconName"):
                widget.setIcon(self.theme.icon(widget.property("iconName")))
            widget.update()
        if self.theme.appearance["reduce_motion"] and self.progress_animation.state() == QVariantAnimation.State.Running:
            self.progress_animation.stop()
            self._animate_progress(round(self.task_progress.fraction * 10000))

    def system_theme_changed(self, *_):
        if self.settings.value["theme"] == "system":
            self.apply_appearance()

    def run(self, work, done=None, *, rescan=True, title=tr("Running maintenance", "メンテナンスを実行しています"), show_progress=True):
        if self.busy:
            return False
        self.busy = True
        self.poll_timer.setInterval(30)
        self.operation_changed.emit(True)
        self.task_strip.begin(show_progress)
        self.task_progress = TaskProgress(message=title)
        self.progress_animation.stop()
        self._animate_progress(0)
        self.status_label.setText(title)
        self.update_controls()
        service = self.service

        def report(fraction, message):
            self.events.put(("progress", (fraction, message)))

        def worker():
            try:
                service.progress = segment(report, 0, 0.9 if rescan else 0.99)
                value = work()
                states = None
                if rescan:
                    report(0.9, tr("Checking final installation state", "インストール後の状態を確認しています"))
                    service.progress = segment(report, 0.9, 0.99)
                    states = service.inspect_all()
                self.events.put(("history", service.latest_install()))
                outcome = ("done", (value, states, done))
            except Exception as exc:
                outcome = ("error", str(exc))
                try:
                    service.log.emit("operation", tr("Operation incomplete", "操作は未完了です"), level="ERROR", error_code=getattr(exc, "code", type(exc).__name__), detail=str(exc), traceback=traceback.format_exc())
                except OSError:
                    pass  # A full/unavailable log disk must not strand the UI as busy.
            finally:
                service.progress = None
            # Publish completion only after releasing the old progress observer;
            # a callback may immediately start the next task on this same service.
            self.events.put(outcome)
        self.worker = threading.Thread(target=worker, daemon=True, name="manager-operation")
        self.worker.start()
        return True

    def _animate_progress(self, value):
        self.progress.setValue(int(value))
        self.percent_label.setText(f"{100 if int(value) == 10000 else min(99, int(value) // 100)}%")

    def render_progress(self):
        target = round(self.task_progress.fraction * 10000)
        self.progress_animation.stop()
        if self.theme.appearance["reduce_motion"]:
            self._animate_progress(target)
        else:
            self.progress_animation.setStartValue(self.progress.value())
            self.progress_animation.setEndValue(target)
            self.progress_animation.setDuration(260)
            self.progress_animation.start()
        self.status_label.setText((tr("Closing safely · ", "安全に終了しています · ") if self.close_requested else "") + self.task_progress.message)

    def poll(self):
        self.poll_activation()
        logs, progress_changed = [], False
        for _ in range(160):
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                logs.append(value)
            elif kind == "update_hint":
                self.release_checking = False
                self.update_release = value
                if value:
                    self.release_checked.emit(value)
            elif kind == "history":
                self.undo_transaction = value
            elif kind == "operator":
                self.operator_checking = False
                pending = value
                new = pending - self.known_requests
                if new or self.review_pending and pending:
                    self.open_operator(sorted(new or pending)[0])
                self.review_pending = False
                self.known_requests = pending
                if self.pending_approvals != len(pending):
                    self.pending_approvals = len(pending)
                    self.approvals_changed.emit(self.pending_approvals)
            elif kind == "progress":
                self.task_progress.advance(*value)
                progress_changed = True
            elif kind in {"done", "error"}:
                self.busy = False
                self.poll_timer.setInterval(250)
                self.operation_changed.emit(False)
                self.install_cancel = None
                if kind == "error":
                    self.close_requested = False
                    self.task_progress.complete(False)
                    self.task_strip.complete(False)
                    self.error(tr("Operation incomplete", "操作は未完了です"), value)
                else:
                    result, states, callback = value
                    cancelled = isinstance(result, list) and bool(result) and all(isinstance(item, dict) and item.get("cancelled") for item in result)
                    failed = result is False or isinstance(result, list) and any(isinstance(item, dict) and item.get("ok") is False and not item.get("cancelled") for item in result)
                    if failed:
                        self.close_requested = False
                    self.task_progress.complete(not failed)
                    if cancelled:
                        self.task_progress.message = tr("Installation undone. Original files and settings were restored.", "インストールを取り消して元のファイルと設定を復元しました。")
                    self.task_strip.complete(not failed)
                    if states is not None:
                        self.accept_states(states)
                    self.render_status()
                    if callback:
                        try:
                            callback(result)
                        except Exception as exc:
                            self.error(tr("Could not open results", "結果画面を開けませんでした"), str(exc))
                self.update_controls()
                if self.close_requested and not self.busy:
                    QTimer.singleShot(0, self.close)
                progress_changed = True
        if logs:
            self.logs.append_rows(logs)
        if progress_changed:
            self.render_progress()

    def scan(self, details=False, *, quiet=False):
        def work():
            if (self.service.backend.data / "cleanup-pending.json").exists():
                try:
                    self.service.process_pending_cleanup()
                except Exception as exc:
                    self.service.log.emit("cleanup", tr("Deferred cleanup is still pending. The runtime was kept.", "後で行う整理が完了していません。ランタイムは保持されています。"), level="WARNING", detail=str(exc))
            states = self.service.inspect_all()
            self.service.log.emit("scan", tr("Installation check complete", "インストール状態の確認が完了しました"), level="SUCCESS")
            return states
        def done(states):
            self.accept_states(states)
            if details:
                from installer.ui.dialogs import StatusDialog
                StatusDialog(self)
        return self.run(work, done, rescan=False, title=tr("Checking each client, Skill and MCP connection", "クライアント、Skill、MCP を確認しています"), show_progress=not quiet)

    def startup_sync(self):
        return self.run(self.service.synchronize_installed, rescan=True,
                        title=tr("Verifying and synchronizing installed integrations", "インストール済みの連携を確認して同期しています"), show_progress=False)

    def check_update_hint(self):
        if self.release_checking or self.update_release is not None:
            return
        self.release_checking = True
        from installer.updates import UpdateService
        updater = UpdateService(self.service.backend.data, self.version, portable=self.settings.portable_data is not None)
        def check():
            try:
                self.events.put(("update_hint", updater.check()))
            except Exception:
                self.events.put(("update_hint", None))
        threading.Thread(target=check, daemon=True, name="release-hint").start()

    def accept_states(self, states):
        if not any(state.receipt_valid for state in states.values()):
            self.undo_transaction = None
        self.selection.refresh(states)
        self.selector.refresh()
        self.render_status()
        self.update_controls()

    def render_status(self):
        states = self.selection.states
        detected = sum(s.presence == Presence.DETECTED for s in states.values())
        installed = sum(s.status == IntegrationStatus.INSTALLED_MANAGED for s in states.values())
        self.tiles["clients"].set_value(str(detected), tr("/ {0} detected", "/ {0} 件を検出", len(states)))
        self.tiles["skill"].set_value(str(installed), tr("installed", "件インストール済み"))
        results = list(self.service.health_results.values())
        latest = max(results, key=lambda value: value["checked_at"]) if results else None
        if latest:
            self.tiles["mcp"].set_value(tr("Passed", "成功") if latest["ok"] else tr("Failed", "失敗"), tr("Last check", "前回の確認"), role="success" if latest["ok"] else "error")
        else:
            self.tiles["mcp"].set_value(tr("Unverified", "未検証"), "", role="secondary")

    def render_selection(self):
        names = [self.selection.states[key].display_name for key in sorted(self.selection.selected) if key in self.selection.states]
        self.selection_title.setText(tr("Clients selected: {0}", "選択中のクライアント {0} 件", len(names)) if names else tr("No clients selected", "クライアントが選択されていません"))
        detail = "、".join(names) if names else tr("Select clients to install", "インストールするクライアントを選択してください")
        self.selection_detail.setText(self.selection_detail.fontMetrics().elidedText(detail, Qt.TextElideMode.ElideRight, 260))
        self.selection_detail.setToolTip("、".join(names))

    def selection_changed(self):
        self.selector.refresh()
        self.update_controls()

    def update_controls(self):
        self.undo_button.setEnabled((self.install_cancel is not None and not self.install_cancel.is_set()) if self.busy else self.undo_transaction is not None)
        self.undo_button.setText(tr("Undoing…", "取り消しています…") if self.install_cancel is not None and self.install_cancel.is_set() else tr("Undo", "取り消す"))
        self.install_button.setEnabled(bool(self.selection.selected) and not self.busy)
        self.uninstall_button.setEnabled(not self.busy and any(state.receipt_valid for state in self.selection.states.values()))
        for widget in self.action_buttons:
            widget.setEnabled(not self.busy)
        self.selector.setEnabled(not self.busy)
        self.render_selection()

    def install(self):
        if self.busy or not self.selection.selected:
            return
        ids = sorted(self.selection.selected)
        from installer.ui.dialogs import Preview
        self.run(lambda: self.service.preview("install", ids), lambda plan: Preview(self, tr("Confirm Skill + MCP installation", "Skill + MCP のインストールを確認"), plan, lambda: self.start_install(ids, plan["digest"])), rescan=False, title=tr("Checking the installation preview", "インストールのプレビューを確認しています"))

    def start_install(self, ids, digest):
        if self.busy:
            return
        cancel = threading.Event()
        self.install_cancel = cancel
        def finished(results):
            from installer.ui.dialogs import Results
            batch_id = next((row.get("batch_id") for row in results if row.get("ok")), None)
            if cancel.is_set() and batch_id:
                # The click can land after worker commit but before its UI event.
                def undo():
                    plan = self.service.preview_undo_install(batch_id)
                    return self.service.undo_install(batch_id, plan["digest"])
                self.run(undo, lambda rows: Results(self, tr("Undo installation result", "インストールの取り消し結果"), rows), title=tr("Undoing the installation that just finished", "直前のインストールを取り消しています"))
            elif any(not row.get("ok") for row in results):
                Results(self, tr("Installation results", "インストール結果"), results)
        self.run(lambda: self.service.install_targets(ids, digest=digest, cancel=cancel), finished, title=tr("Installing the Skill and MCP", "Skill と MCP をインストールしています"))

    def undo_install(self):
        if self.busy:
            if self.install_cancel is not None:
                self.install_cancel.set()
                self.status_label.setText(tr("Stopping installation and restoring snapshots…", "インストールを中止し、スナップショットを復元しています…"))
                self.update_controls()
            return
        transaction = self.undo_transaction
        if transaction is None:
            return
        from installer.ui.dialogs import Preview, Results
        def preview(plan):
            Preview(self, tr("Undo last installation", "前回のインストールを取り消す"), plan, lambda: self.run(lambda: self.service.undo_install(transaction, plan["digest"]), lambda rows: Results(self, tr("Undo installation result", "インストールの取り消し結果"), rows), title=tr("Restoring pre-installation files and settings", "インストール前のファイルと設定を復元しています")))
        self.run(lambda: self.service.preview_undo_install(transaction), preview, rescan=False, title=tr("Checking for an installation that can be undone", "取り消せるインストールを確認しています"))

    def show_paths(self):
        from installer.ui.settings_dialog import paths
        paths(self)

    def open_operator(self, request_id=None):
        if not self.approval_store:
            return
        if request_id:
            from actilo.infrastructure.trust import TrustStore

            if TrustStore(self.approval_store.directory).automatic():
                self.approval_store.dismiss_automatic()
                return  # Ignore a delayed review notification already covered by the preference.
        from installer.ui.operator_dialog import OperatorCenter
        if self.operator_window and self.operator_window.isVisible():
            if request_id is None:
                self.operator_window.enable_defaults()
            self.operator_window.request_id = request_id or self.operator_window.request_id
            self.operator_window.refresh()
            self.operator_window.raise_()
            self.operator_window.activateWindow()
        else:
            self.operator_window = OperatorCenter(self, self.approval_store, request_id)
        self._alert_operator()

    def _alert_operator(self):
        """Flash the taskbar button: Windows often keeps a window started by a background
        process behind others, and AI input stays paused until the review is answered."""
        try:
            from PySide6.QtWidgets import QApplication

            if self.operator_window is not None:
                QApplication.alert(self.operator_window, 0)
        except Exception:  # noqa: BLE001 -- a missing flash must never break the review
            pass

    def poll_activation(self):
        activation = self.wake_signal() if self.wake_signal else None
        if activation:
            self.showNormal()
            self.raise_()
            self.activateWindow()
            if activation == "review":
                # The signed approval store carries request details. Wake
                # events carry no commands, paths or authorization grants.
                self.review_pending = True

    def poll_operator(self):
        self.poll_activation()
        try:
            # Read a notification left by an older launcher, but new launches
            # exclusively use native events and never contend on this file.
            if self.wake_path and self.wake_path.exists():
                wake = json.loads(self.wake_path.read_text(encoding="utf-8"))
                self.wake_path.unlink()
                if wake.get("request_id"):
                    self.open_operator(wake["request_id"])
                else:
                    self.showNormal()
                    self.raise_()
                    self.activateWindow()
        except (OSError, ValueError, KeyError):
            pass
        # A stale or locked legacy notification cannot starve signed requests.
        if self.approval_store and not self.operator_checking:
            self.operator_checking = True
            store = self.approval_store
            def read_pending():
                try:
                    store.dismiss_automatic()
                    pending = {item["request_id"] for item in store.pending() if not item["approved"]}
                except (OSError, ValueError, KeyError):
                    pending = self.known_requests.copy()
                self.events.put(("operator", pending))
            threading.Thread(target=read_pending, daemon=True, name="manager-approval-check").start()

    def error(self, title, message):
        from installer.ui.dialogs import Preview
        return Preview(self, title, {tr("Issue", "問題"): message})

    def closeEvent(self, event):
        if self.busy:
            # Keep the original close request without a nested modal event loop.
            # Completion (including a chained rollback) closes us exactly once.
            self.close_requested = True
            self.render_progress()
            event.ignore()
            return
        self.close_requested = False
        try:
            self.settings.save({**self.settings.value, "layout": self.workspace.snapshot()})
        except Exception as exc:
            self.error(tr("Layout was not saved", "レイアウトを保存できませんでした"), str(exc))
            event.ignore()
            return
        self.poll_timer.stop()
        self.scan_timer.stop()
        self.operator_timer.stop()
        for dialog in list(self.dialogs):
            dialog.close()
        event.accept()

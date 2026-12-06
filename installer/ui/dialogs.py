"""Readable maintenance sheets; raw details remain optional and previews stay immutable."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QButtonGroup, QDialog, QFileDialog, QFrame, QLineEdit, QPlainTextEdit, QScrollArea, QWidget, QSizePolicy, QLayout, QStyle

from installer.i18n import tr
from installer.models import IntegrationStatus
from installer.ui.client_list import status_tone
from installer.ui.controls import CheckBox
from installer.ui.theme import Card, backdrop, button, column, label, notice, pill, row

NAMES = {"install": tr("Install Skill + MCP", "Skill + MCP をインストール"), "uninstall": tr("Uninstall Skill + MCP", "Skill + MCP をアンインストール"), "repair": tr("Smart repair", "スマート修復"), "verify": tr("Verify MCP connection", "MCP 接続を検証"), "backup": tr("Back up settings", "設定をバックアップ"), "adopt": tr("Adopt external integration", "外部連携を引き継ぐ"), "upgrade": tr("Upgrade installed components", "インストール済みのコンポーネントを更新")}
CLIENT_NAMES = {"claude": "Claude Code", "codex": tr("Codex desktop", "Codex デスクトップ"), "deepseek": "DeepSeek Harness", "opencode": "OpenCode", "gemini": "Gemini CLI", "zcode": "Zcode", "trae": "Trae"}
PROBLEMS = {"INCOMPLETE_INTEGRATION": tr("Incomplete integration", "連携が未完了です"), "MANAGED_FILE_MODIFIED": tr("Managed files were modified", "管理対象のファイルが変更されています"), "MCP_ENTRY_MODIFIED": tr("The MCP configuration differs from the receipt", "MCP 設定が連携記録と異なります"), "RUNTIME_MISSING": tr("Runtime missing", "ランタイムがありません"), "RUNTIME_HASH_MISMATCH": tr("Runtime verification mismatch", "ランタイムの検証結果が一致しません"), "LEGACY_RECEIPT": tr("Legacy receipt", "旧版の連携記録"), "VERSION_DIFFERS": tr("Integration version mismatch", "連携のバージョンが異なります"), "CONFIG_OR_RECEIPT_INVALID": tr("Invalid configuration or receipt", "設定または連携記録が無効です"), "SCAN_FAILED": tr("Could not read the state", "状態を読み取れませんでした")}


class Detail(QDialog):
    """Fluent content dialog: title, scrollable body and a tinted command footer."""
    def __init__(self, owner, title, size=(780, 590), *, show=True):
        super().__init__(owner)
        self.owner = owner
        self.setWindowTitle(title)
        self.setWindowIcon(owner.windowIcon())
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        available = self.screen().availableGeometry()
        self.resize(min(size[0], available.width() - 35), min(size[1], available.height() - 65))
        self.setMinimumSize(min(520, available.width() - 35), min(320, available.height() - 65))
        root = column(self, 0, 0)
        self.heading = label(title, "title", selectable=False)
        self.heading.setContentsMargins(24, 20, 24, 2)
        root.addWidget(self.heading)
        holder = QWidget()
        self.body = column(holder, 0, 12)
        self.body.setContentsMargins(24, 12, 24, 18)
        root.addWidget(holder, 1)
        self.footer = None
        owner.dialogs.append(self)
        self.finished.connect(lambda _: owner.dialogs.remove(self) if self in owner.dialogs else None)
        if show:
            self.show()
            backdrop(self, owner.theme.mode == "dark")

    def scroll(self):
        scroll, content = QScrollArea(), QWidget()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body.addWidget(scroll, 1)
        scroll.setWidget(content)
        layout = column(content, 0, 10)
        layout.setContentsMargins(0, 0, 4, 2)
        return layout

    def actions(self, *items):
        """Commands live in the footer; None pushes the following items to the right."""
        if self.footer is None:
            self.footer = QFrame()
            self.footer.setObjectName("dialog-footer")
            column(self.footer, 0, 0).setContentsMargins(24, 14, 24, 14)
            self.layout().addWidget(self.footer)
        self.footer.layout().addWidget(row(*items))
        return self.footer


def text_box(parent, value):
    box = QPlainTextEdit()
    box.setReadOnly(True)
    box.setProperty("details", True)
    box.setPlainText(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2))
    parent.addWidget(box, 1)
    return box


class DetailsText(QPlainTextEdit):
    """Keep wheel events inside this detail panel, including at either boundary."""
    def wheelEvent(self, event):
        super().wheelEvent(event)
        event.accept()


def disclosure(layout, title, text):
    """A Fluent expander: a full-width header that reveals read-only technical details."""
    layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
    control = button(title, compact=True)
    control.setProperty("detailToggle", True)
    control.setProperty("expander", True)
    control.setContentAlignment(Qt.AlignmentFlag.AlignLeft)
    control.setCheckable(True)
    control.setFixedHeight(44)
    box = DetailsText()
    box.setReadOnly(True)
    box.setProperty("details", True)
    box.setPlainText(text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, indent=2))
    box.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
    box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    box.ensurePolished()
    margins = box.contentsMargins()
    chrome = margins.top() + margins.bottom() + round(box.document().documentMargin() * 2)
    chrome += box.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent)
    box.setFixedHeight(min(220, max(64, box.document().blockCount() * box.fontMetrics().lineSpacing() + chrome)))
    box.hide()
    control.toggled.connect(box.setVisible)
    control.toggled.connect(lambda _: control.update())
    layout.addWidget(control)
    layout.addWidget(box)
    return box


def fact(layout, title, value, role=None):
    block = QWidget()
    body = column(block, 0, 2)
    body.addWidget(label(title, "caption", role="secondary"))
    body.addWidget(label(str(value), role=role, wrap=True))
    layout.addWidget(block)


def path_field(layout, title, path):
    layout.addWidget(label(title, "caption", role="secondary"))
    field = QLineEdit(str(path))
    field.setReadOnly(True)
    field.setCursorPosition(0)
    field.setAccessibleName(title)
    layout.addWidget(field)


def card(layout, margin=18, spacing=10, **options):
    item = Card(**options)
    stack = column(item, margin, spacing)
    stack.setContentsMargins(margin, margin - 4, margin, margin - 2)
    layout.addWidget(item)
    return item, stack


class Preview(Detail):
    def __init__(self, owner, title, plan, apply=None):
        height = min(720, 400 + len(plan["targets"]) * 96) if isinstance(plan, dict) and isinstance(plan.get("targets"), list) else 540
        if isinstance(plan, dict) and plan.get("operation") == "undo_install":
            height = min(680, 380 + len(plan["profiles"]) * 64)
        super().__init__(owner, title, (760, height))
        content = self.scroll()
        if isinstance(plan, dict) and "targets" in plan and isinstance(plan["targets"], list):
            operation = plan["operation"]
            summaries = {"install": tr("Install the Skill and MCP connection", "Skill と MCP 接続をインストール"), "upgrade": tr("Update the Skill, MCP connection and shared service", "Skill、MCP 接続、共有サービスを更新"), "repair": tr("Repair the Skill, MCP connection and service", "Skill、MCP 接続、サービスを修復"), "uninstall": tr("Remove the Skill and MCP connection installed by this manager", "この管理画面でインストールした Skill と MCP 接続を削除"), "adopt": tr("Manage the existing integration", "既存の連携を管理対象に追加")}
            _, group = card(content, tone="selected")
            group.addWidget(row(label(NAMES.get(operation, operation), "section"), None, pill("v" + plan["version"], "accent")))
            group.addWidget(label(summaries.get(operation, NAMES.get(operation, operation)) + tr(" · Clients: {0}", " · {0} 件のクライアント", len(plan['targets'])), "caption", role="secondary", wrap=True))
            for target in plan["targets"]:
                _, stack = card(content, spacing=8)
                stack.addWidget(row(label(target["name"], "strong"), None, pill(tr("Will uninstall", "アンインストール予定") if operation == "uninstall" else tr("Will update", "更新予定") if operation == "upgrade" else tr("Pending", "処理待ち"), "warning" if operation == "uninstall" else "accent")))
                disclosure(stack, tr("Install locations and files", "インストール先とファイル一覧"), {tr("Skill folder", "Skill フォルダー"): target["skill"], tr("Connection configuration file", "接続設定ファイル"): target["config"], tr("Pre-operation file check", "操作前のファイル確認"): target["fingerprints"]})
            if operation == "uninstall":
                content.addWidget(label(tr("Shared services still used by other applications are kept.", "他のアプリで使用中の共有サービスは保持します。"), "caption", role="secondary", wrap=True))
            disclosure(content, tr("Shared service and verification details", "共有サービスと検証の詳細"), {tr("Service executable", "サービスの実行ファイル"): plan["runtime"], tr("Shared service retention policy", "共有サービスの保持ルール"): plan["runtime_retention"], tr("Preview verification", "プレビューの検証"): plan["digest"]})
        elif isinstance(plan, dict) and plan.get("operation") == "restore_config":
            _, group = card(content, spacing=14)
            group.addWidget(label(CLIENT_NAMES.get(plan["target"], plan["target"]), "section"))
            before, after = QWidget(), QWidget()
            fact(column(before, 0, 6), tr("Current MCP connection", "現在の MCP 接続"), tr("Configured", "設定済み") if plan["current_entry"] is not None else tr("Not configured", "未設定"))
            fact(column(after, 0, 6), tr("MCP connection after restore", "復元後の MCP 接続"), tr("Restore the backed-up connection", "バックアップの接続を復元") if plan["restore_entry"] is not None else tr("Remove the Actilo connection", "Actilo の接続を削除"), role="warning" if plan["restore_entry"] is None else "success")
            arrow = label("→", "section", role="tertiary", selectable=False)
            group.addWidget(row(before, arrow, after, spacing=18))
            group.addWidget(label(tr("Keep the current Skill and other application settings", "現在の Skill と他のアプリの設定を保持します"), "caption", role="secondary"))
            path_field(content, tr("Configuration file", "設定ファイル"), plan["path"])
            disclosure(content, tr("Show connection details and backup ID", "接続の詳細とバックアップ ID を表示"), {tr("Current connection", "現在の接続"): plan["current_entry"] or tr("None", "なし"), tr("Restored connection", "復元後の接続"): plan["restore_entry"] or tr("None (remove this connection)", "なし (この接続を削除)"), tr("Backup ID", "バックアップ ID"): plan["id"]})
        elif isinstance(plan, dict) and plan.get("operation") == "undo_install":
            content.addWidget(label(tr("Undo this installation and restore its original files and settings", "このインストールを取り消し、元のファイルと設定を復元"), "section", wrap=True))
            for key in plan["profiles"]:
                _, stack = card(content, margin=16)
                stack.addWidget(row(label(CLIENT_NAMES.get(key, key), "strong"), None, pill(tr("Will undo", "取り消し予定"), "warning")))
            content.addWidget(label(tr("This removes the Skill, MCP connection and receipt created by this installation.", "このインストールで追加した Skill、MCP 接続、連携記録を取り消します。"), "caption", role="secondary", wrap=True))
            if plan.get("conflicts"):
                content.addWidget(notice(tr("Some items changed after installation. A complete undo is unavailable. Existing files will be kept.", "インストール後に一部の項目が変わりました。完全には取り消せません。既存のファイルは保持します。"), "warning"))
                disclosure(content, tr("Show changed files", "変更されたファイルを表示"), plan["conflicts"])
            disclosure(content, tr("Show undo scope", "取り消す範囲を表示"), plan["files"])
        elif isinstance(plan, dict):
            for name, value in plan.items():
                if name in {"digest", "current_hash", "sha256"}:
                    continue
                if isinstance(value, (dict, list)):
                    disclosure(content, str(name) + tr(" · Show details", " · 詳細を表示"), value)
                else:
                    fact(content, str(name), value)
        else:
            content.addWidget(label(str(plan), wrap=True))
        content.addStretch()
        controls = [None, button(tr("Cancel", "キャンセル") if apply else tr("Close", "閉じる"), self.close)]
        if apply:
            confirm = button(tr("Confirm undo", "取り消しを確定") if isinstance(plan, dict) and plan.get("operation") == "undo_install" else tr("Confirm restore", "復元を確定") if isinstance(plan, dict) and plan.get("operation") == "restore_config" else tr("Confirm", "実行を確定"), lambda: (self.close(), apply()), primary=True)
            if isinstance(plan, dict) and plan.get("operation") == "undo_install" and plan.get("conflicts"):
                confirm.setEnabled(False)
            controls.append(confirm)
        self.actions(*controls)


class StatusDialog(Detail):
    def __init__(self, owner):
        super().__init__(owner, tr("Installation status", "インストール状態"), (800, 660))
        states = owner.selection.states
        self.body.addWidget(label(tr("Installed {0} / {1}", "インストール済み {0} / {1}", sum(s.receipt_valid for s in states.values()), len(states)), "caption", role="secondary"))
        content = self.scroll()
        for key, state in states.items():
            _, stack = card(content, margin=16, spacing=8)
            stack.addWidget(row(label(state.display_name, "strong"), None, pill(state.label, status_tone(state))))
            if state.problem_codes:
                stack.addWidget(label("\n".join(PROBLEMS.get(code, tr("Check required: ", "要確認: ") + code) for code in state.problem_codes), "caption", role="warning", wrap=True))
            disclosure(stack, tr("Details", "詳細"), {tr("Installation", "インストール"): state.to_dict(), tr("Connection", "接続"): owner.service.health_results.get(key)})
        content.addStretch()
        self.actions(None, button(tr("Close", "閉じる"), self.close))


class Results(Detail):
    def __init__(self, owner, title, results):
        super().__init__(owner, title, (720, 520))
        content = self.scroll()
        for result in results:
            _, body = card(content, margin=16, spacing=10)
            key = result.get("id")
            name = owner.selection.states[key].display_name if key in owner.selection.states else tr("Operation result", "操作結果")
            outcome = tr("Undone", "取り消し済み") if result.get("cancelled") else tr("Complete", "完了") if result.get("ok") else tr("Incomplete", "未完了")
            body.addWidget(row(label(name, "strong"), None, pill(outcome, "neutral" if result.get("cancelled") else "success" if result.get("ok") else "error")))
            fact(body, tr("Outcome", "結果"), result.get("message") or (tr("Operation committed and state verified", "操作を確定し、状態を確認しました") if result.get("ok") else tr("Check logs and diagnostics", "ログと診断を確認してください")))
            if "tool_count" in result:
                fact(body, tr("Live connection check", "実際の接続確認"), tr(
                    "Service {0} · Tools: {1} · Session {2}",
                    "サービス {0} · ツール {1} 件 · セッション {2}",
                    result.get('server_version') or tr("Unknown", "不明"),
                    result['tool_count'],
                    result.get('session_status') or tr("Not ready", "準備未完了"),
                ))
                fact(body, tr("Verified at", "確認日時"), result["checked_at"])
            disclosure(body, tr("Show technical details", "技術情報を表示"), result)
        content.addStretch()
        self.actions(None, button(tr("Close", "閉じる"), self.close))


class Targets(Detail):
    def __init__(self, owner, operation):
        self.operation, self.variables = operation, {}
        eligible = {key: state for key, state in owner.selection.states.items() if (state.status == IntegrationStatus.EXTERNAL if operation == "adopt" else state.receipt_valid if operation in {"uninstall", "repair", "verify", "upgrade"} else state.status != IntegrationStatus.UNKNOWN)}
        super().__init__(owner, NAMES[operation], (640, min(600, 230 + len(eligible) * 62)))
        self.body.addWidget(label(tr("Select clients to manage", "操作するクライアントを選択してください"), "caption", role="secondary"))
        body = self.scroll()
        body.setSpacing(6)
        for key, state in eligible.items():
            item = Card()
            stack = column(item, 0, 2)
            stack.setContentsMargins(8, 4, 12, 4)
            checkbox = CheckBox(state.display_name)
            stack.addWidget(row(checkbox, pill(state.label, status_tone(state))))
            checkbox.toggled.connect(lambda checked, frame=item: (frame.setProperty("selected", checked), frame.update()))
            if state.problem_codes:
                problems = label("；".join(PROBLEMS.get(code, code) for code in state.problem_codes), "caption", role="warning", wrap=True)
                problems.setContentsMargins(30, 0, 0, 6)
                stack.addWidget(problems)
            body.addWidget(item)
            self.variables[key] = checkbox
            checkbox.toggled.connect(lambda _: self.next_button.setEnabled(any(item.isChecked() for item in self.variables.values())))
        if not eligible:
            body.addWidget(label(tr("No eligible clients", "処理できるクライアントがありません"), role="secondary"))
        body.addStretch()
        self.next_button = button(tr("Start verification", "検証を開始") if operation == "verify" else tr("Create backup", "バックアップを作成") if operation == "backup" else tr("Start", "開始"), self.preview, primary=True)
        self.next_button.setEnabled(False)
        self.actions(None, button(tr("Cancel", "キャンセル"), self.close), self.next_button)

    def preview(self):
        ids = [key for key, value in self.variables.items() if value.isChecked()]
        if not ids or self.owner.busy:
            return
        owner, operation = self.owner, self.operation
        self.close()
        if operation == "verify":
            def verify():
                results = []
                for index, key in enumerate(ids):
                    try:
                        result = owner.service.verify(key, progress=lambda fraction, message: owner.service.report((index + fraction) / len(ids), message)).to_dict()
                    except Exception as exc:
                        result = {"ok": False, "message": str(exc)}
                    results.append({"id": key, **result})
                    owner.service.report(len(results) / len(ids), tr("Client connection check returned", "クライアントの接続確認結果を取得しました"))
                return results
            owner.run(verify, lambda results: Results(owner, tr("MCP connection results", "MCP 接続の検証結果"), results), rescan=False, title=tr("Waiting for the MCP handshake", "MCP ハンドシェイクを待っています"))
        elif operation == "backup":
            owner.run(lambda: owner.service.backup(ids), lambda values: Preview(owner, tr("Backup created", "バックアップを作成しました"), {tr("Backup count", "バックアップ数"): len(values), tr("Backup records", "バックアップの記録"): values}), rescan=False, title=tr("Creating configuration snapshots", "設定のスナップショットを作成しています"))
        else:
            def prepare():
                if operation == "upgrade" and set(ids) != set(owner.service.upgrade_targets()):
                    raise ValueError(tr("Select all managed integrations to upgrade the shared service together.", "共有サービスをまとめて更新するには、管理対象の連携をすべて選択してください。"))
                return owner.service.preview(operation, ids)
            owner.run(prepare, lambda plan: Preview(owner, NAMES[operation] + tr(" · Preview", " · プレビュー"), plan, lambda: owner.run(lambda: owner.service.apply_plan(operation, ids, plan["digest"]), lambda results: Results(owner, NAMES[operation] + tr(" · Results", " · 結果"), results), title=tr("Running: ", "処理中: ") + NAMES[operation])), rescan=False, title=tr("Preparing a file-by-file preview", "ファイルごとのプレビューを準備しています"))


class Diagnostics(Detail):
    def __init__(self, owner, report=False):
        super().__init__(owner, tr("Logs and diagnostics", "ログと診断"), (840, 640))
        self.report_mode, self.value = report, None
        self.query = QLineEdit()
        self.query.setPlaceholderText(tr("Search clients, sessions, error codes or messages", "クライアント、セッション、エラーコード、ログを検索"))
        self.history_button = button(tr("Log history", "ログ履歴"), lambda: self.mode(False), compact=True, subtle=True)
        self.report_button = button(tr("Preview error report", "エラーレポートのプレビュー"), lambda: self.mode(True), compact=True, subtle=True)
        self.views = QButtonGroup(self)
        for control in (self.history_button, self.report_button):
            control.setCheckable(True)
            self.views.addButton(control)
        self.body.addWidget(row(self.query, self.history_button, self.report_button, spacing=6))
        self.summary = label("", "caption", role="secondary", wrap=True)
        self.body.addWidget(self.summary)
        self.box = text_box(self.body, "")
        self.actions(button(tr("Copy preview", "プレビューをコピー"), self.copy, icon="copy"), None, button(tr("Close", "閉じる"), self.close), button(tr("Export preview", "プレビューをエクスポート"), self.export, primary=True))
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.timeout.connect(self.refresh)
        self.query.textChanged.connect(lambda _: self.search_timer.start(250))
        self.refresh()

    def mode(self, report):
        self.report_mode = report
        self.refresh()

    def refresh(self):
        service = self.owner.service
        (self.report_button if self.report_mode else self.history_button).setChecked(True)
        self.query.setEnabled(not self.report_mode)
        if self.report_mode:
            self.value = service.log.report(self.owner.selection.states, service.health_results)
            self.summary.setText(tr("Error report · Review its contents before exporting", "エラーレポート · エクスポート前に内容を確認できます"))
            self.box.setPlainText(json.dumps(self.value, ensure_ascii=False, indent=2))
        else:
            self.value = service.log.history(self.query.text())
            self.summary.setText(tr("Events: {0}", "イベント {0} 件", len(self.value)))
            self.box.setPlainText("\n".join(f"{event['time_iso']}  {event['level']}  {event['message']}  {event.get('error_code') or ''}" for event in self.value))

    def copy(self):
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self.box.toPlainText())

    def export(self):
        target, _ = QFileDialog.getSaveFileName(self, tr("Export the redacted preview", "機密情報を除いた内容をエクスポート"), f"Actilo-report-{datetime.now():%Y%m%d-%H%M%S}.json", "JSON (*.json)")
        if target:
            from installer.backend import atomic_write
            from installer.storage import check_path
            try:
                atomic_write(check_path(Path(target)), json.dumps(self.value, ensure_ascii=False, indent=2).encode("utf-8"))
                self.summary.setText(tr("Exported", "エクスポートしました"))
            except Exception as exc:
                self.owner.error(tr("Export failed", "エクスポートできませんでした"), str(exc))

"""One local full-access switch, with exact one-use decisions when it is off."""
import json
import time
from datetime import datetime

from PySide6.QtCore import QPropertyAnimation, QEasingCurve, Qt
from PySide6.QtWidgets import QGraphicsOpacityEffect
from installer.i18n import tr
from installer.ui.controls import ChoiceBox as QComboBox
from installer.ui.controls import Switch
from installer.ui.dialogs import Detail, text_box
from installer.ui.overview import IconChip
from installer.ui.theme import Card, button, label, notice, row, column
from actilo.infrastructure.trust import TrustStore


class OperatorCenter(Detail):
    def __init__(self, owner, store, request_id=None):
        super().__init__(owner, tr("Local operation approval", "ローカル操作の承認"), (700, 470), show=False)
        self.store, self.request_id, self.rows = store, request_id, {}
        self.trust = TrustStore(store.directory)
        card = Card()
        content = column(card, 0, 2)
        content.setContentsMargins(16, 10, 14, 12)
        self.auto_approve = Switch(tr("Always automatic · Full access", "常時自動 · フルアクセス"))
        self.auto_approve.setAccessibleDescription(tr(
            "Applies immediately. Allows file, network and available operations under your ordinary Windows permissions until switched off. It cannot elevate permissions.",
            "すぐに反映されます。解除するまで、通常の Windows 権限で許されたファイル、ネットワーク、操作にアクセスします。 権限の昇格はできません。",
        ))
        content.addWidget(row(IconChip("shield", 32), self.auto_approve, spacing=12))
        self.trust_hint = label("", "caption", role="secondary", wrap=True)
        self.trust_hint.setContentsMargins(44, 0, 0, 0)
        content.addWidget(self.trust_hint)
        self.body.addWidget(card)
        self.default_notice = notice("", "error")
        self.default_notice.hide()
        self.body.addWidget(self.default_notice)
        self.state = label("", "section", wrap=True)
        self.body.addSpacing(4)
        self.body.addWidget(self.state)
        self.selector = QComboBox()
        self.body.addWidget(self.selector)
        self.summary = label("", role="secondary", wrap=True)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.body.addWidget(self.summary)
        self.detail_button = button(tr("Show request details", "リクエストの詳細を表示"), self.toggle_details, compact=True, subtle=True)
        self.detail_button.setProperty("accent", True)
        self.body.addWidget(row(self.detail_button, None))
        self.details = text_box(self.body, "")
        self.details.setMinimumHeight(100)
        self.details.hide()
        self.expiry = label("", "caption", role="warning")
        self.body.addWidget(self.expiry)
        self.body.addStretch()
        self.reject_button = button(tr("Deny request", "拒否する"), lambda: self.decide(False))
        self.approve_button = button(tr("Approve once", "1 回だけ承認"), lambda: self.decide(True), primary=True)
        self.actions(self.reject_button, None, button(tr("Close", "閉じる"), self.close), self.approve_button)
        self.effect = QGraphicsOpacityEffect(self.state)
        self.state.setGraphicsEffect(self.effect)
        self.animation = QPropertyAnimation(self.effect, b"opacity", self)
        self.animation.setDuration(160)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        # clicked expresses human activation; restoring or refreshing checked
        # state never creates a grant. There is no separate Save/Trust dialog.
        self.auto_approve.clicked.connect(self.save_defaults)
        self.selector.currentIndexChanged.connect(self.select)
        self.refresh()
        from actilo.infrastructure.operator_ui import mark_operator_window
        mark_operator_window(self)
        self.update_review_pause()
        self.show()
        from PySide6.QtCore import QTimer
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(2000)
        self.finished.connect(self.timer.stop)
        self.finished.connect(lambda: setattr(owner, "operator_window", None))

    def refresh(self):
        if self.trust.automatic():
            self.store.dismiss_automatic()
        self.rows = {record["request_id"]: record for record in self.store.pending()}
        self.selector.blockSignals(True)
        self.selector.clear()
        for key, record in self.rows.items():
            self.selector.addItem(f"{record['tool']} · {tr("Approved and ready", "承認済み") if record['approved'] else tr("Awaiting approval", "承認待ち")}", key)
        if self.request_id is None:
            self.request_id = next(iter(self.rows), None)
        index = self.selector.findData(self.request_id)
        if index < 0 and self.request_id:
            self.selector.addItem(tr("The selected request has expired", "選択したリクエストの期限が切れました"), self.request_id)
            index = self.selector.count() - 1
        if index >= 0:
            self.selector.setCurrentIndex(index)
        self.selector.blockSignals(False)
        full = self.trust.full_access()
        self.auto_approve.setChecked(full)
        self.trust_hint.setText(tr(
            "Allows ongoing file, network and available operations with ordinary Windows permissions. Applies immediately and persists across restarts and reconnects. It cannot elevate permissions.",
            "通常の Windows 権限でファイル、ネットワーク、利用可能な操作への継続アクセスを許可します。すぐに反映され、再起動や再接続後も有効です。 権限の昇格はできません。",
        ))
        self.state.setText(tr("Full access is enabled", "フルアクセスは有効です") if full else tr("Waiting for your decision", "承認をお待ちしています") if self.rows else tr("No pending requests", "承認待ちのリクエストはありません"))
        if not full and self.trust.automatic():
            self.state.setText(tr("Legacy automatic approval is active. Use the switch above to enable full access.", "旧版の自動承認が有効です。上のスイッチでフルアクセスに切り替えられます。"))
        self.render()
        self.update_review_pause()

    def enable_defaults(self):
        self.refresh()

    def update_review_pause(self):
        from actilo.infrastructure.operator_ui import set_operator_pause
        set_operator_pause(self, any(not item["approved"] for item in self.rows.values()) and not self.trust.automatic())

    def save_defaults(self, checked=None):
        checked = self.auto_approve.isChecked() if checked is None else checked
        try:
            if checked:
                self.trust.grant_automatic(operator="approval-switch", full_access=True)
                self.store.dismiss_automatic()
            else:
                self.trust.revoke()
            self.default_notice.hide()
            self.refresh()
            self.animation.stop()
            if not self.owner.theme.appearance["reduce_motion"]:
                self.animation.setStartValue(0.35)
                self.animation.setEndValue(1.0)
                self.animation.start()
            else:
                self.effect.setOpacity(1.0)
        except (OSError, ValueError) as exc:
            self.auto_approve.setChecked(self.trust.full_access())
            self.default_notice.setText(tr("Settings were not saved: {0}", "設定を保存できませんでした: {0}", exc))
            self.default_notice.show()

    def select(self, index):
        self.request_id = self.selector.itemData(index)
        self.render()

    def toggle_details(self):
        self.details.setVisible(not self.details.isVisible())
        self.detail_button.setText(tr("Hide request details", "リクエストの詳細を閉じる") if self.details.isVisible() else tr("Show request details", "リクエストの詳細を表示"))

    def render(self):
        record = self.rows.get(self.request_id)
        active = bool(record and not record["approved"] and record["expires_at"] > time.time())
        try:
            arguments = self.store.operator_arguments(self.request_id) if record else None
        except (OSError, ValueError, KeyError, PermissionError):
            arguments = None
        self.approve_button.setEnabled(active and arguments is not None)
        self.reject_button.setEnabled(active)
        self.approve_button.setVisible(record is not None)
        self.reject_button.setVisible(record is not None)
        self.auto_approve.setEnabled(True)
        self.selector.setVisible(len(self.rows) > 1)
        self.detail_button.setVisible(record is not None)
        if record:
            exact = " · ".join(f"{name}: {arguments[name]}" for name in ("operation", "action", "mode", "path", "destination", "url", "command", "text", "loc") if arguments is not None and name in arguments)
            self.summary.setText(f"{record['tool']} · {record['description']}\n{exact[:240]}")
            self.details.setPlainText(json.dumps({tr("Tool", "ツール"): record["tool"], tr("Reason", "理由"): record["description"], tr("Risk level", "リスクレベル"): record["risk"], tr("Session", "セッション"): record["session_id"], tr("Application scope", "アプリの対象範囲"): record.get("authorization_scope"), tr("Network destination", "ネットワークの接続先"): record.get("network_origins", []), tr("Expires at", "有効期限"): datetime.fromtimestamp(record["expires_at"]).astimezone().isoformat(timespec="seconds"), tr("Arguments", "引数"): arguments, tr("Exact-operation SHA-256", "対象操作の SHA-256"): record["action_hash"]}, ensure_ascii=False, indent=2))
            self.expiry.setText(tr("Time remaining: {0} s", "残り {0} 秒", max(0, int(record['expires_at'] - time.time()))))
        else:
            self.summary.setText(tr("AI can run tasks automatically. You can switch off automatic approval at any time.", "AI がタスクを自動で実行できます。常時自動はいつでも解除できます。") if self.trust.full_access() else tr("Requests appear here when approval is needed. Approve once or enable automatic approval.", "承認が必要なリクエストはここに表示されます。1 回だけ承認するか、常時自動を有効にできます。"))
            self.details.clear()
            self.details.hide()
            self.expiry.clear()

    def decide(self, approve):
        try:
            record = self.store.read(self.request_id)
            if record["approved"] or record["expires_at"] <= time.time():
                self.refresh()
                return
            if approve:
                if self.store.operator_arguments(self.request_id) is None:
                    return
                self.store.approve(self.request_id)
            else:
                self.store.reject(self.request_id)
            self.close()
        except Exception as exc:
            self.owner.error(tr("The request changed", "リクエストが変わりました"), tr("No new permission was granted: {0}", "新しい権限は付与されませんでした: {0}", exc))
            self.refresh()

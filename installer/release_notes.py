"""Per-user/version atomic acknowledgement, recorded only by a visible Qt sheet."""
from __future__ import annotations

import json
import time

from installer.i18n import language, tr
from installer.backend import atomic_write
from installer.storage import ProcessLock, private_directory
from actilo.infrastructure.runtime_paths import CONFIG_DIRNAME
from actilo.product import release_version

TITLE = tr("What's new", "今回の更新")
CONTENT = tr("""Actilo {0}

The Fluent manager includes English and Japanese, a clear client list, connection and repair cards, and reduced motion.

Use careful, balanced, fast or turbo. Label-based scrolling rechecks its target. Coordinate clicks can report nearby controls. Win32 window captures include previously missing text where supported.

Tool failures return isError and are audited as FAILED. The installer verifies the integrated Skill and MCP service and preserves rollback data. Desktop and terminal actions run with an ordinary Windows user token.""", """Actilo {0}

Fluent デザインの管理画面は英語と日本語に対応し、クライアント一覧、接続と修復のカード、アニメーションの軽減を備えています。

操作速度は careful、balanced、fast、turbo から選べます。ラベル指定のスクロールでは対象を再確認し、座標指定のクリックでは付近の候補を返せます。対応する Win32 ウィンドウの画像で文字が欠ける問題を修正しました。

ツールの失敗は isError として返り、監査に FAILED を記録します。インストーラーは Skill と MCP を検証し、ロールバック用のデータを保持します。デスクトップと端末の操作は通常の Windows ユーザートークンで行います。""", release_version())


class ReleaseNotesState:
    def __init__(self, home, version):
        self.directory, self.version = home / CONFIG_DIRNAME, version
        self.path = self.directory / "release-notes-shown.json"

    def shown(self):
        if not self.path.exists():
            return False
        if self.path.stat().st_size > 65536:
            raise ValueError(tr("The release notes record is too large. It was kept.", "更新履歴の表示記録が大きすぎます。元の記録は保持しました。"))
        row = json.loads(self.path.read_text(encoding="utf-8"))
        return self.version in row.get("versions", {})

    def record_visible(self):
        private_directory(self.directory)
        with ProcessLock(self.directory / "release-notes.lock"):
            if self.shown():
                return False
            row = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {"schema": 1, "versions": {}}
            row["versions"][self.version] = {"displayed_at": time.time()}
            atomic_write(self.path, json.dumps(row, ensure_ascii=False).encode())
            return True


def show_release_notes(owner, *, automatic=False):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QTextBrowser
    from installer.ui.dialogs import Detail
    from installer.ui.theme import button
    import webbrowser
    from actilo.product import REPOSITORY

    state = ReleaseNotesState(owner.settings.home, owner.version)
    display_lock = None
    def release_display_lock(*_):
        nonlocal display_lock
        if display_lock is not None:
            display_lock.__exit__()
            display_lock = None
    if automatic:
        try:
            private_directory(state.directory)
            display_lock = ProcessLock(state.directory / "release-notes-display.lock")
            display_lock.__enter__()
        except Exception as exc:
            display_lock = None
            if getattr(exc, "code", None) == "INSTALLER_BUSY":
                return None  # Another session is already displaying this sheet.
            raise
        try:
            if state.shown():
                release_display_lock()
                return None
        except Exception as exc:
            release_display_lock()
            owner.error(tr("Could not read the release notes record", "更新履歴の表示記録を読み取れませんでした"), str(exc))
            return None
    if getattr(owner, "release_notes_window", None) is not None:
        release_display_lock()
        owner.release_notes_window.raise_()
        return owner.release_notes_window

    class Notes(Detail):
        def showEvent(self, event):
            super().showEvent(event)
            if automatic:
                QTimer.singleShot(0, self.confirm_visible)

        def confirm_visible(self):
            if not self.isVisible():
                return
            try:
                state.record_visible()
            except Exception as exc:
                owner.error(tr("Could not save the release notes record", "更新履歴の表示記録を保存できませんでした"), str(exc))
            finally:
                release_display_lock()

    sheet = Notes(owner, TITLE, (720, 680), show=False)
    owner.release_notes_window = sheet
    sheet.finished.connect(lambda _: setattr(owner, "release_notes_window", None))
    sheet.finished.connect(release_display_lock)
    body = QTextBrowser()
    body.setPlainText(CONTENT)
    body.setAccessibleName(tr("Actilo release highlights", "Actilo の主な変更点"))
    sheet.body.addWidget(body, 1)
    changelog = "CHANGELOG.ja.md" if language() == "ja" else "CHANGELOG.md"
    sheet.actions(button(tr("View the full changelog", "変更履歴をすべて表示"), lambda: webbrowser.open(f"{REPOSITORY}/blob/main/{changelog}"), icon="link"), None, button(tr("Get started", "はじめる"), sheet.close, primary=True))
    sheet.show()
    return sheet

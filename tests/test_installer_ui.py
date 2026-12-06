"""Exercise fixed panels, real widget interactions and background work lifecycle."""
from pathlib import Path
import copy
import sys
import threading
import time

import pytest
from PySide6.QtCore import Qt, QPoint, QPointF, QEvent, QRect, QUrl
from PySide6.QtGui import QAccessible, QWheelEvent, QColor, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPlainTextEdit, QProgressBar, QPushButton

from installer.settings import SettingsService
from installer.models import SelectionModel
from installer.ui.dialogs import Targets, StatusDialog, Preview
from installer.ui.main_window import MainWindow
from installer.ui.controls import CheckBox
from installer.ui.settings_dialog import Appearance, SettingsHub, Preferences, Backups, Updates
from installer.ui.task_strip import HEIGHT
from installer.ui.theme import Flyout, application
from tests.installer_helpers import make_service

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def native_window(tmp_path_factory):
    app = application()
    tmp = tmp_path_factory.mktemp("native-manager")
    service = make_service(tmp)
    settings = SettingsService(tmp / "ui-home", env={"LOCALAPPDATA": str(tmp / "ui-home/appdata")})
    window = MainWindow(ROOT, settings, service.backend.source_executable, service=service, auto_scan=False)
    window.show()
    QTest.qWait(100)
    yield window
    window.close()
    app.processEvents()


@pytest.fixture
def window(native_window, tmp_path, monkeypatch):
    from installer.detection import ClientDiscovery
    from installer.models import Presence
    class IsolatedDiscovery(ClientDiscovery):
        def detect(self, profile):
            return super().detect(profile) if self.overrides.get(profile.id) else (Presence.NOT_FOUND, None)
    monkeypatch.setattr(native_window.settings, "discovery", lambda: IsolatedDiscovery(tmp_path))
    for dialog in list(native_window.dialogs):
        dialog.close()
    service = make_service(tmp_path)
    service.install_targets(["codex"])
    native_window.service = service
    native_window.undo_transaction = service.latest_install()
    from actilo.infrastructure.approvals import ApprovalStore
    native_window.approval_store = ApprovalStore(tmp_path / "manager-approvals")
    native_window.known_requests = set()
    native_window.pending_approvals = 0
    service.log.callback = lambda event: native_window.events.put(("log", event))
    native_window.selection = SelectionModel()
    native_window.selector.model = native_window.selection
    native_window.accept_states(service.inspect_all())
    native_window.workspace.reset()
    QTest.qWait(50)
    return native_window


def test_installed_checkbox_and_select_all_cannot_override_eligibility(window):
    checkbox = window.selector.checks["codex"]
    assert not checkbox.isEnabled()
    checkbox.click()
    assert not checkbox.isChecked()
    window.selector.choose("codex", True)
    window.selector.select_all()
    assert "codex" not in window.selection.selected
    assert window.selector.checks["claude"].isChecked()


def test_uninstall_chooses_installed_target_independently(window):
    assert window.uninstall_button.isEnabled()
    dialog = Targets(window, "uninstall")
    assert "codex" in dialog.variables
    assert not any(item.isChecked() for item in dialog.variables.values())
    assert not dialog.next_button.isEnabled()
    dialog.variables["codex"].click()
    assert dialog.next_button.isEnabled()
    dialog.close()


def test_refresh_keeps_rows_and_clears_only_ineligible_selections(window):
    rows = dict(window.selector.entries)
    window.selector.choose("claude", True)
    assert window.selector.entries["claude"].property("selected")
    window.service.install_targets(["claude"])
    window.accept_states(window.service.inspect_all())
    assert not window.selection.selected
    assert not window.install_button.isEnabled()
    assert window.selector.entries == rows
    assert not window.selector.checks["claude"].isEnabled()
    assert window.selector.statuses["claude"].text() == "Installed"


def test_client_row_click_toggles_eligible_clients_and_ignores_installed(window):
    status = window.selector.statuses["deepseek"]
    QTest.mouseClick(status, Qt.MouseButton.LeftButton)
    assert "deepseek" in window.selection.selected and window.install_button.isEnabled()
    assert window.selection_title.text() == "Clients selected: 1"
    QTest.mouseClick(status, Qt.MouseButton.LeftButton)
    assert "deepseek" not in window.selection.selected and not window.install_button.isEnabled()
    QTest.mouseClick(window.selector.statuses["codex"], Qt.MouseButton.LeftButton)
    assert "codex" not in window.selection.selected


def test_client_list_is_visible_without_a_popup_scrolls_when_compact_and_marks_installed(window):
    assert window.selector.isVisible() and not window.selector.findChildren(QDialog)
    assert "opencode" not in window.selector.checks
    assert {"zcode", "trae"} <= window.selector.checks.keys()
    assert all(entry.isVisibleTo(window) for entry in window.selector.entries.values())
    installed = window.selector.checks["codex"]
    assert installed.property("installed") and not installed.isChecked() and not installed.isEnabled()
    original = window.size()
    try:
        window.resize(760, 620)
        QTest.qWait(60)
        assert window.workspace.compact and window.footer_host.isAncestorOf(window.install_button)
        bar = window.selector.scroll.verticalScrollBar()
        assert bar.maximum() > 0
        bar.setValue(bar.maximum())
        assert bar.value() > 0
    finally:
        window.resize(original)
        QTest.qWait(60)
    assert not window.workspace.compact and window.workspace.panels["actions"].isAncestorOf(window.install_button)


def test_japanese_manager_actions_fit_after_resizing(tmp_path, monkeypatch):
    from installer import i18n
    monkeypatch.setattr(i18n, "language", lambda: "ja")
    app = application()
    service = make_service(tmp_path)
    settings = SettingsService(tmp_path / "ui-home", env={"LOCALAPPDATA": str(tmp_path / "ui-home/appdata")})
    manager = MainWindow(ROOT, settings, service.backend.source_executable, service=service, auto_scan=False)
    manager.show()
    controls = (manager.install_button, manager.uninstall_button, *manager.action_buttons)
    try:
        assert manager.install_button.text() == "Skill + MCP をインストール"
        for width, height in ((1300, 730), (1120, 640), (900, 520), (760, 730), (680, 520), (1300, 520)):
            manager.resize(width, height)
            QTest.qWait(50)
            assert manager.workspace_scroll.horizontalScrollBar().maximum() == 0
            for control in controls:
                corner = control.mapTo(manager, control.rect().bottomRight())
                assert corner.x() < manager.width(), control.text()
            for control in (manager.install_button, manager.uninstall_button):
                assert manager.footer_host.isAncestorOf(control)
                assert manager.rect().contains(control.mapTo(manager, control.rect().bottomRight())), control.text()
    finally:
        manager.close()
        app.processEvents()


def test_details_fit_short_content_and_keep_wheel_inside_the_detail(window):
    from installer.ui.dialogs import Preview
    from PySide6.QtWidgets import QScrollArea

    paths = Preview(window, "Actual installation paths", {"Claude Code": {"skill": "C:/example/skills", "mcp": "C:/example/config.json", "custom": False}})
    control = next(item for item in paths.findChildren(QPushButton) if "Show details" in item.text())
    control.click()
    QTest.qWait(20)
    short = paths.findChild(QPlainTextEdit)
    assert short.isVisible() and short.height() < 160
    assert short.verticalScrollBar().maximum() == 0
    paths.close()
    dialog = StatusDialog(window)
    next(item for item in dialog.findChildren(QPushButton) if item.text() == "Details").click()
    QTest.qWait(20)
    controls = [item for item in dialog.findChildren(QPushButton) if item.text() == "Details"]
    assert all(item.height() >= 44 for item in controls)
    outer = dialog.findChild(QScrollArea).verticalScrollBar()
    box = next(item for item in dialog.findChildren(QPlainTextEdit) if item.isVisible())
    for delta in (120, -120):
        box.verticalScrollBar().setValue(0 if delta > 0 else box.verticalScrollBar().maximum())
        outer.setValue(outer.maximum() // 2)
        before = outer.value()
        position = box.viewport().rect().center()
        event = QWheelEvent(QPointF(position), QPointF(box.viewport().mapToGlobal(position)), QPoint(), QPoint(0, delta),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(box.viewport(), event)
        assert event.isAccepted() and outer.value() == before
    dialog.close()


def test_status_shows_readable_facts_and_collapses_raw_details(window):
    dialog = StatusDialog(window)
    assert any(item.text().startswith("Installed ") for item in dialog.findChildren(QLabel))
    assert not any("MCP configuration" in item.text() or "Client  " in item.text() for item in dialog.findChildren(QLabel))
    assert any(item.text() == "Details" for item in dialog.findChildren(QPushButton))
    details = dialog.findChildren(QPlainTextEdit)
    assert details and all(item.isHidden() for item in details)
    dialog.close()


def test_appearance_commits_only_when_done_without_rescanning(window):
    service, events = window.service, list(window.service.log.events)
    original = copy.deepcopy(window.settings.value)
    mode = window.theme.mode
    stylesheet = window.logs.styleSheet()
    popup = Appearance(window)
    assert [popup.controls["theme"].itemData(index) for index in range(popup.controls["theme"].count())] == ["light", "dark", "system"]
    popup.controls["theme"].setCurrentIndex(popup.controls["theme"].findData("dark"))
    popup.controls["log_background"].setCurrentIndex(popup.controls["log_background"].findData("dark"))
    assert window.theme.mode == mode and window.logs.styleSheet() == stylesheet
    assert window.settings.value == original
    popup.save()
    assert window.theme.mode == "dark" and "#161C22" in window.logs.styleSheet()
    assert window.service is service and window.service.log.events == events
    window.settings.save(original)
    window.apply_appearance()


def test_appearance_wheel_and_cancel_never_change_saved_preferences(window, monkeypatch):
    original = copy.deepcopy(window.settings.value)
    popup = Appearance(window)
    assert not hasattr(popup, "strength")
    for choice in popup.controls.values():
        choice.setFocus()
        initial = choice.currentIndex()
        event = QWheelEvent(QPointF(20, 20), QPointF(choice.mapToGlobal(QPoint(20, 20))), QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(choice, event)
        assert choice.currentIndex() == initial
    monkeypatch.setattr("installer.ui.settings_dialog.QColorDialog.getColor", lambda *_: QColor("#ABCDEF"))
    popup.choose_color()
    popup.controls["theme"].setCurrentIndex(2)
    popup.reduced.click()
    popup.close()
    QTest.qWait(250)
    assert window.settings.value == original


def test_client_folder_picker_keeps_real_folder_for_explicit_background_detection(window, tmp_path, monkeypatch):
    folder = tmp_path / "Harness"
    folder.mkdir()
    (folder / "DeepSeek Harness.exe").write_bytes(b"fixture")
    monkeypatch.setattr("installer.ui.settings_dialog.QFileDialog.getExistingDirectory", lambda *_: str(folder))
    popup = Preferences(window)
    QTest.qWait(50)
    popup.browse("exe:deepseek")
    popup.detect_button.click()
    assert popup.fields["exe:deepseek"].text() == str(folder)
    deadline = time.monotonic() + 5
    while popup.folder_notices["exe:deepseek"].text() == "Detecting…" and time.monotonic() < deadline:
        QTest.qWait(30)
    assert not window.busy
    assert "DeepSeek Harness.exe" in popup.folder_notices["exe:deepseek"].text()
    popup.close()


def test_backup_and_restore_present_chinese_effects_with_details_collapsed(window):
    popup = Backups(window)
    labels = [item.text() for item in popup.findChildren(QLabel)]
    assert "Codex desktop" in labels
    assert any("Pre-installation backup" in text for text in labels)
    assert not any("committed" in text or " · install" in text for text in labels)
    from installer.ui.controls import ChoiceBox
    assert not popup.findChildren(ChoiceBox)  # One target never needs a dropdown.
    plan = window.service.preview_restore(window.service.latest_install(), "codex")
    preview = Preview(window, "Preview configuration restore", plan)
    labels = [item.text() for item in preview.findChildren(QLabel)]
    assert "Remove the Actilo connection" in labels
    assert "Keep the current Skill and other application settings" in labels
    assert not any(text in {"restore_config", "None", "target", "operation"} for text in labels)
    assert all(box.isHidden() for box in preview.findChildren(QPlainTextEdit))
    preview.close()
    popup.close()


def test_undo_button_is_before_copy_and_restores_completed_install(window):
    assert window.undo_button.isEnabled()
    log_toolbar = window.undo_button.parentWidget()
    names = [item.text() for item in log_toolbar.findChildren(QPushButton)]
    assert names == ["Undo", "Copy", "Clear log"]
    transaction = window.service.latest_install()
    plan = window.service.preview_undo_install(transaction)
    assert not plan["conflicts"]
    result = window.service.undo_install(transaction, plan["digest"])
    window.accept_states(window.service.inspect_all())
    assert all(row["ok"] for row in result)
    assert not window.undo_button.isEnabled()


def test_undo_button_cancels_background_install_and_preserves_previous_client(window):
    import asyncio
    from tests.installer_helpers import Healthy
    entered, closed = threading.Event(), threading.Event()
    class Probe(Healthy):
        async def probe(self, executable):
            entered.set()
            try:
                await asyncio.sleep(60)
            finally:
                closed.set()
    window.service.health = Probe()
    plan = window.service.preview("install", ["claude"])
    window.start_install(["claude"], plan["digest"])
    deadline = time.monotonic() + 5
    while not entered.is_set() and time.monotonic() < deadline:
        QTest.qWait(20)
        time.sleep(0.01)  # Let the Python worker run outside QTest's nested event loop.
    if not entered.is_set():
        window.undo_install()
    assert entered.is_set() and window.busy and window.undo_button.isEnabled()
    window.undo_button.click()
    assert not window.undo_button.isEnabled()
    while window.busy and time.monotonic() < deadline:
        QTest.qWait(20)
        time.sleep(0.01)
    assert closed.is_set() and not window.busy
    assert not window.service.backend.clients["claude"].config.exists()
    assert window.service.detector.inspect("codex").receipt_valid
    assert window.service.backend.executable.exists()


def test_settings_order_and_no_external_adoption_menu(window):
    popup = SettingsHub(window)
    assert popup.names == ["Appearance", "Advanced", "Operation approvals", "Configuration and recovery", "Installation paths", "Check for updates", "Logs and diagnostics"]
    popup.close()


def test_approval_has_one_full_access_switch_and_no_secondary_authorization(window):
    from installer.ui.operator_dialog import OperatorCenter
    dialog = OperatorCenter(window, window.approval_store)
    assert not any("Operation authorization" in button.text() or "Save default approval" in button.text() for button in dialog.findChildren(QPushButton))
    assert dialog.auto_approve.isEnabled()
    assert not dialog.approve_button.isEnabled()
    dialog.close()


def test_top_navigation_is_transparent_and_stays_above_fixed_panels(window):
    assert window.top_bar.geometry().bottom() < window.workspace_scroll.geometry().top()
    assert window.settings_button.geometry().right() < window.about_button.geometry().left()
    assert window.settings_button.isVisible() and window.about_button.isVisible()
    assert window.settings_button.property("transparent") and window.about_button.property("transparent")
    window.about_button.click()
    about = window.dialogs[-1]
    assert about.windowTitle() == "About Actilo"
    assert any(item.text() == "Actilo · " + window.version for item in about.findChildren(QLabel))
    about.close()


@pytest.mark.parametrize("delta", [QPoint(-180, 0), QPoint(180, 0), QPoint(0, -180), QPoint(0, 180)])
def test_fixed_panels_ignore_title_and_boundary_drags_and_old_layout(window, delta):
    from PySide6.QtWidgets import QDockWidget, QSplitter
    space = window.workspace
    assert not space.findChildren(QDockWidget) and not space.findChildren(QSplitter)
    initial = {key: panel.geometry() for key, panel in space.panels.items()}
    for panel in space.panels.values():
        for target, start in ((panel.heading, panel.heading.rect().center()), (space, QPoint(panel.x() + panel.width() + 5, panel.y() + 80))):
            end = start + delta
            QTest.mousePress(target, Qt.MouseButton.LeftButton, pos=start)
            QApplication.sendEvent(target, QMouseEvent(QEvent.Type.MouseMove, end, target.mapToGlobal(end), Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
            QTest.mouseRelease(target, Qt.MouseButton.LeftButton, pos=end)
    space.load({"state": "legacy native dock state", "collapsed": {"targets": "left"}})
    assert all(panel.isVisible() and panel.geometry() == initial[key] for key, panel in space.panels.items())
    assert space.snapshot() == {"schema": 2, "mode": "fixed"}
    original_size = window.size()
    window.resize(1000, 680)
    QTest.qWait(30)
    left, right, actions = (
        QRect(panel.mapTo(window, QPoint()), panel.size())
        for panel in (space.panels[key] for key in ("targets", "maintenance", "actions"))
    )
    assert left.top() == right.top() and left.bottom() == right.bottom()
    assert left.right() < right.left() and actions.left() == right.left()
    assert right.bottom() < actions.top()
    assert window.rect().contains(actions)
    assert actions.height() <= 140 and actions.height() >= window.install_button.height()
    window.resize(original_size)


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_navigation_paints_no_frame_or_dark_background_in_pointer_states(window, mode):
    from installer.ui.controls import NavigationButton
    original = copy.deepcopy(window.settings.value)
    window.settings.value["theme"] = mode
    window.apply_appearance()
    clicks = []
    control = NavigationButton("Settings", lambda: clicks.append(True), window.theme.icon("settings"))
    control.resize(control.sizeHint())
    control.show()
    QTest.qWait(30)
    control.clearFocus()
    before = control.grab().toImage()
    try:
        QTest.mouseMove(control, control.rect().center())
        QTest.mousePress(control, Qt.MouseButton.LeftButton)
        assert control.isDown() and control.grab().toImage() == before
        QTest.mouseRelease(control, Qt.MouseButton.LeftButton)
        assert clicks == [True] and control.grab().toImage() == before
        QTest.keyClick(control, Qt.Key.Key_Space)
        assert clicks == [True, True]
    finally:
        control.close()
        window.settings.value = original
        window.apply_appearance()


@pytest.mark.parametrize("key", ["theme", "log_background"])
def test_appearance_choices_toggle_on_repeated_trigger_clicks(window, key):
    dialog = Appearance(window)
    choice = dialog.controls[key]
    QTest.qWait(30)
    original = choice.currentIndex()
    for expected in (True, False, True, False):
        QTest.mouseClick(choice, Qt.MouseButton.LeftButton)
        QTest.qWait(20)
        assert choice.popup.isVisible() == expected
        assert choice.currentIndex() == original
    dialog.close()


def test_numeric_preferences_cannot_select_text_but_step_buttons_work(window):
    dialog = Preferences(window)
    QTest.qWait(30)
    for key, title in (("health_timeout", "Connection check timeout (seconds)"), ("log_retention_days", "Log retention (days)"), ("log_max_mb", "Log storage limit (MB)")):
        value = dialog.fields[key]
        original = value.value()
        QTest.mouseDClick(value, Qt.MouseButton.LeftButton)
        QTest.mousePress(value, Qt.MouseButton.LeftButton, pos=QPoint(10, 15))
        QTest.mouseMove(value, QPoint(value.width() - 10, 15))
        QTest.mouseRelease(value, Qt.MouseButton.LeftButton, pos=QPoint(value.width() - 10, 15))
        assert value.textInteractionFlags() == Qt.TextInteractionFlag.NoTextInteraction
        assert not value.hasSelectedText() and value.value() == original
        next(item for item in dialog.findChildren(QPushButton) if item.accessibleName() == "Increase" + title).click()
        assert value.value() == original + 1
        next(item for item in dialog.findChildren(QPushButton) if item.accessibleName() == "Decrease" + title).click()
        assert value.value() == original
    dialog.close()


def test_preferences_detects_existing_programs_without_saving_and_reports_absence(window, tmp_path, monkeypatch):
    from installer.models import Presence
    from installer.detection import ClientDiscovery
    executable = tmp_path / "Trae.exe"
    executable.write_bytes(b"fixture, never executed")
    class Discovery(ClientDiscovery):
        def detect(self, profile):
            return (Presence.DETECTED, str(executable)) if profile.id == "trae" else (Presence.NOT_FOUND, None)
    monkeypatch.setattr(window.settings, "discovery", lambda: Discovery(tmp_path))
    original = copy.deepcopy(window.settings.value)
    dialog = Preferences(window)
    deadline = time.monotonic() + 3
    while not dialog.fields["exe:trae"].text() and time.monotonic() < deadline:
        QTest.qWait(20)
    assert dialog.fields["exe:trae"].text() == str(executable)
    assert dialog.folder_notices["exe:zcode"].text() == "Client not detected"
    assert window.settings.value == original and not window.busy
    dialog.fields["exe:trae"].setText("user-edited-draft")
    generation = dialog.detection_generations["exe:trae"]
    dialog.detected({"exe:trae": (generation, "", str(executable), "late result")})
    assert dialog.fields["exe:trae"].text() == "user-edited-draft"
    dialog.close()


def test_about_has_six_requested_pages_and_opens_bundled_licenses(window):
    from installer.ui.settings_dialog import About, POLICIES
    dialog = About(window)
    assert [dialog.tabs.tabText(index) for index in range(dialog.tabs.count())] == [name for name, _ in POLICIES]
    assert list(dialog.documents) == ["About", "Usage policy", "Privacy policy", "License", "Third-party notices", "AI disclaimer"]
    for title, _ in POLICIES:
        text = dialog.documents[title].toPlainText()
        assert "jingyanx2@gmail.com" in text and "October 24, 2026" in text
        assert len(text) > (400 if title == "About" else 1000) and "Jia001me" in text
        assert "{{VERSION}}" not in text
    privacy = dialog.documents["Privacy policy"].toPlainText()
    assert all(phrase in privacy for phrase in ("off by default", "abroad", "withdrawal", "deletion", "DPAPI", "30 days", "50 MB", "client"))
    ai = dialog.documents["AI disclaimer"].toPlainText()
    assert all(phrase in ai for phrase in ("visible", "embedded", "does not exclude", "personal injury", "gross negligence", "fault", "Measures for Labeling AI-Generated and Synthetic Content"))
    for url, required in (("license:mit", "Permission is hereby granted"), ("license:qt", "GNU LESSER GENERAL PUBLIC LICENSE"), ("license:thirdparty", "Declared license")):
        dialog.open_reference(QUrl(url))
        notice = window.dialogs[-1]
        from PySide6.QtWidgets import QTextBrowser
        assert required in notice.findChild(QTextBrowser).toPlainText()
        notice.close()
    dialog.close()


def test_settings_notification_dot_is_on_the_right_and_preserves_row_alignment(window):
    popup = SettingsHub(window)
    QTest.qWait(30)
    rectangles = [control.geometry() for control in popup.controls.values()]
    assert len({rect.left() for rect in rectangles}) == 1
    assert len({rect.width() for rect in rectangles}) == 1
    assert all(control.content_alignment == Qt.AlignmentFlag.AlignLeft for control in popup.controls.values())
    original = popup.size(), [control.geometry() for control in popup.controls.values()]
    popup.release_hint({"available": True})
    control = popup.controls["Check for updates"]
    raster = control.grab().toImage()
    red = [(x, y) for y in range(raster.height()) for x in range(raster.width())
           if (color := raster.pixelColor(x, y)).red() > 170 and color.green() < 110 and color.blue() < 130]
    assert red and min(x for x, _ in red) > raster.width() * .8
    popup.release_hint({"available": False})
    assert not control.notification_dot
    assert (popup.size(), [item.geometry() for item in popup.controls.values()]) == original
    popup.close()


def test_settings_approval_entry_opens_defaults_before_any_request(window, monkeypatch):
    monkeypatch.setattr("actilo.infrastructure.operator_ui.mark_operator_window", lambda _: None)
    popup = SettingsHub(window)
    popup.controls["Operation approvals"].click()
    dialog = window.operator_window
    assert dialog is not None and dialog.isVisible()
    assert dialog.auto_approve.isVisible() and dialog.auto_approve.isEnabled()
    assert not dialog.auto_approve.isChecked()
    assert window.approval_store.pending() == [] and not dialog.trust.allows()
    dialog.close()


def test_dark_settings_keep_left_alignment_and_update_dot(window):
    previous = window.settings.value["theme"]
    window.settings.value["theme"] = "dark"
    window.apply_appearance()
    popup = SettingsHub(window)
    try:
        popup.release_hint({"available": True})
        control = popup.controls["Check for updates"]
        image = control.grab().toImage()
        assert control.content_alignment == Qt.AlignmentFlag.AlignLeft
        assert any((color := image.pixelColor(x, y)).red() > 170 and color.green() < 110
                   for x in range(image.width() * 4 // 5, image.width()) for y in range(image.height()))
    finally:
        popup.close()
        window.settings.value["theme"] = previous
        window.apply_appearance()


def test_full_access_switch_immediately_persists_and_revokes_without_another_click(window, monkeypatch):
    from installer.ui.operator_dialog import OperatorCenter
    from actilo.infrastructure.policy import PolicyBlocked, PolicyGate
    monkeypatch.setattr("actilo.infrastructure.operator_ui.mark_operator_window", lambda _: None)
    monkeypatch.setattr("actilo.infrastructure.operator_ui.operator_review_active", lambda: False)
    store = window.approval_store
    dialog = OperatorCenter(window, store)
    assert not dialog.trust.full_access()
    QTest.mouseClick(dialog.auto_approve, Qt.MouseButton.LeftButton)
    gate = PolicyGate(approvals=store)
    assert gate.trust.full_access() and dialog.isVisible()
    assert gate.authorize("future-session", "PowerShell", {"command": "Get-Process"}) == 3
    dialog.close()
    reopened = OperatorCenter(window, store)
    assert reopened.auto_approve.isChecked()
    QTest.mouseClick(reopened.auto_approve, Qt.MouseButton.LeftButton)
    assert not gate.trust.allows() and not reopened.auto_approve.isChecked()
    with pytest.raises(PolicyBlocked):
        gate.authorize("future-session", "Click", {"loc": [100, 200]})
    reopened.close()


def test_programmatic_checkbox_restore_or_refresh_never_grants_access(window, monkeypatch):
    from installer.ui.operator_dialog import OperatorCenter
    monkeypatch.setattr("actilo.infrastructure.operator_ui.mark_operator_window", lambda _: None)
    dialog = OperatorCenter(window, window.approval_store)
    dialog.auto_approve.setChecked(True)
    assert not dialog.trust.full_access()
    dialog.refresh()
    assert not dialog.auto_approve.isChecked() and not dialog.trust.allows()
    dialog.close()


def test_manager_drops_late_review_notifications_when_automatic_is_active(window, monkeypatch, tmp_path):
    import json
    from actilo.infrastructure.trust import TrustStore

    store = window.approval_store
    TrustStore(store.directory).grant_automatic()
    request = store.request("old-server", "Click", {"loc": [1, 2]}, 2, "late notification")
    monkeypatch.setattr("installer.ui.operator_dialog.OperatorCenter", lambda *args, **kwargs: pytest.fail("Covered request opened an approval window"))
    window.open_operator(request["request_id"])
    assert store.pending() == [] and window.operator_window is None
    request = store.request("old-server", "Click", {"loc": [3, 4]}, 2, "late wake")
    wake = tmp_path / "wake.json"
    wake.write_text(json.dumps({"request_id": request["request_id"]}))
    monkeypatch.setattr(window, "wake_path", wake)
    window.poll_operator()
    assert not wake.exists() and store.pending() == []
    assert window.pending_approvals == 0 and window.operator_window is None
    store.request("old-server", "Click", {"loc": [5, 6]}, 2, "late poll")
    deadline = time.monotonic() + 3
    while window.operator_checking and time.monotonic() < deadline:
        QTest.qWait(10)
        window.poll()
    window.poll_operator()
    while window.operator_checking and time.monotonic() < deadline:
        QTest.qWait(10)
        window.poll()
    assert store.pending() == [] and window.operator_window is None


def test_native_review_wake_reopens_known_pending_request_without_authorizing(window, monkeypatch):
    from actilo.infrastructure.trust import TrustStore

    request = window.approval_store.request("session", "Click", {"loc": [1, 2]}, 2, "review wake")
    request_id = request["request_id"]
    monkeypatch.setattr(window, "known_requests", {request_id})
    monkeypatch.setattr(window, "operator_checking", True)
    monkeypatch.setattr(window, "wake_signal", lambda: "review")
    opened = []
    monkeypatch.setattr(window, "open_operator", opened.append)
    window.poll_operator()
    assert window.review_pending and opened == []
    window.events.put(("operator", {request_id}))
    window.poll()
    assert opened == [request_id] and not window.review_pending
    assert not TrustStore(window.approval_store.directory).full_access()
    assert not window.approval_store.pending()[0]["approved"]


def test_invalid_legacy_wake_does_not_block_signed_approval_poll(monkeypatch, tmp_path):
    from actilo.infrastructure.approvals import ApprovalStore

    wake = tmp_path / "legacy-wake.json"
    wake.write_text("partial legacy notification")
    app = application()
    settings = SettingsService(tmp_path / "home", env={"LOCALAPPDATA": str(tmp_path / "home/appdata")})
    window = MainWindow(ROOT, settings, Path(sys.executable), service=make_service(tmp_path / "service"),
                        approval_store=ApprovalStore(tmp_path / "approvals"), wake_path=wake, auto_scan=False)
    request = window.approval_store.request("session", "Click", {"loc": [1, 2]}, 2, "legacy wake")
    opened = []
    monkeypatch.setattr(window, "open_operator", opened.append)
    try:
        window.poll_operator()
        deadline = time.monotonic() + 3
        while not opened and time.monotonic() < deadline:
            QTest.qWait(10)
            window.poll()
        assert opened == [request["request_id"]] and window.pending_approvals == 1
    finally:
        window.close()
        app.processEvents()


@pytest.fixture
def isolated_closing_manager(tmp_path):
    app = application()
    settings = SettingsService(tmp_path / "home", env={"LOCALAPPDATA": str(tmp_path / "home/appdata")})
    manager = MainWindow(ROOT, settings, Path(sys.executable), service=make_service(tmp_path / "service"), auto_scan=False)
    manager.show()
    app.processEvents()
    yield manager
    manager.close()
    app.processEvents()


def test_one_close_waits_without_modal_and_exits_after_chained_safe_work(isolated_closing_manager, tmp_path):
    manager = isolated_closing_manager
    entered, release, rollback_entered, rollback_release = (threading.Event() for _ in range(4))
    marker = tmp_path / "completed.txt"

    def work():
        entered.set()
        assert release.wait(5)
        return True

    def rollback():
        rollback_entered.set()
        assert rollback_release.wait(5)
        marker.write_text("safely completed")
        return True

    try:
        manager.run(work, lambda _: manager.run(rollback, rescan=False), rescan=False)
        assert entered.wait(3)
        assert not manager.close()  # Returns immediately, without a message box.
        assert manager.isVisible() and manager.close_requested and not marker.exists()
        release.set()
        deadline = time.monotonic() + 3
        while not rollback_entered.is_set() and time.monotonic() < deadline:
            QTest.qWait(10)
        assert rollback_entered.is_set() and manager.isVisible() and manager.close_requested
        rollback_release.set()
        deadline = time.monotonic() + 3
        while manager.isVisible() and time.monotonic() < deadline:
            QTest.qWait(10)
        assert not manager.isVisible() and not manager.busy
        assert marker.read_text() == "safely completed"
    finally:
        release.set()
        rollback_release.set()


def test_failed_work_retains_error_instead_of_silently_closing(isolated_closing_manager, monkeypatch):
    manager = isolated_closing_manager
    entered, release = threading.Event(), threading.Event()
    errors = []
    monkeypatch.setattr(manager, "error", lambda title, message: errors.append((title, message)))

    def fail():
        entered.set()
        assert release.wait(5)
        raise RuntimeError("preserved recovery information")

    try:
        manager.run(fail, rescan=False)
        assert entered.wait(3)
        assert not manager.close() and manager.close_requested
        release.set()
        deadline = time.monotonic() + 3
        while manager.busy and time.monotonic() < deadline:
            QTest.qWait(10)
        assert errors and manager.isVisible() and not manager.busy and not manager.close_requested
    finally:
        release.set()


@pytest.fixture
def operator_dialog(window, tmp_path, monkeypatch):
    from installer.ui.operator_dialog import OperatorCenter
    from actilo.infrastructure.approvals import ApprovalStore
    from actilo.infrastructure.policy import PolicyGate

    # Exercise real widgets and signed temporary records without depending on
    # another application's live human-review window or sending desktop input.
    monkeypatch.setattr("actilo.infrastructure.operator_ui.mark_operator_window", lambda _: None)
    monkeypatch.setattr("actilo.infrastructure.operator_ui.operator_review_active", lambda: False)
    store = ApprovalStore(tmp_path / "approval-checkbox")
    request = store.request("fixture-session", "Click", {"loc": [100, 200]}, 2, "isolated click", authorization_scope={"application": "notepad.exe"})
    dialog = OperatorCenter(window, store, request["request_id"])
    gate = PolicyGate(approvals=store)
    yield dialog, gate, request
    dialog.close()


def test_operator_unchecked_approval_is_single_use(operator_dialog, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from actilo.infrastructure.policy import PolicyBlocked

    dialog, gate, _ = operator_dialog
    assert not dialog.auto_approve.isChecked()
    assert dialog.approve_button.text() == "Approve once"
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    dialog.approve_button.click()
    assert not gate.trust.allows()
    assert gate.authorize("fixture-session", "Click", {"loc": [100, 200]}) == 2
    with pytest.raises(PolicyBlocked):
        gate.authorize("fixture-session", "Click", {"loc": [100, 200]})


def test_operator_full_access_immediately_covers_clients_and_restarts(operator_dialog):
    from actilo.infrastructure.policy import PolicyGate
    dialog, gate, _ = operator_dialog
    QTest.mouseClick(dialog.auto_approve, Qt.MouseButton.LeftButton)
    assert gate.trust.full_access() and gate.approvals.pending() == []
    assert not dialog.approve_button.isEnabled()
    assert gate.authorize("next-session", "Type", {"text": "next action"}, scope={"application": "other.exe"}) == 2
    restarted = PolicyGate(approvals=gate.approvals)
    assert restarted.authorize("reconnected", "PowerShell", {"command": "Get-Process"}) == 3
    QTest.mouseClick(dialog.auto_approve, Qt.MouseButton.LeftButton)
    assert not restarted.trust.automatic() and not restarted.allow_r3


def test_failed_full_access_save_restores_switch_and_reports_inline(operator_dialog, monkeypatch):
    dialog, gate, _ = operator_dialog
    def fail(**kwargs):
        raise OSError("disk unavailable")
    monkeypatch.setattr(dialog.trust, "grant_automatic", fail)
    QTest.mouseClick(dialog.auto_approve, Qt.MouseButton.LeftButton)
    assert not dialog.auto_approve.isChecked() and not gate.trust.allows()
    assert "disk unavailable" in dialog.default_notice.text()


def test_operator_request_expiry_never_approves(operator_dialog, monkeypatch):
    dialog, gate, request = operator_dialog
    monkeypatch.setattr("actilo.infrastructure.approvals.time.time", lambda: request["expires_at"] + 1)
    dialog.decide(True)
    assert not gate.approvals.consume("fixture-session", "Click", {"loc": [100, 200]})
    assert not gate.trust.allows()


def test_empty_or_automatic_review_does_not_pause_but_remains_protected(window, monkeypatch):
    import ctypes
    from types import SimpleNamespace
    from PySide6.QtWidgets import QDialog
    from installer.ui.operator_dialog import OperatorCenter
    from actilo.infrastructure import operator_ui
    from actilo.infrastructure.authorization import window_scope
    from actilo.infrastructure.policy import PolicyBlocked

    dialog = OperatorCenter(window, window.approval_store)
    popup = QDialog(dialog)
    hwnd = int(dialog.winId())
    native = ctypes.WinDLL("user32", use_last_error=True)

    # Enumerate just this actual native test window, ignoring unrelated operator
    # windows on the user's desktop. Property reads remain real Win32 calls.
    def enumerate_test_window(callback, parameter):
        return callback(hwnd, parameter)

    facade = SimpleNamespace(GetPropW=native.GetPropW, IsWindowVisible=native.IsWindowVisible,
                             EnumWindows=enumerate_test_window)
    try:
        assert operator_ui.is_operator_window(hwnd)
        assert operator_ui.is_operator_window(int(dialog.auto_approve.winId()))
        assert operator_ui.is_operator_window(int(popup.winId()))
        with pytest.raises(PolicyBlocked, match="authorization controls"):
            window_scope(hwnd)
        with monkeypatch.context() as patch:
            patch.setattr(ctypes, "WinDLL", lambda *args, **kwargs: facade)
            assert not operator_ui.operator_review_active()
        request = window.approval_store.request("fixture", "Click", {"loc": [1, 2]}, 2, "owned test")
        dialog.refresh()
        with monkeypatch.context() as patch:
            patch.setattr(ctypes, "WinDLL", lambda *args, **kwargs: facade)
            assert operator_ui.operator_review_active()
        dialog.trust.grant_automatic()
        dialog.refresh()
        with monkeypatch.context() as patch:
            patch.setattr(ctypes, "WinDLL", lambda *args, **kwargs: facade)
            assert not operator_ui.operator_review_active()
        assert not window.approval_store.consume("fixture", "Click", {"loc": [1, 2]}, request["request_id"])
        with pytest.raises(PolicyBlocked, match="authorization controls"):
            window_scope(hwnd)
    finally:
        popup.close()
        dialog.close()


def test_advanced_settings_groups_values_without_helper_descriptions(window):
    dialog = Preferences(window)
    QTest.qWait(50)
    assert dialog.body.contentsMargins().left() >= 24
    labels = [item.text() for item in dialog.findChildren(QLabel)]
    assert "Connection and logs" in labels and "Client executable paths" in labels
    assert not any("Codex CLI" in text for text in labels)
    assert dialog.fields["health_timeout"].width() >= 100
    editor = dialog.fields["health_timeout"]
    assert editor.width() >= editor.fontMetrics().horizontalAdvance(editor.text()) + 24
    assert dialog.fields["exe:deepseek"].accessibleName() == "DeepSeek Harness"
    dialog.close()


def test_client_check_boxes_keep_keyboard_accessibility_and_disabled_protection(window):
    control = window.selector.checks["deepseek"]
    assert isinstance(control, CheckBox)
    control.setFocus()
    QTest.keyClick(control, Qt.Key.Key_Space)
    assert control.isChecked() and "deepseek" in window.selection.selected
    interface = QAccessible.queryAccessibleInterface(control)
    assert interface.role() == QAccessible.Role.CheckBox and interface.state().checked
    disabled = window.selector.checks["codex"]
    assert not disabled.isEnabled()
    disabled.click()
    assert not disabled.isChecked()


def test_main_and_panel_headers_have_no_helper_copy_or_permanent_layout_buttons(window):
    labels = [item.text() for item in window.findChildren(QLabel)]
    assert not any("Install multiple clients" in text or "The Skill provides" in text or "Drag to move" in text or "Existing clients" in text or "Last check 20" in text for text in labels)
    for panel in window.workspace.panels.values():
        assert not panel.heading.findChildren(QPushButton)
    assert window.top_bar.isAncestorOf(window.settings_button)
    assert window.top_bar.isAncestorOf(window.about_button)
    assert not window.workspace.panels["actions"].isAncestorOf(window.settings_button)


def test_no_duplicate_brand_banner_and_footer_contains_only_action_controls(window):
    assert not any(item.text() == "Windows MCP" for item in window.findChildren(QLabel))
    assert not window.workspace.panels["actions"].findChildren(QProgressBar)
    assert window.settings_button.isVisible() and window.about_button.isVisible()
    footer_buttons = {item.text() for item in window.workspace.panels["actions"].content.findChildren(QPushButton)}
    assert footer_buttons == {"Install Skill + MCP", "Uninstall Skill + MCP"}


def test_progress_fades_without_moving_logs_and_new_task_cancels_old_timeout(window):
    strip = window.task_strip
    strip.begin()
    QTest.qWait(30)
    before = window.logs.geometry()
    strip.complete(True)
    assert strip.delay.interval() == 8000
    strip.delay.start(40)
    QTest.qWait(420)
    assert strip.content.isHidden() and strip.height() == HEIGHT
    assert window.logs.geometry() == before
    strip.begin()
    strip.complete(True)
    strip.begin()
    assert not strip.delay.isActive() and strip.content.isVisible()
    strip.complete(False)
    assert not strip.delay.isActive() and strip.content.isVisible()


def test_success_hide_timer_also_runs_while_maintenance_panel_is_parked(window):
    strip = window.task_strip
    strip.begin()
    dock = window.workspace.panels["maintenance"]
    dock.hide()
    assert not strip.content.isVisible() and not strip.content.isHidden()
    strip.complete(True)
    assert strip.delay.isActive()
    strip.delay.start(35)
    QTest.qWait(420)
    dock.show()
    assert strip.content.isHidden()


def test_task_progress_waits_for_actual_completion_and_never_displays_premature_100(window):
    release = threading.Event()
    def work():
        window.service.report(0.6, "Completed real steps")
        release.wait(5)
        return [{"ok": False}]
    assert window.run(work, rescan=False)
    assert not window.run(lambda: None)
    try:
        QTest.qWait(450)
        assert 5900 <= window.progress.value() < 6000
        assert window.busy
    finally:
        release.set()
    deadline = time.monotonic() + 5
    while window.busy and time.monotonic() < deadline:
        QTest.qWait(30)
    assert window.task_progress.failed
    assert window.task_progress.fraction < 1
    window._animate_progress(9999)
    assert window.percent_label.text() == "99%"
    window._animate_progress(10000)
    assert window.percent_label.text() == "100%"


def test_worker_releases_busy_even_if_the_error_log_cannot_be_written(window, monkeypatch):
    monkeypatch.setattr(window.service.log, "emit", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("fixture disk unavailable")))
    def fail():
        raise ValueError("fixture failure")
    window.run(fail, rescan=False)
    deadline = time.monotonic() + 3
    while window.busy and time.monotonic() < deadline:
        QTest.qWait(30)
    assert not window.busy and window.task_progress.failed


def test_expired_explicit_approval_never_switches_or_grants(window, tmp_path):
    from installer.ui.operator_dialog import OperatorCenter
    from actilo.infrastructure.approvals import ApprovalStore
    store = ApprovalStore(tmp_path / "approval-fixture")
    other = store.request("synthetic-session", "Files", {"operation": "write"}, 2, "isolated fixture")
    dialog = OperatorCenter(window, store, "0" * 32)
    assert dialog.request_id == "0" * 32
    assert not dialog.approve_button.isEnabled()
    assert not store.read(other["request_id"])["approved"]
    dialog.close()


def test_choice_popup_has_rounded_delegate_and_commits_only_explicit_selection(window):
    from installer.ui.controls import ChoiceDelegate
    popup = Appearance(window)
    choice = popup.controls["log_background"]
    original = choice.currentIndex()
    choice.showPopup()
    QTest.qWait(30)
    view = choice.popup.list
    assert isinstance(view.itemDelegate(), ChoiceDelegate)
    assert choice.popup.windowFlags() & Qt.WindowType.FramelessWindowHint
    assert choice.popup.layout().contentsMargins().top() == Flyout.MARGIN + 4
    target = choice.model().index(1, 0)
    QTest.mouseMove(view.viewport(), view.visualRect(target).center())
    assert choice.currentIndex() == original
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert not choice.popup.isVisible() and choice.currentIndex() == original
    choice.showPopup()
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=view.visualRect(target).center())
    assert choice.currentIndex() == 1 and not choice.popup.isVisible()
    assert window.settings.value["appearance"]["log_background"] != "warm"
    popup.close()


def test_automatic_update_hint_refreshes_open_menu_and_waits_for_user_click(window, monkeypatch):
    window.update_release = None
    hub = SettingsHub(window)
    assert not hub.controls["Check for updates"].notification_dot
    original = hub.size(), {name: item.geometry() for name, item in hub.controls.items()}
    release = {"available": True, "current": window.version, "latest": "99.0.0", "notes": "A new update", "kind": "installer"}
    window.events.put(("update_hint", release))
    window.poll()
    assert hub.controls["Check for updates"].notification_dot
    assert (hub.size(), {name: item.geometry() for name, item in hub.controls.items()}) == original
    hub.close()
    calls = []
    monkeypatch.setattr(window, "run", lambda *args, **kwargs: calls.append((args, kwargs)))
    dialog = Updates(window)
    assert not calls and dialog.download_button.isEnabled()
    assert "99.0.0" in dialog.notice.text()
    dialog.download_button.click()
    assert len(calls) == 1 and "Download" in calls[0][1]["title"]
    dialog.close()
    window.update_release = None


@pytest.mark.parametrize("kind", ["installer", "portable"])
def test_user_requested_update_launches_without_another_wizard_preview(window, monkeypatch, tmp_path, kind):
    from installer.ui import settings_dialog
    window.update_release = {"available": True, "current": window.version, "latest": "99.0.0", "kind": kind}
    dialog = Updates(window)
    path = tmp_path / "next.exe"
    calls = []
    monkeypatch.setattr(settings_dialog.sys, "frozen", True, raising=False)
    monkeypatch.setattr(window, "close", lambda: calls.append("close"))
    monkeypatch.setattr(dialog.updater, "launch_installer", lambda *args: calls.append("installer"))
    monkeypatch.setattr(dialog.updater, "prepare", lambda *args: (tmp_path / "plan.json", "nonce"))
    monkeypatch.setattr(settings_dialog, "start_update", lambda *args: calls.append("portable"))
    dialog.downloaded(path)
    deadline = time.monotonic() + 3
    while window.busy and time.monotonic() < deadline:
        QTest.qWait(30)
    assert calls == [kind, "close"]
    assert not any(isinstance(item, Preview) for item in window.dialogs)
    dialog.close()
    window.update_release = None


def test_clear_all_selection_keeps_rows_and_does_not_change_installed_files(window):
    selector, service = window.selector, window.service
    profile = service.backend.clients["codex"]
    files = [profile.config, profile.skill_root / "actilo/SKILL.md", service.backend.receipt_path(profile)]
    before = {path: path.read_bytes() for path in files}
    rows = dict(selector.entries)
    selector.select_all()
    names = [control.accessibleName() for control in selector.tools.findChildren(QPushButton)]
    assert names.index("Clear selection") == names.index("Select all available clients") + 1
    assert selector.clear_button.isEnabled() and window.install_button.isEnabled()
    assert not selector.select_all_button.isEnabled()
    assert window.selection_title.text() == f'Clients selected: {len(window.selection.selected)}'
    selector.clear_button.click()
    assert not window.selection.selected and not window.install_button.isEnabled()
    assert selector.entries == rows and not selector.clear_button.isEnabled()
    assert all(not checkbox.isChecked() for checkbox in selector.checks.values())
    assert not selector.checks["codex"].isEnabled()
    window.accept_states(service.inspect_all())
    assert not window.selection.selected and {path: path.read_bytes() for path in files} == before

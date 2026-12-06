"""Flat Fluent controls: activation, cancellation, touch, accessibility and palette contrast."""
import time
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QPoint
from PySide6.QtGui import QAccessible, QIcon, QColor
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtTest import QTest

from installer.ui.button import Button
from installer.ui.theme import PALETTES, application

ROOT = Path(__file__).resolve().parents[1]


def wait_for_release(button):
    # Qt's animation timer can deliver its final frame late on a busy CI
    # desktop. Wait for the real endpoint, rather than a fixed frame budget.
    deadline = time.monotonic() + 1
    while button._press != 0 and time.monotonic() < deadline:
        QTest.qWait(20)


@pytest.fixture
def control():
    app = application()
    button = Button("Upload", tone="primary")
    button.resize(260, 48)
    button.show()
    button.activateWindow()
    assert QTest.qWaitForWindowActive(button)
    yield button
    button.close()
    app.processEvents()


def test_mouse_press_releases_once_without_becoming_selected(control):
    clicks = []
    control.clicked.connect(lambda checked=False: clicks.append(checked))
    original = control.geometry()
    QTest.mousePress(control, Qt.MouseButton.LeftButton, pos=control.rect().center())
    QTest.qWait(110)
    assert control.isDown() and control._press > .95
    assert control.geometry() == original and not control.isCheckable()
    QTest.mouseRelease(control, Qt.MouseButton.LeftButton, pos=control.rect().center())
    wait_for_release(control)
    assert len(clicks) == 1 and not control.isDown() and control._press == 0


def test_drag_release_outside_never_activates(control):
    clicks = []
    control.clicked.connect(lambda checked=False: clicks.append(checked))
    QTest.mousePress(control, Qt.MouseButton.LeftButton, pos=control.rect().center())
    QTest.mouseMove(control, QPoint(-20, -20))
    QTest.mouseRelease(control, Qt.MouseButton.LeftButton, pos=QPoint(-20, -20))
    wait_for_release(control)
    assert not clicks and not control.isDown() and control._press == 0


@pytest.mark.parametrize("key", [Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_keyboard_activates_only_on_release_and_has_focus(control, key):
    clicks = []
    control.clicked.connect(lambda checked=False: clicks.append(checked))
    control.clearFocus()
    control.setFocus(Qt.FocusReason.TabFocusReason)
    assert control._keyboard_focus and control.hasFocus()
    QTest.keyPress(control, key)
    QTest.qWait(110)
    assert control.isDown() and not clicks
    QTest.keyRelease(control, key)
    QTest.qWait(160)
    assert len(clicks) == 1 and not control.isDown() and not control.isChecked()


def test_disabled_and_busy_controls_block_all_activation_and_keep_dimensions(control):
    clicks = []
    control.clicked.connect(lambda checked=False: clicks.append(checked))
    original = control.size()
    control.setEnabled(False)
    control.click()
    QTest.keyClick(control, Qt.Key.Key_Return)
    QTest.mouseClick(control, Qt.MouseButton.LeftButton)
    assert not clicks
    control.setEnabled(True)
    control.setLoading(True, progress=.3)
    assert not control.isEnabled() and control.size() == original
    assert "30%" in control.accessibleDescription()
    control.click()
    assert not clicks
    control.setEnabled(False)  # A caller's disable must survive the end of loading.
    control.setLoading(False)
    assert not control.isEnabled()


def test_loading_animation_stops_offscreen_and_reduced_motion_has_no_tween(control):
    control.setLoading(True)
    assert control.spinner.isActive()
    control.hide()
    assert not control.spinner.isActive()
    control.show()
    control.setReducedMotion(True)
    assert not control.spinner.isActive()
    control.setLoading(False)
    QTest.mousePress(control, Qt.MouseButton.LeftButton, pos=control.rect().center())
    assert control._press == 1 and control.press_animation.state() != control.press_animation.State.Running
    QTest.mouseRelease(control, Qt.MouseButton.LeftButton, pos=control.rect().center())
    assert control._press == 0


def test_native_set_disabled_survives_loading(control):
    control.setDisabled(True)
    control.setLoading(True)
    control.setLoading(False)
    assert not control.isEnabled()
    control.setDisabled(False)
    assert control.isEnabled()


def test_vector_icon_retains_its_logical_size_and_centre_at_high_dpi(control):
    source = str(ROOT / "installer/resources/icons/arrow-up.svg")
    assert QSvgRenderer(source).isValid()
    control.setIcon(QIcon(source))
    logical = []
    for ratio in (1.0, 1.5, 2.0):
        image = control.tinted_icon(60, QColor("#F4F9FC"), ratio).toImage()
        points = [(x, y) for y in range(image.height()) for x in range(image.width()) if image.pixelColor(x, y).alpha() > 200]
        assert points, f"The icon must render at device pixel ratio {ratio}"
        left, top = min(x for x, _ in points), min(y for _, y in points)
        right, bottom = max(x for x, _ in points), max(y for _, y in points)
        dpr = image.devicePixelRatio()
        logical.append(((right - left + 1) / dpr, (bottom - top + 1) / dpr))
        assert abs((left + right) / (2 * dpr) - 30) < 2
        assert abs((top + bottom) / (2 * dpr) - 30) < 2
    assert max(width for width, _ in logical) - min(width for width, _ in logical) < 1.5
    assert max(height for _, height in logical) - min(height for _, height in logical) < 1.5


def test_accessible_native_role_and_focus_are_preserved(control):
    control.setAccessibleName("选择本地文件")
    interface = QAccessible.queryAccessibleInterface(control)
    assert interface.role() == QAccessible.Role.Button
    assert interface.text(QAccessible.Text.Name) == "选择本地文件"
    control.setFocus(Qt.FocusReason.TabFocusReason)
    assert interface.state().focusable and interface.state().focused
    control.setEnabled(False)
    assert interface.state().disabled


def test_touch_press_and_release_follow_native_button_semantics(control):
    clicks = []
    control.clicked.connect(lambda checked=False: clicks.append(checked))
    device = QTest.createTouchDevice()
    position = control.rect().center()
    QTest.touchEvent(control, device).press(0, position, control).commit()
    QTest.qWait(120)
    assert control.isDown() and control._press > .95
    QTest.touchEvent(control, device).release(0, position, control).commit()
    wait_for_release(control)
    assert len(clicks) == 1 and not control.isDown() and control._press == 0


def test_text_is_never_elided_at_its_own_size_hint():
    application()
    for tone in ("neutral", "primary", "subtle"):
        for compact in (False, True):
            button = Button("撤销安装记录", tone=tone, compact=compact)
            button.resize(button.sizeHint())
            assert button.height() >= 32
            # Mirrors paintEvent: a 1.5px frame on each side, the content inset, then a 2px elision allowance.
            available = round(button.width() - 3 - 2 * button.inset()) + 2
            assert button.fontMetrics().elidedText(button.text(), Qt.TextElideMode.ElideRight, available) == button.text()


def test_unknown_tone_is_rejected():
    application()
    with pytest.raises(ValueError):
        Button("x", tone="glass")


def contrast(a, b):
    def luminance(color):
        parts = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4 for value in parts]
        return sum(value * weight for value, weight in zip(linear, (.2126, .7152, .0722)))
    lower, upper = sorted((luminance(a), luminance(b)))
    return (upper + .05) / (lower + .05)


@pytest.mark.parametrize("mode", list(PALETTES))
def test_palette_text_meets_wcag_aa_on_every_surface(mode):
    c = PALETTES[mode]
    for surface in ("bg", "surface", "subtle"):
        assert contrast(c["text"], c[surface]) >= 7
        assert contrast(c["secondary"], c[surface]) >= 4.5
        assert contrast(c["accent_text"], c[surface]) >= 4.5
    assert contrast(c["on_accent"], c["accent_fill"]) >= 4.5
    assert contrast(c["on_accent"], c["accent_fill_hover"]) >= 4.5
    for foreground, background in (("accent_text", "tint"), ("success", "success_bg"), ("warning", "warning_bg"), ("error", "error_bg"), ("secondary", "hover")):
        assert contrast(c[foreground], c[background]) >= 4.5, (foreground, background)
    assert contrast(c["control"], c["surface"]) >= 3  # Unchecked boxes and switch tracks.
    assert contrast(c["accent"], c["surface"]) >= 3  # Focus rings, checked boxes and progress.


def test_light_palette_is_the_requested_sky_blue_without_gradients():
    source = (ROOT / "installer/ui/theme.py").read_text(encoding="utf-8")
    assert PALETTES["light"]["accent"] == "#1E88E5"
    for module in ("theme", "button", "controls", "client_list", "overview", "workspace", "dialogs", "settings_dialog"):
        text = (ROOT / f"installer/ui/{module}.py").read_text(encoding="utf-8")
        assert "Gradient" not in text, module
    assert "glass" not in source.lower().replace("glass_strength", "")

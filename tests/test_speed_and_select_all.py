"""Faster actions and safer select-all: settle window, brisk pointer timing, Ctrl+A guards."""

from __future__ import annotations

import asyncio
import time

import pytest

from actilo.desktop import elements as el
from actilo.desktop import native_input as ni
from actilo.desktop import pointer_motion as pm
from tests.test_elements import make
from tests.tool_helpers import FakeMCP


def _observation(title="Doc", focus=None) -> el.Observation:
    return el.Observation(None, {1: title}, focus)


# ---- settle window -------------------------------------------------------------------------


class TestSettleWindow:
    def test_default_is_150_ms(self, monkeypatch):
        monkeypatch.delenv("ACTILO_SETTLE_MS", raising=False)
        assert el.settle_seconds() == pytest.approx(0.15)

    def test_zero_timeout_reads_once_without_sleep_or_claiming_a_quiet_window(self, monkeypatch):
        reads = []
        monkeypatch.setattr(el.time, "sleep", lambda _: pytest.fail("an immediate read must not sleep"))
        monkeypatch.setattr(el, "observe", lambda include_focus: reads.append(1) or _observation())
        assert el.wait_for_changes(_observation(), timeout=0) == []
        assert reads == [1]
        assert "immediate readback" in el.effects_line([], timeout=0)

    @pytest.mark.parametrize(
        ("value", "expected"),
        [("40", 0.04), ("0", 0.0), ("99999", 2.0), ("-5", 0.0), ("nope", 0.15), ("nan", 0.15)],
    )
    def test_env_override_is_clamped_and_garbage_falls_back(self, monkeypatch, value, expected):
        monkeypatch.setenv("ACTILO_SETTLE_MS", value)
        assert el.settle_seconds() == pytest.approx(expected)

    def test_nothing_changing_costs_the_quiet_window_not_the_full_timeout(self, monkeypatch):
        monkeypatch.setenv("ACTILO_SETTLE_MS", "80")
        monkeypatch.setattr(el, "observe", lambda include_focus=True: _observation())
        started = time.monotonic()
        assert el.wait_for_changes(_observation(), timeout=5.0) == []
        assert time.monotonic() - started < 0.5  # used to burn the whole timeout

    def test_timeout_still_caps_the_quiet_window(self, monkeypatch):
        monkeypatch.setenv("ACTILO_SETTLE_MS", "2000")
        monkeypatch.setattr(el, "observe", lambda include_focus=True: _observation())
        started = time.monotonic()
        el.wait_for_changes(_observation(), timeout=0.1)
        assert time.monotonic() - started < 0.5

    def test_a_visible_change_returns_immediately_without_waiting_out_the_window(self, monkeypatch):
        monkeypatch.setenv("ACTILO_SETTLE_MS", "2000")
        monkeypatch.setattr(el, "observe", lambda include_focus=True: _observation("Doc*"))
        started = time.monotonic()
        changes = el.wait_for_changes(_observation("Doc"), timeout=5.0)
        assert changes == ['window title changed: "Doc" -> "Doc*"']
        assert time.monotonic() - started < 0.5

    def test_a_change_that_appears_a_moment_later_is_still_caught(self, monkeypatch):
        monkeypatch.setenv("ACTILO_SETTLE_MS", "500")
        late = time.monotonic() + 0.1
        monkeypatch.setattr(
            el, "observe",
            lambda include_focus=True: _observation("Save As" if time.monotonic() > late else "Doc"),
        )
        assert el.wait_for_changes(_observation("Doc"), timeout=2.0)

    def test_the_no_change_line_states_the_window_so_the_agent_can_judge_it(self, monkeypatch):
        monkeypatch.setenv("ACTILO_SETTLE_MS", "150")
        assert "within 150 ms" in el.effects_line([])


# ---- brisk pointer motion --------------------------------------------------------------------


class TestPointerTiming:
    def test_short_hop_is_about_a_tenth_of_a_second_and_sweeps_are_capped(self):
        assert pm.travel_seconds(50, 24) < 0.15
        assert pm.travel_seconds(10_000_000, 1) == pytest.approx(0.28)

    def test_dwell_and_hold_are_short(self):
        assert pm.current_timing().dwell_s <= 0.02 and pm.current_timing().hold_s <= 0.03

    def test_every_press_is_hit_tested_exactly_once(self, monkeypatch):
        """The guard runs before each press -- but no longer an extra time before the loop."""
        calls = []

        class Guard:
            def __call__(self, x, y):
                calls.append((x, y))

        monkeypatch.setattr(pm, "move", lambda *a, **k: (10, 10))
        monkeypatch.setattr(pm, "gesture", _null_gesture)
        monkeypatch.setattr(ni, "cursor_position", lambda: (10, 10))
        monkeypatch.setattr(ni, "_check_active", lambda: None)
        monkeypatch.setattr(ni, "_wait", lambda seconds: None)
        monkeypatch.setattr(ni, "press", lambda button="left": None)
        monkeypatch.setattr(ni, "release", lambda button="left": None)
        pm.click(10, 10, count=2, target=Guard())
        assert calls == [(10, 10), (10, 10)]  # one per press, not three

    def test_a_hover_is_still_hit_tested_before_it_is_reported(self, monkeypatch):
        calls = []
        monkeypatch.setattr(pm, "move", lambda *a, **k: (4, 4))
        monkeypatch.setattr(pm, "gesture", _null_gesture)
        monkeypatch.setattr(ni, "_wait", lambda seconds: None)
        assert pm.click(4, 4, count=0, target=lambda x, y: calls.append((x, y))) == (4, 4)
        assert calls == [(4, 4)]


from contextlib import contextmanager  # noqa: E402


@contextmanager
def _null_gesture(target=None, *, budget=3.0):
    yield type("Job", (), {"token": None, "replans": 0})()


# ---- Ctrl+A / "clear the field" guard -------------------------------------------------------


def _page_body():
    # Chrome: the page body is a Document whose ValuePattern (the URL) is read-only.
    return make("Docs", "Document", capabilities=frozenset({"value", "text"}), state={"value": "https://x", "read_only": True})


class TestFocusClassification:
    @pytest.mark.parametrize("control_type", ["Button", "Hyperlink", "Text", "Pane", "Group", "ListItem", "Window"])
    def test_controls_that_never_take_text_are_non_text(self, control_type):
        assert el.is_non_text_focus(make(control_type=control_type))

    def test_browser_page_body_is_non_text(self):
        assert el.is_non_text_focus(_page_body())

    @pytest.mark.parametrize(
        "element",
        [
            make("Name", "Edit", capabilities=frozenset({"value"}), state={"value": "x", "read_only": False}),
            make("Body", "Document", capabilities=frozenset({"text"})),  # Word-like editor: not read-only
            make("Editor", "Document", capabilities=frozenset({"value", "text"}), state={"read_only": False}),
            make("Combo", "ComboBox"),
            make("Pw", "Edit", password=True),
            make("Canvas", "Custom"),
        ],
    )
    def test_text_inputs_and_unknown_controls_are_never_blocked(self, element):
        assert not el.is_non_text_focus(element)

    def test_unreadable_focus_is_not_blocked(self):
        assert not el.is_non_text_focus(None)


class TestRequireTextFocus:
    def test_refuses_when_the_click_missed_the_field(self, monkeypatch):
        monkeypatch.setattr(el, "focused_element", _page_body)
        with pytest.raises(el.ElementError, match="NOT_A_TEXT_FIELD") as exc:
            el.require_text_focus("Ctrl+A / Backspace")
        assert "was NOT sent" in str(exc.value) and "select_text" in str(exc.value)

    def test_passes_for_a_text_field_and_for_unknown_focus(self, monkeypatch):
        monkeypatch.setattr(el, "focused_element", lambda: make("Name", "Edit"))
        el.require_text_focus("x")
        monkeypatch.setattr(el, "focused_element", lambda: None)
        el.require_text_focus("x")

    def test_waits_for_focus_that_lands_a_moment_after_the_click(self, monkeypatch):
        late = time.monotonic() + 0.08
        monkeypatch.setattr(
            el, "focused_element",
            lambda: make("Name", "Edit") if time.monotonic() > late else _page_body(),
        )
        el.require_text_focus("x")  # no raise: focus arrived inside the grace window

    def test_keyboard_replace_sends_no_keys_when_focus_is_on_the_page(self, monkeypatch):
        sent = []
        element = make("Search", "Edit", capabilities=frozenset({"value"}))
        monkeypatch.setattr(el, "prepare_for_pointer", lambda desktop, e: (5, 5, e, []))
        monkeypatch.setattr(el, "pointer_guard", lambda e: None)
        monkeypatch.setattr(el, "root_at", lambda x, y: 1)
        monkeypatch.setattr(el, "ensure_foreground", lambda desktop, hwnd: None)
        monkeypatch.setattr(el, "focused_element", _page_body)
        monkeypatch.setattr(ni, "click", lambda *a, **k: (5, 5))
        monkeypatch.setattr(ni, "press_keys", lambda spec, *a, **k: sent.append(spec))
        monkeypatch.setattr(ni, "type_text", lambda text: sent.append(text))
        with pytest.raises(el.ElementError, match="NOT_A_TEXT_FIELD"):
            el.keyboard_replace(object(), element, "hello", clear=True)
        assert sent == []  # no Ctrl+A, no Backspace, nothing typed

    def test_keyboard_replace_still_works_in_a_real_field(self, monkeypatch):
        sent = []
        element = make("Search", "Edit", capabilities=frozenset({"value"}))
        monkeypatch.setattr(el, "prepare_for_pointer", lambda desktop, e: (5, 5, e, []))
        monkeypatch.setattr(el, "pointer_guard", lambda e: None)
        monkeypatch.setattr(el, "root_at", lambda x, y: 1)
        monkeypatch.setattr(el, "ensure_foreground", lambda desktop, hwnd: None)
        monkeypatch.setattr(el, "focused_element", lambda: make("Search", "Edit"))
        monkeypatch.setattr(ni, "click", lambda *a, **k: (5, 5))
        monkeypatch.setattr(ni, "press_keys", lambda spec, *a, **k: sent.append(spec))
        monkeypatch.setattr(ni, "type_text", lambda text: sent.append(text))
        el.keyboard_replace(object(), element, "hello", clear=True)
        assert sent == ["ctrl+a", "backspace", "hello"]


class TestShortcutSelectAllWarning:
    def _tools(self, desktop):
        from actilo.tools import input as input_tools

        mcp = FakeMCP()
        input_tools.register(mcp, get_desktop=lambda: desktop, get_analytics=lambda: None)
        return mcp.tools

    @pytest.fixture(autouse=True)
    def _quiet_observation(self, monkeypatch):
        monkeypatch.setattr(el, "observe", lambda include_focus=True: _observation())
        monkeypatch.setattr(el, "wait_for_changes", lambda *a, **k: [])

    class _Desktop:
        def __init__(self):
            self.sent = []

        def shortcut(self, shortcut, repeat=1):
            self.sent.append(shortcut)

    def test_warns_when_ctrl_a_lands_on_a_page_but_still_sends_it(self, monkeypatch):
        monkeypatch.setattr(el, "focused_element", _page_body)
        desktop = self._Desktop()
        result = asyncio.run(self._tools(desktop)["Shortcut"](shortcut="ctrl+a"))
        assert desktop.sent == ["ctrl+a"]  # select-all on a page can be exactly what is wanted
        assert "WARNING" in result and "not a text field" in result and "select_text" in result

    def test_no_warning_inside_a_text_field(self, monkeypatch):
        monkeypatch.setattr(el, "focused_element", lambda: make("Name", "Edit"))
        result = asyncio.run(self._tools(self._Desktop())["Shortcut"](shortcut="ctrl+a"))
        assert "WARNING" not in result

    def test_other_shortcuts_do_not_even_look_at_the_focus(self, monkeypatch):
        monkeypatch.setattr(el, "focused_element", lambda: pytest.fail("only Ctrl+A needs the focus check"))
        result = asyncio.run(self._tools(self._Desktop())["Shortcut"](shortcut="ctrl+c"))
        assert "WARNING" not in result

    def test_a_ctrl_a_step_inside_a_chord_sequence_is_noticed(self, monkeypatch):
        monkeypatch.setattr(el, "focused_element", _page_body)
        result = asyncio.run(self._tools(self._Desktop())["Shortcut"](shortcut="ctrl+a ctrl+c"))
        assert "WARNING" in result


# ---- "Ctrl+A" is Ctrl+A, not Ctrl+Shift+A ----------------------------------------------------


class TestUppercaseLetterInShortcuts:
    @pytest.mark.parametrize("spec", ["ctrl+A", "Ctrl+A", "CTRL+A", "alt+F"])
    def test_letter_case_does_not_add_shift_when_a_modifier_is_present(self, spec):
        chord = ni.parse_chord(spec)
        assert ni.VK_SHIFT not in chord.modifiers
        assert chord == ni.parse_chord(spec.lower())

    def test_shift_is_still_available_when_asked_for_explicitly(self):
        assert ni.VK_SHIFT in ni.parse_chord("ctrl+shift+A").modifiers

    def test_a_lone_capital_letter_still_means_a_capital(self):
        assert ni.VK_SHIFT in ni.parse_chord("A").modifiers

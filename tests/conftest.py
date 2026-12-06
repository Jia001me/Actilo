import atexit
import ctypes
import os
import shutil
import tempfile

import pytest

# Never touch the operator's real home: the policy gate, audit log and settings default to
# ~/.actilo, which belongs to the installed program. Redirect it before anything imports actilo.
_TEST_HOME = tempfile.mkdtemp(prefix="actilo-test-home-")
atexit.register(shutil.rmtree, _TEST_HOME, ignore_errors=True)
for _name in ("USERPROFILE", "HOME"):
    os.environ[_name] = _TEST_HOME
os.environ["LOCALAPPDATA"] = os.path.join(_TEST_HOME, "AppData", "Local")
os.environ["APPDATA"] = os.path.join(_TEST_HOME, "AppData", "Roaming")

# Disable the post-screenshot flash overlay during the test suite. The overlay
# spawns a Tk window on a daemon thread which races with pytest teardown and
# can crash the interpreter. Tests for the flash itself set/clear this env var
# explicitly via monkeypatch.
os.environ.setdefault("ACTILO_DISABLE_FLASH", "1")
# Native text assertions use a fixed locale. The packaged smoke tests cover both.
os.environ["ACTILO_UI_LANGUAGE"] = "en"

from actilo.tree.views import BoundingBox, Center, TreeElementNode, ScrollElementNode  # noqa: E402 - needs the redirected home
from actilo.desktop.views import Window, Status, DesktopState  # noqa: E402


@pytest.fixture(autouse=True)
def block_unmocked_unit_input(request, monkeypatch):
    """Only the explicit tests/desktop harness may reach real Windows input APIs.

    Backend migrations must fail a unit test instead of moving the operator's pointer.
    Individual unit tests may replace these guards with their own recording stubs.
    """
    if request.node.path.parent.name == "desktop":
        return
    if request.node.path.name != "test_execution_security.py":
        from actilo.infrastructure import execution_security
        # Unit targets are synthetic HWNDs/PIDs. Security-specific and real
        # desktop acceptance use actual tokens and are never patched here.
        monkeypatch.setattr(execution_security, "require_standard", lambda pid=None: {"elevated": False, "integrity": 0x2000})
        monkeypatch.setattr(execution_security, "check_window", lambda hwnd: None)
    from actilo.desktop import native_input
    from actilo.desktop import coordination

    # Synthetic desktop jobs must not reserve the operator's production mutex.
    # Process-boundary tests explicitly pass this private namespace to their child.
    monkeypatch.setattr(coordination, "NAME", rf"Local\WindowsMCP.Test.{os.getpid()}")

    def blocked(*args, **kwargs):
        pytest.fail("Unit tests must stub native input; real input belongs in tests/desktop")

    for library in (native_input._user32, ctypes.windll.user32):
        for name in ("SendInput", "SetCursorPos", "mouse_event", "keybd_event"):
            monkeypatch.setattr(library, name, blocked)

@pytest.fixture
def sample_bounding_box():
    return BoundingBox(left=100, top=50, right=300, bottom=150, width=200, height=100)


@pytest.fixture
def sample_center():
    return Center(x=200, y=100)


@pytest.fixture
def sample_tree_element_node(sample_bounding_box, sample_center):
    return TreeElementNode(
        bounding_box=sample_bounding_box,
        center=sample_center,
        name="OK",
        control_type="Button",
        window_name="Notepad",
        metadata={
            "value": "",
            "shortcut": "Alt+O",
            "has_focused": True,
        },
    )


@pytest.fixture
def sample_scroll_element_node(sample_bounding_box, sample_center):
    return ScrollElementNode(
        name="Document",
        control_type="Pane",
        window_name="Notepad",
        bounding_box=sample_bounding_box,
        center=sample_center,
        metadata={
            "horizontal_scrollable": False,
            "horizontal_scroll_percent": 0.0,
            "vertical_scrollable": True,
            "vertical_scroll_percent": 42.5,
            "has_focused": False,
        },
    )


@pytest.fixture
def sample_window(sample_bounding_box):
    return Window(
        name="Untitled - Notepad",
        is_browser=False,
        depth=0,
        status=Status.NORMAL,
        bounding_box=sample_bounding_box,
        handle=12345,
        process_id=6789,
    )


@pytest.fixture
def sample_desktop_state(sample_window):
    return DesktopState(
        active_desktop={"name": "Desktop 1", "id": "abc-123"},
        all_desktops=[
            {"name": "Desktop 1", "id": "abc-123"},
            {"name": "Desktop 2", "id": "def-456"},
        ],
        active_window=sample_window,
        windows=[sample_window],
    )

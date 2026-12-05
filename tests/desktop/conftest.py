"""Real-desktop tests: the tools drive a genuine Win32 application and we check what it received.

Opt-in only -- they move the real mouse and type real keys, so they never run by accident:

    set ACTILO_DESKTOP_TESTS=1
    uv run pytest tests/desktop -v

Safety: the fixture window is topmost and closes itself after two minutes; every raw coordinate
the tests use is checked to belong to the fixture process right before the tool is called, and
keyboard tools refuse to type unless the fixture window is in the foreground. Keep your hands off
the mouse and keyboard while the suite runs (about a minute).
"""

from __future__ import annotations

import asyncio
import ctypes
import ctypes.wintypes as wt
import contextvars
import json
import os
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest

from tests.tool_helpers import FakeMCP
from tests.fixtures.process import fixture_owner, stop_fixture

ENABLED = os.getenv("ACTILO_DESKTOP_TESTS", "").strip().lower() in {"1", "true", "yes", "on"}

if not ENABLED:
    collect_ignore_glob = ["test_*.py"]

FIXTURE_SCRIPT = Path(__file__).resolve().parents[1] / "fixtures" / "win32_fixture.py"
_fixture_clip = contextvars.ContextVar("fixture_cursor_bounds", default=None)


def pytest_addoption(parser):
    from actilo.infrastructure.config import SPEEDS

    parser.addoption("--fixture-speed", choices=tuple(SPEEDS), default="balanced",
                     help="Apply this interaction speed to the isolated desktop runtime")
    parser.addoption("--fixture-cursor", action="store_true", default=False,
                     help="Temporarily constrain the pointer to each test window; restore its prior clip afterwards")


@contextmanager
def fixture_cursor(instance, enabled):
    if not enabled:
        yield
        return
    from tests.desktop.guard import pid_of

    if pid_of(instance.hwnd) != instance.pid:
        raise RuntimeError("Fixture identity changed before setting test cursor bounds")
    user32 = ctypes.windll.user32
    user32.GetClipCursor.argtypes = (ctypes.POINTER(wt.RECT),)
    user32.ClipCursor.argtypes = (ctypes.POINTER(wt.RECT),)
    original, bounded = wt.RECT(), wt.RECT(*instance.window)
    if not user32.GetClipCursor(ctypes.byref(original)):
        raise RuntimeError("Cannot save the original cursor restriction")
    if not user32.ClipCursor(ctypes.byref(bounded)):
        raise RuntimeError("Cannot establish fixture cursor bounds")
    token = _fixture_clip.set({"pid": instance.pid, "bounds": tuple(instance.window)})
    try:
        yield
    finally:
        _fixture_clip.reset(token)
        if not user32.ClipCursor(ctypes.byref(original)):
            raise RuntimeError("Could not restore the original cursor restriction")


class FixtureApp:
    """One running instance of ``tests/fixtures/win32_fixture.py``."""

    def __init__(self, directory: Path, title: str, lifetime: float = 120.0, *, static_frame: bool = False) -> None:
        self.title = title
        self.log = directory / f"{uuid.uuid4().hex}.jsonl"
        self.owner = None
        command = [sys.executable, str(FIXTURE_SCRIPT), str(self.log), title, str(lifetime)]
        self.proc = subprocess.Popen(command + (["--static-frame"] if static_frame else []))
        deadline = time.monotonic() + 20
        ready = None
        while time.monotonic() < deadline and ready is None and self.proc.poll() is None:
            ready = next((e for e in self.events() if e["ev"] == "ready"), None)
            time.sleep(0.05)
        if ready is None:
            self.close()
            raise RuntimeError(f"fixture did not start (exit code {self.proc.poll()})")
        self.hwnd: int = ready["hwnd"]
        self.pid: int = ready["pid"]
        self.owner = fixture_owner(self.proc, self.pid)
        self.window: list[int] = ready["window"]
        self.canvas: list[int] = ready["canvas"]
        self.controls: dict[str, list[int]] = ready["controls"]
        time.sleep(0.3)
        if self.proc.poll() is not None:
            raise RuntimeError("fixture exited right after start-up")

    def events(self, since: int = 0) -> list[dict]:
        try:
            with open(self.log, encoding="utf-8") as handle:
                lines = [json.loads(line) for line in handle if line.strip()]
        except FileNotFoundError:
            return []
        return lines[since:]

    def mark(self) -> int:
        return len(self.events())

    def wait_for(self, predicate, since: int, timeout: float = 3.0) -> list[dict]:
        deadline = time.monotonic() + timeout
        while True:
            found = [event for event in self.events(since) if predicate(event)]
            if found or time.monotonic() >= deadline:
                return found
            time.sleep(0.05)

    def center(self, control: str) -> tuple[int, int]:
        left, top, right, bottom = self.controls[control] if control != "canvas" else self.canvas
        return (left + right) // 2, (top + bottom) // 2

    def close(self) -> None:
        stop_fixture(self.proc, self.owner)


@pytest.fixture(scope="session", autouse=True)
def isolated_desktop_authority(tmp_path_factory, request):
    """Real fixture actions never reuse the user's approval, trust or audit storage."""
    if not ENABLED:
        yield
        return
    from tests.desktop.guard import on_input_desktop

    if not on_input_desktop():
        pytest.exit("The test process is not on the Windows input desktop. Open an interactive Windows session.", 4)
    from actilo.engine import sessions
    from actilo.infrastructure.policy import PolicyGate
    from actilo.infrastructure.approvals import ApprovalStore
    from actilo.infrastructure.config import MotionSettings
    from actilo.infrastructure.audit import AuditLog
    from actilo import server

    directory = tmp_path_factory.mktemp("desktop-authority")
    workspace = directory / "workspace"
    workspace.mkdir()
    runtime = sessions.EngineRuntime(PolicyGate(roots=[workspace], approvals=ApprovalStore(directory / "approvals")),
                                     motion=MotionSettings(speed=request.config.getoption("--fixture-speed")))
    runtime.audit = AuditLog(directory / "audit.jsonl")
    previous, previous_mcp = sessions._runtime, server._mcp
    sessions._runtime, server._mcp = runtime, None
    try:
        yield
    finally:
        asyncio.run(runtime.close())
        sessions._runtime, server._mcp = previous, previous_mcp


@pytest.fixture(scope="session")
def desktop():
    from actilo.desktop.service import Desktop
    from actilo.runtime import call_on_desktop

    os.environ.setdefault("ACTILO_DISABLE_FLASH", "1")
    return call_on_desktop(Desktop)


@pytest.fixture(scope="session")
def tools(desktop):
    from actilo.tools import register_all

    mcp = FakeMCP()
    register_all(mcp, get_desktop=lambda: desktop, get_analytics=lambda: None)
    return mcp.tools


@pytest.fixture
def call(tools):
    def run(tool_name: str, /, **kwargs):
        # The harness is the local operator and approves each exact fixture action;
        # it does not bypass the server gateway or permit arbitrary R3 commands.
        from actilo.engine.sessions import get_runtime

        runtime = get_runtime()
        arguments = runtime.normalize(tool_name, kwargs)
        from actilo.runtime import call_on_desktop

        with runtime.bind("local") as state:
            scope = call_on_desktop(runtime.scope_resolver, tool_name, arguments, state)
        clip = _fixture_clip.get()
        if clip is not None:
            # A modal dialog can extend past its fixture's main window. Expand only
            # for windows independently resolved to this exact fixture process.
            import win32gui

            rectangles = [clip["bounds"]]
            for window in scope.get("windows", [scope]):
                if window.get("pid") == clip["pid"] and window.get("window"):
                    rectangles.append(win32gui.GetWindowRect(window["window"]))
            bounds = wt.RECT(min(r[0] for r in rectangles), min(r[1] for r in rectangles),
                             max(r[2] for r in rectangles), max(r[3] for r in rectangles))
            if not ctypes.windll.user32.ClipCursor(ctypes.byref(bounds)):
                raise RuntimeError("Cannot set bounds for the fixture's owned dialog")
        risk = runtime.policy.risk(tool_name, arguments, scope)
        if risk >= 2:
            request = runtime.policy.approvals.request(runtime.current().session_id, tool_name, arguments, risk, "Authorized fixture-only regression action", authorization_scope=scope)
            runtime.policy.approvals.approve(request["request_id"])
        return asyncio.run(tools[tool_name](**kwargs))

    return run


@pytest.fixture
def app(tmp_path, request):
    instance = FixtureApp(tmp_path, f"WMCP Fixture {uuid.uuid4().hex[:6]}")
    try:
        with fixture_cursor(instance, request.config.getoption("--fixture-cursor")):
            yield instance
    finally:
        instance.close()


@pytest.fixture
def make_app(tmp_path):
    started: list[FixtureApp] = []

    def start(title: str | None = None, *, static_frame: bool = False) -> FixtureApp:
        instance = FixtureApp(tmp_path, title or f"WMCP Fixture {uuid.uuid4().hex[:6]}", static_frame=static_frame)
        started.append(instance)
        return instance

    yield start
    for instance in started:
        instance.close()

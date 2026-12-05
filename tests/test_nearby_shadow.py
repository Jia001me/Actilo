"""Coordinate-click shadow estimates, including incomplete and ambiguous UIA observations."""

import asyncio
from types import SimpleNamespace

import pytest

from actilo.desktop import elements, nearby
from actilo.engine.sessions import EngineRuntime
from actilo.tools import input as input_tools
from tests.test_elements import make
from tests.tool_helpers import register_tools


@pytest.fixture
def scene(monkeypatch):
    window = SimpleNamespace(handle=0x100, name="Editor", process_id=42, pid=42)
    box = SimpleNamespace(left=10, top=10, right=110, bottom=40)
    saved = SimpleNamespace(window_name="Editor", name="Save", bounding_box=box)
    tree = SimpleNamespace(interactive_nodes=[saved])
    state = SimpleNamespace(active_window=window, windows=[], tree_state=tree)
    desktop = SimpleNamespace(desktop_state=state, element_registry=elements.ElementRegistry())
    original = make("Window", "Pane", capabilities=frozenset())
    nodes = [make()]
    monkeypatch.setattr(elements, "root_at", lambda x, y: window.handle)
    monkeypatch.setattr(elements, "window_info", lambda handle: window)
    monkeypatch.setattr(elements, "walk_bounded", lambda *a, **kw: (nodes, False, []))
    monkeypatch.setattr(elements, "hits", lambda node, x, y: True)
    return desktop, original, nodes


@pytest.mark.parametrize(("offset", "expected"), [(5, "would_snap"), (8, "would_snap"), (9, "no_candidate")])
def test_radius_uses_reachable_physical_pixels(scene, offset, expected):
    desktop, hit, nodes = scene
    nodes.append(make())
    outcome, hints = nearby.inspect_point(desktop, hit, 50, 10 - offset)
    assert outcome == expected
    assert hints.count("Save") == 1
    assert f'#0 Button "Save" (+0,+{offset})' in hints


def test_tie_and_incomplete_scan_never_count_as_unique(scene, monkeypatch):
    desktop, hit, nodes = scene
    nodes.append(make("Other", runtime_id=(4,), rect=(60, 0, 90, 12)))
    assert nearby.inspect_point(desktop, hit, 56, 5)[0] == "multiple_candidates"
    nodes.pop()
    for truncated, diagnostics in ((True, []), (False, ["provider unavailable"])):
        monkeypatch.setattr(elements, "walk_bounded", lambda *a, **kw: (nodes, truncated, diagnostics))
        assert nearby.inspect_point(desktop, hit, 56, 5)[0] == "incomplete"
    nodes.extend(make(str(i), runtime_id=(10, i)) for i in range(7))
    monkeypatch.setattr(elements, "walk_bounded", lambda *a, **kw: (nodes, False, []))
    monkeypatch.setattr(elements, "hits", lambda node, *p: node.name == "Save")
    assert nearby.inspect_point(desktop, hit, 56, 5)[0] == "incomplete"


def test_window_identity_and_occlusion(scene, monkeypatch):
    desktop, hit, _ = scene
    desktop.desktop_state.windows.append(SimpleNamespace(handle=999, name="Editor", process_id=42))
    outcome, hints = nearby.inspect_point(desktop, hit, 50, 5)
    assert outcome == "would_snap" and 'e1 Button "Save"' in hints
    monkeypatch.setattr(elements, "root_at", lambda x, y: 0x100 if y < 10 else 999)
    assert nearby.inspect_point(desktop, hit, 50, 5) == ("no_candidate", "")
    assert nearby.inspect_point(desktop, hit, 50, 15) == ("unidentified", "")


def test_coordinate_dispatch_stays_at_original_point_and_counts_only_its_session(scene, monkeypatch):
    desktop, hit, _ = scene
    sent = []
    desktop.click = lambda loc, **kwargs: sent.append(tuple(loc)) or tuple(loc)
    monkeypatch.setattr(elements, "element_at", lambda x, y: hit)
    monkeypatch.setattr(elements, "observe", lambda: None)
    monkeypatch.setattr(elements, "wait_for_changes", lambda *a, **kw: [])
    click = register_tools(input_tools.register, desktop)["Click"]
    runtime = EngineRuntime()
    with runtime.bind("first") as first:
        assert "Nearby:" in asyncio.run(click(loc=[50, 5]))
        asyncio.run(click(loc=[50, 5], clicks=0))
    assert sent == [(50, 5), (50, 5)]
    assert first.click_outcomes == {"would_snap": 1}
    assert runtime.session("second").click_outcomes == {}

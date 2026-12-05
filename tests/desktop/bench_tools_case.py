"""Collected explicitly by scripts/bench_tools.py; all actual input is scoped to our fixture."""

import math
import platform
import statistics
import time
from dataclasses import replace
from types import SimpleNamespace

import win32api
import win32con
import win32gui

from actilo.desktop import native_input
from actilo.engine.sessions import get_runtime
from actilo.profiling import measure_action
from tests.desktop.conftest import fixture_cursor
from tests.desktop.guard import assert_foreground_owned, assert_point_owned


def check_displays(app):
    original = win32gui.GetWindowRect(app.hwnd)
    results = []
    flags = win32con.SWP_NOSIZE | win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE
    try:
        for handle, _, _ in win32api.EnumDisplayMonitors():
            info = win32api.GetMonitorInfo(handle)
            left, top, right, bottom = info["Work"]
            if win32api.MonitorFromWindow(app.hwnd) != handle:
                win32gui.SetWindowPos(app.hwnd, 0, left, top, 0, 0, flags)
            bounds = win32gui.GetWindowRect(app.hwnd)
            x0, y0, x1, y1 = (max(left, bounds[0]) + 20, max(top, bounds[1]) + 60,
                              min(right, bounds[2]) - 20, min(bottom, bounds[3]) - 20)
            if x1 <= x0 or y1 <= y0:
                raise RuntimeError("The fixture cannot be reached on this display")
            view = SimpleNamespace(hwnd=app.hwnd, pid=app.pid, window=bounds)
            errors = []
            with fixture_cursor(view, True):
                for point in ((x0, y0), ((x0 + x1) // 2, (y0 + y1) // 2), (x1, y1)):
                    assert_point_owned(*point, {app.pid})
                    native_input.move_to(*point)
                    actual = native_input.cursor_position()
                    errors.append(max(abs(x - y) for x, y in zip(point, actual, strict=True)))
            results.append({"display": info["Device"], "bounds": list(info["Monitor"]),
                            "samples": len(errors), "max_error_px": max(errors)})
    finally:
        win32gui.SetWindowPos(app.hwnd, 0, original[0], original[1], 0, 0, flags)
    return results


def test_benchmark_fixture(app, call, benchmark_run, monkeypatch):
    options, report = benchmark_run
    runtime = get_runtime()
    monkeypatch.setattr(runtime, "motion", replace(runtime.motion, speed=options.speed))
    pids = {app.pid}
    window = str(app.hwnd)
    call("App", mode="switch", handle=app.hwnd)
    assert_foreground_owned(pids)
    displays = check_displays(app)
    call("Snapshot", window=window)
    state = get_runtime().session("local").desktop_state
    save = next(i for i, node in enumerate(state.tree_state.interactive_nodes) if node.name == "Save")
    name_point = app.center("name")

    rows = {name: [] for name in ("Click", "Type", "Shortcut")}
    hits = 0
    for _ in range(options.samples):
        for name, kwargs in (("Click", {"label": save}),
                             ("Type", {"loc": list(name_point), "text": "x"}),
                             ("Shortcut", {"window": window, "shortcut": "end"})):
            assert_foreground_owned(pids)
            assert_point_owned(*(app.center("save") if name == "Click" else name_point), pids)
            mark = app.mark()
            with measure_action() as stages:
                started = time.perf_counter()
                call(name, **kwargs)
                elapsed = (time.perf_counter() - started) * 1000
            if name == "Click":
                hits += int(bool(app.wait_for(lambda e: e.get("control") == "save", mark)))
            if name == "Type":
                assert app.wait_for(lambda e: e.get("control") == "name" and e.get("value", "").endswith("x"), mark)
            rows[name].append((elapsed, stages))
    # Keep the timed label/keyboard sequence comparable to previous baselines.
    # Measure raw-coordinate accuracy separately against the application's click log.
    point = app.center("save")
    session = runtime.session("local")
    initial_counts = session.click_outcomes.copy()
    coordinate_hits = 0
    for _ in range(options.samples):
        assert_foreground_owned(pids)
        assert_point_owned(*point, pids)
        mark = app.mark()
        call("Click", loc=list(point))
        coordinate_hits += int(bool(app.wait_for(lambda e: e.get("control") == "save", mark)))
    report.update(speed=options.speed, samples=options.samples, python=platform.python_version(),
                  click_hits=hits, click_attempts=options.samples, tools={},
                  coordinate_click_hits=coordinate_hits, coordinate_click_attempts=options.samples,
                  coordinate_shadow=dict(session.click_outcomes - initial_counts),
                  pointer_check=displays)
    save_node = state.tree_state.interactive_nodes[save]
    offsets = []
    for offset in (5, 8, 10, 15):
        point = [save_node.center.x, save_node.bounding_box.top - offset]
        assert_foreground_owned(pids)
        assert_point_owned(*point, pids)
        counts_before, mark = session.click_outcomes.copy(), app.mark()
        result = call("Click", loc=point)
        suggested = f'#{save} Button "Save"' in result
        clicked = any(event.get("control") == "save" for event in app.events(mark))
        offsets.append({"offset_px": offset, "suggested_save": suggested, "clicked_save": clicked,
                        "shadow": dict(session.click_outcomes - counts_before)})
        assert suggested and not clicked, (offset, result, app.events(mark))
    report["nearby_offsets"] = offsets
    for name, samples in rows.items():
        times = sorted(row[0] for row in samples)
        report["tools"][name] = {
            "p50_ms": round(statistics.median(times), 2),
            "p95_ms": round(times[math.ceil(.95 * len(times)) - 1], 2),
            "stage_p50_ms": {key: round(statistics.median(s.get(key, 0) for _, s in samples), 2)
                             for key in ("authorization", "glide", "hit_test", "settle")},
        }
    assert hits == coordinate_hits == options.samples and all(d["max_error_px"] == 0 for d in displays), report

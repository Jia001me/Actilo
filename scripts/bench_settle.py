"""Compare UIA notifications with live Win32 title reads on a dedicated, non-activating window."""

import argparse
import json
from pathlib import Path
import statistics
import sys
import tempfile
import time

import win32gui

from actilo.desktop.elements import poll_changes
from actilo.infrastructure.config import SPEEDS
from actilo.uia.enums import PropertyId
from actilo.watchdog.service import WatchDog


def sample(app, watchdog, quiet, new_title):
    from tests.desktop.guard import pid_of

    if pid_of(app.hwnd) != app.pid:
        raise RuntimeError("The benchmark window no longer belongs to its fixture")
    before = win32gui.GetWindowText(app.hwnd)
    hub = watchdog.subscriptions
    sub = hub.subscribe("settle-benchmark", app.hwnd, timed=True)
    try:
        if not watchdog.handlers_ready.wait(5):
            raise RuntimeError("UIA handlers did not register on the benchmark desktop")
        hub.drain(sub)
        started = time.perf_counter()
        if new_title is not None:
            win32gui.SetWindowText(app.hwnd, new_title)
        first_read = None

        def read_changes():
            nonlocal first_read
            if win32gui.GetWindowText(app.hwnd) == before:
                return []
            if first_read is None:
                first_read = time.perf_counter()
            return ["title changed"]

        changes = poll_changes(read_changes, quiet)
        finished = time.perf_counter()
        if bool(changes) != (new_title is not None):
            raise RuntimeError("The fixture readback disagreed with the requested title change")
        # Collect late events over the same measurement window in both arms.
        deadline = started + max(0.2, quiet)
        events, overflow = [], False
        while True:
            items, dropped = hub.drain(sub)
            events.extend(items)
            overflow |= dropped
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                break
            sub.signal.wait(remaining)
        name_event = next((e["received"] for e in events if started <= e["received"] <= deadline
                           and e["event"] == "property" and e["property_id"] == PropertyId.NameProperty), None)
        return {"changed": bool(changes), "overflow": overflow,
                "first_title_event_ms": round((name_event - started) * 1000, 3) if name_event is not None else None,
                "first_changed_read_ms": round((first_read - started) * 1000, 3) if first_read is not None else None,
                "settle_ms": round((finished - started) * 1000, 3)}
    finally:
        hub.cancel(sub.subscription_id, sub.owner_session)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=12, help="Pairs of quiet and changed samples")
    parser.add_argument("--speed", choices=tuple(SPEEDS), default="balanced")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 1 <= args.samples <= 100:
        parser.error("--samples must be in 1..100")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from tests.desktop.conftest import FixtureApp

    quiet = SPEEDS[args.speed].quiet_ms / 1000
    rows = []
    with tempfile.TemporaryDirectory(prefix="Actilo-settle-") as directory, WatchDog() as watchdog:
        for i in range(args.samples):
            app = FixtureApp(Path(directory), f"Actilo settle {i}", static_frame=True)
            try:
                rows.append(sample(app, watchdog, quiet, None))
                rows.append(sample(app, watchdog, quiet, f"Actilo changed {i}"))
            finally:
                app.close()
    changed = [row for row in rows if row["changed"] and not row["overflow"]]
    paired = [row["first_title_event_ms"] - row["first_changed_read_ms"] for row in changed
              if row["first_title_event_ms"] is not None]
    result = {"scenario": "owned_win32_window_title", "speed": args.speed, "pairs": args.samples,
              "changed_with_title_event": len(paired),
              "quiet_with_title_event": sum(not r["changed"] and r["first_title_event_ms"] is not None for r in rows),
              "event_minus_read_p50_ms": round(statistics.median(paired), 3) if paired else None,
              "quiet_settle_p50_ms": round(statistics.median(r["settle_ms"] for r in rows if not r["changed"]), 3),
              "samples": rows}
    report = json.dumps(result, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report + "\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()

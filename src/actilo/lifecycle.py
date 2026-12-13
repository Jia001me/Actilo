"""Process lifetime guards: never linger as an orphan, never hang forever on exit.

Each stdio client starts its own ``Actilo --serve`` process. If that process gets stuck (a
desktop call into a hung application, a thread pool join at interpreter exit) it used to stay
in the background holding the cross-process desktop lease, so every later client failed with
DESKTOP_BUSY and reconnects piled up more processes. These guards bound every way out:

* :func:`start_parent_watchdog` exits when the client that launched us is gone;
* :func:`arm_exit_deadline` turns a shutdown that does not finish in time into a hard exit;
* :func:`start_desktop_stall_watchdog` reports a desktop job that never returns and, as a last
  resort, exits so Windows releases the abandoned desktop mutex.

All of them use ``os._exit`` on purpose: a stuck non-daemon thread would block a normal exit.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time

logger = logging.getLogger(__name__)

_guards = {"enabled": False}
_deadline_lock = threading.Lock()
_deadline: float | None = None
_stall = {"started": None, "beat": None, "stalled": False, "longest": 0.0}


def enable_process_guards() -> None:
    """Called by ``actilo --serve`` only: hard exits are wrong for an embedding host or a test run."""
    _guards["enabled"] = True


def process_guards_enabled() -> bool:
    return _guards["enabled"]


def _disabled(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"off", "0", "false", "no", "disabled"}


def _flush_logs() -> None:
    for handler in logging.getLogger().handlers:
        try:
            handler.flush()
        except Exception:  # noqa: BLE001 -- best effort before a hard exit
            pass
    for stream in (sys.stderr, sys.stdout):
        try:
            stream.flush()
        except Exception:  # noqa: BLE001
            pass


def hard_exit(code: int, reason: str) -> None:
    logger.warning("Actilo exiting: %s", reason)
    _flush_logs()
    os._exit(code)


def arm_exit_deadline(seconds: float, reason: str = "shutdown did not finish in time") -> None:
    """Exit hard if the process is still alive ``seconds`` from now (earliest deadline wins)."""
    global _deadline
    when = time.monotonic() + max(0.0, seconds)
    with _deadline_lock:
        if _deadline is not None and _deadline <= when:
            return
        _deadline = when

    def wait() -> None:
        while True:
            with _deadline_lock:
                remaining = (_deadline or when) - time.monotonic()
            if remaining <= 0:
                hard_exit(0, reason)
                return
            time.sleep(min(remaining, 0.5))

    threading.Thread(target=wait, name="actilo-exit-deadline", daemon=True).start()


def _process_identity(pid: int) -> float | None:
    try:
        import psutil

        return psutil.Process(pid).create_time()
    except Exception:  # noqa: BLE001 -- psutil.Error, OSError, ImportError
        return None


def parent_alive(pid: int, created: float | None) -> bool:
    """True while the original parent exists (a reused PID with a new start time is not it)."""
    current = _process_identity(pid)
    if current is None:
        return False
    return created is None or abs(current - created) < 1.0


def start_parent_watchdog(interval: float = 2.0, grace: float = 5.0) -> threading.Thread | None:
    """Exit when the client process that launched this stdio server disappears.

    Clients that only close the pipe, crash, or are killed would otherwise leave this process
    behind. Disable with ``ACTILO_PARENT_WATCHDOG=off`` for unusual launchers that exit early
    while handing their pipes to someone else.
    """
    if _disabled("ACTILO_PARENT_WATCHDOG"):
        return None
    parent = os.getppid()
    if parent <= 1:
        return None
    created = _process_identity(parent)
    if created is None:
        return None

    def watch() -> None:
        while True:
            time.sleep(interval)
            if not parent_alive(parent, created):
                logger.warning("Client process %s exited; shutting down this Actilo server", parent)
                arm_exit_deadline(grace, f"client process {parent} exited")
                return

    thread = threading.Thread(target=watch, name="actilo-parent-watchdog", daemon=True)
    thread.start()
    return thread


def desktop_job_started() -> None:
    _stall["started"] = _stall["beat"] = time.monotonic()


def desktop_heartbeat() -> None:
    """Called from long gestures (typing, pointer motion) so progress is not mistaken for a hang."""
    if _stall["started"] is not None:
        _stall["beat"] = time.monotonic()
        _stall["stalled"] = False


def desktop_job_finished() -> None:
    started = _stall["started"]
    if started is not None:
        _stall["longest"] = max(_stall["longest"], time.monotonic() - started)
    _stall["started"] = _stall["beat"] = None
    _stall["stalled"] = False


def desktop_stall_status() -> dict:
    started = _stall["started"]
    running = 0.0 if started is None else time.monotonic() - started
    return {"stalled": bool(_stall["stalled"]), "current_job_seconds": round(running, 1),
            "longest_job_seconds": round(float(_stall["longest"]), 1)}


def start_desktop_stall_watchdog(report_after: float = 20.0, exit_after: float | None = 120.0,
                                 interval: float = 1.0) -> threading.Thread:
    """Flag a desktop job that made no progress; optionally exit after ``exit_after`` seconds.

    A desktop call blocked inside a hung application cannot be interrupted from Python. Ending
    the process lets Windows release the abandoned desktop mutex so other clients recover; the
    MCP client reports the disconnect and starts a fresh server. ``ACTILO_DESKTOP_STALL_EXIT=off``
    keeps the process alive and only reports the stall.
    """
    if _disabled("ACTILO_DESKTOP_STALL_EXIT"):
        exit_after = None

    def watch() -> None:
        while True:
            time.sleep(interval)
            beat = _stall["beat"]
            if _stall["started"] is None or beat is None:
                continue
            elapsed = time.monotonic() - beat
            if elapsed >= report_after and not _stall["stalled"]:
                _stall["stalled"] = True
                logger.error("Desktop job has not returned for %.0f s; a target application may be hung", elapsed)
            if exit_after is not None and elapsed >= exit_after:
                hard_exit(3, f"desktop job stuck for {elapsed:.0f} s; exiting so the desktop lease is released")
                return

    thread = threading.Thread(target=watch, name="actilo-desktop-stall-watchdog", daemon=True)
    thread.start()
    return thread

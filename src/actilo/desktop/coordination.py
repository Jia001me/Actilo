"""Cooperating Actilo processes share a desktop job lease in this logon session."""

from __future__ import annotations

import os
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

import win32api
import win32event

NAME = r"Local\WindowsMCP.Desktop.v1"
SHARED_SERVER_MUTEX = r"Local\Actilo.SharedServer.v1"
_local = threading.local()


def _lease_wait_ms() -> int:
    """How long a job waits for another Actilo process to finish its own desktop job.

    Waiting zero milliseconds made two clients fail each other's clicks whenever their jobs
    merely overlapped. A short bounded wait absorbs ordinary overlap; a process that is truly
    stuck still produces DESKTOP_BUSY instead of an unbounded queue.
    """
    try:
        value = int(os.environ.get("ACTILO_DESKTOP_LEASE_WAIT_MS", "3000"))
    except ValueError:
        value = 3000
    return max(0, min(value, 30000))


def _owner_file() -> Path:
    safe = "".join(ch if ch.isalnum() else "_" for ch in NAME)
    return Path(tempfile.gettempdir()) / f"{safe}.owner"


def _record_owner() -> None:
    try:
        _owner_file().write_text(str(os.getpid()), encoding="ascii")
    except OSError:
        pass


def lease_owner_pid() -> int | None:
    """Best-effort PID of the process that last acquired the desktop lease (diagnostics only)."""
    try:
        return int(_owner_file().read_text(encoding="ascii").strip() or 0) or None
    except (OSError, ValueError):
        return None


class DesktopBusyError(RuntimeError):
    pass


@contextmanager
def shared_server_slot():
    """Reserve one shared HTTP server for the lifetime of this Windows session's service."""
    handle = win32event.CreateMutex(None, False, SHARED_SERVER_MUTEX)
    try:
        result = win32event.WaitForSingleObject(handle, 0)
        acquired = result in (win32event.WAIT_OBJECT_0, win32event.WAIT_ABANDONED)
        try:
            yield acquired
        finally:
            if acquired:
                win32event.ReleaseMutex(handle)
    finally:
        win32api.CloseHandle(handle)


@contextmanager
def desktop_lease(wait_ms: int | None = None):
    """Wait briefly for the lease, then fail before running the job if it is still taken.

    Windows releases an abandoned mutex if its owning thread/process exits. Other automation
    products do not participate; this is coordination, not a security boundary.
    """
    if getattr(_local, "held", False):
        yield
        return
    handle = win32event.CreateMutex(None, False, NAME)
    acquired = False
    try:
        result = win32event.WaitForSingleObject(handle, _lease_wait_ms() if wait_ms is None else max(0, wait_ms))
        if result not in (win32event.WAIT_OBJECT_0, win32event.WAIT_ABANDONED):
            owner = lease_owner_pid()
            holder = f" (held by Actilo process {owner})" if owner and owner != os.getpid() else ""
            raise DesktopBusyError(f"DESKTOP_BUSY: another Actilo process owns the desktop{holder}; "
                                   "this job was not started. Retry shortly; if it persists, close the other client "
                                   "or end that Actilo process.")
        acquired = _local.held = True
        _record_owner()
        yield
    finally:
        if acquired:
            _local.held = False
            win32event.ReleaseMutex(handle)
        win32api.CloseHandle(handle)


def status() -> dict:
    if getattr(_local, "held", False):
        return {"scope": "windows_logon_session", "busy": True, "owned_by_this_thread": True}
    handle = win32event.CreateMutex(None, False, NAME)
    try:
        result = win32event.WaitForSingleObject(handle, 0)
        acquired = result in (win32event.WAIT_OBJECT_0, win32event.WAIT_ABANDONED)
        if acquired:
            win32event.ReleaseMutex(handle)
        report = {"scope": "windows_logon_session", "busy": not acquired, "owned_by_this_thread": False}
        if not acquired:
            report["owner_pid"] = lease_owner_pid()
        return report
    finally:
        win32api.CloseHandle(handle)

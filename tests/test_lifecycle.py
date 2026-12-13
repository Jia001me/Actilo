"""Process guards that keep a stuck or orphaned server from lingering in the background."""

import subprocess
import sys
import textwrap
import time

from actilo import lifecycle


def test_guards_are_off_in_process_until_serve_enables_them():
    assert not lifecycle.process_guards_enabled()


def test_parent_alive_rejects_reused_pid(monkeypatch):
    monkeypatch.setattr(lifecycle, "_process_identity", lambda pid: 100.0)
    assert lifecycle.parent_alive(1234, 100.2)
    assert not lifecycle.parent_alive(1234, 50.0)
    monkeypatch.setattr(lifecycle, "_process_identity", lambda pid: None)
    assert not lifecycle.parent_alive(1234, 100.0)


def test_stall_status_tracks_jobs_and_heartbeats():
    lifecycle.desktop_job_started()
    lifecycle.desktop_heartbeat()
    status = lifecycle.desktop_stall_status()
    assert status["current_job_seconds"] >= 0 and not status["stalled"]
    lifecycle.desktop_job_finished()
    assert lifecycle.desktop_stall_status()["current_job_seconds"] == 0


def test_exit_deadline_ends_a_process_whose_threads_never_stop():
    code = textwrap.dedent("""
        import threading, time
        from actilo import lifecycle
        threading.Thread(target=lambda: time.sleep(60)).start()  # non-daemon: blocks normal exit
        lifecycle.arm_exit_deadline(0.5, "test")
    """)
    started = time.monotonic()
    result = subprocess.run([sys.executable, "-c", code], timeout=30, capture_output=True)
    assert result.returncode == 0
    assert time.monotonic() - started < 20

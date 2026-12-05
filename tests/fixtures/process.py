"""Identify the interpreter behind a Windows venv launcher and reap only our fixture."""

from __future__ import annotations

import subprocess

import psutil


def fixture_owner(launcher: subprocess.Popen, pid: int) -> psutil.Process:
    owner = psutil.Process(pid)
    if pid != launcher.pid and not any(parent.pid == launcher.pid for parent in owner.parents()):
        raise RuntimeError("Fixture reported a process outside its launcher tree")
    return owner


def stop_fixture(launcher: subprocess.Popen, owner: psutil.Process | None) -> None:
    """Stop the actual owner first, including a partially started fixture without a handshake."""
    if owner is not None:
        processes = [owner]
    elif launcher.poll() is None:
        try:
            processes = psutil.Process(launcher.pid).children(recursive=True)
        except psutil.NoSuchProcess:
            processes = []
    else:
        processes = []
    for process in reversed(processes):
        try:
            process.kill()
            process.wait(timeout=5)
        except psutil.NoSuchProcess:
            continue
    if launcher.poll() is None:
        launcher.kill()
    launcher.wait(timeout=5)

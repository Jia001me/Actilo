"""Entry policy shared by the two Claude distributions. Set by their packaged entry only."""

from __future__ import annotations

import os
import sys
from pathlib import Path

edition: str | None = None


def data_root() -> Path:
    local = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    return Path(local) / "ActiloClaude"


def windows_environment() -> dict[str, str]:
    # Helpers need a Windows profile, COM, a temporary directory and system DLLs.
    # A host's API keys, proxy credentials, Python hooks and Qt/SDK plugins are unrelated.
    names = ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "TEMP", "TMP", "USERPROFILE",
             "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
             "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "COMMONPROGRAMFILES",
             "USERNAME", "USERDOMAIN", "COMPUTERNAME", "PROCESSOR_ARCHITECTURE",
             "NUMBER_OF_PROCESSORS", "OS", "SESSIONNAME")
    env = {name: os.environ[name] for name in names if name in os.environ}
    windows = Path(env.get("SYSTEMROOT") or env.get("WINDIR") or "C:/Windows")
    system = windows / "System32"
    env.update(SYSTEMROOT=str(windows), WINDIR=str(windows), COMSPEC=str(system / "cmd.exe"),
               PATH=os.pathsep.join(map(str, (system, windows, system / "WindowsPowerShell/v1.0"))),
               PATHEXT=".COM;.EXE;.BAT;.CMD")
    return env


def activate(product: str) -> None:
    global edition
    if product not in {"desktop", "directory"} or (edition and edition != product):
        raise ValueError("Unknown or conflicting Claude distribution")
    edition = product
    env = windows_environment()
    env.update(FASTMCP_TELEMETRY_MODE="off", FASTMCP_ENV_FILE=os.devnull,
               FASTMCP_HOME=str(data_root() / product / "fastmcp"), OTEL_SDK_DISABLED="true",
               PYTHONIOENCODING="utf-8", NO_COLOR="1")
    for name in tuple(os.environ):
        if name.upper() not in env:
            del os.environ[name]
    os.environ.update(env)
    from actilo.infrastructure.local_storage import private_directory
    private_directory(data_root() / product)
    private_directory(data_root() / product / "config/approvals")


def helper_command(action: str, *args: str) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, action, *args]
    if edition == "directory":
        entry = Path(__file__).resolve().parents[1] / "entry.py"
    else:
        entry = Path(__file__).resolve().with_name("source_helper.py")
    return [sys.executable, "-I", "-B", str(entry), action, *args]


def run_helper(args: list[str]) -> None:
    if args in (["native-helper"], ["native-helper", "--stream"]):
        from actilo.vision.native_worker import main
        main(stream=len(args) == 2)
    elif len(args) == 3 and args[0] == "--review-request":
        from actilo.infrastructure.review_window import review
        review(args[1], int(args[2]))
    else:
        raise SystemExit("Unknown Actilo helper invocation")


def run(product: str, args: list[str]) -> None:
    activate(product)
    from actilo.infrastructure.stdio import restore_stdio
    restore_stdio()
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    verb = "--serve" if product == "desktop" else "serve"
    if args == [verb, "--profile", "ui-core"]:
        from actilo.__main__ import main
        main(args=["serve", "--transport", "stdio", "--profile", "ui-core"])
    else:
        run_helper(args)

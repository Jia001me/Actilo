"""App tool — launch, resize, switch applications."""

import json
import subprocess
from functools import partial
from pathlib import Path
from typing import Literal

from fastmcp import Context
from actilo.coercion import json_list
from actilo.tools._common import declare_tool


def _as_args(value: list[str] | str | None) -> list[str]:
    args = json_list(value)
    if args is None:
        return []
    if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
        raise ValueError("args must be a list of strings")
    return args


def _resolve_executable(executable: str) -> Path:
    path = Path(executable).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"Executable does not exist: {path}")
    return path


def _resolve_cwd(cwd: str | None) -> Path | None:
    if cwd is None:
        return None
    path = Path(cwd).expanduser().resolve()
    if not path.is_dir():
        raise ValueError(f"Working directory does not exist: {path}")
    return path


def _launch_executable(
    executable: str,
    args: list[str] | str | None,
    cwd: str | None,
) -> str:
    from actilo.infrastructure.execution_security import require_standard
    from actilo import claude_runtime
    from actilo.terminal import reject_elevation
    require_standard()
    resolved_executable = _resolve_executable(executable)
    resolved_cwd = _resolve_cwd(cwd)
    resolved_args = _as_args(args)
    reject_elevation(subprocess.list2cmdline([str(resolved_executable), *resolved_args]))

    process = subprocess.Popen(
        [str(resolved_executable), *resolved_args],
        cwd=str(resolved_cwd) if resolved_cwd is not None else None,
        shell=False,
        env=claude_runtime.windows_environment() if claude_runtime.edition else None,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    return json.dumps(
        {
            "pid": process.pid,
            "executable": str(resolved_executable),
            "args": resolved_args,
            "cwd": str(resolved_cwd) if resolved_cwd is not None else None,
        },
        indent=2,
    )


def register(mcp, *, get_desktop, get_analytics):
    tool = partial(declare_tool, mcp, get_analytics)

    @tool(
        "App",
        description=(
            "Launch a Start Menu or PATH program and report its window title and handle. launch_executable takes a "
            "path, separate args and optional cwd. Address a window by title, process or handle to switch to it "
            "(verified foreground), resize, minimize, maximize, restore or close. Confirm with the user before "
            "closing a window that may contain unsaved work."
        ),
        access="write",
        analytics="App-Tool",
    )
    def app_tool(
        mode: Literal[
            "launch", "launch_executable", "resize", "switch", "minimize", "maximize", "restore", "close"
        ] = "launch",
        name: str | None = None,
        window_loc: list[int] | None = None,
        window_size: list[int] | None = None,
        executable: str | None = None,
        args: list[str] | str | None = None,
        cwd: str | None = None,
        handle: int | None = None,
        ctx: Context = None,
    ):
        exact_launch_inputs = (executable, args, cwd)
        if mode != "launch_executable" and any(value is not None for value in exact_launch_inputs):
            raise ValueError('executable, args, and cwd require mode="launch_executable"')

        if mode == "launch_executable":
            if executable is None:
                raise ValueError('executable is required for mode="launch_executable"')
            if name is not None or window_loc is not None or window_size is not None or handle is not None:
                raise ValueError(
                    "name, window_loc, window_size and handle are not supported for "
                    'mode="launch_executable"'
                )
            return _launch_executable(executable, args, cwd)

        if mode in ("minimize", "maximize", "restore", "close"):
            if name is None and handle is None:
                raise ValueError(f'mode="{mode}" needs name (window title/process) or handle')
            return get_desktop().window_command(mode, name=name, handle=handle)

        if mode == "launch" and not name:
            raise ValueError('mode="launch" needs name')
        if handle is not None:
            return get_desktop().app(mode, name, window_loc, window_size, handle=handle)
        return get_desktop().app(mode, name, window_loc, window_size)

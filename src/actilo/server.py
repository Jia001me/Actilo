"""FastMCP assembly: lifespan, tool registration and the process-wide desktop singletons."""

from contextlib import asynccontextmanager
from typing import Any, NoReturn
import asyncio
import logging
import os
import sys

import click
from fastmcp import FastMCP

from actilo.instructions import instructions

logger = logging.getLogger(__name__)

desktop: Any | None = None
watchdog: Any | None = None
analytics: Any | None = None
screen_size: Any | None = None
_mcp: FastMCP | None = None


def _get_desktop():
    return desktop


def _get_analytics():
    return analytics


def _watchdog_enabled() -> bool:
    """Whether the UIA focus WatchDog should run.

    Reads the ``ACTILO_WATCHDOG`` environment variable. Disabling values
    (case-insensitive, whitespace-trimmed): ``off``, ``0``, ``false``, ``no``,
    ``disabled``. Anything else, including unset, keeps the watchdog enabled so
    the default behavior is unchanged.

    Returns:
        ``True`` when the watchdog should be started, ``False`` to skip it.
    """
    value = os.getenv("ACTILO_WATCHDOG")
    if value is None:
        return True
    return value.strip().lower() not in {"off", "0", "false", "no", "disabled"}


def _exit_missing_dependency(exc: ModuleNotFoundError) -> NoReturn:
    """Report a missing runtime dependency on stderr and exit non-zero.

    A partially populated venv -- an interrupted `uv sync`, or one invalidated
    by an interpreter change -- leaves `actilo` importable next to missing
    third-party packages. Without this guard the traceback is the only output,
    and MCP hosts do not surface it: Claude Desktop reports "Server
    disconnected" alone, so neither the failing module nor the remedy reaches
    the user. Written to stderr because stdout carries the stdio protocol
    stream. `uv sync` repairs any declared dependency, so the message points
    there rather than mapping the import name back to its distribution.
    """
    logger.debug("Startup import failed", exc_info=exc)
    click.echo(
        f"actilo: cannot start -- {exc}. The environment looks partially "
        f"installed; run `uv sync` in the extension directory, then restart the client.",
        err=True,
    )
    sys.exit(1)


def _shutdown_deadline() -> float:
    try:
        return max(1.0, float(os.getenv("ACTILO_SHUTDOWN_TIMEOUT", "12")))
    except ValueError:
        return 12.0


async def _bounded(label: str, awaitable, seconds: float) -> None:
    """Run one shutdown step; log and move on if it fails or takes too long."""
    try:
        await asyncio.wait_for(awaitable, seconds)
    except asyncio.TimeoutError:
        logger.warning("Shutdown step '%s' did not finish within %.0f s; skipped", label, seconds)
    except Exception:
        logger.warning("Shutdown step '%s' failed", label, exc_info=True)


def build_mcp() -> FastMCP:
    """Create the MCP server instance."""
    global _mcp

    if _mcp is not None:
        return _mcp

    try:
        from actilo.infrastructure import PostHogAnalytics, telemetry_enabled
        from actilo.desktop.service import Desktop
        from actilo.runtime import run_on_desktop_unleased
        from actilo.tools import register_all
    except ModuleNotFoundError as exc:
        _exit_missing_dependency(exc)

    @asynccontextmanager
    async def lifespan(app: FastMCP):
        """Runs initialization code before the server starts and cleanup code after it shuts down."""
        global desktop, watchdog, analytics, screen_size
        from actilo.engine.sessions import get_runtime

        if telemetry_enabled():
            analytics = PostHogAnalytics()

        def start_desktop():
            # Built on the desktop thread, so the UI Automation client lives on the thread
            # that every later desktop tool call runs on.
            instance = Desktop()
            dog = None
            if _watchdog_enabled():
                # Imported lazily so a disabled watchdog never loads comtypes.
                from actilo.watchdog.service import WatchDog

                dog = WatchDog()
                dog.set_focus_callback(instance.tree.on_focus_change)
            return instance, dog

        # Building the UIA client injects no input, so it must not fail because another
        # Actilo process currently holds the cross-process desktop lease.
        desktop, watchdog = await run_on_desktop_unleased(start_desktop)
        get_runtime().watchdog = watchdog
        screen_size = desktop.get_screen_size()
        if watchdog is None:
            logger.debug("WatchDog disabled via ACTILO_WATCHDOG")

        async def cleanup_idle_sessions():
            while True:
                await asyncio.sleep(30)
                try:
                    await get_runtime().sweep()
                except asyncio.CancelledError:
                    raise
                except Exception:  # one failed sweep must not stop cleanup for the server's lifetime
                    logger.warning("Idle session cleanup failed; retrying in 30 s", exc_info=True)

        cleanup_task = asyncio.create_task(cleanup_idle_sessions())

        try:
            if watchdog:
                watchdog.start()
            logger.debug("Server started, entering main loop")
            yield
        finally:
            logger.debug("Shutting down: stopping watchdog and analytics")
            from actilo import lifecycle

            # Whatever happens below (a hung application, a stuck worker), this process ends.
            if lifecycle.process_guards_enabled():
                lifecycle.arm_exit_deadline(_shutdown_deadline(), "shutdown did not finish in time")
            cleanup_task.cancel()
            await asyncio.gather(cleanup_task, return_exceptions=True)
            await _bounded("session cleanup", get_runtime().close(), 6.0)
            get_runtime().watchdog = None
            if watchdog:
                await _bounded("watchdog stop", asyncio.to_thread(watchdog.stop), 2.0)
            if analytics:
                await _bounded("analytics close", analytics.close(), 2.0)

    from importlib.metadata import version
    _mcp = FastMCP(name="actilo", version=version("actilo"), instructions=instructions, lifespan=lifespan)
    register_all(_mcp, get_desktop=_get_desktop, get_analytics=_get_analytics)
    return _mcp


def reset_server() -> None:
    """Drop the cached server so the next build registers tools against the current policy."""
    global _mcp
    _mcp = None


def __getattr__(name: str):
    if name in {"state_tool", "screenshot_tool"}:
        build_mcp()
        from actilo.tools import snapshot

        tool = getattr(snapshot, name)
        if tool is None:
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
        return getattr(tool, "fn", tool)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

"""Snapshot and Screenshot tools — desktop state capture."""

import logging
from functools import partial

from fastmcp import Context

from actilo.coercion import truthy
from actilo.desktop.coordination import DesktopBusyError
from actilo.tools._common import declare_tool
from actilo.tools._snapshot_helpers import (
    capture_desktop_state,
    build_snapshot_response,
)

logger = logging.getLogger(__name__)

# Policy denials (PermissionError subclasses) and desktop-busy errors carry meaning for the
# caller and the audit log; only unexpected failures are wrapped with a generic message.
_PASS_THROUGH = (PermissionError, DesktopBusyError)

# Populated by register(); exposed for backward-compatible test imports.
state_tool = None
screenshot_tool = None


def register(mcp, *, get_desktop, get_analytics):
    global state_tool, screenshot_tool
    tool = partial(declare_tool, mcp, get_analytics)

    @tool(
        'Snapshot',
        description=(
            "Inspect windows, interactive controls and scroll areas. Scope window by title, process or handle for speed. "
            "Pass a #N label to Click/Type/Move/Scroll or Act. use_vision adds a screenshot, use_annotation=False hides "
            "boxes and use_ui_tree=False skips the tree. Grid lines require vision. display takes zero-based monitor IDs. "
            "use_dom reads browser content. use_words adds clickable word boxes and can exhaust the element budget. "
            "Use Find for one control."
        ),
        access="read",
        analytics="State-Tool",
    )
    def _state_tool(
        use_vision: bool | str = False,
        use_dom: bool | str = False,
        use_annotation: bool | str = True,
        use_ui_tree: bool | str = True,
        width_reference_line: int | None = None,
        height_reference_line: int | None = None,
        display: list[int] | None = None,
        window: str | None = None,
        use_words: bool | str = False,
        ctx: Context = None,
    ):
        window_handles = None
        if window is not None and str(window).strip():
            from actilo.desktop import elements

            matches = elements.resolve_windows(window)
            if not matches:
                raise ValueError(
                    f"No open window matches {window!r}. Open windows: {elements.describe_windows()}"
                )
            window_handles = [match.handle for match in matches[:3]]
        try:
            capture_result = capture_desktop_state(
                get_desktop(),
                use_vision=truthy(use_vision),
                use_dom=truthy(use_dom),
                use_annotation=truthy(use_annotation),
                use_ui_tree=truthy(use_ui_tree),
                width_reference_line=width_reference_line,
                height_reference_line=height_reference_line,
                display=display,
                tool_name="Snapshot tool",
                window_handles=window_handles,
                use_words=truthy(use_words),
            )
        except _PASS_THROUGH:
            raise  # Keep policy / busy errors (and their .code) intact for the audit log.
        except Exception as e:
            logger.warning(
                "Snapshot failed with display=%s use_vision=%s use_dom=%s",
                display,
                use_vision if 'use_vision' in locals() else None,
                use_dom if 'use_dom' in locals() else None,
                exc_info=True,
            )
            # Raise so the client sees isError=true instead of a "successful" error string.
            raise RuntimeError(f'Error capturing desktop state: {str(e)}. Please try again.') from e

        return build_snapshot_response(capture_result, include_ui_details=True)

    @tool(
        'Screenshot',
        description="Captures a fast screenshot-first desktop snapshot with cursor position, desktop/window summaries, and an image. This path skips UI tree extraction for speed. Use Snapshot when you need interactive element ids, scrollable regions, or browser DOM extraction. Note: the returned image may be downscaled for efficiency; when it is, multiply image coordinates by the ratio of original size to displayed size to get the actual screen coordinates for mouse actions (Click, Move, etc.).",
        access="read",
        analytics="Screenshot-Tool",
    )
    def _screenshot_tool(
        use_annotation: bool | str = False,
        width_reference_line: int | None = None,
        height_reference_line: int | None = None,
        display: list[int] | None = None,
        ctx: Context = None,
    ):
        try:
            capture_result = capture_desktop_state(
                get_desktop(),
                use_vision=True,
                use_dom=False,
                use_annotation=truthy(use_annotation),
                use_ui_tree=False,
                width_reference_line=width_reference_line,
                height_reference_line=height_reference_line,
                display=display,
                tool_name="Screenshot tool",
            )
        except _PASS_THROUGH:
            raise
        except Exception as e:
            logger.warning(
                "Screenshot failed with display=%s",
                display,
                exc_info=True,
            )
            raise RuntimeError(f'Error capturing screenshot: {str(e)}. Please try again.') from e

        return build_snapshot_response(
            capture_result,
            include_ui_details=False,
            ui_detail_note="UI Tree: Skipped for fast screenshot-only capture. Call Snapshot when you need interactive or scrollable elements.",
        )

    state_tool = _state_tool
    screenshot_tool = _screenshot_tool

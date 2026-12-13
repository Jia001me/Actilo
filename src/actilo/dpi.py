"""One place that fixes the process DPI awareness: Per-Monitor V2.

The first successful call wins for the whole process and later calls fail silently. The UIA
backend used to set Per-Monitor V1 at import, so the V2 request in native_input lost without
anyone noticing. Every module now calls :func:`ensure_per_monitor_v2` instead.
"""

from __future__ import annotations

import ctypes
import logging

logger = logging.getLogger(__name__)

_DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
_state: dict = {}


def awareness() -> str:
    """The awareness the current thread really runs with: unaware, system, per_monitor(_v2)."""
    try:
        user32 = ctypes.windll.user32
        user32.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        context = user32.GetThreadDpiAwarenessContext()
        value = user32.GetAwarenessFromDpiAwarenessContext(ctypes.c_void_p(context))
        if value == 2 and user32.AreDpiAwarenessContextsEqual(
                ctypes.c_void_p(context), ctypes.c_void_p(_DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)):
            return "per_monitor_v2"
        return {0: "unaware", 1: "system", 2: "per_monitor"}.get(value, "unknown")
    except (AttributeError, OSError):
        return "unknown"


def ensure_per_monitor_v2() -> dict:
    """Request Per-Monitor V2 once (falling back to V1, then system) and record what happened."""
    if _state:
        return dict(_state)
    method = "none"
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        if hasattr(user32, "SetProcessDpiAwarenessContext"):
            user32.SetProcessDpiAwarenessContext.argtypes = (ctypes.c_void_p,)
            user32.SetProcessDpiAwarenessContext.restype = ctypes.c_int
            if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(_DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)):
                method = "per_monitor_v2"
            else:
                # ERROR_ACCESS_DENIED: already fixed by the manifest or an earlier call.
                method = "already_set" if ctypes.get_last_error() == 5 else "v2_failed"
        if method in {"none", "v2_failed"}:
            try:
                if ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0:
                    method = "per_monitor_v1"
            except (AttributeError, OSError):
                if ctypes.windll.user32.SetProcessDPIAware():
                    method = "system"
    except (AttributeError, OSError):  # non-Windows test environments
        method = "unavailable"
    _state.update(method=method, awareness=awareness())
    if not str(_state["awareness"]).startswith("per_monitor"):
        logger.warning("DPI awareness is %s (%s); coordinates on scaled monitors may be off",
                       _state["awareness"], method)
    else:
        logger.debug("DPI awareness: %s (%s)", _state["awareness"], method)
    return dict(_state)

"""Read-only suggestions following a coordinate click in an empty part of a window."""

from _ctypes import COMError
import logging

from actilo.desktop import elements
from actilo.tree.config import INTERACTIVE_CONTROL_TYPE_NAMES


logger = logging.getLogger(__name__)
_CONTAINERS = {"Pane", "Group", "Document", "Window", "Custom"}
_ACTIONS = {"invoke", "toggle", "select", "expand", "value", "range"}


def _snapshot_label(desktop, node):
    tree = getattr(desktop.desktop_state, "tree_state", None)
    for label, saved in enumerate(tree.interactive_nodes if tree else ()):
        box = saved.bounding_box
        if (saved.window_name == node.window_title and saved.name == node.name
                and (box.left, box.top, box.right, box.bottom) == node.rect):
            return f"#{label}"
    return desktop.element_registry.register(node)


def suggestions(desktop, hit, x, y):
    """Suggest up to three live targets near this exact point in the original window."""
    if hit is None or hit.control_type not in _CONTAINERS or hit.capabilities & _ACTIONS:
        return ""
    if not hit.window_handle or elements.root_at(x, y) != hit.window_handle:
        return ""
    window = elements.window_info(hit.window_handle)
    if window is None or window.pid != hit.pid:
        return ""
    try:
        nodes, _, _ = elements.walk_bounded(window, limit=64, max_depth=4, time_budget=.1)
    except (COMError, OSError) as exc:
        logger.debug("Nearby controls unavailable: %s", type(exc).__name__)
        return ""
    ranked = []
    for node in nodes:
        if (not node.enabled or node.offscreen or not node.has_area or node.pid != window.pid
                or not (node.control_type + "Control" in INTERACTIVE_CONTROL_TYPE_NAMES or node.capabilities & _ACTIONS)):
            continue
        left, top, right, bottom = node.rect
        px, py = min(max(x, left), right - 1), min(max(y, top), bottom - 1)
        distance = (px - x) ** 2 + (py - y) ** 2
        if 0 < distance <= 32 ** 2:
            ranked.append((distance, node, px, py))
    lines = []
    for _, node, px, py in sorted(ranked, key=lambda item: item[0])[:6]:
        if elements.root_at(px, py) == window.handle and elements.hits(node, px, py):
            ref = _snapshot_label(desktop, node)
            lines.append(f"{ref} {node.label} ({px - x:+d},{py - y:+d})")
            if len(lines) == 3:
                break
    return "\nNearby: " + ", ".join(lines) if lines else ""

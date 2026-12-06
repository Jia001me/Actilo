"""Read-only analysis of the original point of a coordinate click."""

from _ctypes import COMError
import logging

from actilo.desktop import elements
from actilo.tree.config import INTERACTIVE_CONTROL_TYPE_NAMES


logger = logging.getLogger(__name__)
_CONTAINERS = {"Pane", "Group", "Document", "Window", "Custom"}
_ACTIONS = {"invoke", "toggle", "select", "expand", "range"}
SHADOW_RADIUS = 8


def _actionable(node):
    return (node.control_type + "Control" in INTERACTIVE_CONTROL_TYPE_NAMES
            or bool(node.capabilities & _ACTIONS)
            or ("value" in node.capabilities and not node.state.get("read_only", False)))


def _snapshot_label(desktop, node):
    state = desktop.desktop_state
    if state and state.tree_state:
        identities = {(w.handle, w.process_id) for w in [state.active_window, *state.windows]
                      if w and w.name == node.window_title}
        if identities == {(node.window_handle, node.pid)}:
            labels = []
            for label, saved in enumerate(state.tree_state.interactive_nodes):
                box = saved.bounding_box
                if (saved.window_name == node.window_title and saved.name == node.name
                        and (box.left, box.top, box.right, box.bottom) == node.rect):
                    labels.append(label)
            if len(labels) == 1:
                return f"#{labels[0]}"
    return desktop.element_registry.register(node)


def original_window(hit, x, y):
    if hit is None or not hit.window_handle or elements.root_at(x, y) != hit.window_handle:
        return None
    live = elements.window_info(hit.window_handle)
    return live if live and live.pid == hit.pid else None


def _candidates(nodes, hit, x, y):
    ranked, seen = [], set()
    for node in nodes:
        if (node.window_handle != hit.window_handle or node.pid != hit.pid
                or not node.enabled or node.offscreen or not node.has_area or not _actionable(node)):
            continue
        if node.runtime_id:
            if node.runtime_id in seen:
                continue
            seen.add(node.runtime_id)
        left, top, right, bottom = node.rect
        px, py = min(max(x, left), right - 1), min(max(y, top), bottom - 1)
        distance = (px - x) ** 2 + (py - y) ** 2
        if distance <= 32 ** 2:
            ranked.append((distance, node, px, py))
    return sorted(ranked, key=lambda item: item[0])


def inspect_point(desktop, hit, x, y):
    """Return a possible correction and suggestions without moving or clicking."""
    if hit is None:
        return "unidentified", ""
    if _actionable(hit) and hit.enabled and not hit.offscreen:
        return "on_control", ""
    if hit.control_type not in _CONTAINERS:
        return "unidentified", ""
    try:
        window = original_window(hit, x, y)
        if window is None:
            return "unidentified", ""
        nodes, truncated, diagnostics = elements.walk_bounded(window, limit=64, max_depth=4, time_budget=.1)
        ranked = _candidates(nodes, hit, x, y)
        radius_squared = SHADOW_RADIUS ** 2
        incomplete = truncated or bool(diagnostics) or (len(ranked) > 6 and ranked[6][0] <= radius_squared)
        count, lines = 0, []
        for distance, node, px, py in ranked[:6]:
            if elements.root_at(px, py) != hit.window_handle:
                continue
            if not elements.hits(node, px, py):
                if distance <= radius_squared:
                    incomplete = True
                continue
            if distance == 0:
                return "on_control", ""
            if distance <= radius_squared:
                count += 1
            if len(lines) < 3:
                ref = _snapshot_label(desktop, node)
                lines.append(f"{ref} {node.label} ({px - x:+d},{py - y:+d})")
        if count >= 2:
            outcome = "multiple_candidates"
        elif incomplete:
            outcome = "incomplete"
        else:
            outcome = "would_snap" if count else "no_candidate"
        return outcome, "\nNearby: " + ", ".join(lines) if lines else ""
    except (COMError, OSError) as exc:
        logger.debug("Nearby controls unavailable: %s", type(exc).__name__)
        return "incomplete", ""

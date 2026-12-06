"""Explicit portable bundle paths; never infer storage from the working directory."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from actilo.product import CURRENT, LEGACY

CONFIG_DIRNAME = CURRENT.config_dirname  # Per-user state directory name, relative to the home directory.
LEGACY_CONFIG_DIRNAME = LEGACY.config_dirname
PORTABLE_MARKER = "Actilo.portable.json"
LEGACY_PORTABLE_MARKER = "WindowsMCP.portable.json"
PORTABLE_MARKERS = (PORTABLE_MARKER, LEGACY_PORTABLE_MARKER)
PORTABLE_MODE = {"schema": 1, "mode": "portable"}


def _is_link(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def _holds_files(directory: Path) -> bool:
    return any(not path.is_dir() or _is_link(path) for path in directory.rglob("*"))


def relocate_directory(old: Path, new: Path) -> str:
    """Rename a pre-1.9.14 state directory to its current name.

    Returns ``"moved"``, ``"absent"`` (nothing to move) or ``"conflict"`` (both locations hold
    data, or one is a link). It only renames: nothing is copied, merged or deleted, so a failure
    leaves the original directory exactly as it was. A held file raises ``OSError``.
    """
    if _is_link(old):
        return "conflict"
    if not old.is_dir():
        return "absent"
    if _is_link(new):
        return "conflict"
    if new.exists():
        if not new.is_dir() or _holds_files(new):
            return "conflict"
        # Only empty directories are in the way: placeholders created by our own start-up or locks.
        for leftover in sorted(new.rglob("*"), reverse=True):
            leftover.rmdir()
        new.rmdir()
    new.parent.mkdir(parents=True, exist_ok=True)
    os.rename(old, new)
    return "moved"


def portable_data_directory(executable: Path | None = None, *, frozen: bool | None = None) -> Path | None:
    if frozen is None:
        frozen = getattr(sys, "frozen", False)
    if not frozen:
        return None
    executable = Path(sys.executable) if executable is None else executable
    directory = executable.absolute().parent
    candidates = [directory]
    # The manager copies its service into data/Actilo.exe. Both entry
    # points must use the same config, approval authority and protected data.
    if directory.name.casefold() == "data":
        candidates.append(directory.parent)
    for root in candidates:
        markers = (root / name for name in PORTABLE_MARKERS)
        marker = next((path for path in markers if path.exists() or _is_link(path)), None)
        if marker is None:
            continue
        data = root / "data"
        for path in (marker, data, *data.parents):
            if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
                raise PermissionError("Portable storage cannot use links or junctions")
        if marker.stat().st_size > 1024 or json.loads(marker.read_text(encoding="utf-8")) != PORTABLE_MODE:
            raise ValueError("Invalid Actilo portable marker; extract the complete official ZIP")
        # Expand Win32 8.3 aliases (for example RUNNER~1) after rejecting
        # links. Ownership and scope checks compare canonical user paths.
        return data.resolve()
    return None


def configuration_directory() -> Path:
    from actilo import claude_runtime
    if claude_runtime.edition:
        return claude_runtime.data_root() / claude_runtime.edition / "config"
    data = portable_data_directory()
    return data / "config" if data is not None else Path.home() / CONFIG_DIRNAME

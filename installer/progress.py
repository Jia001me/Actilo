"""Truthful, monotonic work progress; animation belongs exclusively to the view."""

from __future__ import annotations

import math
from dataclasses import dataclass
from installer.i18n import tr


@dataclass
class TaskProgress:
    fraction: float = 0.0
    message: str = tr("Preparing", "準備中")
    finished: bool = False
    failed: bool = False

    def advance(self, fraction: float, message: str):
        if self.finished or not math.isfinite(fraction):
            return
        # Only successful completion may reach 100. Retries/rollback never rewind.
        self.fraction = max(self.fraction, min(0.995, max(0.0, fraction)))
        self.message = message

    def complete(self, ok=True):
        self.finished, self.failed = True, not ok
        if ok:
            self.fraction = 1.0
        self.message = tr("Operation complete", "操作が完了しました") if ok else tr("Operation incomplete. Check diagnostics.", "操作が完了していません。診断を確認してください。")


def segment(callback, start, end):
    """Map completed work in a bounded subtask into its parent's fixed work budget."""
    return lambda fraction, message: callback(start + (end - start) * fraction, message)

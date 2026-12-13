"""Track UIA calls that may outlive their caller. A timeout is not cancellation."""

from __future__ import annotations

import contextvars
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable


class ActionInProgress(RuntimeError):
    code = "ACTION_IN_PROGRESS"

    def __init__(self, action_id: str) -> None:
        self.action_id = action_id
        super().__init__(f"{self.code}: {action_id}; read Session status and verify the result. "
                         "A timed-out action may still execute. Acknowledge it only after it finishes; never replay it blindly.")


_executing: contextvars.ContextVar[str | None] = contextvars.ContextVar("wmcp_pending_action", default=None)


# A completed action nobody acknowledged stops blocking input after this long.
COMPLETED_EXPIRY_SECONDS = 600.0
# How often a timed-out action may look for a modal dialog it opened.
MODAL_PROBE_INTERVAL = 0.25


@dataclass
class PendingAction:
    action_id: str
    session_id: str
    process_id: int | None = None
    started: float = field(default_factory=time.monotonic)
    done: threading.Event = field(default_factory=threading.Event)
    completed_at: float | None = None
    timed_out: bool = False
    value: Any = None
    error: BaseException | None = None


def _default_modal_probe(process_id: int) -> bool:
    try:
        from actilo.desktop.elements import process_has_modal_dialog
    except Exception:  # noqa: BLE001 -- non-Windows or partially imported environments
        return False
    try:
        return process_has_modal_dialog(process_id)
    except Exception:  # noqa: BLE001 -- a failed probe keeps the conservative behaviour
        return False


class PendingActions:
    def __init__(self, modal_probe: Callable[[int], bool] | None = None) -> None:
        self._lock = threading.RLock()
        self._action: PendingAction | None = None
        self._released: dict | None = None
        self._modal_probe = modal_probe or _default_modal_probe
        self._last_probe = 0.0

    def _release_locked(self, reason: str) -> None:
        action = self._action
        if action is None:
            return
        self._released = {"action_id": action.action_id, "reason": reason,
                          "state": "COMPLETED" if action.done.is_set() else "RUNNING",
                          "result_requires_verification": True}
        self._action = None

    def _auto_release_locked(self) -> None:
        """Stop blocking when waiting longer can only hurt.

        * The application opened a modal dialog: the call usually returns only once that dialog
          is closed, and closing it needs exactly the input we would refuse (a deadlock).
        * The call completed long ago and no client acknowledged it (the owner reconnected).
        """
        action = self._action
        if action is None:
            return
        now = time.monotonic()
        if action.done.is_set():
            if action.completed_at is not None and now - action.completed_at > COMPLETED_EXPIRY_SECONDS:
                self._release_locked("completed_unacknowledged_expired")
            return
        if action.timed_out and action.process_id and now - self._last_probe >= MODAL_PROBE_INTERVAL:
            self._last_probe = now
            if self._modal_probe(action.process_id):
                self._release_locked("modal_dialog_opened")

    def check(self) -> None:
        with self._lock:
            self._auto_release_locked()
            if self._action and _executing.get() != self._action.action_id:
                raise ActionInProgress(self._action.action_id)

    def begin(self, session_id: str, process_id: int | None = None) -> PendingAction:
        with self._lock:
            self._auto_release_locked()
            if self._action is not None:
                raise ActionInProgress(self._action.action_id)
            action = PendingAction(f"action_{uuid.uuid4().hex}", session_id, process_id)
            self._action = action
            return action

    @contextmanager
    def executing(self, action: PendingAction):
        token = _executing.set(action.action_id)
        try:
            yield
        finally:
            _executing.reset(token)

    def completed(self, action: PendingAction, *, value=None, error: BaseException | None = None) -> None:
        with self._lock:
            action.value, action.error = value, error
            action.completed_at = time.monotonic()
            action.done.set()

    def finish_wait(self, action: PendingAction, finished: bool) -> None:
        with self._lock:
            if not finished:
                action.timed_out = True
                raise ActionInProgress(action.action_id)
            if self._action is action:
                self._action = None
        if action.error is not None:
            raise action.error

    def status(self) -> dict | None:
        with self._lock:
            self._auto_release_locked()
            action = self._action
            if action is None:
                return None
            return {"action_id": action.action_id, "session_id": action.session_id,
                    "state": "COMPLETED" if action.done.is_set() else "RUNNING",
                    "timed_out": action.timed_out, "elapsed_seconds": round(time.monotonic() - action.started, 3),
                    "error_type": type(action.error).__name__ if action.error is not None else None,
                    "result_requires_verification": True}

    def acknowledge(self, session_id: str, action_id: str | None) -> None:
        """Clear a finished action. Any client that knows its id may do so once it completed.

        Restricting this to the original session locked the whole desktop when that client
        reconnected under a new session id.
        """
        with self._lock:
            action = self._action
            if action is None or action.action_id != action_id:
                raise ValueError("No pending action with this id")
            if not action.done.is_set():
                raise ActionInProgress(action.action_id)
            self._action = None
            self._released = None

    def last_released(self) -> dict | None:
        with self._lock:
            return dict(self._released) if self._released else None

    def owns(self, session_id: str) -> bool:
        with self._lock:
            return self._action is not None and self._action.session_id == session_id

    def blocks_cleanup(self, session_id: str) -> bool:
        """Keep a session alive only while its action is still running."""
        with self._lock:
            action = self._action
            return action is not None and action.session_id == session_id and not action.done.is_set()

    def forget_session(self, session_id: str) -> None:
        """The owner was reaped: a completed action can no longer be acknowledged by it."""
        with self._lock:
            action = self._action
            if action is not None and action.session_id == session_id and action.done.is_set():
                self._release_locked("owner_session_closed")

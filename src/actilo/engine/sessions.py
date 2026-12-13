"""Server-owned client identities and bounded observations. No agent-selected owner ids."""

from __future__ import annotations

import contextvars
import asyncio
import threading
import time
import uuid
import weakref
from collections import Counter, OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from actilo.engine.contracts import Observation
from actilo.engine.pending import PendingActions
from actilo.infrastructure.audit import AuditLog
from actilo.infrastructure.config import CONFIG_DIR
from actilo.infrastructure.policy import PolicyGate


@dataclass
class SessionState:
    session_id: str = field(default_factory=lambda: f"sess_{uuid.uuid4().hex}")
    revision: int = 0
    cancelled: threading.Event = field(default_factory=threading.Event)
    generation: int = 0
    observations: OrderedDict[str, Observation] = field(default_factory=OrderedDict)
    targets: dict[str, dict[str, Any]] = field(default_factory=dict)
    visuals: dict[str, Any] = field(default_factory=dict)
    desktop_state: Any = None
    legacy_registry: Any = None
    touched: float = field(default_factory=time.monotonic)
    active_calls: int = 0
    pointer_interruption: str | None = None
    last_pointer_motion: dict | None = None
    click_outcomes: Counter[str] = field(default_factory=Counter)
    lock: threading.RLock = field(default_factory=threading.RLock)

    def check(self, generation: int | None = None) -> None:
        if self.cancelled.is_set() or (generation is not None and generation != self.generation):
            raise RuntimeError("CANCELLED: session cancelled; use Session(operation='resume')")

    def cancel(self) -> None:
        with self.lock:
            self.generation += 1
            self.cancelled.set()

    def store(self, scope: str, observation: Observation, targets: dict[str, dict]) -> None:
        previous = self.observations.get(scope)
        if previous:
            for item in previous.elements:
                self.targets.pop(item.element_id, None)
        self.observations[scope] = observation
        self.observations.move_to_end(scope)
        self.targets.update(targets)
        while len(self.observations) > 8:
            _, removed = self.observations.popitem(last=False)
            for item in removed.elements:
                self.targets.pop(item.element_id, None)


_bound: contextvars.ContextVar[SessionState | None] = contextvars.ContextVar("wmcp_session", default=None)


def record_coordinate_click(outcome: str) -> None:
    session = _bound.get()
    if session is not None:
        with session.lock:
            session.click_outcomes[outcome] += 1


class EngineRuntime:
    def __init__(self, policy: PolicyGate | None = None, *, interaction_mode: str = "semantic", motion=None) -> None:
        if interaction_mode not in {"semantic", "pointer"}:
            raise ValueError("interaction_mode must be semantic or pointer")
        self.interaction_mode = interaction_mode
        from actilo.desktop.pointer_motion import MotionSettings

        self.motion = motion or MotionSettings()
        self.policy = policy or PolicyGate()
        self.audit = AuditLog(CONFIG_DIR / "audit.jsonl")
        self.sessions: OrderedDict[str, SessionState] = OrderedDict()
        self._lock = threading.Lock()
        self._endpoint_owners = weakref.WeakKeyDictionary()
        self.normalizers: dict[str, Any] = {}
        self.pending = PendingActions()
        self.scope_resolver = None
        self.browser = None
        self.terminals = None
        self.watchdog = None

    def owner(self, context) -> str:
        """Use the trusted transport endpoint when SDK 2 recreates Connection per exchange.

        Context.session_id alone is not stable for the modern single-exchange stdio path.
        The outbound dispatcher belongs to the client duplex stream and cannot be chosen
        through tool arguments. Weak keys prevent object-id reuse from reviving an owner.
        """
        session = context.session
        connection = getattr(session, "_connection", None)
        if connection is not None:
            negotiated = getattr(connection, "session_id", None)
            if negotiated:
                return f"negotiated:{negotiated}"
            endpoint = getattr(connection, "outbound", None)
            endpoint = getattr(endpoint, "_outbound", endpoint)
            if endpoint is not None and type(endpoint).__name__ != "_NoChannelOutbound":
                try:
                    with self._lock:
                        if endpoint not in self._endpoint_owners:
                            self._endpoint_owners[endpoint] = f"endpoint:{uuid.uuid4().hex}"
                        return self._endpoint_owners[endpoint]
                except TypeError:
                    pass  # An SDK endpoint without weakref support falls back safely.
        return str(context.session_id)

    def session(self, owner: str = "local") -> SessionState:
        with self._lock:
            if owner not in self.sessions:
                if len(self.sessions) >= 64:
                    raise RuntimeError("Session capacity reached; reconnect after server cleanup")
                self.sessions[owner] = SessionState()
            state = self.sessions[owner]
            state.touched = time.monotonic()
            return state

    def current(self) -> SessionState:
        return _bound.get() or self.session()

    @contextmanager
    def bind(self, owner: str):
        token = _bound.set(self.session(owner))
        try:
            yield self.current()
        finally:
            _bound.reset(token)

    def normalize(self, tool: str, arguments: dict) -> dict:
        if tool not in self.normalizers:
            raise ValueError(f"Unknown or unavailable tool {tool}")
        return self.normalizers[tool](arguments)

    async def close(self) -> None:
        """Release everything; each step is bounded so one stuck resource cannot block exit."""
        import logging

        logger = logging.getLogger(__name__)

        async def step(label: str, awaitable, seconds: float) -> None:
            try:
                await asyncio.wait_for(awaitable, seconds)
            except asyncio.TimeoutError:
                logger.warning("Close step '%s' did not finish within %.0f s; skipped", label, seconds)
            except Exception:
                logger.warning("Close step '%s' failed", label, exc_info=True)

        for state in self.sessions.values():
            state.cancelled.set()
        if self.browser:
            await step("browser", self.browser.close_all(), 3.0)
        if self.terminals:
            await step("terminals", asyncio.to_thread(self.terminals.close_owner, None), 2.0)
        from actilo.desktop.pointer_monitor import monitor

        await step("pointer monitor", asyncio.to_thread(monitor.stop), 1.0)
        from actilo.vision.capture_worker import worker

        await step("capture worker", asyncio.to_thread(worker.close), 2.0)
        from actilo.runtime import run_on_desktop_unleased

        # Dropping Python references injects no input: no cross-process lease, and a stuck
        # desktop thread only costs a bounded wait instead of blocking exit forever.
        states = list(self.sessions.values())
        await step("release sessions", run_on_desktop_unleased(self._release_all, states), 3.0)
        self.sessions.clear()

    @classmethod
    def _release_all(cls, states: list[SessionState]) -> None:
        for state in states:
            cls._release(state)

    @staticmethod
    def _release(state: SessionState) -> None:
        state.legacy_registry = None
        state.desktop_state = None
        state.targets.clear()
        state.visuals.clear()
        state.observations.clear()

    async def sweep(self) -> None:
        import logging

        from actilo.runtime import run_on_desktop_unleased

        with self._lock:
            snapshot = list(self.sessions.items())
        expired = [(owner, state) for owner, state in snapshot
                   if state.active_calls == 0 and not self.pending.blocks_cleanup(state.session_id)
                   and time.monotonic() - state.touched > 900]
        for owner, state in expired:
            try:
                state.cancelled.set()
                if self.browser:
                    await self.browser.close_session(state.session_id)
                if self.terminals:
                    await asyncio.to_thread(self.terminals.close_owner, state.session_id)
                await run_on_desktop_unleased(self._release, state, timeout=5.0)
            except Exception:  # one bad session must not stop cleanup of the rest
                logging.getLogger(__name__).warning("Cleanup of an idle session failed", exc_info=True)
            finally:
                # A finished, unacknowledged action of a reaped client would otherwise lock
                # every other client out of the desktop forever.
                self.pending.forget_session(state.session_id)
                with self._lock:
                    self.sessions.pop(owner, None)


_runtime: EngineRuntime | None = None


def get_runtime() -> EngineRuntime:
    global _runtime
    if _runtime is None:
        _runtime = EngineRuntime()
    return _runtime


def configure_runtime(policy: PolicyGate, *, interaction_mode: str = "semantic", motion=None) -> EngineRuntime:
    global _runtime
    _runtime = EngineRuntime(policy, interaction_mode=interaction_mode, motion=motion)
    return _runtime

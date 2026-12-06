"""Opt-in timing of the Snapshot pipeline (``ACTILO_PROFILE_SNAPSHOT=1``)."""

from __future__ import annotations

import os
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from time import perf_counter


_action_times = ContextVar("actilo_action_times", default=None)
_current_span = ContextVar("actilo_current_span", default=None)


@contextmanager
def measure_action():
    """Collect exclusive milliseconds for this call, including its desktop worker."""
    times = {}
    token = _action_times.set(times)
    parent = _current_span.set(None)
    try:
        yield times
    finally:
        _current_span.reset(parent)
        _action_times.reset(token)


def action_stage(name):
    def decorate(func):
        @wraps(func)
        def measured(*args, **kwargs):
            times = _action_times.get()
            if times is None:
                return func(*args, **kwargs)
            parent = _current_span.get()
            nested = [0.0]
            token = _current_span.set(nested)
            start = perf_counter()
            try:
                return func(*args, **kwargs)
            finally:
                elapsed = (perf_counter() - start) * 1000
                _current_span.reset(token)
                times[name] = times.get(name, 0.0) + elapsed - nested[0]
                if parent is not None:
                    parent[0] += elapsed
        return measured
    return decorate


def snapshot_profile_enabled() -> bool:
    value = os.getenv("ACTILO_PROFILE_SNAPSHOT", "")
    return value.strip().lower() in {"1", "true", "yes", "on"}


class StageTimer:
    """Named lap timer; ``lap`` is a no-op unless profiling is enabled."""

    def __init__(self, enabled: bool | None = None) -> None:
        self.enabled = snapshot_profile_enabled() if enabled is None else enabled
        self.started = perf_counter()
        self._lap_start = self.started
        self.stages: dict[str, float] = {}

    def lap(self, name: str) -> None:
        """Record the milliseconds since the previous lap under ``name``."""
        if self.enabled:
            now = perf_counter()
            self.stages[name] = (now - self._lap_start) * 1000
            self._lap_start = now

    def ms(self, name: str) -> float:
        return self.stages.get(name, 0.0)

    def total_ms(self) -> float:
        return (perf_counter() - self.started) * 1000

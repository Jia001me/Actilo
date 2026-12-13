"""A timed-out UIA action must never lock every client out of the desktop for good."""

import time

import pytest

from actilo.engine import pending as pending_module
from actilo.engine.pending import ActionInProgress, PendingActions


def _timed_out(actions: PendingActions, session_id: str = "owner", process_id: int | None = None):
    action = actions.begin(session_id, process_id)
    with pytest.raises(ActionInProgress):
        actions.finish_wait(action, False)
    return action


def test_any_client_may_acknowledge_once_the_action_completed():
    actions = PendingActions(modal_probe=lambda pid: False)
    action = _timed_out(actions)
    with pytest.raises(ActionInProgress):
        actions.acknowledge("reconnected-client", action.action_id)
    actions.completed(action, value="done")
    with pytest.raises(ValueError):
        actions.acknowledge("reconnected-client", "action_other")
    actions.acknowledge("reconnected-client", action.action_id)
    assert actions.status() is None
    actions.check()


def test_reaping_the_owner_releases_a_completed_action_but_not_a_running_one():
    actions = PendingActions(modal_probe=lambda pid: False)
    action = _timed_out(actions)
    assert actions.blocks_cleanup("owner")
    actions.forget_session("owner")
    with pytest.raises(ActionInProgress):
        actions.check()
    actions.completed(action)
    assert not actions.blocks_cleanup("owner")
    actions.forget_session("owner")
    actions.check()
    assert actions.last_released()["reason"] == "owner_session_closed"


def test_completed_unacknowledged_action_expires(monkeypatch):
    actions = PendingActions(modal_probe=lambda pid: False)
    action = _timed_out(actions)
    actions.completed(action)
    with pytest.raises(ActionInProgress):
        actions.check()
    monkeypatch.setattr(pending_module, "COMPLETED_EXPIRY_SECONDS", 0.0)
    action.completed_at = time.monotonic() - 1
    actions.check()
    assert actions.last_released()["reason"] == "completed_unacknowledged_expired"


def test_modal_dialog_opened_by_the_target_releases_input():
    probed = []
    modal = {"open": False}
    actions = PendingActions(modal_probe=lambda pid: probed.append(pid) or modal["open"])
    _timed_out(actions, process_id=4242)
    with pytest.raises(ActionInProgress):
        actions.check()
    assert probed == [4242]
    modal["open"] = True
    actions._last_probe = 0.0
    actions.check()  # the dialog must be operable
    released = actions.last_released()
    assert released["reason"] == "modal_dialog_opened" and released["state"] == "RUNNING"
    # A new pattern call may start while the old one is still parked on the dialog.
    assert actions.begin("owner").action_id != released["action_id"]


def test_action_without_process_is_never_released_by_the_modal_probe():
    actions = PendingActions(modal_probe=lambda pid: pytest.fail("must not probe without a process id"))
    _timed_out(actions)
    with pytest.raises(ActionInProgress):
        actions.check()

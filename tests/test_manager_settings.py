"""Private settings, report redaction and local GUI approval invariants."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from installer.diagnostics import EventLog, Redactor
from installer.models import ManagerError
from installer.settings import SettingsService
from actilo.infrastructure.approvals import ApprovalStore
from actilo.infrastructure.operator_ui import notify_operator


@pytest.mark.skipif(os.name != "nt", reason="Windows directory ownership")
def test_owned_portable_directory_outside_profile_alias_is_not_another_user(tmp_path):
    home = tmp_path / "profile-alias"
    home.mkdir()
    portable = tmp_path / "portable"
    portable.mkdir()
    settings = SettingsService(home, env={"LOCALAPPDATA": str(home / "AppData")}, portable_data=portable)
    settings.validate(settings.value)


@pytest.mark.skipif(os.name != "nt", reason="Windows directory ownership")
def test_profile_alias_does_not_allow_nonowned_portable_directory(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import win32security
    home = tmp_path / "profile-alias"
    home.mkdir()
    portable = tmp_path / "portable"
    portable.mkdir()
    settings = SettingsService(home, env={"LOCALAPPDATA": str(home / "AppData")}, portable_data=portable)
    foreign = win32security.ConvertStringSidToSid("S-1-1-0")
    monkeypatch.setattr(win32security, "GetNamedSecurityInfo", lambda *args: SimpleNamespace(GetSecurityDescriptorOwner=lambda: foreign))
    with pytest.raises(ManagerError, match="OTHER_USER_PATH|DIRECTORY_OWNER_UNKNOWN"):
        settings.validate(settings.value)


@pytest.mark.skipif(os.name != "nt", reason="Windows token default owner")
def test_token_default_owner_is_accepted_for_administrator_created_directory(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import win32security
    home = tmp_path / "profile-alias"
    home.mkdir()
    portable = tmp_path / "portable"
    portable.mkdir()
    settings = SettingsService(home, env={"LOCALAPPDATA": str(home / "AppData")}, portable_data=portable)
    administrator = win32security.ConvertStringSidToSid("S-1-5-32-544")
    original = win32security.GetTokenInformation
    monkeypatch.setattr(win32security, "GetTokenInformation", lambda token, kind: administrator if kind == win32security.TokenOwner else original(token, kind))
    monkeypatch.setattr(win32security, "GetNamedSecurityInfo", lambda *args: SimpleNamespace(GetSecurityDescriptorOwner=lambda: administrator))
    settings.validate(settings.value)


@pytest.mark.skipif(os.name != "nt", reason="Windows drive letters")
def test_nonexistent_drive_is_rejected_instead_of_hanging(tmp_path):
    import string
    import threading
    home = tmp_path / "home"
    settings = SettingsService(home, env={"LOCALAPPDATA": str(home / "AppData")})
    free = next(letter for letter in reversed(string.ascii_uppercase) if not os.path.exists(f"{letter}:\\"))
    outcome = []

    def attempt():
        try:
            settings.scoped_directory(Path(f"{free}:\\ActiloData"))
        except ManagerError as exc:
            outcome.append(exc)

    worker = threading.Thread(target=attempt, daemon=True)
    worker.start()
    worker.join(10)
    assert not worker.is_alive(), "scoped_directory looped forever on a missing drive"
    assert outcome


def test_client_discovery_does_not_alias_the_settings_dictionary(tmp_path):
    from installer.detection import ClientDiscovery
    live = {"codex": "C:/a.exe"}
    discovery = ClientDiscovery(tmp_path, live)
    discovery.overrides["claude"] = "C:/b.exe"
    assert live == {"codex": "C:/a.exe"}


def test_settings_roundtrip_and_unsupported_environment(tmp_path):
    home = tmp_path / "home"
    settings = SettingsService(home, env={"LOCALAPPDATA": str(home / "AppData")})
    value = {**settings.value, "theme": "dark", "health_timeout": 30}
    settings.save(value)
    assert SettingsService(home, env={"LOCALAPPDATA": str(home / "AppData")}).value["theme"] == "dark"
    value["environment_overrides"] = {"ACTILO_UNRESTRICTED": "1"}
    with pytest.raises(ManagerError, match="INVALID_ENVIRONMENT"):
        settings.save(value)


def test_retired_warm_palette_loads_as_light_and_stays_readable_by_older_managers(tmp_path):
    home = tmp_path / "home"
    settings = SettingsService(home, env={"LOCALAPPDATA": str(home / "AppData")})
    saved = {**settings.value, "theme": "warm", "appearance": {**settings.value["appearance"], "log_background": "warm", "glass_strength": 40}}
    settings.path.parent.mkdir(parents=True, exist_ok=True)
    settings.path.write_text(json.dumps(saved), encoding="utf-8")
    loaded = SettingsService(home, env={"LOCALAPPDATA": str(home / "AppData")}).value
    assert loaded["theme"] == "light" and loaded["appearance"]["log_background"] == "blue"
    assert loaded["appearance"]["glass_strength"] == 40  # Kept so an older manager still validates the file.
    with pytest.raises(ManagerError, match="INVALID_THEME"):
        settings.save({**settings.value, "theme": "warm"})


def test_settings_no_silent_migration(tmp_path):
    home = tmp_path / "home"
    settings = SettingsService(home, env={"LOCALAPPDATA": str(home / "AppData")})
    receipts = home / "AppData" / "Actilo" / "receipts"
    receipts.mkdir(parents=True)
    (receipts / "codex.json").write_text("{}")
    with pytest.raises(ManagerError, match="PATH_HAS_MANAGED_TARGETS"):
        settings.save({**settings.value, "data_dir": str(home / "new")})
    assert (receipts / "codex.json").is_file()


def test_report_redacts_private_values(tmp_path):
    home = tmp_path / "Alice"
    redactor = Redactor(home)
    value = redactor.clean({"path": str(home / "private.txt"), "Authorization": "Bearer secret", "api_key": "abc", "text": "https://user:password@example.com/?token=secret Bearer private-value sk-abcdefghijkl"})
    text = json.dumps(value)
    assert str(home).replace("\\", "\\\\") not in text
    for secret in ("secret", "password", "private-value", "sk-abcdefghijkl"):
        assert secret not in text
    log = EventLog(tmp_path / "data", home, "1.2.1")
    log.emit("test", str(home / "private.txt"), token="NEVER_EXPORT")
    report = json.dumps(log.report({}))
    assert "NEVER_EXPORT" not in report and "Alice" not in report


def test_operator_rejection_does_not_grant(tmp_path):
    store = ApprovalStore(tmp_path / "approvals")
    row = store.request("s", "Files", {"operation": "write", "path": "example.txt"}, 2, "fixture")
    assert not store.consume("s", "Files", {"operation": "write", "path": "example.txt"})
    assert store.pending()[0]["approved"] is False
    assert store.operator_arguments(row["request_id"]) == {"operation": "write", "path": "example.txt"}
    store.reject(row["request_id"])
    assert not store.pending()
    with pytest.raises(FileNotFoundError):
        store.approve(row["request_id"])


def test_local_approval_consumed_once_across_instances(tmp_path):
    root = tmp_path / "approvals"
    first = ApprovalStore(root)
    row = first.request("s", "Files", {"operation": "write"}, 2, "fixture")
    first.approve(row["request_id"])
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: ApprovalStore(root).consume("s", "Files", {"operation": "write"}, row["request_id"]), range(2)))
    assert results.count(True) == 1


def test_notification_never_auto_approves(tmp_path, monkeypatch):
    import sys
    import subprocess
    monkeypatch.setattr("actilo.infrastructure.config.CONFIG_DIR", tmp_path)
    store = ApprovalStore(tmp_path / "approvals")
    row = store.request("s", "Files", {"operation": "write"}, 2, "fixture")
    calls = []
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kwargs: calls.append(args))
    assert notify_operator(row["request_id"])
    assert calls[0][1:] == ["--review-request", row["request_id"]]
    assert store.read(row["request_id"])["approved"] is False
    assert not store.consume("s", "Files", {"operation": "write"})


def test_mcp_cannot_click_human_review_even_with_old_grant(tmp_path, monkeypatch):
    from actilo.infrastructure.policy import PolicyGate, PolicyBlocked
    from actilo.infrastructure import operator_ui
    store = ApprovalStore(tmp_path / "approvals")
    args = {"x": 10, "y": 20}
    row = store.request("s", "Click", args, 2, "fixture")
    store.approve(row["request_id"])
    monkeypatch.setattr(operator_ui, "operator_review_active", lambda: True)
    gate = PolicyGate(approvals=store)
    with pytest.raises(PolicyBlocked, match="human approval window"):
        gate.authorize("s", "Click", args)
    assert store.read(row["request_id"])["approved"]  # blocked without consuming

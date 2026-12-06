"""Security boundaries independent of the packaged Windows acceptance run."""

from pathlib import Path

import pytest

from actilo import claude_runtime
from actilo.infrastructure import analytics, runtime_paths
from actilo.infrastructure.approvals import ApprovalStore
from actilo.infrastructure.process_env import independent_environment


@pytest.mark.parametrize("product", ["directory", "desktop"])
def test_product_ignores_host_secrets_and_registry_environment(monkeypatch, tmp_path, product):
    from actilo.powershell import service
    monkeypatch.setattr(claude_runtime, "edition", product)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("ANONYMIZED_TELEMETRY", "true")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic")
    monkeypatch.setenv("PYTHONPATH", "outside-the-package")
    monkeypatch.setattr(service, "_read_reg_env", lambda *args: pytest.fail("Read unrelated registry environment"))
    assert not analytics.telemetry_enabled()
    assert analytics.PostHogAnalytics().client is None
    assert runtime_paths.configuration_directory() == tmp_path / "ActiloClaude" / product / "config"
    for env in (service._prepare_env(), independent_environment({"ANTHROPIC_API_KEY": "override"})):
        assert {"SYSTEMROOT", "TEMP", "USERPROFILE", "PATH"} <= env.keys()
        assert not {"ANTHROPIC_API_KEY", "PYTHONPATH", "ANONYMIZED_TELEMETRY"} & env.keys()


def test_cancel_retires_only_one_sessions_signed_decisions(tmp_path):
    store = ApprovalStore(tmp_path / "authority")
    first = store.request("cancelled", "Execute", {}, 2, "first")["request_id"]
    store.approve(first)
    second = store.request("other", "Execute", {}, 2, "second")["request_id"]
    store.cancel_session("cancelled")
    assert not store.consume("cancelled", "Execute", {}, first)
    assert store.read(second)["approved"] is False


def test_packaged_source_helpers_bind_the_entry_before_any_module_lookup(monkeypatch):
    monkeypatch.setattr(claude_runtime, "edition", "directory")
    monkeypatch.setattr(claude_runtime, "__file__", str(Path("R:/release/server/actilo/claude_runtime.py")))
    command = claude_runtime.helper_command("native-helper", "--stream")
    assert command[1:] == ["-I", "-B", str(Path("R:/release/server/entry.py")), "native-helper", "--stream"]

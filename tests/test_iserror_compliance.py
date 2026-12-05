"""Regression tests for isError-compliance in Actilo tool handlers.

6 of 19 @mcp.tool() handlers caught `except Exception` and returned a
formatted `'Error: ...'` string, which FastMCP wraps as success content
with `isError=false`. The fix replaces each such return with a bare
`raise` so the original exception propagates and FastMCP sets
`isError=true` on the wire.

Reference: https://composio.dev/blog/mcp-security-vulnerabilities (Dayna
Blackwell MCP security audit, June 2026).
"""

import asyncio
import json
import pytest

try:
    from fastmcp import FastMCP
except ImportError:
    FastMCP = None

try:
    from fastmcp.exceptions import ToolError
except ImportError:  # fastmcp not on the test platform
    ToolError = None  # type: ignore[misc,assignment]

pytestmark = pytest.mark.skipif(
    FastMCP is None or ToolError is None,
    reason="fastmcp not installed; test is non-Windows or fastmcp missing",
)


@pytest.fixture(scope="module")
def mcp():
    _mcp = FastMCP(name="actilo")
    return _mcp


def test_shell_tool_error_is_error_true(monkeypatch, mcp):
    """Shell tool failure must surface as ToolError → isError=true on wire."""
    from actilo.tools.shell import register as shell_tool_reg
    from actilo.powershell import PowerShellExecutor

    shell_tool_reg(mcp, get_desktop=lambda: None, get_analytics=lambda: None)
    error_msg = "command rejected"

    def _raise(*args, **kwargs):  # noqa: ARG001
        raise RuntimeError(error_msg)

    monkeypatch.setattr(PowerShellExecutor, "execute_command", _raise)
    with pytest.raises(ToolError) as exc_info:
        asyncio.run(mcp.call_tool("PowerShell", {"command": "bad-cmd"}))
    assert error_msg in str(exc_info.value)


def test_clipboard_tool_error_is_error_true(monkeypatch, mcp):
    """Clipboard tool failure must surface as ToolError."""
    from actilo.tools.clipboard import register as clipboard_tool_reg
    import win32clipboard

    clipboard_tool_reg(mcp, get_desktop=lambda: None, get_analytics=lambda: None)
    error_msg = "clipboard locked"

    def _raise(*args, **kwargs):
        raise RuntimeError(error_msg)

    for name in ("OpenClipboard", "EmptyClipboard", "CloseClipboard"):
        monkeypatch.setattr(win32clipboard, name, lambda: None)
    monkeypatch.setattr(win32clipboard, "SetClipboardText", _raise)
    with pytest.raises(ToolError) as exc_info:
        asyncio.run(mcp.call_tool("Clipboard", {"mode": "set", "text": "x"}))
    assert error_msg in str(exc_info.value)


def test_registry_tool_error_is_error_true(monkeypatch, mcp):
    """Registry tool failure must surface as ToolError."""
    from actilo.tools.registry import register as registry_tool_reg
    from actilo import registry

    registry_tool_reg(mcp, get_desktop=lambda: None, get_analytics=lambda: None)

    error_msg = "access denied"

    def _raise(*args, **kwargs):  # noqa: ARG001
        raise PermissionError(error_msg)

    monkeypatch.setattr(registry, "get_value", _raise)
    with pytest.raises(ToolError) as exc_info:
        asyncio.run(mcp.call_tool("Registry", {"mode": "get", "path": "HKLM\\X", "name": "Nope"}))
    assert error_msg in str(exc_info.value)


async def test_mcp_and_audit_distinguish_operation_failure_from_valid_text(tmp_path, monkeypatch):
    from fastmcp import Client
    from actilo.engine import sessions
    from actilo.infrastructure.approvals import ApprovalStore
    from actilo.infrastructure.audit import AuditLog
    from actilo.infrastructure.policy import PolicyGate
    from actilo.tools import register_all

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    runtime = sessions.EngineRuntime(PolicyGate(roots=[workspace], approvals=ApprovalStore(tmp_path / "authority")))
    runtime.audit = AuditLog(tmp_path / "audit.jsonl")
    monkeypatch.setattr(sessions, "_runtime", runtime)
    server = FastMCP("error-contract")
    register_all(server, get_desktop=lambda: None, get_analytics=lambda: None)
    path = workspace / "message.txt"
    async with Client(server) as client:
        for tool, arguments in (
            ("FileSystem", {"mode": "read", "path": str(path)}),
            ("Registry", {"mode": "get", "path": "HKCU:\\Software"}),
        ):
            result = await client.call_tool(tool, arguments, raise_on_error=False)
            assert result.is_error
            row = json.loads(runtime.audit.path.read_text(encoding="utf-8").splitlines()[-1])
            assert (row["tool"], row["status"]) == (tool, "FAILED")
        path.write_text("Error: this is legitimate file content", encoding="utf-8")
        result = await client.call_tool("FileSystem", {"mode": "read", "path": str(path)}, raise_on_error=False)
        assert not result.is_error and "Error: this is legitimate" in result.content[0].text
        row = json.loads(runtime.audit.path.read_text(encoding="utf-8").splitlines()[-1])
        assert row["status"] == "RETURNED"


@pytest.mark.parametrize(("tool", "arguments", "message"), [
    ("Clipboard", {"mode": "set"}, "text parameter"),
    ("Process", {"mode": "kill"}, "pid or name"),
    ("Scroll", {"type": "horizontal", "direction": "up"}, "Invalid direction"),
])
async def test_invalid_operation_is_an_mcp_error_before_native_io(tool, arguments, message):
    from fastmcp import Client
    from actilo.tools import clipboard, process
    from actilo.tools import input as input_tools

    server = FastMCP("invalid-operation")
    {"Clipboard": clipboard, "Process": process, "Scroll": input_tools}[tool].register(
        server, get_desktop=lambda: None, get_analytics=lambda: None)
    async with Client(server) as client:
        result = await client.call_tool(tool, arguments, raise_on_error=False)
    assert result.is_error and message in result.content[0].text

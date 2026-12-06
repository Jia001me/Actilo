"""Actual bounded MCP handshakes, separate from static installation state."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from installer.i18n import tr


@dataclass(frozen=True)
class HealthResult:
    ok: bool
    code: str
    message: str
    checked_at: str
    elapsed_ms: int
    tool_count: int = 0
    server_version: str | None = None
    session_status: str | None = None
    schema_checked: bool = False
    result_checked: bool = False
    native_components: dict | None = None
    warnings: list[str] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


def session_data(result) -> dict:
    for name in ("data", "structured_content", "structuredContent"):
        value = getattr(result, name, None)
        if isinstance(value, dict):
            return value
    for block in getattr(result, "content", []):
        if getattr(block, "type", None) == "text":
            try:
                value = json.loads(block.text)
                if isinstance(value, dict):
                    return value
            except ValueError:
                pass
    return {}


class HealthChecker:
    def __init__(self, manifest: dict, timeout: float = 60, *, arguments=None, home: Path | None = None):
        self.manifest, self.timeout = manifest, timeout
        self.arguments = ["--serve"] if arguments is None else arguments
        self.home = home

    async def probe(self, executable: Path, *, progress=None) -> HealthResult:
        started = time.monotonic()
        now = datetime.now().astimezone().isoformat(timespec="seconds")

        def result(ok, code, message, **data):
            return HealthResult(ok, code, message, now, int((time.monotonic() - started) * 1000), **data)

        if not executable.is_file():
            return result(False, "RUNTIME_MISSING", tr("The MCP service executable is missing", "MCP サービスの実行ファイルがありません"))
        from fastmcp import Client
        from fastmcp.client.transports import StdioTransport
        from actilo.infrastructure.catalog import initialize_client_options

        try:
            async with asyncio.timeout(self.timeout):
                from actilo.infrastructure.process_env import independent_environment

                env = independent_environment({"ANONYMIZED_TELEMETRY": "false", "ACTILO_WATCHDOG": "off", "ACTILO_DISABLE_FLASH": "1"})
                if self.home:
                    # Acceptance probes isolate core config and audit files as well
                    # as client configs. Normal GUI verification keeps the real home.
                    self.home.mkdir(parents=True, exist_ok=True)
                    env.update(USERPROFILE=str(self.home), HOMEDRIVE=self.home.drive, HOMEPATH=str(self.home)[len(self.home.drive):], APPDATA=str(self.home / "AppData" / "Roaming"), LOCALAPPDATA=str(self.home / "AppData" / "Local"))
                transport = StdioTransport(command=str(executable), args=self.arguments, env=env)
                async with Client(transport, timeout=self.timeout, **initialize_client_options()) as client:
                    if progress:
                        progress(0.3, tr("MCP stdio handshake completed", "MCP stdio のハンドシェイクが完了しました"))
                    tools = await client.list_tools()
                    expected = {item["name"] for item in self.manifest["tools"]}
                    if {tool.name for tool in tools} != expected:
                        return result(False, "TOOL_LIST_MISMATCH", tr("The live tool list differs from the current release", "実際のツール一覧が現行リリースと異なります"), tool_count=len(tools))
                    static = self.manifest.get("_meta", {}).get("com.microsoft.windows", {}).get("static_responses")
                    if static:
                        from jsonschema import Draft202012Validator
                        from actilo.infrastructure.catalog import wire_model

                        if wire_model(client.initialize_result) != static.get("initialize"):
                            return result(False, "INITIALIZE_MISMATCH", tr("Handshake capabilities or protocol data differ from the release manifest", "初期化機能またはプロトコル情報がリリースマニフェストと異なります"), tool_count=len(tools))
                        actual = [wire_model(tool) for tool in tools]
                        try:
                            for tool in actual:
                                Draft202012Validator.check_schema(tool["inputSchema"])
                                if tool.get("outputSchema"):
                                    Draft202012Validator.check_schema(tool["outputSchema"])
                        except Exception:
                            return result(False, "TOOL_SCHEMA_INVALID", tr("The service returned an invalid tool schema", "サービスが無効なツールスキーマを返しました"), tool_count=len(tools))
                        if actual != static.get("tools/list", {}).get("tools"):
                            return result(False, "TOOL_SCHEMA_MISMATCH", tr("Tool parameters, result schemas, or descriptions differ from the release manifest", "ツールの引数、結果スキーマ、説明のいずれかがリリースマニフェストと異なります"), tool_count=len(tools))
                    if progress:
                        progress(0.6, tr("Verified every entry in the live tool list", "実際のツール一覧を 1 件ずつ検証しました"))
                    response = await client.call_tool("Session", {"operation": "status"})
                    state = session_data(response)
                    if response.is_error or state.get("status") != "READY":
                        return result(False, "SESSION_NOT_READY", tr("The MCP session is not ready", "MCP セッションの準備ができていません"), tool_count=len(tools), session_status=state.get("status"))
                    if static:
                        schema = next(item.get("outputSchema") for item in actual if item["name"] == "Session")
                        try:
                            if schema:
                                Draft202012Validator(schema).validate(state)
                            if not isinstance(state.get("session_id"), str) or not state["session_id"].startswith("sess_"):
                                raise ValueError("Invalid session identity")
                        except Exception:
                            return result(False, "SESSION_RESULT_INVALID", tr("The Session result failed profile and identity verification", "Session の結果でプロファイルと識別情報を確認できませんでした"), schema_checked=True)
                    if progress:
                        progress(0.85, tr("Session READY confirmed. Checking the service version", "Session が READY です。サービスのバージョンを確認しています"))
                    info = getattr(client.initialize_result, "server_info", None) or client.initialize_result.serverInfo
                    version = info.version
                    if version != self.manifest["version"]:
                        return result(False, "VERSION_MISMATCH", tr("The service version differs from the manager. Check Version and updates.", "サービスと管理画面のバージョンが異なります。「バージョンと更新」で確認してください。"), tool_count=len(tools), server_version=version, session_status="READY")
                    if progress:
                        progress(1, tr("Verified the MCP version, tool list and session state", "MCP のバージョン、ツール一覧、セッション状態を検証しました"))
                    native = state.get("native_components")
                    warnings = []
                    if native and not (native.get("windows_ocr", {}).get("available") or native.get("tesseract", {}).get("available")):
                        warnings.append(tr("Optional local OCR is unavailable. Basic desktop operations still work. See doctor for details.", "オプションのローカル OCR は使用できません。基本のデスクトップ操作は使用できます。詳細は doctor で確認してください。"))
                    return result(True, "VERIFIED", tr("Last MCP connection check passed", "前回の MCP 接続確認に成功しました"), tool_count=len(tools), server_version=version,
                                  session_status="READY", schema_checked=bool(static), result_checked=bool(static),
                                  native_components=native, warnings=warnings)
        except TimeoutError:
            return result(False, "MCP_TIMEOUT", tr("The connection check timed out and its process was closed", "接続確認がタイムアウトし、確認プロセスを終了しました"))
        except Exception as exc:
            # Details can be added to a private redacted report, not dumped on MCP stdout.
            return result(False, "MCP_CONNECTION_FAILED", tr("Could not verify the MCP connection ({0})", "MCP 接続を検証できませんでした ({0})", type(exc).__name__))

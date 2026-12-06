"""Exercise an unpacked Claude release over actual stdio in a disposable Windows profile."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from contextlib import contextmanager
from pathlib import Path

from claude_distribution import ROOT, TEMPLATES, VERSION, connect, core_files, digest, files, isolated_environment, write_json


DIRECTORY_CONFIG = {"type": "stdio", "command": "node",
                    "args": ["${CLAUDE_PLUGIN_ROOT}/server/start.cjs"]}
DIRECTORY_RUNTIME = ".actilo-runtime"


def check_inventory(root, *, provisioned=False):
    expected = {name: sha for sha, name in (line.split("  ", 1) for line in
                (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines())}
    actual = {}
    for p in files(root):
        relative = p.relative_to(root)
        if relative.name == "SHA256SUMS" and len(relative.parts) == 1:
            continue
        if provisioned and relative.parts[0] == DIRECTORY_RUNTIME:
            continue
        actual[relative.as_posix()] = digest(p)
    if actual != expected:
        raise ValueError(f"Integrity check failed: {[k for k in actual.keys() | expected.keys() if actual.get(k) != expected.get(k)][:10]}")
    return len(actual)


def launch_config(root, edition):
    desktop = edition == "desktop"
    manifest = json.loads((root / ("manifest.json" if desktop else ".claude-plugin/plugin.json")).read_text(encoding="utf-8"))
    config = manifest["server"]["mcp_config"] if desktop else manifest["mcpServers"]["actilo"]
    if config.get("env") or manifest.get("userConfig") or manifest.get("user_config"):
        raise ValueError("Claude manifest unexpectedly configures the runtime environment")
    if desktop:
        if (config["command"] != "${__dirname}/runtime/Actilo.exe" or
                config["args"] != ["--serve", "--profile", "ui-core"] or not (root / "runtime/Actilo.exe").is_file()):
            raise ValueError("MCPB manifest does not bind its packaged executable")
        variable = "${__dirname}"
    else:
        if config != DIRECTORY_CONFIG or not (root / "server/start.cjs").is_file():
            raise ValueError("Directory manifest does not bind the bundled source launcher")
        variable = "${CLAUDE_PLUGIN_ROOT}"
    args = [part.replace(variable, str(root)) for part in [config["command"], *config["args"]]]
    if not desktop:
        node = shutil.which("node.exe")
        if node is None:
            raise RuntimeError("Windows x64 Node.js 22 or newer must be on PATH to test the Directory plugin")
        args[0] = node
    return args, manifest


def directory_environment(home):
    env = isolated_environment(home)
    node = shutil.which("node.exe")
    if node is None:
        raise RuntimeError("Windows x64 Node.js 22 or newer must be on PATH to test the Directory plugin")
    env["PATH"] = os.pathsep.join((str(Path(node).parent), env["PATH"]))
    return env


def provision_directory(root, home):
    # Exercise dependency installation without a preinstalled Python or uv on PATH.
    env = directory_environment(home)
    node = shutil.which("node.exe", path=env["PATH"])
    subprocess.run([node, str(root / "install-runtime.cjs")], cwd=root, env=env, check=True, timeout=420)
    return root / DIRECTORY_RUNTIME / digest(root / "RUNTIME.json")[:32]


def data(response):
    if response.get("isError"):
        raise ValueError(response["content"][0]["text"])
    if response.get("structuredContent"):
        return response["structuredContent"]
    return json.loads(next(item["text"] for item in response["content"] if item["type"] == "text"))


def wait_for(callback, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        result = callback()
        if result:
            return result
        time.sleep(0.1)
    raise TimeoutError(f"Timed out waiting for {callback.__name__}")


@contextmanager
def fixture(home):
    from tests.fixtures.process import fixture_owner, stop_fixture
    events = home / "fixture.jsonl"
    name = f"Actilo package test {os.getpid()}"
    process = subprocess.Popen([sys.executable, str(ROOT / "tests/fixtures/win32_fixture.py"), str(events), name],
                               creationflags=subprocess.CREATE_NO_WINDOW)
    owner = None
    try:
        def ready():
            if events.exists():
                return next((json.loads(line) for line in events.read_text(encoding="utf-8").splitlines()
                             if '"ready"' in line and line.endswith("}")), None)
        first = wait_for(ready)
        owner = fixture_owner(process, first["pid"])
        yield first["hwnd"]
    finally:
        stop_fixture(process, owner)


def marked_window(server_pid):
    import psutil
    import win32gui
    import win32process
    from actilo.infrastructure.operator_ui import is_operator_window
    pids = {p.pid for p in psutil.Process(server_pid).children(recursive=True)}
    windows = []
    def visit(hwnd, _):
        if win32process.GetWindowThreadProcessId(hwnd)[1] in pids and win32gui.IsWindowVisible(hwnd) and is_operator_window(hwnd):
            windows.append(hwnd)
        return True
    win32gui.EnumWindows(visit, None)
    return next(iter(windows), None)


def exercise(client, home, edition, *, human=False):
    import win32con
    import win32gui
    from actilo.infrastructure.approvals import ApprovalStore
    from actilo.infrastructure.operator_ui import is_operator_window

    def call(name, args):
        return data(client.call(name, args))
    state = call("Session", {"operation": "status"})
    assert state["status"] == "READY" and not state["full_access"], state["status"]
    assert state["execution_privilege"]["allowed"] and state["human_takeover"]
    native = state["native_components"]
    assert native["wgc"]["available"] and not native["tesseract"]["available"] and not native["windows_ocr"]["available"]
    with fixture(home) as hwnd:
        observed = call("Observe", {"window": str(hwnd)})
        target = next(n["element_id"] for n in observed["elements"] if (n["name"], n["role"]) == ("Name", "Edit"))
        phrase = "Actilo 中文 日本語"
        expected = {"kind": "element_state", "target": target, "state": {"value": phrase}}
        args = {"target": target, "action": "set_value", "value": phrase, "expected": expected}
        photo = client.call("Visual", {"window": str(hwnd), "fallback_reason": "canvas", "backend": "printwindow",
                                      "max_width": 180, "ocr": True})
        assert not photo.get("isError") and any(item["type"] == "image" for item in photo["content"]), str(photo)[:240]
        wgc = client.call("Visual", {"window": str(hwnd), "fallback_reason": "canvas", "backend": "wgc", "max_width": 180})
        assert not wgc.get("isError") and any(item["type"] == "image" for item in wgc["content"]), str(wgc)[:240]
        store = ApprovalStore(home / "Local/ActiloClaude" / edition / "config/approvals")
        def request():
            return call("RequestApproval", {"tool": "Execute", "arguments": args, "description": "Write the test phrase in the disposable Actilo test window."})
        first = request()
        assert first["status"] == "NEEDS_APPROVAL" and first["operator_ui_opened"], first
        window = wait_for(lambda: marked_window(client.process.pid))
        assert is_operator_window(window)
        assert client.call("Execute", args).get("isError"), "Input permitted during local review"
        win32gui.PostMessage(window, win32con.WM_CLOSE, 0, 0)
        wait_for(lambda: not win32gui.IsWindow(window))
        assert (store.directory / (first["request_id"] + ".rejected")).is_file()
        assert client.call("Execute", args).get("isError"), "Denied action ran"
        second = request()
        window = wait_for(lambda: marked_window(client.process.pid))
        assert call("Session", {"operation": "cancel"})["status"] == "CANCELLED"
        wait_for(lambda: not win32gui.IsWindow(window))
        assert call("Session", {"operation": "resume"})["status"] == "READY"
        assert not (store.directory / (second["request_id"] + ".json")).exists()
        accepted = request()
        window = wait_for(lambda: marked_window(client.process.pid))
        if human:
            print("In the Actilo review window, check the disposable test action and select Approve once.", flush=True)
            wait_for(lambda: not win32gui.IsWindow(window), 240)
        else:
            # Exercise the signed one-use protocol only in this generated profile.
            # Leave the affirmative UI button for the explicit human acceptance run.
            if not store.directory.is_relative_to(home.resolve()) or not home.name.startswith("profile "):
                raise ValueError("Fixture grant outside the disposable profile")
            store.approve(accepted["request_id"])
            wait_for(lambda: not win32gui.IsWindow(window))
        assert call("Execute", args)["status"] == "VERIFIED"
        assert call("Verify", {"expected": expected})["status"] == "VERIFIED"
        assert client.call("Execute", args).get("isError"), "One-use decision replayed"
        assert phrase in (home / "fixture.jsonl").read_text(encoding="utf-8")
    return {"native_probe": native, "printwindow_image": True, "wgc_image": True, "approval_hwnd_marked": True,
            "review_blocked_input": True, "close_denied": True, "cancel_retired_request": True,
            "approval_once": "human button" if human else "disposable signed-store fixture",
            "semantic_write_and_independent_readback": True, "replay_refused": True,
            "production_trust_inherited": False}


def check(root, edition, home, human):
    import psutil
    from actilo.desktop.coordination import desktop_lease
    from actilo.infrastructure.profiles import PROFILES
    from actilo.infrastructure.trust import TrustStore
    count = check_inventory(root, provisioned=edition == "directory")
    command, manifest = launch_config(root, edition)
    if edition == "directory":
        expected = {p.relative_to(ROOT / "src"): digest(p) for p in core_files()}
        actual = {p.relative_to(root / "server"): digest(p) for p in (root / "server/actilo").rglob("*.py")}
        entries = {"server/entry.py": "entry.py", "server/runtime.cjs": "runtime.cjs",
                   "server/start.cjs": "start.cjs", "install-runtime.cjs": "install-runtime.cjs"}
        if actual != expected or any(digest(root / file) != digest(TEMPLATES / template) for file, template in entries.items()):
            raise ValueError("Directory source differs from the shared core or fixed entry")
    home.mkdir(exist_ok=True)
    # A synthetic full-access grant in the standalone store must not authorize the plugin.
    legacy_store = home / ".actilo/approvals"
    TrustStore(legacy_store).grant_automatic(operator="distribution-test", full_access=True)
    before = {p.name: digest(p) for p in files(legacy_store)}
    credential_probes = {name: f"synthetic-{name}-claude-package-test"
                         for name in ("ANTHROPIC_API_KEY", "GITHUB_TOKEN", "AWS_SESSION_TOKEN")}
    with connect(command, home, environment=credential_probes if edition == "directory" else None) as client:
        info = client.initialize["serverInfo"]
        tools = client.tools()
        assert info["version"] == VERSION
        assert [t["name"] for t in tools] == sorted(PROFILES["ui-core"])
        declared = manifest["tools"] if edition == "desktop" else manifest["metadata"]["tools"]
        assert declared == [{"name": t["name"], "description": t["description"]} for t in tools]
        result = exercise(client, home, edition, human=human)
        state = data(client.call("Session", {"operation": "status"}))
        worker = psutil.Process(state["capture_worker"]["pid"])
        if edition == "directory":
            launcher = psutil.Process(client.process.pid)
            launcher_environment = launcher.environ()
            assert {name: launcher_environment.get(name) for name in credential_probes} == credential_probes
            server = worker.parent()
            assert server is not None and server.cmdline()[-4:] == [
                str(root / "server/entry.py"), "serve", "--profile", "ui-core"]
            assert launcher.pid in {ancestor.pid for ancestor in server.parents()}
            for process in (server, worker):
                assert credential_probes.keys().isdisjoint(key.upper() for key in process.environ())
            result["synthetic_credential_keys_absent_from_server_and_capture_helper"] = sorted(credential_probes)
        with desktop_lease():
            assert data(client.call("Session", {"operation": "status"}))["desktop_coordination"]["busy"]
        standalone = [sys.executable, "-I", "-m", "actilo", "serve", "--profile", "ui-core"]
        with connect(standalone, home, environment={"ANONYMIZED_TELEMETRY": "false", "FASTMCP_ENV_FILE": os.devnull}) as other:
            assert data(other.call("Session", {"operation": "status"}))["full_access"]
            assert not data(client.call("Session", {"operation": "status"}))["full_access"]
    worker.wait(8)
    assert before == {p.name: digest(p) for p in files(legacy_store)}
    assert not list(home.rglob(".actilo-user-id"))
    assert count == check_inventory(root, provisioned=edition == "directory")
    return {"version": VERSION, "edition": edition, "files_checked": count, "server": info,
            "tools": [t["name"] for t in tools], "standalone_grant_unchanged": True,
            "standalone_and_plugin_concurrent": True, "shared_desktop_lease_observed": True,
            "capture_worker_exited": True, **result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path, help="MCPB file or generated Directory plugin")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--human-review", action="store_true")
    parser.add_argument("--claude-code", type=Path, help="Also run this Claude Code executable's strict validation and plugin MCP health check")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="Actilo 中文 日本語 ") as work:
        work = Path(work)
        root = work / "package with spaces"
        if args.package.is_file():
            with zipfile.ZipFile(args.package) as archive:
                archive.extractall(root)
            edition = "desktop"
        else:
            shutil.copytree(args.package, root)
            edition = "directory"
        home = work / "profile 中文 日本語"
        if edition == "directory":
            check_inventory(root)
            unprovisioned = subprocess.run(launch_config(root, edition)[0], cwd=root, env=isolated_environment(home),
                                           input="", capture_output=True, text=True, timeout=30)
            if unprovisioned.returncode == 0 or unprovisioned.stdout or "Run node install-runtime.cjs" not in unprovisioned.stderr:
                raise RuntimeError(f"Missing dependencies did not fail cleanly: {unprovisioned.stderr}")
            provision_directory(root, home)
        result = check(root, edition, home, args.human_review)
        if edition == "directory":
            result["explicit_install_with_node_and_system_path_only"] = True
            result["unprovisioned_start_exits_without_mcp_output"] = True
        if args.claude_code:
            if edition != "directory":
                parser.error("--claude-code checks a Directory plugin")
            cli = str(args.claude_code.resolve(strict=True))
            env = directory_environment(home)
            env.update(CLAUDE_CONFIG_DIR=str(home / "claude-code"), CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
                       DISABLE_AUTOUPDATER="1", NO_COLOR="1")
            def invoke(*args):
                return subprocess.run([cli, *args], cwd=home, env=env, stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                                      check=True, timeout=100).stdout.strip()
            version = invoke("--version")
            validation = invoke("plugin", "validate", "--strict", str(root))
            health = invoke("--plugin-dir", str(root), "mcp", "list")
            if not any("plugin:actilo:actilo:" in line and "Connected" in line for line in health.splitlines()):
                raise RuntimeError(f"Claude Code did not connect to the packaged server: {health}")
            result["claude_code"] = {"version": version, "strict_validation": validation,
                                    "client_health": health, "model_prompt_sent": False}
        authority = home / "Local/ActiloClaude" / edition / "config/approvals"
        records = {p.name: digest(p) for p in files(authority)}
        relocated = work / "replacement 日本語"
        root.rename(relocated)
        with connect(launch_config(relocated, edition)[0], home) as client:
            status = data(client.call("Session", {"operation": "status"}))
            assert not status["full_access"] and Path(status["workspace_roots"][0]).parent == authority.parent
        if not relocated.resolve().is_relative_to(work.resolve()):
            raise ValueError("Relocated package escaped the test workspace")
        shutil.rmtree(relocated)
        assert all((authority / k).is_file() and digest(authority / k) == v for k, v in records.items())
        result["package_relocation_and_removal_preserved_authority"] = True
    write_json(args.output, result)
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    main()

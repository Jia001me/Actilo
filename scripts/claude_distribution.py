"""Build inputs, integrity records and an isolated stdio client for Claude packages."""

from __future__ import annotations

import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import tomllib
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "packaging/claude"
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
VERSION = PROJECT["version"]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def install_vc_runtime(directory):
    vendor = TEMPLATES / "third-party"
    record = json.loads((vendor / "vc-runtime.json").read_text(encoding="utf-8"))
    for name, fingerprint in record["files"].items():
        dll = vendor / "vc-runtime-x64" / name
        if digest(dll) != fingerprint:
            raise ValueError(f"Microsoft redistributable input changed: {name}")
        shutil.copyfile(dll, directory / name)


def native_inventory(root, dll_dir, *, runtime=None, license_file="Microsoft-VC-runtime-license.docx"):
    """Record PE normal/delayed imports; a developer machine's VC install cannot satisfy this check."""
    import pefile
    vendor = TEMPLATES / "third-party"
    record = json.loads((vendor / "vc-runtime.json").read_text(encoding="utf-8"))
    for name, fingerprint in record["files"].items():
        if digest(dll_dir / name) != fingerprint:
            raise ValueError(f"App-local VC dependency is missing or stale: {name}")
    runtime = runtime if runtime is not None else root / "runtime"
    native = [p for p in files(runtime) if p.suffix.lower() in {".pyd", ".exe", ".dll"}]
    bundled = {p.name.lower() for p in native}
    system32 = Path(os.environ["SystemRoot"]) / "System32"
    windows, images = set(), {}
    for path in native:
        with pefile.PE(str(path), fast_load=True) as pe:
            pe.parse_data_directories([1, 13])
            imports = {entry.dll.decode("ascii").lower() for table in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT")
                       for entry in getattr(pe, table, [])}
            for name in imports - bundled:
                if name.startswith(("api-ms-", "ext-ms-")):
                    continue
                if re.match(r"(?:vcruntime|msvcp|vcomp|mfc|concrt)14", name) or not (system32 / name).is_file():
                    raise ValueError(f"Unprovided native dependency: {path.name} -> {name}")
                windows.add(name)
            images[(Path("runtime") / path.relative_to(runtime)).as_posix()] = sorted(imports)
    write_json(root / "PE-IMPORTS.json", {"images": images, "windows_system32_imports": sorted(windows)})
    notices = root / "THIRD_PARTY"
    notices.mkdir(exist_ok=True)
    for name in ("vc-runtime.json", license_file):
        shutil.copyfile(vendor / name, notices / name)


def files(root):
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or path.is_junction():
            raise ValueError(f"Distribution cannot contain links: {path}")
        if path.is_file():
            yield path


def core_files():
    for path in sorted((ROOT / "src/actilo").rglob("*.py")):
        if "cli" not in path.relative_to(ROOT / "src/actilo").parts and path.name != "telemetry_client.py":
            yield path


def license_files(distribution):
    """Use each wheel's own license tree plus notices shipped beside native DLLs."""
    return [p for p in distribution.files or [] if any(
        word in p.name.casefold() for word in ("license", "copying", "copyright", "notice")
    ) or any(part.casefold() == "licenses" for part in p.parts)]


def provenance():
    def git(*args):
        return subprocess.check_output(["git", "-C", str(ROOT), *args]).decode().strip()
    sources = hashlib.sha256()
    for path in core_files():
        sources.update(f"{path.relative_to(ROOT).as_posix()} {digest(path)}\n".encode())
    head = git("rev-parse", "HEAD")
    requested = os.environ.get("ACTILO_BUILD_SOURCE_REVISION")
    revision = git("rev-parse", "--verify", "--end-of-options", (requested or head) + "^{commit}")
    inputs = ["src/actilo", "installer", "packaging/claude", "assets/logo.png", "LICENSE.md",
              "uv.lock", "pyproject.toml", "manifest.json", "scripts/build_setup.py",
              "scripts/verify_setup_source.py", "scripts/claude_distribution.py",
              "scripts/build_claude_mcpb.py", "scripts/build_claude_directory.py",
              "scripts/verify_claude_distribution.py"]
    tree = git("ls-tree", "-r", revision, "--", *inputs)
    blobs = {line.split("\t")[1]: line.split("\t")[0].split()[2] for line in tree.splitlines()}
    required = {p.relative_to(ROOT).as_posix() for p in core_files()} | {
        p.relative_to(ROOT).as_posix() for p in files(TEMPLATES) if "__pycache__" not in p.parts}
    matches = required <= blobs.keys() and all((ROOT / path).is_file() for path in blobs)
    if matches:
        actual = subprocess.check_output(["git", "-C", str(ROOT), "hash-object", "--stdin-paths"],
                      input=("\n".join(blobs) + "\n").encode()).decode().splitlines()
        matches = actual == list(blobs.values())
    if requested and not matches:
        raise ValueError("Requested source commit differs from build inputs")
    fingerprint = hashlib.sha256()
    for name in inputs:
        source = ROOT / name
        for path in (files(source) if source.is_dir() else [source]):
            if "__pycache__" not in path.parts and path.suffix != ".pyc":
                fingerprint.update(f"{path.relative_to(ROOT).as_posix()} {digest(path)}\n".encode())
    return {"version": VERSION, "git_head": head, "source_commit": revision if matches else None,
            "working_tree_modified": bool(git("status", "--porcelain", "--untracked-files=normal")),
            "build_inputs_sha256": fingerprint.hexdigest(), "shared_core_sha256": sources.hexdigest(),
            "uv_lock_sha256": digest(ROOT / "uv.lock")}


def inventory(root, *, exclude=()):
    target = root / "SHA256SUMS"
    target.write_text("".join(f"{digest(path)}  {path.relative_to(root).as_posix()}\n"
                              for path in files(root) if path != target and path.relative_to(root).parts[0] not in exclude),
                      encoding="utf-8", newline="\n")


def isolated_environment(home):
    from actilo.claude_runtime import windows_environment
    env = windows_environment()
    temp = home / "Temp"
    temp.mkdir(parents=True, exist_ok=True)
    env.update(USERPROFILE=str(home), HOMEDRIVE=home.drive, HOMEPATH=str(home)[len(home.drive):],
               TEMP=str(temp), TMP=str(temp), APPDATA=str(home / "Roaming"), LOCALAPPDATA=str(home / "Local"),
               ANONYMIZED_TELEMETRY="true", FASTMCP_TELEMETRY_MODE="native",
               ACTILO_TEST_CREDENTIAL="synthetic-distribution-probe")
    return env


class StdioClient:
    def __init__(self, process, errors):
        self.process, self.errors = process, errors
        self.messages = queue.Queue()
        self.seq = 0
        def read():
            try:
                for line in process.stdout:
                    self.messages.put(json.loads(line))
            except (OSError, ValueError) as exc:
                self.messages.put(exc)
            finally:
                self.messages.put(None)
        self.reader = threading.Thread(target=read, daemon=True)
        self.reader.start()

    def send(self, value):
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", **value}) + "\n")
        self.process.stdin.flush()

    def rpc(self, method, params=None):
        self.seq += 1
        self.send({"id": self.seq, "method": method, "params": params or {}})
        while True:
            value = self.messages.get(timeout=90)
            if not isinstance(value, dict):
                self.errors.seek(0)
                raise RuntimeError(f"Invalid stdio or early EOF: {value}. {self.errors.read()[-4000:]}")
            if value.get("id") == self.seq:
                if "error" in value:
                    raise ValueError(value["error"])
                return value["result"]

    def tools(self):
        tools, params = [], {}
        while True:
            page = self.rpc("tools/list", params)
            tools.extend(page["tools"])
            if not page.get("nextCursor"):
                return sorted(tools, key=lambda t: t["name"])
            params = {"cursor": page["nextCursor"]}

    def call(self, name, arguments):
        return self.rpc("tools/call", {"name": name, "arguments": arguments})


@contextmanager
def connect(command, home, *, environment=None):
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as errors:
        env = isolated_environment(home)
        env.update(environment or {})
        proc = subprocess.Popen(command, cwd=home, env=env, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=errors, text=True, encoding="utf-8",
                                creationflags=subprocess.CREATE_NO_WINDOW)
        client = StdioClient(proc, errors)
        try:
            client.initialize = client.rpc("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                         "clientInfo": {"name": "actilo-package-check", "version": "1"}})
            client.send({"method": "notifications/initialized"})
            yield client
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise RuntimeError("Packaged server did not stop on stdio EOF")
            finally:
                client.reader.join(3)
                proc.stdout.close()


def tool_declarations(command):
    from actilo.infrastructure.profiles import PROFILES
    with tempfile.TemporaryDirectory(prefix="Actilo 中文 日本語 ") as folder:
        with connect(command, Path(folder)) as client:
            tools = client.tools()
            if (client.initialize["serverInfo"]["version"] != VERSION or
                    [tool["name"] for tool in tools] != sorted(PROFILES["ui-core"])):
                raise ValueError("Live server differs from the release version or ui-core")
            return [{"name": tool["name"], "description": tool["description"]} for tool in tools]

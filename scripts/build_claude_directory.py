"""Assemble a Windows source plugin from the project lock and PSF embeddable CPython."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
import zipfile
from importlib.metadata import distributions
from pathlib import Path
from urllib.parse import unquote, urlsplit

from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.tags import compatible_tags, cpython_tags
from packaging.utils import canonicalize_name, parse_wheel_filename

from claude_distribution import (
    ROOT, TEMPLATES, VERSION, core_files, digest, install_vc_runtime, inventory, license_files,
    native_inventory, provenance, tool_declarations, write_json,
)
from verify_claude_distribution import check, check_inventory, launch_config

PYTHON = "3.14.7"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip"
PYTHON_SHA = "d297e5ff019966817ad8502465176139f2d3d840fa4ed84b13bed399a6ab1f15"
PLUGIN = ROOT / "plugins/claude-directory"


def locked_requirements():
    # uv evaluates the complete transitive graph. Select one exact Windows artifact per
    # distribution from that same lock. Only wheels are installed in this release.
    exported = subprocess.check_output(["uv", "export", "--project", str(ROOT), "--locked", "--no-dev",
        "--extra", "capture", "--prune", "posthog", "--no-emit-project", "--no-hashes", "--no-header",
        "--no-annotate"], text=True)
    packages = {(p["name"], p["version"]): p for p in tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]}
    tags = [*cpython_tags((3, 14), ["cp314"], ["win_amd64"]), *compatible_tags((3, 14), "cp314", ["win_amd64"])]
    ranks = {tag: i for i, tag in enumerate(tags)}
    environment = dict(default_environment(), python_version="3.14", python_full_version=PYTHON,
                       implementation_version=PYTHON, platform_machine="AMD64", sys_platform="win32")
    locked = []
    for line in exported.splitlines():
        requirement = Requirement(line)
        if requirement.marker and not requirement.marker.evaluate(environment):
            continue
        version = next(iter(requirement.specifier)).version
        name = canonicalize_name(requirement.name)
        package = packages[name, version]
        candidates = []
        for wheel in package.get("wheels", []):
            filename = unquote(urlsplit(wheel["url"]).path.rsplit("/", 1)[1])
            compatible = parse_wheel_filename(filename)[3] & ranks.keys()
            if compatible:
                candidates.append((min(ranks[tag] for tag in compatible), wheel))
        if not candidates:
            raise ValueError(f"No locked Windows x64 wheel for {name} {version}")
        artifact = min(candidates, key=lambda row: row[0])[1]
        locked.append({"name": name, "version": version, "url": artifact["url"], "hash": artifact["hash"]})
    return locked


def extract_python(target, cache):
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / PYTHON_URL.rsplit("/", 1)[1]
    if not archive.is_file() or digest(archive) != PYTHON_SHA:
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as tmp:
            path = Path(tmp.name)
        try:
            with urllib.request.urlopen(PYTHON_URL, timeout=60) as response, path.open("wb") as out:
                shutil.copyfileobj(response, out)
            if digest(path) != PYTHON_SHA:
                raise ValueError("PSF embeddable CPython SHA-256 mismatch")
            os.replace(path, archive)
        finally:
            path.unlink(missing_ok=True)
    with zipfile.ZipFile(archive) as z:
        z.extractall(target)
    # ._pth disables registry, user site, current directory and PYTHONPATH resolution.
    # List the pywin32 wheel's search paths explicitly. The entry registers its DLLs.
    (target / "python314._pth").write_text(
        "python314.zip\n.\n../server\npackages\npackages/win32\npackages/win32/lib\n",
        encoding="ascii")


def install_packages(root, locked):
    vendor = root / "runtime/packages"
    requirements = root / "requirements.lock"
    requirements.write_text("".join(f"{p['name']} @ {p['url']} --hash={p['hash']}\n" for p in locked),
                            encoding="utf-8")
    # Only the build machine downloads or builds dependencies. uv verifies the chosen artifact hashes.
    subprocess.run(["uv", "pip", "install", "--no-deps", "--only-binary", ":all:", "--require-hashes", "--no-config",
                    "--link-mode", "copy", "--python", str(root / "runtime/python.exe"),
                    "--target", str(vendor), "-r", str(requirements)], check=True)
    installed = {canonicalize_name(d.metadata["Name"]): d for d in distributions(path=[str(vendor)])}
    if {k: d.version for k, d in installed.items()} != {p["name"]: p["version"] for p in locked}:
        raise ValueError("Installed Windows dependency versions differ from the lock")
    # Build-only console stubs embed target-specific absolute paths. No runtime command uses them.
    # Keep upstream modules, native libraries, package data and all bundled legal notices.
    for relative in ("Scripts", "bin", "fastmcp/cli", "pythonwin"):
        path = vendor / relative
        if path.is_dir():
            shutil.rmtree(path)
    # Upstream test suites, examples, interactive IDE and Windows service installer
    # are development programs. Preserve any legal text within a development tree.
    development = {"test", "tests", "demos", "examples"}
    for base, directories, filenames in os.walk(vendor, topdown=False):
        parent = Path(base)
        if not any(part.casefold() in development for part in parent.relative_to(vendor).parts):
            continue
        for name in filenames:
            if not any(word in name.casefold() for word in ("license", "copying", "copyright", "notice")):
                (parent / name).unlink()
        if not any(parent.iterdir()):
            parent.rmdir()
    for relative in ("PyWin32.chm", "win32/pythonservice.exe"):
        (vendor / relative).unlink(missing_ok=True)
    for folder in sorted(vendor.rglob("__pycache__"), reverse=True):
        shutil.rmtree(folder)
    for path in vendor.rglob("*.pyc"):
        path.unlink()
    for name in ("INSTALLER", "direct_url.json", "uv_cache.json", "REQUESTED"):
        for path in vendor.glob("*.dist-info/" + name):
            path.unlink()
    gen = vendor / "comtypes/gen/__init__.py"
    if not gen.exists():
        gen.parent.mkdir(exist_ok=True)
        gen.write_text("# comtypes.gen package, directory for generated files.\n", encoding="utf-8")
    notices = root / "THIRD_PARTY"
    notices.mkdir()
    shutil.copyfile(root / "runtime/LICENSE.txt", notices / "CPython.txt")
    shutil.copyfile(TEMPLATES / "third-party/UIAutomation-LICENSE.txt", notices / "UIAutomation-LICENSE.txt")
    # fastmcp-slim and fastmcp are released from the same source tree. The
    # metapackage carries the upstream license for both wheels of this release.
    index = []
    for p in locked:
        d = installed[p["name"]]
        legal = sorted(vendor / f for f in license_files(d) if ".." not in f.parts and
                       f.suffix not in {".py", ".pyc"} and (vendor / f).is_file())
        if not legal and p["name"] == "fastmcp-slim" and installed["fastmcp"].version == d.version:
            legal = list(vendor.glob(f"fastmcp-{d.version}.dist-info/licenses/LICENSE"))
        if not legal:
            raise ValueError(f"Missing third-party license text for {p['name']} {p['version']}")
        index.append({**p, "notice_files": [path.relative_to(root).as_posix() for path in legal]})
    write_json(notices / "index.json", index)


def prepare(root):
    extract_python(root / "runtime", ROOT / "build/claude-inputs")
    install_vc_runtime(root / "runtime")
    locked = locked_requirements()
    install_packages(root, locked)
    native_inventory(root, root / "runtime")
    for path in core_files():
        target = root / "server" / path.relative_to(ROOT / "src")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    shutil.copyfile(TEMPLATES / "entry.py", root / "server/entry.py")
    # importlib.metadata.version('actilo') must work without an editable install.
    metadata = root / f"server/actilo-{VERSION}.dist-info"
    metadata.mkdir()
    (metadata / "METADATA").write_text(f"Metadata-Version: 2.1\nName: actilo\nVersion: {VERSION}\nLicense: MIT\n", encoding="utf-8")
    config = {"type": "stdio", "command": "${CLAUDE_PLUGIN_ROOT}/runtime/python.exe",
              "args": ["-I", "-B", "${CLAUDE_PLUGIN_ROOT}/server/entry.py", "serve", "--profile", "ui-core"]}
    manifest = {"name": "actilo", "displayName": "Actilo for Windows", "version": VERSION,
                "description": "Observe, operate and verify Windows apps with local human approval.",
                "homepage": "https://github.com/Jia001me/Actilo", "repository": "https://github.com/Jia001me/Actilo",
                "author": {"name": "Jia001me"}, "license": "MIT", "icon": "./.claude-plugin/icon.png",
                "mcpServers": {"actilo": config}}
    target = root / ".claude-plugin/plugin.json"
    write_json(target, manifest)
    tools = tool_declarations(launch_config(root, "directory")[0])
    manifest["metadata"] = {"platform": "Windows x64", "profile": "ui-core", "tools": tools}
    write_json(target, manifest)
    shutil.copyfile(ROOT / "assets/logo.png", target.with_name("icon.png"))
    write_json(root / "SOURCE.json", {**provenance(), "python_version": PYTHON, "python_archive": PYTHON_URL,
               "python_sha256": PYTHON_SHA, "python_source": f"https://github.com/python/cpython/tree/v{PYTHON}"})
    for name in ("README.md", "PRIVACY.md", "SECURITY.md"):
        shutil.copyfile(TEMPLATES / name, root / name)
    shutil.copyfile(ROOT / "LICENSE.md", root / "LICENSE")
    skill = root / "skills/actilo/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text((TEMPLATES / "SKILL.md").read_text(encoding="utf-8").replace("{{tools}}", ", ".join(t["name"] for t in tools)), encoding="utf-8")
    inventory(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prototype-only", action="store_true")
    parser.add_argument("--from-prototype", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Build and test this distribution on Windows x64")
    out = (args.out or (ROOT / "build/claude-prototype" if args.prototype_only else PLUGIN)).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix="actilo-stage-") as stage:
        root = Path(stage) / "plugin"
        if args.from_prototype:
            check_inventory(args.from_prototype)
            source = json.loads((args.from_prototype / "SOURCE.json").read_bytes())
            if source.get("build_inputs_sha256") != provenance()["build_inputs_sha256"]:
                raise ValueError("Prototype sources, dependency inputs or packaging scripts differ from this checkout")
            shutil.copytree(args.from_prototype, root)
        else:
            prepare(root)
        if not args.prototype_only:
            with tempfile.TemporaryDirectory(prefix="Actilo 測試 日本語 ") as work:
                proof = check(root, "directory", Path(work) / "profile prototype", human=False)
            write_json(ROOT / "dist/claude/directory-prototype-test.json", proof)
        # Only replace an intact, previously generated product. Never merge with or remove
        # a user's edited directory. Keep the prior complete tree until the rename succeeds.
        previous = Path(stage) / "previous"
        if out.exists():
            if not (out / "SOURCE.json").is_file() or not (out / ".claude-plugin/plugin.json").is_file():
                raise ValueError(f"Output already exists and is not an Actilo release: {out}")
            check_inventory(out)
            out.rename(previous)
        try:
            root.rename(out)
        except BaseException:
            if previous.exists():
                previous.rename(out)
            raise
    print(out)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    main()

"""Build the Windows Claude Directory source plugin and verify its explicit runtime provisioner."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import tomllib
from importlib.metadata import distributions
from pathlib import Path
from urllib.parse import unquote, urlsplit

from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.tags import compatible_tags, cpython_tags
from packaging.utils import canonicalize_name, parse_wheel_filename

from claude_distribution import (
    ROOT, TEMPLATES, VERSION, core_files, digest, inventory, license_files,
    native_inventory, provenance, tool_declarations, write_json,
)
from verify_claude_distribution import DIRECTORY_CONFIG, DIRECTORY_RUNTIME, check, check_inventory, launch_config, provision_directory

PYTHON = "3.14.7"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip"
PYTHON_SHA = "d297e5ff019966817ad8502465176139f2d3d840fa4ed84b13bed399a6ab1f15"
UV = "0.12.10"
UV_WHEEL = ("https://files.pythonhosted.org/packages/a6/88/"
            "e980985d93283c546374b6b9dfa486a28091c4c056226711e31bb0f722d1/"
            f"uv-{UV}-py3-none-win_amd64.whl")
UV_SHA = "2ad71395c31b5db20c56327f62ee0299f75833308d4413284aba87324d092afa"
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
                       implementation_name="cpython", implementation_version=PYTHON, os_name="nt",
                       platform_machine="AMD64", platform_system="Windows", sys_platform="win32")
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


def write_notice_index(root, runtime, locked):
    vendor = runtime / "packages"
    installed = {canonicalize_name(d.metadata["Name"]): d for d in distributions(path=[str(vendor)])}
    if {name: d.version for name, d in installed.items()} != {p["name"]: p["version"] for p in locked}:
        raise ValueError("Installed Windows dependency versions differ from the project lock")
    notices = root / "THIRD_PARTY"
    shutil.copyfile(runtime / "LICENSE.txt", notices / "CPython.txt")
    shutil.copyfile(TEMPLATES / "third-party/UIAutomation-LICENSE.txt", notices / "UIAutomation-LICENSE.txt")
    index = []
    for package in locked:
        d = installed[package["name"]]
        legal = sorted(f for f in license_files(d) if ".." not in f.parts and f.suffix not in {".py", ".pyc"}
                       and (vendor / f).is_file())
        # The two FastMCP distributions use the same source and upstream license.
        if not legal and package["name"] == "fastmcp-slim" and installed["fastmcp"].version == d.version:
            legal = [p.relative_to(vendor) for p in vendor.glob(f"fastmcp-{d.version}.dist-info/licenses/LICENSE")]
        if not legal:
            raise ValueError(f"Missing third-party license for {package['name']} {package['version']}")
        paths = []
        for relative in legal:
            target = notices / "wheels" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(vendor / relative, target)
            paths.append(target.relative_to(root).as_posix())
        index.append({**package, "notice_files": paths})
    write_json(notices / "index.json", index)


def prepare(root, *, exercise_runtime):
    locked = locked_requirements()
    root.mkdir()
    requirements = root / "requirements.lock"
    requirements.write_text("".join(f"{p['name']} @ {p['url']} --hash={p['hash']}\n" for p in locked),
                            encoding="utf-8", newline="\n")
    record = json.loads((TEMPLATES / "third-party/vc-runtime.json").read_bytes())
    redistributable = json.loads((TEMPLATES / "directory-vc-runtime.json").read_bytes())
    if redistributable["entries"].keys() != record["files"].keys():
        raise ValueError("Microsoft package does not provide the required Windows binaries")
    redistributable["files"] = record["files"]
    redistributable["license"] = record["license"]
    write_json(root / "RUNTIME.json", {
        "python": {"version": PYTHON, "abi": "314", "url": PYTHON_URL, "sha256": PYTHON_SHA,
                   "source": f"https://github.com/python/cpython/tree/v{PYTHON}", "license": "PSF-2.0"},
        "uv": {"version": UV, "url": UV_WHEEL, "sha256": UV_SHA,
               "source": f"https://github.com/astral-sh/uv/tree/{UV}", "license": "MIT OR Apache-2.0"},
        "requirements_sha256": digest(requirements), "redistributable": redistributable,
    })
    for path in core_files():
        target = root / "server" / path.relative_to(ROOT / "src")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    for name in ("entry.py", "runtime.cjs", "start.cjs"):
        shutil.copyfile(TEMPLATES / name, root / "server" / name)
    shutil.copyfile(TEMPLATES / "install-runtime.cjs", root / "install-runtime.cjs")
    # The core's version lookup must work without a local Actilo installation.
    metadata = root / f"server/actilo-{VERSION}.dist-info"
    metadata.mkdir()
    (metadata / "METADATA").write_text(f"Metadata-Version: 2.1\nName: actilo\nVersion: {VERSION}\nLicense: MIT\n",
                                      encoding="utf-8", newline="\n")
    manifest = {"name": "actilo", "displayName": "Actilo for Windows", "version": VERSION,
                "description": "Observe, operate and verify Windows apps with local human approval.",
                "homepage": "https://github.com/Jia001me/Actilo", "repository": "https://github.com/Jia001me/Actilo",
                "author": {"name": "Jia001me"}, "license": "MIT", "icon": "./.claude-plugin/icon.png",
                "mcpServers": {"actilo": DIRECTORY_CONFIG}}
    target = root / ".claude-plugin/plugin.json"
    write_json(target, manifest)
    shutil.copyfile(ROOT / "assets/logo.png", target.with_name("icon.png"))
    for name in ("README.md", "PRIVACY.md", "SECURITY.md"):
        shutil.copyfile(TEMPLATES / name, root / name)
    shutil.copyfile(ROOT / "LICENSE.md", root / "LICENSE")
    write_json(root / "SOURCE.json", {**provenance(), "runtime_lock_sha256": digest(root / "RUNTIME.json")})
    with tempfile.TemporaryDirectory(prefix="Actilo 測試 日本語 ") as workspace:
        home = Path(workspace) / "profile prototype"
        runtime = provision_directory(root, home)
        native_inventory(root, runtime, runtime=runtime, license_file="Microsoft-VC-runtime-license.txt")
        write_notice_index(root, runtime, locked)
        tools = tool_declarations(launch_config(root, "directory")[0])
        manifest["metadata"] = {"platform": "Windows x64", "profile": "ui-core", "tools": tools}
        write_json(target, manifest)
        skill = root / "skills/actilo/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text((TEMPLATES / "SKILL.md").read_text(encoding="utf-8").replace("{{tools}}", ", ".join(t["name"] for t in tools)),
                         encoding="utf-8", newline="\n")
        inventory(root, exclude=(DIRECTORY_RUNTIME,))
        result = check(root, "directory", home, human=False) if exercise_runtime else None
    remove_build_runtime(root)
    check_inventory(root)
    return result


def remove_build_runtime(stage):
    runtime = stage / DIRECTORY_RUNTIME
    if not runtime.resolve().is_relative_to(stage.resolve()):
        raise ValueError("Build runtime escaped its staging directory")
    shutil.rmtree(runtime)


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
            proof = prepare(root, exercise_runtime=not args.prototype_only)
        if args.from_prototype and not args.prototype_only:
            with tempfile.TemporaryDirectory(prefix="Actilo 測試 日本語 ") as work:
                home = Path(work) / "profile prototype"
                provision_directory(root, home)
                proof = check(root, "directory", home, human=False)
            remove_build_runtime(root)
        if not args.prototype_only:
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

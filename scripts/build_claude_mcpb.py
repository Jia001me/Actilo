"""Build, inspect and pack a full Windows x64 Claude Desktop extension."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from importlib.metadata import distribution, packages_distributions
from pathlib import Path

from claude_distribution import ROOT, VERSION, digest, files, inventory, license_files, native_inventory, provenance, tool_declarations, write_json

sys.path.insert(0, str(ROOT))


def frozen_notices(root, runtime, bundle):
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(str(runtime / "Actilo.exe")).open_embedded_archive("PYZ.pyz")
    modules = {name.split(".")[0] for name in archive.toc}
    support = runtime / bundle["contents"]
    modules.update(path.name.split(".")[0] for path in support.iterdir())
    owners = packages_distributions()
    names = {dist for module in modules for dist in owners.get(module, [])}
    names.update({"PyInstaller", "fastmcp"})
    index = {}
    for name in sorted(names - {"actilo"}):
        d = distribution(name)
        source = distribution("fastmcp") if name.lower() == "fastmcp-slim" else d
        notices = []
        for f in license_files(source):
            original = Path(source.locate_file(f))
            if ".." in f.parts or not original.is_file() or original.suffix in {".py", ".pyc"}:
                continue
            target = root / "THIRD_PARTY" / name / f
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(original, target)
            notices.append(target.relative_to(root).as_posix())
        if not notices:
            raise ValueError(f"No bundled license evidence for {name} {d.version}")
        index[name] = {"version": d.version, "notices": notices}
    write_json(root / "THIRD_PARTY/index.json", index)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path, help="Reverify and use an existing Claude freeze")
    parser.add_argument("--out", type=Path, default=ROOT / "dist/claude")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    runtime = (args.payload or ROOT / "build/claude-frozen/Actilo").resolve()
    if not args.payload:
        subprocess.run([sys.executable, str(ROOT / "scripts/build_setup.py"), "--claude-extension",
                        "--with-capture", "--out", str(runtime.parent), "--work", str(ROOT / "build/claude-freeze")], check=True)
    from installer.bundle import load
    from scripts.verify_setup_source import verify_claude
    verified = verify_claude(runtime / "Actilo.exe")
    bundle = load(runtime)
    if bundle["version"] != VERSION:
        raise ValueError("Stale extension runtime")
    # Execute the official CLI via node with an argument vector, including paths with spaces.
    tools = ROOT / "build/claude-tools"
    cli_pkg = tools / "node_modules/@anthropic-ai/mcpb"
    if not cli_pkg.is_dir():
        subprocess.run(["npm.cmd", "install", "--prefix", str(tools), "--no-audit", "--no-fund",
                        "@anthropic-ai/mcpb@2.1.2"], check=True)
    pkg = json.loads((cli_pkg / "package.json").read_text(encoding="utf-8"))
    if pkg["version"] != "2.1.2":
        raise ValueError("MCPB packer must be version 2.1.2")
    cli = ["node", str(cli_pkg / pkg["bin"])]
    with tempfile.TemporaryDirectory(dir=out, prefix="MCPB 中文 日本語 ") as work:
        root = Path(work) / "stage"
        target = Path(work) / f"Actilo-{VERSION}-windows-x64.mcpb"
        for name in [*bundle["files"], "Actilo.bundle.json"]:
            file = root / "runtime" / name
            file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(runtime / name, file)
        entry = "runtime/Actilo.exe"
        args = ["--serve", "--profile", "ui-core"]
        declared = tool_declarations([str(root / entry), *args])
        write_json(root / "manifest.json", {"manifest_version": "0.4", "name": "actilo-desktop",
                   "display_name": "Actilo for Windows", "version": VERSION,
                   "description": "Observe Windows applications, request local approval, act and verify the result.",
                   "author": {"name": "Jia001me"}, "license": "MIT", "icon": "icon.png",
                   "server": {"type": "binary", "entry_point": entry,
                              "mcp_config": {"command": "${__dirname}/" + entry, "args": args}},
                   "compatibility": {"platforms": ["win32"]}, "tools": declared})
        shutil.copyfile(ROOT / "assets/logo.png", root / "icon.png")
        shutil.copyfile(ROOT / "LICENSE.md", root / "LICENSE")
        shutil.copyfile(ROOT / "installer/resources/third-party-licenses.txt", root / "THIRD-PARTY-LICENSES.txt")
        frozen_notices(root, runtime, bundle)
        native_inventory(root, root / "runtime" / bundle["contents"])
        shutil.copyfile(ROOT / "packaging/claude/third-party/UIAutomation-LICENSE.txt", root / "THIRD_PARTY/UIAutomation-LICENSE.txt")
        shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", root / "PYTHON-LICENSE.txt")
        shutil.copyfile(ROOT / "packaging/claude/DESKTOP.md", root / "README.md")
        write_json(root / "SOURCE.json", {**provenance(), "freeze": verified, "packer": pkg["version"]})
        inventory(root)
        subprocess.run([*cli, "validate", str(root / "manifest.json")], check=True)
        subprocess.run([*cli, "pack", str(root), str(target)], check=True)
        with zipfile.ZipFile(target) as z:
            expected = {p.relative_to(root).as_posix(): p for p in files(root)}
            names = [item.filename for item in z.infolist() if not item.is_dir()]
            if len(names) != len(expected) or set(names) != expected.keys():
                raise ValueError(f"Packer changed the file list: {set(names) ^ expected.keys()}")
            for name in names:
                with z.open(name) as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != digest(expected[name]):
                        raise ValueError(f"Packed bytes differ: {name}")
        final = out / target.name
        os.replace(target, final)
        final.with_suffix(".mcpb.sha256").write_text(f"{digest(final)}  {final.name}\n", encoding="ascii")
        print(final)


if __name__ == "__main__":
    main()

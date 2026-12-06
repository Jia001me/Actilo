"""Check the Claude Directory size limits against a complete Git repository ZIP."""

import argparse
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

PLUGIN = PurePosixPath("plugins/claude-directory")
MIB = 1024 ** 2
LIMITS = {"plugin_file_bytes": 5 * MIB, "zip_bytes": 50 * MIB,
          "unpacked_bytes": 256 * MIB, "entries": 10_000}


def measure(archive):
    with zipfile.ZipFile(archive) as source:
        records = source.infolist()
    manifest = PLUGIN / ".claude-plugin/plugin.json"
    plugin = [(PurePosixPath(item.filename).relative_to(PLUGIN), item.file_size)
              for item in records if not item.is_dir() and PurePosixPath(item.filename).is_relative_to(PLUGIN)]
    if not any(PurePosixPath(item.filename) == manifest for item in records):
        raise ValueError(f"Git archive does not contain {manifest}")
    path, size = max(plugin, key=lambda item: item[1])
    values = {"plugin_file_bytes": size, "zip_bytes": archive.stat().st_size,
              "unpacked_bytes": sum(item.file_size for item in records), "entries": len(records)}
    return {**values, "plugin_files": len(plugin), "plugin_bytes": sum(size for _, size in plugin),
            "largest_plugin_file": str(path), "limits_exclusive": LIMITS,
            "plugin_files_at_least_256_kib": [str(path) for path, size in plugin if size >= 256 * 1024],
            "exceeded": [name for name, limit in LIMITS.items() if values[name] >= limit]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    revision = subprocess.check_output(["git", "rev-parse", "--verify", "--end-of-options", args.ref + "^{commit}"],
                                       text=True).strip()
    with tempfile.TemporaryDirectory(prefix="Actilo Git archive ") as work:
        archive = Path(work) / "repository.zip"
        subprocess.run(["git", "-c", "core.autocrlf=false", "archive", "--format=zip", "-o", str(archive), revision], check=True)
        report = {"commit": revision, **measure(archive)}
    result = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result, encoding="utf-8")
    print(result, end="")
    if report["exceeded"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

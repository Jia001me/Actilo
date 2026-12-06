"""Package the verified GUI/service as a portable, adjacent-data bundle."""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

def package(executable: Path, output: Path, version: str):
    from installer.distribution import portable_name, portable_bundle_name, portable_root, verify_portable
    from installer.bundle import BUNDLE_FILE, load, verify
    from installer.storage import check_path
    from actilo.infrastructure.runtime_paths import LEGACY_PORTABLE_MARKER, PORTABLE_MARKER, PORTABLE_MODE
    from actilo.product import CURRENT, LEGACY, REPOSITORY

    executable, output = check_path(executable), check_path(output)
    output.mkdir(parents=True, exist_ok=True)
    bundle = load(executable.parent)
    if bundle:
        verify(executable.parent, bundle)
    # The full bundle uses the current names; the bridge ZIP for pre-1.9.14 updaters keeps the legacy ones.
    layout = CURRENT if bundle else LEGACY
    marker = PORTABLE_MARKER if bundle else LEGACY_PORTABLE_MARKER
    target = output / (portable_bundle_name(version) if bundle else portable_name(version))
    root = portable_root(version, legacy=not bundle)
    readme = f"""Actilo {version} x64 Portable

Extract the entire ZIP, then run {layout.executable}. Keep {marker} and the adjacent
runtime files. Settings, logs, backups, receipts and approvals live under data.
Review installation paths before connecting a client. Remove managed integrations
in the manager before moving the folder. Windows encrypts approvals for the current
user. A shared maintenance lock coordinates installed and portable copies.

Actilo {version} x64 ポータブル版

ZIP をすべて展開してから {layout.executable} を実行します。
{marker} と隣のランタイムファイルを保持してください。設定、ログ、バックアップ、
連携記録、承認は data フォルダーに保存されます。接続先の設定を確認してから
連携してください。フォルダーの移動前には管理対象の連携を解除してください。
承認データは現在の Windows ユーザー用に暗号化されます。
インストール版とポータブル版の同時メンテナンスは共有ロックで管理されます。

Documentation / ドキュメント
{REPOSITORY}
{REPOSITORY}/blob/main/README.ja.md
"""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        archive.write(executable, f"{root}/{layout.executable}")
        if bundle:
            archive.write(executable.parent / BUNDLE_FILE, f"{root}/{BUNDLE_FILE}")
            for name in bundle["files"]:
                if name != layout.executable:
                    archive.write(executable.parent / name, f"{root}/{name}")
        archive.writestr(f"{root}/{marker}", json.dumps(PORTABLE_MODE) + "\n")
        archive.writestr(f"{root}/README.txt", readme.encode("utf-8-sig"))
        archive.write(ROOT / "LICENSE.md", f"{root}/LICENSE.txt")
        archive.write(ROOT / "installer/resources/third-party-licenses.txt", f"{root}/THIRD-PARTY-LICENSES.txt")
        archive.writestr(f"{root}/data/", b"")
    result = verify_portable(target, version, legacy=not bundle)
    result.pop("bundle", None)
    record = "portable-structure-verification.json" if bundle else "legacy-portable-structure-verification.json"
    (output / record).write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "dist/setup")
    args = parser.parse_args()
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    print(json.dumps(package(args.executable, args.out, version), indent=2))


if __name__ == "__main__":
    main()

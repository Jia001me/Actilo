"""Keep manifest version/tool descriptions derived from the registered source tools."""

import json
import asyncio
import tomllib
from pathlib import Path

from actilo.product import MAINTAINER, NAME, PROTOCOL, REPOSITORY
from actilo.tools import register_all

ROOT = Path(__file__).resolve().parents[1]


class Catalog:
    def __init__(self):
        self.tools = []

    def tool(self, *, name, **options):
        self.tools.append({"name": name, "description": options.get("description", "")})
        return lambda func: func


def main():
    catalog = Catalog()
    register_all(catalog, get_desktop=lambda: None, get_analytics=lambda: None, catalog_only=True)
    path = ROOT / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["version"] = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    manifest["name"] = PROTOCOL
    manifest["display_name"] = NAME
    manifest["homepage"] = manifest["documentation"] = REPOSITORY
    manifest["repository"]["url"] = REPOSITORY
    manifest["author"] = {"name": MAINTAINER, "url": f"https://github.com/{MAINTAINER}"}
    manifest["description"] = "Verified Windows desktop automation through MCP. / MCP で Windows デスクトップの操作と検証を行います。"
    manifest["long_description"] = (
        f"Actilo {manifest['version']} uses the actilo MCP identity. "
        "It provides typed observations, native pointer input and action verification, with optional browser, capture and OCR components. "
        "AI execution requires a verifiable non-elevated Windows user token and follows the local operator's permissions. "
        "The installer migrates managed integrations and verifies them before launching the manager. "
        "Windows アプリの状態を読み取り、権限の範囲内で操作し、結果を確認します。"
    )
    manifest["tools"] = catalog.tools
    from actilo.infrastructure.catalog import export_manifest

    manifest = asyncio.run(export_manifest(manifest, "full"))
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

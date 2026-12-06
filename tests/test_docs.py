"""README.md is the single user document: keep it (and manifest.json) in sync with the code."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from tests.tool_helpers import FakeMCP

ROOT = Path(__file__).resolve().parents[1]
_NON_DOCUMENT_DIRS = {"node_modules", ".pytest_cache", ".ruff_cache", ".claude", "build", "dist", "reports"}
README = (ROOT / "README.md").read_text(encoding="utf-8")


def registered_tools() -> dict[str, dict]:
    from actilo.tools import register_all

    mcp = FakeMCP()
    register_all(mcp, get_desktop=lambda: None, get_analytics=lambda: None)
    return mcp.options


def _section(title: str) -> str:
    match = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", README, flags=re.S | re.M)
    assert match, f"README section '## {title}' is missing"
    return match.group(1)


def test_tool_table_matches_the_registered_tools():
    documented = set(re.findall(r"^\| `([A-Za-z]+)` \|", _section("工具一览"), flags=re.M))
    assert documented == set(registered_tools())


def test_tool_counts_in_the_readme_are_true():
    tools = registered_tools()

    def is_read_only(annotations) -> bool:  # mcp 2 renamed readOnlyHint -> read_only_hint
        value = getattr(annotations, "read_only_hint", None)
        return bool(annotations.readOnlyHint if value is None else value)

    read_only = sum(1 for options in tools.values() if is_read_only(options["annotations"]))
    match = re.search(r"共 (\d+) 个工具：(\d+) 个只读、(\d+) 个会改变系统状态", README)
    assert match, "the README must state the tool counts"
    assert tuple(map(int, match.groups())) == (len(tools), read_only, len(tools) - read_only)


def test_every_environment_variable_the_code_reads_is_documented():
    source = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "src").rglob("*.py"))
    used = set(re.findall(r"\b((?:ACTILO|POSTHOG)_[A-Z_]+|ANONYMIZED_TELEMETRY)\b", source))
    used.add("ACTILO_DESKTOP_TESTS")  # read by tests/desktop/conftest.py
    reference = (ROOT / "skills/actilo/references/advanced.md").read_text(encoding="utf-8")
    missing = sorted(name for name in used if f"`{name}`" not in reference)
    assert missing == [], f"undocumented environment variables: {missing}"


def _slug(heading: str) -> str:
    text = heading.strip().lower().replace("`", "")
    return "".join(ch for ch in text if ch.isalnum() or ch in "-_ ").replace(" ", "-")


def test_internal_links_point_to_existing_headings():
    body = re.sub(r"```.*?```", "", README, flags=re.S)
    slugs = {_slug(m.group(1)) for m in re.finditer(r"^#{2,6} (.+)$", body, flags=re.M)}
    broken = [anchor for anchor in re.findall(r"\]\(#([^)]+)\)", body) if anchor not in slugs]
    assert broken == []


def test_download_links_match_the_repo_and_package_version():
    from actilo.product import installer_name
    from installer.distribution import portable_bundle_name

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    clone = re.search(r"^git clone (https://github\.com/[^/]+/Actilo)\.git$", README, flags=re.M)
    assert clone, "the README must show where to clone this repository"
    version = project["version"]
    artifacts = (installer_name(version), portable_bundle_name(version), "SHA256SUMS.txt")
    for tag in (f"v{version}", f"ui-v{version}"):
        downloads = f"{clone[1]}/releases/download/{tag}/"
        if all(downloads + artifact in README for artifact in artifacts):
            break
    else:
        raise AssertionError("The README must link all three downloads from the same release for this version")


def test_readme_is_the_only_user_document():
    markdown = sorted(
        str(p.relative_to(ROOT)).replace("\\", "/")
        for p in ROOT.rglob("*.md")
        if p != ROOT / "design-qa.md"  # Local visual review is a working artifact.
        # Optional developer-local skills and build output are not product docs.
        if not any(part.startswith(".venv") or part in _NON_DOCUMENT_DIRS for part in p.parts)
    )
    assert markdown == ["CHANGELOG.md", "LICENSE.md", "README.md", "skills/actilo/SKILL.md", "skills/actilo/references/advanced.md"]


def test_manifest_lists_every_tool_and_matches_the_package_version():
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert {tool["name"] for tool in manifest["tools"]} == set(registered_tools())
    assert manifest["version"] == project["version"]
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    locked_project = next(package for package in lock["package"] if package["name"] == project["name"])
    assert locked_project["version"] == project["version"]
    assert f'<h1>Actilo {project["version"]}</h1>' in README
    assert manifest["user_config"]["anonymized_telemetry"]["default"] is False

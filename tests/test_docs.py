"""Keep the English and Japanese user documentation in sync with the MCP tools."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from tests.tool_helpers import FakeMCP

ROOT = Path(__file__).resolve().parents[1]
_NON_DOCUMENT_DIRS = {"node_modules", ".pytest_cache", ".ruff_cache", ".claude", "build", "dist", "reports"}
README = (ROOT / "README.md").read_text(encoding="utf-8")
README_JA = (ROOT / "README.ja.md").read_text(encoding="utf-8")


def registered_tools() -> dict[str, dict]:
    from actilo.tools import register_all

    mcp = FakeMCP()
    register_all(mcp, get_desktop=lambda: None, get_analytics=lambda: None)
    return mcp.options


def _section(readme: str, title: str) -> str:
    match = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", readme, flags=re.S | re.M)
    assert match, f"README section '## {title}' is missing"
    return match.group(1)


def test_tool_table_matches_the_registered_tools():
    tools = set(registered_tools())
    for readme, heading in ((README, "Tools"), (README_JA, "ツール一覧")):
        documented = set(re.findall(r"^\| `([A-Za-z]+)` \|", _section(readme, heading), flags=re.M))
        assert documented == tools


def test_tool_counts_in_the_readme_are_true():
    tools = registered_tools()

    def is_read_only(annotations) -> bool:  # mcp 2 renamed readOnlyHint -> read_only_hint
        value = getattr(annotations, "read_only_hint", None)
        return bool(annotations.readOnlyHint if value is None else value)

    read_only = sum(1 for options in tools.values() if is_read_only(options["annotations"]))
    for readme, pattern in (
        (README, r"(\d+) tools, including (\d+) read-only tools and (\d+) tools"),
        (README_JA, r"(\d+) 個のツールには、読み取り専用の (\d+) 個と状態を変更できる (\d+) 個"),
    ):
        match = re.search(pattern, readme)
        assert match, "the README must state the tool counts"
        assert tuple(map(int, match.groups())) == (len(tools), read_only, len(tools) - read_only)


def test_every_environment_variable_the_code_reads_is_documented():
    source = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "src").rglob("*.py"))
    used = set(re.findall(r"\b((?:ACTILO|POSTHOG)_[A-Z_]+|ANONYMIZED_TELEMETRY)\b", source))
    used.add("ACTILO_DESKTOP_TESTS")  # read by tests/desktop/conftest.py
    for filename in ("advanced.md", "advanced.ja.md"):
        reference = (ROOT / "skills/actilo/references" / filename).read_text(encoding="utf-8")
        missing = sorted(name for name in used if f"`{name}`" not in reference)
        assert missing == [], f"undocumented environment variables in {filename}: {missing}"


def _slug(heading: str) -> str:
    text = heading.strip().lower().replace("`", "")
    return "".join(ch for ch in text if ch.isalnum() or ch in "-_ ").replace(" ", "-")


def test_internal_links_point_to_existing_headings():
    for readme in (README, README_JA):
        body = re.sub(r"```.*?```", "", readme, flags=re.S)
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
    downloads = f"{clone[1]}/releases/latest/download/"
    for readme in (README, README_JA):
        assert all(downloads + artifact in readme for artifact in artifacts)


def test_user_documents_have_the_expected_locales_and_paths():
    markdown = sorted(
        str(p.relative_to(ROOT)).replace("\\", "/")
        for p in ROOT.rglob("*.md")
        if p != ROOT / "design-qa.md"  # Local visual review is a working artifact.
        # The generated Directory runtime also contains upstream dependency READMEs.
        if not p.is_relative_to(ROOT / "plugins/claude-directory")
        if not any(part.startswith(".venv") or part in _NON_DOCUMENT_DIRS for part in p.parts)
    )
    assert markdown == [
        "CHANGELOG.ja.md", "CHANGELOG.md", "LICENSE.md", "README.ja.md", "README.md",
        "docs/claude-release.md",
        "packaging/claude/DESKTOP.md", "packaging/claude/PRIVACY.md", "packaging/claude/README.md",
        "packaging/claude/SECURITY.md", "packaging/claude/SKILL.md",
        "skills/actilo/SKILL.md", "skills/actilo/references/advanced.ja.md", "skills/actilo/references/advanced.md",
    ]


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


def test_claude_plugin_metadata_and_executable_choice():
    from actilo.product import MAINTAINER, REPOSITORY, release_version

    plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    assert plugin["version"] == release_version()
    assert plugin["author"]["name"] == MAINTAINER and plugin["repository"] == REPOSITORY
    assert plugin["userConfig"]["actilo_executable"]["required"]
    server = plugin["mcpServers"]["actilo"]
    assert server["type"] == "stdio" and server["command"] == "${user_config.actilo_executable}"
    assert server["args"] == ["--serve", "--profile", "ui-core"]


def test_public_installer_and_policy_locales():
    wizard = (ROOT / "installer/actilo.iss").read_text(encoding="utf-8-sig")
    languages = wizard.split("[Languages]\n", 1)[1].split("\n[", 1)[0]
    assert re.findall(r'^Name: "([^"]+)"', languages, flags=re.M) == ["english", "japanese"]
    assert "ShowLanguageDialog=yes" in wizard
    legal = ROOT / "installer/resources/legal"
    for path in legal.glob("*.html"):
        assert 'lang="en"' in path.read_text(encoding="utf-8")
        assert 'lang="ja"' in (legal / "ja" / path.name).read_text(encoding="utf-8")

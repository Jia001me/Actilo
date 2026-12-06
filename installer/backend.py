"""Install only owned Skill files and one MCP entry, preserving other client settings."""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

from actilo.infrastructure.local_storage import atomic_write_bytes
from actilo.product import CURRENT, EXECUTABLE, Layout, layout_of_receipt
from installer.i18n import tr

SERVER = CURRENT.server
ROW = SERVER + "-setup"


@dataclass(frozen=True)
class Profile:
    id: str
    name: str
    skill_root: Path
    config: Path
    kind: str


def profiles(home: Path, env: dict | None = None, *, include_legacy: bool = False) -> list[Profile]:
    env = os.environ if env is None else env

    def root(variable: str, fallback: Path) -> Path:
        value = env.get(variable, "").strip()
        return Path(value).expanduser().absolute() if value else fallback

    codex = root("CODEX_HOME", home / ".codex")
    claude = root("CLAUDE_CONFIG_DIR", home / ".claude")
    dsh = root("DSH_HOME", home / ".dsh")
    opencode = root("XDG_CONFIG_HOME", home / ".config") / "opencode"
    opencode_config = root("OPENCODE_CONFIG", opencode / "opencode.json")
    if not env.get("OPENCODE_CONFIG") and (opencode / "opencode.jsonc").exists():
        opencode_config = opencode / "opencode.jsonc"
    roaming = home / "AppData" / "Roaming"
    trae_locations = [(roaming / app / "User" / "mcp.json", home / directory / "skills")
                      for app, directory in (("Trae CN", ".trae-cn"), ("TRAE SOLO CN", ".trae-cn"),
                                             ("Trae", ".trae"), ("TRAE SOLO", ".trae"))]
    trae_locations += [(home / directory / "mcp.json", home / directory / "skills")
                       for directory in (".trae-cn", ".trae")]
    default_trae = next((item for item in trae_locations[:4] if item[0].parent.is_dir()), trae_locations[0])
    trae_config, trae_skills = next((item for item in trae_locations if item[0].is_file()), default_trae)
    result = [
        Profile("claude", "Claude Code", claude / "skills", home / ".claude.json", "json"),
        Profile("codex", "Codex", home / ".agents" / "skills", codex / "config.toml", "toml"),
        Profile("deepseek", "DeepSeek Harness", dsh / "skills", dsh / "cordis.patch.yml", "yaml"),
        Profile("opencode", "OpenCode", opencode / "skills", opencode_config, "opencode"),
        Profile("gemini", "Gemini CLI", home / ".gemini" / "skills", home / ".gemini" / "settings.json", "json"),
        Profile("zcode", "Zcode", home / ".zcode" / "skills", home / ".zcode" / "cli" / "config.json", "zcode"),
        Profile("trae", "Trae", trae_skills, trae_config, "json"),
    ]
    return [profile for profile in result if include_legacy or profile.id != "opencode"]


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def atomic_write(path: Path, content: bytes) -> None:
    from installer.storage import check_path
    path = check_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, content, fsync=True)


def read_file(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() else None


class Configuration:
    def __init__(self, profile: Profile, content: bytes | None, layout: Layout = CURRENT):
        self.profile = profile
        self.layout = layout
        self.server = layout.server  # The entry name differs between product generations.
        text = (content or b"").decode("utf-8-sig")
        self.original_text = text
        self.had_bom = bool(content and content.startswith(b"\xef\xbb\xbf"))
        try:
            if profile.kind == "toml":
                import tomlkit
                self.document = tomlkit.parse(text)
            elif profile.kind == "yaml":
                from ruamel.yaml import YAML
                self.yaml = YAML(typ="rt")
                self.yaml.preserve_quotes = True
                self.document = self.yaml.load(text) if text.strip() else []
                if not isinstance(self.document, list):
                    raise ValueError("Cordis patch must be a list")
            else:
                import json5
                self.document = json5.loads(text, allow_duplicate_keys=False) if text.strip() else {}
                if not isinstance(self.document, dict):
                    raise ValueError("Client configuration must be an object")
            if profile.kind != "yaml":
                section = "mcp_servers" if profile.kind == "toml" else "mcp" if profile.kind == "opencode" else "mcpServers"
                self.section_path = ["mcp", "servers"] if profile.kind == "zcode" else [section]
                existing = self.document
                for key in self.section_path:
                    existing = existing.get(key, {})
                    if not isinstance(existing, dict):
                        raise ValueError("MCP section must be an object")
                self.section = section
                if self.server in existing and not isinstance(existing[self.server], dict):
                    raise ValueError("MCP entry must be an object")
        except Exception as exc:
            raise ValueError(tr("Could not read {0}. The original configuration was kept. Fix its format and try again.", "{0} を読み取れませんでした。元の設定は保持されています。形式を修正してください。", profile.config.name)) from exc

    def get(self):
        if self.profile.kind != "yaml":
            section = self.document
            for key in self.section_path:
                section = section.get(key, {})
            return section.get(self.server)
        matches = [row for patch in self.document if isinstance(patch, dict) for row in patch.get("insert", []) if isinstance(row, dict) and (row.get("id") == self.server + "-setup" or (row.get("name") == "@deepseek-ai/dsh-mcp-client" and row.get("config", {}).get("serverName") == self.server))]
        if len(matches) > 1:
            raise ValueError(tr("Harness has multiple MCP configurations. Merge the duplicates first.", "Harness に複数の MCP 設定があります。重複する設定をまとめてください。"))
        return matches[0] if matches else None

    def set(self, value) -> None:
        if self.profile.kind != "yaml":
            section = self.document
            for key in self.section_path:
                if key not in section:
                    if value is None:
                        return
                    section[key] = {}
                section = section[key]
            if value is None:
                section.pop(self.server, None)
            else:
                section[self.server] = value
            return
        old = self.get()
        for patch in self.document:
            if isinstance(patch, dict) and old in patch.get("insert", []) and old is not None:
                rows = patch["insert"]
                index = rows.index(old)
                if value is None:
                    rows.pop(index)
                    if not rows and len(patch) == 1:
                        self.document.remove(patch)
                else:
                    rows[index] = value
                return
        if value is not None:
            self.document.append({"insert": [value]})

    def encode(self) -> bytes:
        if self.profile.kind == "toml":
            import tomlkit
            return tomlkit.dumps(self.document).encode("utf-8")
        if self.profile.kind == "yaml":
            stream = io.StringIO()
            self.yaml.dump(self.document, stream)
            return stream.getvalue().encode("utf-8")
        from installer.jsonpatch import patch_member
        import json5

        text = patch_member(self.original_text, [*self.section_path, self.server], self.get())
        if json5.loads(text, allow_duplicate_keys=False) != self.document:
            raise ValueError(tr("Configuration verification failed. The original file was kept.", "設定を検証できませんでした。元のファイルは保持されています。"))
        return (("\ufeff" if self.had_bom else "") + text).encode("utf-8")


def mcp_entry(profile: Profile, executable: Path, layout: Layout = CURRENT) -> dict:
    command = str(executable)
    env = {"ANONYMIZED_TELEMETRY": "false"}
    if profile.kind == "toml":
        return {"command": command, "args": ["--serve"], "startup_timeout_sec": 90, "env": env}
    if profile.kind == "opencode":
        return {"type": "local", "command": [command, "--serve"], "enabled": True, "timeout": 90000, "environment": env}
    if profile.kind == "yaml":
        return {"id": layout.server + "-setup", "name": "@deepseek-ai/dsh-mcp-client", "config": {"serverName": layout.server, "transport": "stdio", "command": command, "args": ["--serve"], "env": env, "cwd": str(executable.parent), "toolCallTimeoutMs": 60000, "failOnStartupError": False}}
    entry = {"command": command, "args": ["--serve"], "env": env}
    if profile.id == "zcode":
        entry.update(type="stdio", enable=True)
    if profile.id == "trae":
        entry["env"].update(START_MCP_TIMEOUT_MS="90000", RUN_MCP_TIMEOUT_MS="60000")
    if profile.id == "claude":
        entry["type"] = "stdio"
    return entry


class Installer:
    def __init__(self, home: Path, data: Path, skill: Path, executable: Path, env: dict | None = None):
        self.home = home.absolute()
        self.data = data.absolute()
        self.skill = skill
        self.source_executable = executable.absolute()
        self.executable = self.data / EXECUTABLE
        # Existing OpenCode receipts remain maintainable; it is no longer offered
        # as a new installation target.
        self.clients = {profile.id: profile for profile in profiles(self.home, env, include_legacy=True)
                        if profile.id != "opencode" or (self.data / "receipts/opencode.json").is_file()}
        self.on_write = None
        self.emit = None
        self.version = None

    def _write(self, path: Path, content: bytes | None) -> None:
        if self.on_write:
            self.on_write(path, digest(content) if content is not None else None)
        if content is None:
            path.unlink(missing_ok=True)
        else:
            atomic_write(path, content)

    def _event(self, phase: str, message: str):
        if self.emit:
            self.emit(phase, message)

    def receipt_path(self, profile: Profile) -> Path:
        return self.data / "receipts" / f"{profile.id}.json"

    def inspect(self, profile: Profile) -> dict:
        skill_file = profile.skill_root / SERVER / "SKILL.md"
        configured = Configuration(profile, read_file(profile.config)).get() is not None
        return {"skill_installed": skill_file.is_file(), "mcp_configured": configured, "skill_path": str(skill_file.parent), "config_path": str(profile.config)}

    def _runtime(self) -> None:
        from installer.bundle import BUNDLE_FILE, load, verify, stage_support
        from installer.storage import file_hash

        if not self.source_executable.is_file():
            raise ValueError(tr("The service executable is missing. Use the built Windows installer.", "サービスの実行ファイルがありません。Windows インストーラーを使用してください。"))
        self.data.mkdir(parents=True, exist_ok=True)
        bundle = load(self.source_executable.parent)
        if bundle:
            verify(self.source_executable.parent, bundle)
            stage_support(self.source_executable.parent, self.data, bundle)
        manifest_bytes = (self.source_executable.parent / BUNDLE_FILE).read_bytes() if bundle else None
        def publish_manifest():
            if read_file(self.data / BUNDLE_FILE) != manifest_bytes:
                self._write(self.data / BUNDLE_FILE, manifest_bytes)
        if file_hash(self.executable) == file_hash(self.source_executable):
            publish_manifest()
            return
        temporary = self.data / (".runtime-" + uuid.uuid4().hex + ".exe")
        try:
            shutil.copyfile(self.source_executable, temporary)
            expected = file_hash(self.source_executable)
            if file_hash(temporary) != expected:
                raise ValueError(tr("Runtime copy verification failed", "ランタイムのコピーを検証できませんでした"))
            if self.on_write:
                self.on_write(self.executable, expected)
            try:
                os.replace(temporary, self.executable)
            except PermissionError:
                if not self.executable.exists():
                    raise
                # Preserve a loaded image; never terminate clients or delete it in place.
                retired = self.data / "retired"
                retired.mkdir(exist_ok=True)
                previous = retired / (uuid.uuid4().hex + ".exe")
                os.rename(self.executable, previous)
                try:
                    os.replace(temporary, self.executable)
                except Exception:
                    os.rename(previous, self.executable)
                    raise
            self._event("runtime", tr("MCP runtime copied and verified", "MCP ランタイムをコピーして検証しました"))
            publish_manifest()
        finally:
            temporary.unlink(missing_ok=True)

    def install(self, profile: Profile, skill: bool = True, mcp: bool = True) -> dict:
        if not skill and not mcp:
            raise ValueError(tr("Select at least one component to install.", "インストールする項目を 1 つ以上選択してください。"))
        before_config = read_file(profile.config)
        config = Configuration(profile, before_config) if mcp else None
        expected = mcp_entry(profile, self.executable)
        old_receipt = read_file(self.receipt_path(profile))
        previous = json.loads(old_receipt) if old_receipt else None
        if previous and layout_of_receipt(previous) != CURRENT:
            raise ValueError(tr("A previous integration receipt was found. Complete migration before installing.", "旧版の連携記録が見つかりました。移行後にインストールしてください。"))
        if previous and previous["config_path"] != str(profile.config):
            raise ValueError(tr("The location differs from the existing receipt. Remove the integration at its original location first.", "場所が既存の記録と異なります。元の場所の連携を先に解除してください。"))
        if mcp:
            self._runtime()
            config.set(expected)
        transaction = self.data / "backups" / uuid.uuid4().hex
        transaction.mkdir(parents=True, exist_ok=False)
        self._event("backup", tr("Backup locations created for the original configuration and managed Skill", "既存の設定と管理対象 Skill のバックアップ先を作成しました"))
        receipt = previous or {"profile": profile.id, "config_path": str(profile.config), "skill_root": str(profile.skill_root), "files": {}, "config_backup": None, "config_originally_exists": before_config is not None}
        changes = []
        if mcp:
            if not receipt.get("mcp"):
                backup = transaction / "client-config"
                if before_config is not None:
                    backup.write_bytes(before_config)
                    receipt["config_backup"] = str(backup)
                receipt["config_originally_exists"] = before_config is not None
            changes.append((profile.config, before_config, config.encode()))
            receipt["mcp"] = True
            receipt["entry"] = expected
        if skill:
            supplied = {path.relative_to(self.skill).as_posix() for path in self.skill.rglob("*") if path.is_file()}
            for relative in set(receipt["files"]) - supplied:
                from installer.storage import check_path
                destination = check_path(profile.skill_root / SERVER / relative, profile.skill_root / SERVER)
                record = receipt["files"][relative]
                before = read_file(destination)
                if before is not None and digest(before) != record["hash"]:
                    raise ValueError(tr("Kept a modified old managed file: ", "変更済みの旧管理ファイルを保持しました: ") + relative)
                backup = record.get("backup")
                restored = check_path(Path(backup), self.data / "backups").read_bytes() if backup else None
                changes.append((destination, before, restored))
                receipt["files"].pop(relative)
            for source in self.skill.rglob("*"):
                if not source.is_file():
                    continue
                relative = source.relative_to(self.skill).as_posix()
                destination = profile.skill_root / SERVER / relative
                if destination.is_symlink() or any(parent.is_symlink() or parent.is_junction() for parent in destination.parents if parent != parent.parent):
                    raise ValueError(tr("The Skill location contains a symbolic link. Choose a regular directory.", "Skill のパスにシンボリックリンクが含まれます。通常のフォルダーを選択してください。"))
                content = source.read_bytes()
                before = read_file(destination)
                if relative not in receipt["files"]:
                    if previous and before is not None and before != content:
                        raise ValueError(tr("A new file conflicts with an unmanaged personal file: ", "新しいファイルが管理対象外の個人ファイルと競合しています: ") + relative)
                    backup = transaction / "skill" / relative
                    if before is not None:
                        backup.parent.mkdir(parents=True, exist_ok=True)
                        backup.write_bytes(before)
                    receipt["files"][relative] = {"backup": str(backup) if before is not None else None}
                receipt["files"][relative]["hash"] = digest(content)
                changes.append((destination, before, content))
        applied = []
        try:
            for path, before, after in changes:
                if read_file(path) != before:
                    raise ValueError(tr("Another program modified {0} during installation. Try again.", "インストール中に別のプログラムが {0} を変更しました。再試行してください。", path.name))
                self._write(path, after)
                applied.append((path, before, after))
                self._event("config" if path == profile.config else "skill", tr("MCP configuration merged", "MCP 設定を統合しました") if path == profile.config else tr("Skill files written and verified", "Skill ファイルを書き込んで検証しました"))
                if read_file(path) != after:
                    raise ValueError(tr("Verification of written files failed", "書き込んだファイルを検証できませんでした"))
            if self.version:
                from installer.bundle import BUNDLE_FILE
                from installer.storage import file_hash
                receipt.update(schema=2, version=self.version, runtime_sha256=file_hash(self.executable))
                if (self.data / BUNDLE_FILE).is_file():
                    receipt["bundle_sha256"] = file_hash(self.data / BUNDLE_FILE)
                else:
                    receipt.pop("bundle_sha256", None)
            receipt["layout"] = CURRENT.server  # Lets a later release tell which names this receipt owns.
            self._write(self.receipt_path(profile), json.dumps(receipt, ensure_ascii=False, indent=2).encode("utf-8"))
        except Exception:
            for path, before, after in reversed(applied):
                if read_file(path) == after:
                    self._write(path, before)
            raise
        return {"profile": profile.name, "skill": skill, "mcp": mcp, "backup": str(transaction)}

    def uninstall(self, profile: Profile) -> dict:
        receipt_file = self.receipt_path(profile)
        if not receipt_file.is_file():
            raise ValueError(tr("No receipt for this installer was found. The existing configuration was kept.", "このインストーラーの記録が見つかりません。既存の設定は保持されています。"))
        receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
        if receipt["config_path"] != str(profile.config) or receipt["skill_root"] != str(profile.skill_root):
            raise ValueError(tr("The location differs from the installation receipt. The configuration was kept.", "場所がインストール記録と異なります。設定は保持されています。"))
        # A receipt written before 1.9.14 owns the old server name and Skill directory.
        layout = layout_of_receipt(receipt)
        retained = []

        def backup_content(name: str | None):
            if name is None:
                return None
            from installer.storage import check_path
            path = check_path(Path(name), self.data / "backups")
            return path.read_bytes()

        if receipt.get("mcp"):
            current_content = read_file(profile.config)
            config = Configuration(profile, current_content, layout)
            if config.get() == receipt["entry"]:
                original = Configuration(profile, backup_content(receipt["config_backup"]), layout)
                config.set(original.get())
                if read_file(profile.config) != current_content:
                    raise ValueError(tr("Another program modified the configuration. Try again.", "別のプログラムが設定を変更しました。再試行してください。"))
                self._write(profile.config, config.encode())
                receipt.pop("mcp", None)
            else:
                retained.append(tr("Kept the modified MCP configuration", "変更済みの MCP 設定を保持しました"))
        for relative, record in list(receipt["files"].items()):
            destination = profile.skill_root / layout.server / relative
            if not destination.resolve().is_relative_to((profile.skill_root / layout.server).resolve()):
                raise ValueError(tr("The Skill file path is outside its installation directory.", "Skill のファイルパスがインストール先の外にあります。"))
            content = read_file(destination)
            if content is None or digest(content) == record["hash"]:
                before = backup_content(record["backup"])
                self._write(destination, before)
                receipt["files"].pop(relative)
            else:
                retained.append(tr("Kept the modified file {0}", "変更済みのファイル {0} を保持しました", relative))
        if retained:
            self._write(receipt_file, json.dumps(receipt, ensure_ascii=False, indent=2).encode("utf-8"))
        else:
            self._write(receipt_file, None)
        return {"profile": profile.name, "retained": retained}

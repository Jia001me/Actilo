"""User-scoped manager preferences; no MCP policy changes or implicit path migration."""

from __future__ import annotations

import json
import os
import copy
import re
from pathlib import Path

from installer.i18n import tr
from installer.backend import Installer, atomic_write, profiles
from installer.detection import ClientDiscovery
from installer.models import ManagerError
from installer.storage import check_path, private_directory
from actilo.infrastructure.runtime_paths import CONFIG_DIRNAME, portable_data_directory
from actilo.product import CURRENT, LEGACY

ENV_KEYS = {"CODEX_HOME", "CLAUDE_CONFIG_DIR", "DSH_HOME", "XDG_CONFIG_HOME", "OPENCODE_CONFIG"}


class SettingsService:
    def __init__(self, home: Path, *, env=None, portable_data: Path | None = None):
        self.home = check_path(home).resolve()
        self.env = dict(os.environ if env is None else env)
        self.portable_data = portable_data if portable_data is not None else (portable_data_directory() if env is None else None)
        if self.portable_data is not None:
            self.portable_data = check_path(self.portable_data).resolve()
        self.path = (self.portable_data / "config" if self.portable_data is not None else self.home / CONFIG_DIRNAME) / "manager.json"
        self.defaults = {"schema": 1, "theme": "light", "data_dir": str(self._default_data_dir(home)), "environment_overrides": {}, "client_executables": {}, "health_timeout": 60, "log_retention_days": 30, "log_max_mb": 50}
        self.defaults.update(appearance={"log_background": "blue", "log_custom_color": "#E8F3FF", "glass_strength": 65, "reduce_motion": False}, layout={})
        if self.portable_data is not None:
            self.defaults["data_dir"] = str(self.portable_data)
        self.value = self.load()

    def _local_appdata(self, home) -> Path:
        return Path(self.env.get("LOCALAPPDATA", str(home / "AppData" / "Local")))

    def _default_data_dir(self, home) -> Path:
        """New installs use the current name. An existing previous-generation directory keeps its data in place:
        it may also be the install directory, and renaming it would orphan the installed program."""
        local = self._local_appdata(home)
        previous = local / LEGACY.data_dirname
        return previous if previous.is_dir() and not (local / CURRENT.data_dirname).exists() else local / CURRENT.data_dirname

    def _stored_path(self) -> Path:
        """Where saved settings are read from.

        Settings saved before 1.9.14 sit in the previous state directory until the installer renames
        it. They are only ever read from there, so the installer already sees a custom data directory.
        """
        if self.path.exists() or self.portable_data is not None:
            return self.path
        previous = self.home / LEGACY.config_dirname / "manager.json"
        return previous if previous.is_file() else self.path

    def load(self):
        path = self._stored_path()
        if not path.exists():
            return copy.deepcopy(self.defaults)
        check_path(path, self.portable_data or self.home)
        try:
            value = self.retire_legacy_appearance({**self.defaults, **json.loads(path.read_text(encoding="utf-8"))})
            if self.portable_data is not None and value["data_dir"] != str(self.portable_data):
                if any((self.portable_data / "receipts").glob("*.json")):
                    raise ManagerError("PORTABLE_DIRECTORY_MOVED", tr("The portable folder was moved while integrations were active. Move it back and remove them before moving it.", "連携中にポータブル版のフォルダーが移動されました。元に戻し、連携を解除してから移動してください。"))
                value["data_dir"] = str(self.portable_data)
            self.validate(value)
            return value
        except (ValueError, TypeError, OSError) as exc:
            raise ManagerError("SETTINGS_INVALID", tr("Could not read the manager settings. The original file was kept.", "管理画面の設定を読み取れませんでした。元のファイルは保持されています。")) from exc

    @staticmethod
    def retire_legacy_appearance(value):
        """1.2.919 retired the warm palette; earlier saves fall back to the light theme and log.

        glass_strength stays stored and validated so an older manager can still read this file.
        """
        if value.get("theme") == "warm":
            value["theme"] = "light"
        appearance = value.get("appearance")
        if isinstance(appearance, dict) and appearance.get("log_background") == "warm":
            value["appearance"] = {**appearance, "log_background": "blue"}
        return value

    def scoped_directory(self, path: Path):
        path = check_path(path).resolve()
        if not path.is_absolute() or path == Path(path.anchor):
            raise ManagerError("INVALID_DIRECTORY", tr("Choose a valid folder for the current user", "現在のユーザーが使えるフォルダーを選択してください"))
        users = Path(self.env.get("SystemDrive", "C:") + "/Users")
        for name in ("WINDIR", "ProgramFiles", "ProgramFiles(x86)"):
            if self.env.get(name) and path.is_relative_to(Path(self.env[name])):
                raise ManagerError("SYSTEM_DIRECTORY", tr("A system or program folder cannot be used for data", "システムまたはプログラムのフォルダーはデータ保存先に指定できません"))
        if not path.is_relative_to(self.home) and os.name == "nt":
            import win32api
            import win32con
            import win32security
            parent = path
            while not parent.exists() and parent != parent.parent:
                parent = parent.parent
            if not parent.exists():
                raise ManagerError("INVALID_DIRECTORY", tr("This drive or folder does not exist. Choose an existing folder for the current user.", "ドライブまたはフォルダーが見つかりません。現在のユーザーが使える場所を選択してください。"))
            token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
            try:
                current = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
                default_owner = win32security.GetTokenInformation(token, win32security.TokenOwner)
            finally:
                token.Close()
            owner = win32security.GetNamedSecurityInfo(str(parent), win32security.SE_FILE_OBJECT, win32security.OWNER_SECURITY_INFORMATION).GetSecurityDescriptorOwner()
            # Elevated Windows accounts may create folders owned by their
            # token's default owner (Administrators), rather than TokenUser.
            if owner not in (current, default_owner):
                code = "OTHER_USER_PATH" if path.is_relative_to(users) else "DIRECTORY_OWNER_UNKNOWN"
                raise ManagerError(code, tr("This folder is not owned by the current Windows user. Choose a folder you created.", "現在の Windows ユーザーのフォルダーではありません。自分で作成したフォルダーを選択してください。"))

    def validate(self, value: dict):
        if self.portable_data is not None and Path(value["data_dir"]).absolute() != self.portable_data:
            raise ManagerError("PORTABLE_DATA_FIXED", tr("Portable data must stay in the data folder beside the executable", "ポータブル版のデータは実行ファイルの隣の data フォルダーに保存されます"))
        if value.get("theme") not in {"light", "dark", "system"}:
            raise ManagerError("INVALID_THEME", tr("Invalid theme setting", "テーマの設定が無効です"))
        appearance = value.get("appearance", self.defaults["appearance"])
        if not isinstance(appearance, dict) or appearance.get("log_background") not in {"blue", "dark", "custom"} or not re.fullmatch(r"#[0-9a-fA-F]{6}", str(appearance.get("log_custom_color", ""))):
            raise ManagerError("INVALID_APPEARANCE", tr("Invalid log background", "ログ背景の設定が無効です"))
        strength = appearance.get("glass_strength")
        if type(strength) is not int or not 0 <= strength <= 100 or type(appearance.get("reduce_motion")) is not bool:
            raise ManagerError("INVALID_APPEARANCE", tr("Invalid visual strength or motion setting", "表示効果またはアニメーションの設定が無効です"))
        layout = value.get("layout", {})
        if not isinstance(layout, dict) or len(json.dumps(layout)) > 100000:
            raise ManagerError("INVALID_LAYOUT", tr("Invalid layout setting", "レイアウトの設定が無効です"))
        for name, lower, upper in (("health_timeout", 5, 180), ("log_retention_days", 1, 365), ("log_max_mb", 5, 500)):
            if type(value.get(name)) is not int or not lower <= value[name] <= upper:
                raise ManagerError("INVALID_SETTING", tr("{0} is outside the allowed range {1}–{2}", "{0} が許容範囲 {1}～{2} を超えています", name, lower, upper))
        self.scoped_directory(Path(value["data_dir"]))
        overrides = value.get("environment_overrides", {})
        if not isinstance(overrides, dict) or set(overrides) - ENV_KEYS:
            raise ManagerError("INVALID_ENVIRONMENT", tr("Only client directory variables listed in the documentation are supported", "ドキュメントに記載されているクライアントフォルダーの変数のみ使用できます"))
        for name, target in overrides.items():
            if target:
                self.scoped_directory(Path(target).parent if name == "OPENCODE_CONFIG" else Path(target))
        executables = value.get("client_executables", {})
        if not isinstance(executables, dict) or set(executables) - {"codex", "claude", "deepseek", "opencode", "gemini", "zcode", "trae"}:
            raise ManagerError("INVALID_CLIENT", tr("Invalid client path setting", "クライアントのパス設定が無効です"))
        for target in executables.values():
            if target:
                check_path(Path(target))

    def save(self, value: dict):
        value = {**copy.deepcopy(self.defaults), **value}
        self.validate(value)
        # Changing directories cannot strand old receipts or silently migrate integrations.
        if any(value[key] != self.value.get(key) for key in ("data_dir", "environment_overrides")):
            receipts = Path(self.value["data_dir"]) / "receipts"
            if any(receipts.glob("*.json")):
                raise ManagerError("PATH_HAS_MANAGED_TARGETS", tr(
                    "This folder still contains managed integrations. Remove them before changing the folder. Backups and logs will be kept.",
                    "このフォルダーに管理対象の連携が残っています。フォルダーを変更する前に解除してください。バックアップとログは保持します。",
                ))
        private_directory(self.path.parent)
        atomic_write(self.path, json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8"))
        self.value = value

    def reset(self):
        self.save(dict(self.defaults))

    def effective_env(self):
        return {**self.env, **{key: value for key, value in self.value["environment_overrides"].items() if value}}

    def backend(self, skill: Path, executable: Path):
        self.validate(self.value)
        backend = Installer(self.home, Path(self.value["data_dir"]), skill, executable, self.effective_env())
        for profile in backend.clients.values():
            self.scoped_directory(profile.skill_root)
            self.scoped_directory(profile.config.parent)
        return backend

    def discovery(self):
        return ClientDiscovery(self.home, self.value["client_executables"])

    def path_details(self):
        return {p.id: {"skill": str(p.skill_root / "actilo"), "mcp": str(p.config), "custom": bool(self.value["environment_overrides"])} for p in profiles(self.home, self.effective_env())}

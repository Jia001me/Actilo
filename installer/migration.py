"""Project-owned preflight/commit/rollback, invoked only by the user installer.

No whole-directory deletions: every changed file has a before-image and a
fingerprint. Unknown or edited integrations abort before any destructive step.
"""
from __future__ import annotations

import errno
import json
import os
from pathlib import Path
import time
import uuid

from packaging.version import Version
from installer.i18n import tr
from installer.distribution import uses_pre_17_installer

from installer.backend import atomic_write, digest
from installer.models import ManagerError, IntegrationStatus
from installer.storage import Journal, check_path, file_hash, private_directory
from actilo.infrastructure.approvals import sign_record, read_signed_record
from actilo.infrastructure.runtime_paths import CONFIG_DIRNAME, relocate_directory
from actilo.product import APP_ID, CURRENT, EXECUTABLE, LEGACY, LEGACY_SETUP_PUBLISHER, MAINTAINER, NAME, layout_of_receipt

UNINSTALL_KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{{{APP_ID}}}_is1"


def active_path(service):
    return service.backend.home / CONFIG_DIRNAME / "setup-active.json"


def active(service):
    path = active_path(service)
    if not path.exists():
        return None
    row = read_signed_record(service.backend.home / CONFIG_DIRNAME / "approvals", path)
    if row is None:
        raise ManagerError("INVALID_SETUP_PLAN", tr("The installation transaction marker is invalid. Original files were kept.", "インストール処理のマーカーが無効です。元のファイルは保持されています。"))
    return row


def owner_alive(row):
    import psutil
    try:
        process = psutil.Process(row["pid"])
        return process.create_time() == row["created"] and process.exe() == row["executable"]
    except psutil.NoSuchProcess:
        return False


def assert_available(service):
    if getattr(service, "_setup_recovery", False):
        return
    row = active(service)
    if not row:
        return
    import psutil
    if owner_alive(row) and row["pid"] in {os.getpid(), *(proc.pid for proc in psutil.Process().parents())}:
        return
    raise ManagerError("INSTALLER_BUSY" if owner_alive(row) else "SETUP_RECOVERY_REQUIRED",
                       tr("An installation is still pending. Finish it or rerun Actilo Setup to recover. Backup: ", "インストール処理が未完了です。完了するか、Actilo セットアップを再実行してください。バックアップ: ") + row["plan"])


def directory_layout(directory):
    """The product generation that wrote *directory* (the current names win when both exist)."""
    if (directory / CURRENT.bundle_file).is_file() or (directory / CURRENT.executable).is_file():
        return CURRENT
    return LEGACY


def undo_relocation(moved):
    """Rename relocated state directories back; a directory that is no longer there is left alone."""
    for row in reversed(moved):
        old, new = Path(row["from"]), Path(row["to"])
        if new.is_dir() and not old.exists():
            try:
                os.rename(new, old)
            except OSError:
                pass  # The data stays intact under its new name; the journal still records the move.


def relocate_legacy_state(service, registered, stop):
    """Give the pre-1.9.14 state directory its current name before anything reads it.

    Only renames: nothing is copied, merged or deleted. The previous generation's programs are
    stopped first because an open file blocks a directory rename. Returns the moves performed so
    the transaction can undo them. The data directory is never renamed: it may be the install
    directory, or a location the operator chose, and receipts name their layout themselves.
    """
    home, data = service.backend.home, service.backend.data
    pairs = [(home / LEGACY.config_dirname, home / CONFIG_DIRNAME)]
    pairs = [(old, new) for old, new in pairs if old.exists() or old.is_symlink()]
    if not pairs:
        return []
    if (home / LEGACY.config_dirname / "setup-active.json").exists():
        raise ManagerError("SETUP_RECOVERY_REQUIRED", tr("An older installation is still pending. Complete or recover it with its installer. No data was moved.", "旧版のインストール処理が未完了です。旧版のインストーラーで完了または復元してください。データは移動していません。"))
    running = [data / LEGACY.executable]
    if registered:
        running.append(Path(registered["root"]) / LEGACY.executable)
    stop(running)
    moved = []
    try:
        for old, new in pairs:
            status = relocate_directory(old, new)
            if status == "conflict":
                raise ManagerError("STATE_RELOCATION_CONFLICT", tr("Both the old and new data directories contain files. Nothing was moved: {0} and {1}", "旧版と新版のデータフォルダーの両方にファイルがあります。移動していません: {0} と {1}", old, new))
            if status == "moved":
                moved.append({"from": str(old), "to": str(new)})
    except ManagerError:
        undo_relocation(moved)
        raise
    except OSError as exc:
        undo_relocation(moved)
        raise ManagerError("STATE_RELOCATION_FAILED", tr("The old data directory is in use or inaccessible. Close related programs and retry. No files changed.", "旧データフォルダーは使用中かアクセスできません。関連プログラムを閉じて再試行してください。ファイルは変更していません。")) from exc
    return moved


def registered_install(*, allow_missing=False):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, access=winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            values = {}
            for index in range(winreg.QueryInfoKey(key)[1]):
                name, value, kind = winreg.EnumValue(key, index)
                values[name] = {"value": value, "type": kind}
    except FileNotFoundError:
        return None
    def value(name):
        return values.get(name, {}).get("value", "")
    publisher = value("Publisher")
    display_name = str(value("DisplayName"))
    current_owner = publisher == MAINTAINER and display_name.startswith(NAME)
    legacy_owner = publisher == LEGACY_SETUP_PUBLISHER and display_name.startswith(("Windows-MCP", "Windows MCP", NAME))
    if not (current_owner or legacy_owner):
        raise ManagerError("INSTALL_OWNER_UNCONFIRMED", tr("Ownership of the old installation is unclear. No files were removed.", "旧インストールの所有者を確認できません。ファイルは削除していません。"))
    location = Path(value("InstallLocation"))
    if not location.is_absolute():
        raise ManagerError("INVALID_PREVIOUS_INSTALL", tr("The previous installation directory is not an absolute path", "旧インストール先のパスが絶対パスではありません"))
    root = check_path(location)
    if root == Path(root.anchor) or (not allow_missing and not root.is_dir()):
        raise ManagerError("INVALID_PREVIOUS_INSTALL", tr("The previous installation directory is invalid. Its record was kept.", "旧インストール先が無効です。記録は保持されています。"))
    Version(value("DisplayVersion"))
    return {"root": str(root), "version": value("DisplayVersion"), "registry": values}


def legacy_artifacts(service, registered, target):
    """Identify exact old shortcut targets/uninstall records, never filename alone."""
    if not registered:
        return [], []
    import re
    import winreg
    old = check_path(Path(registered["root"]))
    layout = directory_layout(old)
    owned = {str(old / layout.executable).casefold(), str(service.backend.executable).casefold(),
             str(service.backend.data / LEGACY.executable).casefold()}
    files, values = [], []
    from installer.bundle import load, verify
    record = load(old, layout)
    if record:
        verify(old, executable=False, layout=layout)
        files.extend(old / name for name in record["files"] if name != layout.executable)
        files.append(old / layout.bundle_file)
    if old != target:
        files.append(old / layout.executable)
        command = registered.get("registry", {}).get("UninstallString", {}).get("value", "")
        match = re.fullmatch(r'"([^"\r\n]+)"', command)
        if match:
            uninstaller = check_path(Path(match[1]), old)
            if uninstaller.parent == old and re.fullmatch(r"unins[0-9]{3}\.exe", uninstaller.name, re.I):
                files.extend(path for path in (uninstaller, uninstaller.with_suffix(".dat")) if path.is_file())
    home = service.backend.home
    candidates = [home / "Desktop/Windows-MCP.lnk", home / "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Windows-MCP/Windows-MCP.lnk",
                  home / "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Windows-MCP/Uninstall Windows-MCP.lnk"]
    if any(path.is_file() for path in candidates):
        import win32com.client
        import pythoncom
        pythoncom.CoInitialize()
        try:
            shell = win32com.client.Dispatch("WScript.Shell")
            for path in candidates:
                if not path.is_file():
                    continue
                destination = shell.CreateShortcut(str(check_path(path))).TargetPath
                if (str(Path(destination).absolute()).casefold() in owned
                        or (Path(destination).parent == old and re.fullmatch(r"unins[0-9]{3}\.exe", Path(destination).name, re.I))):
                    files.append(path)
        finally:
            pythoncom.CoUninitialize()
    keyname = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, keyname, access=winreg.KEY_READ) as key:
            for name in ("Windows-MCP", "WindowsMCP", "Windows MCP"):
                try:
                    data, kind = winreg.QueryValueEx(key, name)
                    first = re.match(r'^\s*"([^"]+)"|^\s*(\S+)', str(data))
                    if first and str(Path(first[1] or first[2]).absolute()).casefold() in owned:
                        values.append({"key": keyname, "name": name, "value": data, "type": kind})
                except FileNotFoundError:
                    pass
    except FileNotFoundError:
        pass
    return files, values


def remove_registry(values):
    import winreg
    for item in values:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, item["key"], access=winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            if winreg.QueryValueEx(key, item["name"]) != (item["value"], item["type"]):
                raise ManagerError("REGISTRY_CHANGED", tr("A startup shortcut changed after backup. Setup stopped.", "バックアップ後にスタートアップのショートカットが変更されたため、セットアップを中止しました。"))
            winreg.DeleteValue(key, item["name"])


def restore_registry(values):
    import winreg
    conflicts = []
    for item in values:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, item["key"]) as key:
            try:
                current = winreg.QueryValueEx(key, item["name"])
            except FileNotFoundError:
                current = None
            if current is None:
                winreg.SetValueEx(key, item["name"], 0, item["type"], item["value"])
            elif current != (item["value"], item["type"]):
                conflicts.append("registry:" + item["name"])
    return conflicts


def restore_registration(record):
    """Restore only this exact AppId, and only if its current location is ours."""
    previous = record.get("previous_install")
    if previous is False:  # Explicit isolated fixture: no real registry ownership.
        return []
    current = registered_install(allow_missing=True)
    allowed = {str(Path(record["target"]))}
    if previous:
        allowed.add(str(Path(previous["root"])))
    if current and str(Path(current["root"])) not in allowed:
        return ["registry:InstallLocation changed"]
    import winreg
    if previous:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, access=winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as key:
            for name, item in previous["registry"].items():
                winreg.SetValueEx(key, name, 0, item["type"], item["value"])
    elif current:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, access=winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            if winreg.QueryInfoKey(key)[0]:
                return ["registry:unexpected subkeys retained"]
        winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, winreg.KEY_WOW64_64KEY)
    return []


class SetupJournal(Journal):
    def __init__(self, service, paths):
        self.authority = service.backend.home / CONFIG_DIRNAME / "approvals"
        private_directory(self.authority)
        super().__init__(service.backend.data / "setup", "installer", "install", paths)

    def save(self):
        atomic_write(self.root / "manifest.json", json.dumps(sign_record(self.authority, self.record), ensure_ascii=False).encode())

    @classmethod
    def open(cls, service, path):
        path = check_path(path, service.backend.data / "setup/transactions")
        if path.name != "manifest.json" or len(path.parent.name) != 32:
            raise ManagerError("INVALID_SETUP_PLAN", tr("Invalid installation transaction path", "インストール処理のパスが無効です"))
        obj = cls.__new__(cls)
        obj.authority = service.backend.home / CONFIG_DIRNAME / "approvals"
        obj.record = read_signed_record(obj.authority, path)
        if not obj.record or obj.record.get("id") != path.parent.name or obj.record.get("profile_id") != "installer":
            raise ManagerError("INVALID_SETUP_PLAN", tr("Invalid transaction signature. No files were restored or removed.", "処理記録の署名が無効です。ファイルの復元や削除を行っていません。"))
        obj.id, obj.root = path.parent.name, path.parent
        for item in obj.record["files"]:
            check_path(Path(item["path"]))
            if not item["slot"].isdigit():
                raise ManagerError("INVALID_SETUP_PLAN", tr("Invalid backup slot", "バックアップの保存スロットが無効です"))
        return obj


def stop_owned(executables):
    import psutil
    from actilo.infrastructure.execution_security import token_status
    current = token_status()["user_sid"]
    known = {str(check_path(path)).casefold() for path in executables}
    stopped = []
    for proc in psutil.process_iter(["pid", "exe", "create_time"]):
        if proc.pid == os.getpid() or not proc.info["exe"] or str(Path(proc.info["exe"]).absolute()).casefold() not in known:
            continue
        try:
            if token_status(proc.pid)["user_sid"] != current:
                raise ManagerError("OTHER_USER_PROCESS", tr("Another Windows user owns the previous process. Ask that user to close it.", "旧プロセスは別の Windows ユーザーのものです。そのユーザーに終了してもらってください。"))
            # Only exact owned executable paths, never name matching or a client tree.
            stamp = proc.create_time()
            if stamp != proc.info["create_time"]:
                continue
            proc.terminate()
            proc.wait(8)
            stopped.append({"pid": proc.pid, "created": stamp})
        except psutil.NoSuchProcess:
            continue
        except (psutil.AccessDenied, psutil.TimeoutExpired) as exc:
            raise ManagerError("OWNED_PROCESS_BUSY", tr("Setup could not safely stop the old program. Close it and run Setup again.", "旧プログラムを安全に終了できませんでした。閉じてからセットアップを再実行してください。")) from exc
    return stopped


def prepare(service, target, payload, *, registered=None, stop=stop_owned):
    target = check_path(target)
    if target == Path(target.anchor):
        raise ManagerError("INVALID_DIRECTORY", tr("Actilo cannot be installed at the root of a drive", "ドライブのルートにはインストールできません"))
    # An interrupted uninstall can leave our valid AppId with no program folder.
    # Keep the ownership metadata for backup/repair; do not make reinstall impossible.
    registered = registered_install(allow_missing=True) if registered is None else registered
    relocated = relocate_legacy_state(service, registered, stop)
    try:
        return _prepare(service, target, payload, registered, stop, relocated)
    except BaseException:
        undo_relocation(relocated)
        raise


def _prepare(service, target, payload, registered, stop, relocated):
    from installer.bundle import BUNDLE_FILE, load, verify
    bundle = verify(payload.parent)
    files = {target / name: row["sha256"] for name, row in bundle["files"].items()}
    files[target / BUNDLE_FILE] = file_hash(payload.parent / BUNDLE_FILE)
    previous = active(service)
    if previous and not owner_alive(previous):
        service._setup_recovery = True
        try:
            if rollback(service, Path(previous["plan"])):
                raise ManagerError("RECOVERY_REQUIRED", tr("The last installation backup conflicts with current files. Setup stopped.", "前回のインストールのバックアップが現行ファイルと競合するため、セットアップを中止しました。"))
            active_path(service).unlink()
        finally:
            service._setup_recovery = False
    with service.lock():
        managed = [key for key, profile in service.backend.clients.items() if service.detector.receipt(profile) is not None]
        for key in managed:
            state = service.detector.inspect(key)
            if state.status != IntegrationStatus.INSTALLED_MANAGED:
                raise ManagerError("MIGRATION_CONFLICT", tr("Managed configuration was changed. Its original files were kept. Repair this integration first: ", "管理対象の設定が変更されています。元のファイルは保持されています。先に修復してください: ") + state.display_name)
        if managed:
            service.upgrade_targets()  # Unknown shared-runtime references must be reviewed.
        paths = {path for key in managed for path in service.paths(key)} | set(files)
        old_files, old_values = legacy_artifacts(service, registered, target)
        runtime_roots = set()
        data_layout = directory_layout(service.backend.data)
        data_bundle = load(service.backend.data, data_layout) if managed else None
        if data_bundle:
            verify(service.backend.data, layout=data_layout)
            runtime_roots.add(service.backend.data / data_bundle["contents"])
            old_files.extend(service.backend.data / name for name in data_bundle["files"] if name != data_layout.executable)
            old_files.append(service.backend.data / data_layout.bundle_file)
        old_files = list(dict.fromkeys(old_files))
        paths.update(old_files)
        old = Path(registered["root"]) if registered else None
        old_layout = directory_layout(old) if old else CURRENT
        if old:
            paths.add(check_path(old / old_layout.executable))
            old_bundle = load(old, old_layout)
            if old_bundle:
                verify(old, executable=False, layout=old_layout)  # A registered broken core may be repaired.
                runtime_roots.add(old / old_bundle["contents"])
                paths.add(old / old_layout.bundle_file)
        empty_directories = {directory for path in old_files for directory in path.parents
                             if any(directory == root or directory.is_relative_to(root) for root in runtime_roots)}
        for path in files:
            if path.exists() and (old != target and path != service.backend.executable):
                raise ManagerError("UNOWNED_DESTINATION_FILE", tr("The destination exists and is not owned by this installer. It was kept: ", "インストーラーの管理対象外のファイルが既にあります。そのまま保持しました: ") + path.name)
        journal = SetupJournal(service, sorted(paths))
        # Receipts of the previous product generation (no layout field) and of pre-1.7 installs are migrated,
        # never upgraded in place: their entries use other names than the ones installed from now on.
        legacy = [key for key in managed
                  if layout_of_receipt(service.detector.receipt(service.backend.clients[key])) != CURRENT
                  or uses_pre_17_installer(service.detector.inspect(key).detected_version or "0")]
        journal.record.update(target=str(target), managed=managed, legacy=legacy, previous_install=registered,
                              obsolete_files=[str(path) for path in old_files], obsolete_registry=old_values,
                              version=service.manifest["version"], phase="backed_up", payload_sha256=file_hash(payload),
                              relocated=relocated)
        journal.save()
        import psutil
        parent = psutil.Process().parent()
        marker = {"pid": parent.pid, "created": parent.create_time(), "executable": parent.exe(), "plan": str(journal.root / "manifest.json")}
        atomic_write(active_path(service), json.dumps(sign_record(journal.authority, marker)).encode())
        try:
            journal.record["stopped"] = stop([service.backend.executable, service.backend.data / LEGACY.executable,
                                              *([old / old_layout.executable] if old else [])])
            service.backend.on_write = journal.wrote
            for key in legacy:
                result = service.backend.uninstall(service.backend.clients[key])
                if result["retained"]:
                    raise ManagerError("MIGRATION_CONFLICT", tr("Cleanup of legacy components conflicted with existing files and was rolled back", "旧コンポーネントの整理が競合したため、元に戻しました"))
            remove_registry(old_values)
            rows = {item["path"]: item for item in journal.record["files"]}
            candidates = ([service.backend.executable, service.backend.data / LEGACY.executable] if managed else [])
            candidates += [old / old_layout.executable] if old else []
            # Only programs whose before-image the journal holds may be retired.
            binaries = {path for path in candidates if str(path.absolute()) in rows}
            for path in binaries:
                rows[str(path.absolute())]["after"] = None
            journal.save()
            retired = []
            for path in binaries:
                if not path.exists():
                    continue
                if file_hash(path) != rows[str(path.absolute())]["before"]:
                    raise ManagerError("INSTALL_PLAN_CHANGED", tr("The previous executable changed after backup. Migration stopped.", "バックアップ後に以前の実行ファイルが変更されたため、移行を中止しました。"))
                destination = check_path(journal.root / ("retired-" + uuid.uuid4().hex + ".exe"), journal.root)
                try:
                    os.replace(path, destination)
                except OSError as exc:
                    # Install directory (e.g. D:\Actilo) and the journal (user profile) can be on
                    # different volumes, where os.replace fails with WinError 17. A running image can
                    # still be renamed inside its own directory, so retire it there instead.
                    if getattr(exc, "winerror", None) != 17 and exc.errno != errno.EXDEV:
                        raise
                    destination = path.with_name(".retired-" + uuid.uuid4().hex + ".exe")
                    os.replace(path, destination)
                retired.append(destination)
            # Reconnecting clients cannot reopen the old stable path now.
            # Terminate a bounded race with the rename, including its new image path.
            journal.record["stopped"].extend(stop([*binaries, *retired]))
            for path in retired:
                path.unlink(missing_ok=True)
            for path in old_files:
                rows[str(path.absolute())]["after"] = None
            journal.record["state"] = "writing"
            journal.save()
            for path in old_files:
                path.unlink(missing_ok=True)
            # Same-bundle repair must not leave an empty immutable directory:
            # stage_support correctly refuses to trust an incomplete existing one.
            # Only parents of manifest-owned files are considered; rmdir never
            # removes personal files or non-empty unknown subdirectories.
            for directory in sorted(empty_directories, key=lambda value: len(value.parts), reverse=True):
                try:
                    directory.rmdir()
                except FileNotFoundError:
                    pass
                except OSError as exc:
                    if exc.errno not in {errno.ENOTEMPTY, errno.EEXIST}:
                        raise
            # Predict Inno's exact new bytes before it writes; rollback only
            # touches old bytes, these bytes, or a recorded owned mutation.
            for path, fingerprint in files.items():
                rows[str(path.absolute())]["after"] = fingerprint
            journal.record.update(phase="prepared")
            journal.save()
            return journal.root / "manifest.json"
        except Exception:
            restore_registry(old_values)
            if not journal.rollback():
                active_path(service).unlink(missing_ok=True)
            raise
        finally:
            service.backend.on_write = None


def commit(service, path):
    from installer.bundle import verify
    from installer.backend import Configuration, read_file
    journal = SetupJournal.open(service, path)
    if journal.record.get("phase") != "prepared" or journal.record["version"] != service.manifest["version"]:
        raise ManagerError("INVALID_SETUP_STATE", tr("Installation transaction version or phase mismatch", "インストール処理のバージョンまたは段階が一致しません"))
    with service.lock():
        target = Path(journal.record["target"])
        verify(target)
        if file_hash(target / EXECUTABLE) != journal.record["payload_sha256"]:
            raise ManagerError("INSTALL_VERIFY_FAILED", tr("Application executable verification failed", "アプリの実行ファイルを検証できませんでした"))
        service.backend.on_write = journal.wrote
        try:
            for item in journal.record["files"]:
                if file_hash(Path(item["path"])) != item["after"]:
                    raise ManagerError("INSTALL_PLAN_CHANGED", tr("A file changed after backup. The user's changes were kept: ", "バックアップ後にファイルが変更されました。ユーザーの変更は保持しました: ") + Path(item["path"]).name)
            for key in journal.record["legacy"]:
                service.backend.install(service.backend.clients[key])
            # One owned transaction updates all remaining clients too; using
            # the backend here keeps the global preflight rollback snapshots.
            for key in set(journal.record["managed"]) - set(journal.record["legacy"]):
                service.backend.install(service.backend.clients[key])
            # Removing/recreating an unchanged MCP entry can otherwise accumulate
            # blank lines or discard comments inside it. Preserve the exact
            # original client file when its complete semantic document is still
            # identical; a legitimately changed entry or external edit is retained.
            rows = {item["path"]: item for item in journal.record["files"]}
            for key in journal.record["managed"]:
                profile = service.backend.clients[key]
                item = rows[str(profile.config.absolute())]
                if item["before"] is None:
                    continue
                original = check_path(journal.root / item["slot"], journal.root).read_bytes()
                if digest(original) != item["before"]:
                    raise ManagerError("BACKUP_CORRUPT", tr("Client configuration backup verification failed", "クライアント設定のバックアップを検証できませんでした"))
                current = read_file(profile.config)
                if current is None or digest(current) != item["after"]:
                    raise ManagerError("INSTALL_PLAN_CHANGED", tr("Client configuration changed during synchronization and was kept", "同期中にクライアント設定が変わったため、変更を保持しました"))
                previous_config, updated_config = Configuration(profile, original), Configuration(profile, current)
                same_entry = previous_config.get() == updated_config.get()
                previous_config.set(None)
                updated_config.set(None)
                if original != current and same_entry and previous_config.document == updated_config.document:
                    if read_file(profile.config) != current:
                        raise ManagerError("INSTALL_PLAN_CHANGED", tr("Client configuration changed during synchronization and was kept", "同期中にクライアント設定が変わったため、変更を保持しました"))
                    service.backend._write(profile.config, original)
            if journal.record["managed"]:
                result = service._probe()
                if not result.ok:
                    raise ManagerError(result.code, result.message)
            for key in journal.record["managed"]:
                state = service.detector.inspect(key)
                if state.status != IntegrationStatus.INSTALLED_MANAGED or state.detected_version != service.manifest["version"]:
                    raise ManagerError("COMPONENT_SYNC_FAILED", tr("Component consistency verification is incomplete: ", "コンポーネントの整合性の確認が完了していません: ") + key)
            journal.record.update(phase="verified", verified_at=time.time())
            journal.commit()
            active_path(service).unlink(missing_ok=True)
            return {"version": service.manifest["version"], "phase": "committed", "managed": journal.record["managed"], "legacy_cleaned": journal.record["legacy"], "backup": str(journal.root)}
        except Exception:
            conflicts = journal.rollback()
            raise ManagerError("RECOVERY_REQUIRED" if conflicts else "INSTALL_ROLLED_BACK", tr("Installation verification failed. Backup: ", "インストールを検証できませんでした。バックアップ: ") + str(journal.root))
        finally:
            service.backend.on_write = None


def rollback(service, path):
    with service.lock():
        journal = SetupJournal.open(service, path)
        if journal.record["state"] == "committed":
            return []
        conflicts = journal.rollback()
        conflicts.extend(restore_registry(journal.record.get("obsolete_registry", [])))
        conflicts.extend(restore_registration(journal.record))
        relocated = []
        if not conflicts:
            active_path(service).unlink(missing_ok=True)
            relocated = journal.record.get("relocated", [])
    # The maintenance locks live inside the directories being renamed back; an open file blocks that.
    undo_relocation(relocated)
    return conflicts

"""Private storage, bounded file reads, cross-process locks and recoverable journals."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import uuid
import contextvars
from contextlib import contextmanager
from pathlib import Path

from installer.i18n import tr
from installer.backend import atomic_write
from installer.models import ManagerError
from actilo.infrastructure.local_storage import private_directory, FileLock

_hashes = contextvars.ContextVar("installer_operation_hashes", default=None)


def snapshot_cache():
    """Ephemeral observations shared only inside the current maintenance operation."""
    return _hashes.get()


@contextmanager
def hash_snapshot():
    """Share repeated reads within one operation; no persistent trust cache."""
    if _hashes.get() is not None:
        yield
        return
    token = _hashes.set({})
    try:
        yield
    finally:
        _hashes.reset(token)


def file_hash(path: Path) -> str | None:
    path = check_path(path)
    if not path.exists():
        return None
    if not path.is_file():
        raise ManagerError("NOT_A_FILE", tr("The target is not a regular file", "対象が通常のファイルではありません"))
    before = path.stat()
    key = (str(path), before.st_size, before.st_mtime_ns, before.st_ctime_ns, before.st_ino)
    cache = _hashes.get()
    if cache is not None and key in cache:
        return cache[key]
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns, before.st_ctime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_ino):
        raise ManagerError("FILE_CHANGED", tr("The file changed during verification. Check it again.", "検証中にファイルが変わりました。再確認してください。"))
    result = value.hexdigest()
    if cache is not None and len(cache) < 4096:
        cache[key] = result
    return result


def check_path(path: Path, root: Path | None = None) -> Path:
    if ".." in path.parts:
        raise ManagerError("UNSAFE_PATH", tr("The path refers to a parent directory", "パスに親フォルダーへの移動が含まれています"))
    path = path.absolute()
    if os.name == "nt":
        reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
        if path.drive.startswith("\\\\") or any(":" in part or part.endswith((" ", ".")) or part.split(".")[0].upper() in reserved for part in path.parts[1:]):
            raise ManagerError("UNSAFE_PATH", tr("Setup rejects network paths, device names, data streams and ambiguous paths", "ネットワークパス、デバイス名、データストリーム、曖昧なパスはインストールに使用できません"))
    for part in [path, *path.parents]:
        if part.is_symlink() or (hasattr(part, "is_junction") and part.is_junction()):
            raise ManagerError("UNSAFE_PATH", tr("The path contains a symbolic link or directory reparse point", "パスにシンボリックリンクまたはリパースポイントが含まれています"))
    if root is not None and not path.is_relative_to(root.absolute()):
        raise ManagerError("PATH_OUTSIDE_SCOPE", tr("The path is outside the allowed directory", "パスが許可されたフォルダーの外にあります"))
    return path


class ProcessLock(FileLock):
    def __enter__(self):
        check_path(self.path)
        try:
            return super().__enter__()
        except BlockingIOError as exc:
            raise ManagerError("INSTALLER_BUSY", tr("Another maintenance operation is in progress. Try again later.", "別のメンテナンス処理が進行中です。後で再試行してください。")) from exc


class Journal:
    """Persist before-images before mutation, plus hashes of exact writes we own."""

    def __init__(self, data: Path, profile_id: str, operation: str, paths: list[Path]):
        self.id = uuid.uuid4().hex
        self.root = data / "transactions" / self.id
        private_directory(self.root)
        self.record = {"schema": 1, "id": self.id, "profile_id": profile_id, "operation": operation, "time": time.time(), "state": "prepared", "files": []}
        for index, path in enumerate(dict.fromkeys(paths)):
            check_path(path)
            before = file_hash(path)
            if before is not None:
                shutil.copyfile(path, self.root / str(index))
                if file_hash(self.root / str(index)) != before:
                    raise ManagerError("BACKUP_VERIFY_FAILED", tr("Backup verification failed. No changes were made.", "バックアップの検証に失敗したため、変更を行いませんでした。"))
            self.record["files"].append({"path": str(path.absolute()), "before": before, "after": before, "slot": str(index)})
        self.save()

    def save(self):
        atomic_write(self.root / "manifest.json", json.dumps(self.record, ensure_ascii=False, indent=2).encode("utf-8"))

    def wrote(self, path: Path, expected_hash: str | None) -> None:
        for row in self.record["files"]:
            if row["path"] == str(path.absolute()):
                row["after"] = expected_hash
                self.record["state"] = "writing"
                self.save()
                return
        raise ManagerError("UNPLANNED_WRITE", tr("The operation tried to write a file without a backup", "バックアップがないファイルへの書き込みを検出しました"))

    def commit(self) -> None:
        self.record["state"] = "committed"
        self.save()

    @classmethod
    def load(cls, data: Path, transaction_id: str, allowed: set[Path]):
        if len(transaction_id) != 32 or any(ch not in "0123456789abcdef" for ch in transaction_id):
            raise ManagerError("INVALID_TRANSACTION", tr("Invalid transaction ID", "処理 ID が無効です"))
        obj = cls.__new__(cls)
        obj.id, obj.root = transaction_id, check_path(data / "transactions" / transaction_id, data / "transactions")
        obj.record = json.loads((obj.root / "manifest.json").read_text(encoding="utf-8"))
        if obj.record["id"] != transaction_id:
            raise ManagerError("INVALID_TRANSACTION", tr("Transaction identity mismatch", "処理記録の識別情報が一致しません"))
        normalized = {str(p.absolute()) for p in allowed}
        for row in obj.record["files"]:
            if row["path"] not in normalized or not row["slot"].isdigit():
                raise ManagerError("UNSAFE_TRANSACTION", tr("A transaction or backup path is outside the managed area", "処理またはバックアップのパスが管理範囲外です"))
            check_path(Path(row["path"]))
            check_path(obj.root / row["slot"], obj.root)
        return obj

    def rollback(self, *, protected: set[Path] | None = None) -> list[str]:
        conflicts = []
        for row in reversed(self.record["files"]):
            path = check_path(Path(row["path"]))
            actual = file_hash(path)
            if actual == row["before"]:
                continue
            if protected and path in protected:
                conflicts.append(path.name)
                continue
            if actual != row["after"]:
                conflicts.append(path.name)
                continue
            try:
                if row["before"] is None:
                    path.unlink(missing_ok=True)
                else:
                    source = check_path(self.root / row["slot"], self.root)
                    if file_hash(source) != row["before"]:
                        raise ManagerError("BACKUP_CORRUPT", tr("Backup hash mismatch", "バックアップのハッシュが一致しません"))
                    path.parent.mkdir(parents=True, exist_ok=True)
                    check_path(path)
                    staged = path.with_name(".mcp-restore-" + uuid.uuid4().hex)
                    shutil.copyfile(source, staged)
                    try:
                        os.replace(staged, path)
                    finally:
                        staged.unlink(missing_ok=True)
            except OSError:
                conflicts.append(path.name)
        self.record["state"] = "recovery_required" if conflicts else "rolled_back"
        self.record["conflicts"] = conflicts
        self.save()
        return conflicts

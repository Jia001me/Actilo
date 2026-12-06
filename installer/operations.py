"""One owned installation engine: guarded entry points, plans, journals and rollback."""

from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
from contextlib import contextmanager
from pathlib import Path

from installer.i18n import tr
from installer.backend import Configuration, Installer, atomic_write, digest as content_digest, read_file
from actilo.product import CURRENT, layout_of_receipt
from installer.detection import TargetDetector
from installer.diagnostics import EventLog
from installer.health import HealthChecker
from installer.models import IntegrationStatus as Status, ManagerError
from installer.storage import Journal, ProcessLock, check_path, file_hash, private_directory, hash_snapshot
from actilo.infrastructure.runtime_paths import CONFIG_DIRNAME


def plan_hash(plan: dict) -> str:
    value = {key: item for key, item in plan.items() if key != "digest"}
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class InstallerService:
    def __init__(self, backend: Installer, manifest: dict, *, discovery=None, log=None, health=None):
        self.backend, self.manifest = backend, manifest
        backend.version = manifest["version"]
        self.detector = TargetDetector(backend, discovery, current_version=manifest["version"])
        self.log = log or EventLog(backend.data, backend.home, manifest["version"])
        self.health = health or HealthChecker(manifest)
        self.health_results = {}
        self.progress = None
        self._install_cancel = None
        self._install_batch = None

    def _check_install_cancel(self):
        if self._install_cancel is not None and self._install_cancel.is_set():
            raise ManagerError("INSTALL_CANCELLED", tr("Installation rollback requested", "インストールの取り消しを要求しました"))

    def _rollback_install(self, journal):
        from installer.bundle import BUNDLE_FILE
        keys = journal.record.get("profiles") or [journal.record["profile_id"]]
        # A configuration edited by another program may still need our runtime.
        configs = {row["path"]: row for row in journal.record["files"]}
        changing = {key for key in keys if file_hash(self.backend.clients[key].config) in {configs[str(self.backend.clients[key].config)]["before"], configs[str(self.backend.clients[key].config)]["after"]}}
        references, unknown = self._references()
        protected = {self.backend.executable, self.backend.data / BUNDLE_FILE} if set(references) - changing or unknown else set()
        return journal.rollback(protected=protected)

    def report(self, fraction, message):
        if self.progress:
            self.progress(fraction, message)

    @contextmanager
    def lock(self):
        from installer.migration import assert_available
        assert_available(self)
        private_directory(self.backend.data)
        authority = self.backend.home / CONFIG_DIRNAME
        private_directory(authority)
        # The home lock also protects client configs when two processes have
        # different data-directory preferences. Always acquire in this order.
        with ProcessLock(authority / "maintenance.lock"):
            assert_available(self)
            with ProcessLock(self.backend.data / "locks" / "maintenance.lock"):
                with hash_snapshot():
                    yield

    def paths(self, key: str) -> list[Path]:
        from installer.bundle import BUNDLE_FILE
        profile = self.backend.clients[key]
        paths = [profile.config, self.backend.receipt_path(profile), self.backend.executable, self.backend.data / BUNDLE_FILE]
        relative = {path.relative_to(self.backend.skill).as_posix() for path in self.backend.skill.rglob("*") if path.is_file()}
        receipt = self.detector.receipt(profile)
        # A receipt from before 1.9.14 owns files under the previous server name and runtime names.
        layout = layout_of_receipt(receipt) if receipt else CURRENT
        owned = set(receipt["files"]) if receipt else set()
        if layout != CURRENT:
            paths.extend([self.backend.data / layout.executable, self.backend.data / layout.bundle_file])
            paths.extend(check_path(profile.skill_root / layout.server / name, profile.skill_root / layout.server) for name in owned)
        else:
            relative |= owned
        paths.extend(check_path(profile.skill_root / CURRENT.server / name, profile.skill_root / CURRENT.server) for name in relative)
        return paths

    def inspect_all(self):
        if hasattr(self.detector.discovery, "refresh"):
            self.detector.discovery.refresh()
        states = {}
        with hash_snapshot():
            for index, key in enumerate(self.backend.clients):
                states[key] = self.detector.inspect(key)
                self.report((index + 1) / len(self.backend.clients), tr("Checked {0}", "{0} を確認しました", states[key].display_name))
        return states

    def synchronize_installed(self):
        """A new manager reconciles only intact, already-owned integrations.

        First-time installs stay explicit. User-modified or external entries are
        never silently adopted or overwritten, and a failed upgrade rolls back.
        """
        with self.lock(), hash_snapshot():
            managed = [key for key, profile in self.backend.clients.items() if self.detector.receipt(profile) is not None]
            if not managed:
                return []
            states = {key: self.detector.inspect(key) for key in managed}
            required = any(state.detected_version != self.manifest["version"] for state in states.values())
            required |= file_hash(self.backend.executable) != file_hash(self.backend.source_executable)
            if not required:
                return []
            changed = [state.display_name for state in states.values() if state.status != Status.INSTALLED_MANAGED]
            if changed:
                raise ManagerError("AUTO_SYNC_CONFLICT", tr("Kept changed integrations. Review them in Smart repair: ", "変更済みの連携を保持しました。スマート修復で確認してください: ") + "、".join(changed))
            self.report(0.05, tr("Synchronizing the installed Skill and MCP with the application", "インストール済みの Skill と MCP をアプリと同期しています"))
            return self._upgrade(self.upgrade_targets())

    def _guard(self, key: str, operation: str):
        state = self.detector.inspect(key)
        if operation == "install" and not state.install_eligible:
            raise ManagerError("INSTALL_REJECTED", tr("{0}: {1}. Duplicate installs and overwrites are blocked.", "{0}: {1}。再インストールや上書きはできません。", state.display_name, state.label))
        if operation in {"repair", "uninstall", "upgrade"} and not state.receipt_valid:
            raise ManagerError("NOT_MANAGED", tr("Automatic changes require a valid managed receipt", "自動変更には有効な連携記録が必要です"))
        if operation == "adopt" and state.status != Status.EXTERNAL:
            raise ManagerError("ADOPTION_REJECTED", tr("The target changed. Preview adoption again.", "対象が変わりました。引き継ぎのプレビューを確認し直してください。"))
        if state.status == Status.UNKNOWN:
            raise ManagerError("STATE_UNKNOWN", tr("The target state could not be verified. No changes were made.", "対象の状態を確認できなかったため、変更を行いませんでした。"))
        # Validate all paths and backup pointers before preparing any mutation.
        self.paths(key)
        if operation in {"install", "repair", "adopt"} and self.backend.executable.exists() and file_hash(self.backend.executable) != file_hash(self.backend.source_executable):
            references, unknown = self._references()
            if set(references) - {key} or unknown:
                raise ManagerError("SHARED_UPGRADE_REQUIRED", tr("The shared runtime needs to synchronize first. Reopen the manager to complete the sync.", "共有ランタイムの同期が必要です。管理画面を開き直して同期を完了してください。"))
        return state

    def preview(self, operation: str, ids: list[str]) -> dict:
        if not ids or len(ids) != len(set(ids)) or any(key not in self.backend.clients for key in ids):
            raise ManagerError("INVALID_TARGETS", tr("Select valid, distinct targets", "有効な対象を重複なく選択してください"))
        rows = []
        for key in ids:
            state = self.detector.inspect(key)
            profile = self.backend.clients[key]
            config = Configuration(profile, read_file(profile.config))
            paths = self.paths(key)
            rows.append({"id": key, "name": state.display_name, "status": state.status.value, "receipt_valid": state.receipt_valid, "config": str(profile.config), "skill": str(state.skill_path), "entry": self.log.redactor.clean(config.get()), "fingerprints": {str(path): file_hash(path) for path in paths}})
            self.report(len(rows) / len(ids), tr("Verified the preview fingerprint for {0}", "{0} のプレビューのハッシュを検証しました", state.display_name))
        plan = {"operation": operation, "targets": rows, "runtime": str(self.backend.executable), "runtime_retention": tr("Keep files with existing or unknown references. Clean up only unreferenced files that can be safely removed.", "既存または不明な参照があるファイルを保持します。参照がなく、安全に削除できるファイルだけを整理します。"), "version": self.manifest["version"]}
        plan["digest"] = plan_hash(plan)
        return plan

    def _confirm_plan(self, operation, ids, digest):
        plan = self.preview(operation, ids)
        if not digest or plan["digest"] != digest:
            raise ManagerError("PLAN_CHANGED", tr("The target changed after preview. Preview it again and confirm.", "プレビュー後に対象が変わりました。プレビューし直してから確認してください。"))
        return plan

    def _probe(self, progress=None):
        async def probe():
            work = self.health.probe(self.backend.executable, progress=progress) if isinstance(self.health, HealthChecker) else self.health.probe(self.backend.executable)
            task = asyncio.create_task(work)
            try:
                while not task.done():
                    await asyncio.wait({task}, timeout=0.1)
                    self._check_install_cancel()
                self._check_install_cancel()
                return await task
            finally:
                if not task.done():
                    task.cancel()
                # Always close our own probe transport before restoring its EXE.
                await asyncio.gather(task, return_exceptions=True)
        return asyncio.run(probe())

    def verify(self, key: str, *, progress=None):
        state = self.detector.inspect(key)
        if not state.receipt_valid or not state.runtime_present or state.status != Status.INSTALLED_MANAGED:
            raise ManagerError("UNTRUSTED_RUNTIME", tr("Check or repair the managed runtime first. No external executable was started.", "管理対象ランタイムを確認または修復してください。外部の実行ファイルは起動していません。"))
        self.log.emit("verify", tr("Performing the MCP stdio handshake", "MCP stdio のハンドシェイクを実行しています"), target_id=key)
        result = self._probe(progress or self.report)
        self.health_results[key] = result.to_dict()
        self.log.emit("verify", result.message, level="SUCCESS" if result.ok else "ERROR", error_code=None if result.ok else result.code, target_id=key, tool_count=result.tool_count, checked_at=result.checked_at, server_version=result.server_version)
        return result

    def upgrade_targets(self):
        references, unknown = self._references()
        managed = [key for key in self.backend.clients if self.detector.inspect(key).receipt_valid]
        if unknown or set(references) - set(managed):
            raise ManagerError("EXTERNAL_RUNTIME_REFERENCE", tr("The shared runtime has external or unknown references. Review the external configurations before upgrading.", "共有ランタイムに外部または不明な参照があります。更新する前に外部の設定を確認してください。"))
        return managed

    def _upgrade(self, ids):
        if set(ids) != set(self.upgrade_targets()):
            raise ManagerError("SHARED_UPGRADE_REQUIRED", tr("Upgrade all managed integrations that use this shared runtime together", "共有ランタイムを使うすべての管理対象の連携をまとめて更新してください"))
        paths = set()
        for key in ids:
            self._guard(key, "upgrade")
            paths.update(self.paths(key))
        journal = Journal(self.backend.data, ids[0], "upgrade", sorted(paths))
        journal.record["profiles"] = list(ids)
        journal.save()
        self.backend.on_write = journal.wrote
        self.backend.emit = lambda phase, message: self.log.emit(phase, message, transaction_id=journal.id)
        self.health_results.clear()
        try:
            self.report(0.15, tr("Upgrade snapshot created", "更新用のスナップショットを作成しました"))
            for index, key in enumerate(ids):
                profile = self.backend.clients[key]
                receipt = self.detector.receipt(profile)
                if receipt and layout_of_receipt(receipt) != CURRENT:
                    # Entries of the previous product generation (before 1.9.14) are removed by their own
                    # names first; installing over them would leave a duplicate server entry behind.
                    if self.backend.uninstall(profile)["retained"]:
                        raise ManagerError("MIGRATION_CONFLICT", tr("Cleanup of legacy components conflicted with existing files and was rolled back", "旧コンポーネントの整理が競合したため、元に戻しました"))
                self.backend.install(profile)
                self.report(0.15 + 0.55 * (index + 1) / len(ids), tr("Managed files updated. Verifying the live connection.", "管理対象ファイルを更新しました。実際の接続を検証しています。"))
            checked = self._probe(lambda fraction, message: self.report(0.7 + 0.2 * fraction, message))
            if not checked.ok:
                raise ManagerError(checked.code, checked.message)
            for key in ids:
                if self.detector.inspect(key).status != Status.INSTALLED_MANAGED:
                    raise ManagerError("POSTCONDITION_FAILED", tr("Post-upgrade integrity check failed", "更新後の整合性チェックに失敗しました"))
                self.health_results[key] = checked.to_dict()
            journal.commit()
            self.report(1, tr("Shared service upgrade committed", "共有サービスの更新を確定しました"))
            self.log.emit("upgrade", tr("The shared runtime and all managed integrations were upgraded. The live connection passed verification.", "共有ランタイムと管理対象の連携をまとめて更新し、実際の接続を検証しました。"), level="SUCCESS", transaction_id=journal.id)
            return [{"id": key, "ok": True, "transaction_id": journal.id} for key in ids]
        except Exception as exc:
            self.health_results.clear()
            conflicts = journal.rollback()
            raise ManagerError("RECOVERY_REQUIRED" if conflicts else "UPGRADE_ROLLED_BACK", str(exc)) from exc
        finally:
            self.backend.on_write = self.backend.emit = None

    def _transaction(self, key: str, operation: str, *, index=0, total=1):
        def progress(fraction, message):
            self.report((index + fraction) / total, message)
        state = self._guard(key, operation)
        progress(0.08, tr("{0}: preflight passed", "{0}: 事前確認に成功しました", state.display_name))
        profile = self.backend.clients[key]
        self.log.emit("preflight", tr("Starting {0} for {1}", "{1} の処理を開始します ({0})", operation, state.display_name), target_id=key)
        free = shutil.disk_usage(self.backend.data).free
        if free < self.backend.source_executable.stat().st_size * 3 + 10 * 1024 * 1024:
            raise ManagerError("INSUFFICIENT_DISK", tr("Insufficient space for staging, backup and rollback", "一時ファイル、バックアップ、復元に必要な空き容量が不足しています"))
        journal = Journal(self.backend.data, key, operation, self.paths(key))
        batch = self._install_batch
        if batch is not None:
            journal.record["batch_id"] = batch.id
            journal.save()
        progress(0.2, tr("Saved and verified a complete snapshot", "完全なスナップショットを保存して検証しました"))
        self.log.emit("backup", tr("Saved and verified a complete snapshot", "完全なスナップショットを保存して検証しました"), level="SUCCESS", target_id=key, transaction_id=journal.id)
        def wrote(path, expected_hash):
            journal.wrote(path, expected_hash)
            if batch is not None:
                batch.wrote(path, expected_hash)
        self.backend.on_write = wrote
        self.health_results.clear()
        def emit(phase, message):
            self.log.emit(phase, message, target_id=key, transaction_id=journal.id)
            self._check_install_cancel()
        self.backend.emit = emit
        try:
            self._check_install_cancel()
            if operation == "uninstall":
                result = self.backend.uninstall(profile)
                progress(0.7, tr("Managed integrations updated. Checking shared references.", "管理対象の連携を処理しました。共有参照を確認しています。"))
                for message in result["retained"]:
                    self.log.emit("uninstall", message, level="WARNING", target_id=key, transaction_id=journal.id)
                self._cleanup_runtime(journal)
            else:
                result = self.backend.install(profile)
                progress(0.7, tr("Files written and verified. Waiting for the MCP handshake.", "ファイルの書き込みと検証が完了しました。MCP のハンドシェイクを待っています。"))
                checked = self._probe(lambda fraction, message: progress(0.7 + 0.2 * fraction, message))
                progress(0.9, tr("MCP handshake received. Checking the installation result.", "MCP ハンドシェイクを受信しました。インストール結果を確認しています。"))
                self.health_results[key] = checked.to_dict()
                self.log.emit("verify", checked.message, level="SUCCESS" if checked.ok else "ERROR", target_id=key, transaction_id=journal.id, error_code=None if checked.ok else checked.code, tool_count=checked.tool_count)
                if not checked.ok:
                    raise ManagerError(checked.code, checked.message)
                installed = self.detector.inspect(key)
                if installed.status != Status.INSTALLED_MANAGED:
                    raise ManagerError("POSTCONDITION_FAILED", tr("The post-installation integrity check failed", "インストール後の整合性チェックに失敗しました"))
            self._check_install_cancel()
            journal.commit()
            progress(1, tr("Transaction committed", "処理を確定しました"))
            self.log.emit("commit", tr("Operation committed", "操作を確定しました") if not result.get("retained") else tr("Partial uninstall complete. User changes were kept.", "一部の連携を解除しました。ユーザーの変更は保持されています。"), level="SUCCESS" if not result.get("retained") else "WARNING", target_id=key, transaction_id=journal.id)
            return {"id": key, "ok": not result.get("retained"), "transaction_id": journal.id, **result}
        except Exception as exc:
            self.health_results.clear()
            conflicts = self._rollback_install(journal) if batch is not None else journal.rollback()
            code = "RECOVERY_REQUIRED" if conflicts else getattr(exc, "code", "OPERATION_FAILED")
            self.log.emit("rollback", tr("Rollback needs manual attention", "手動での復元が必要です") if conflicts else tr("The operation failed. Managed changes were rolled back.", "操作が失敗したため、管理対象の変更を元に戻しました。"), level="ERROR", error_code=code, target_id=key, transaction_id=journal.id, detail=str(exc), conflicts=conflicts)
            raise ManagerError(code, str(exc)) from exc
        finally:
            self.backend.on_write = self.backend.emit = None

    def install_targets(self, ids: list[str], emit=None, *, digest=None, cancel=None):
        if not ids or len(ids) != len(set(ids)):
            raise ManagerError("INVALID_TARGETS", tr("Select valid, distinct targets", "有効な対象を重複なく選択してください"))
        results = []
        with self.lock():
            if hasattr(self.detector.discovery, "refresh"):
                self.detector.discovery.refresh()
            if digest is not None:
                self._confirm_plan("install", ids, digest)
            # No writes if any requested target is already installed/ineligible.
            for key in ids:
                if key not in self.backend.clients:
                    raise ManagerError("INVALID_TARGETS", tr("The target does not exist", "対象がありません"))
                self._guard(key, "install")
            batch = Journal(self.backend.data, ids[0], "install_batch", list(dict.fromkeys(path for key in ids for path in self.paths(key))))
            batch.record["profiles"] = list(ids)
            batch.save()
            self._install_cancel, self._install_batch = cancel, batch
            try:
                self._check_install_cancel()
                for index, key in enumerate(ids):
                    try:
                        results.append(self._transaction(key, "install", index=index, total=len(ids)))
                    except ManagerError as exc:
                        results.append({"id": key, "ok": False, "error_code": exc.code, "message": str(exc)})
                    self._check_install_cancel()
                if any(row["ok"] for row in results):
                    batch.commit()
                else:
                    self._rollback_install(batch)
                self._check_install_cancel()
            except Exception as exc:
                self.health_results.clear()
                conflicts = self._rollback_install(batch)
                code = "RECOVERY_REQUIRED" if conflicts else getattr(exc, "code", "INSTALL_ROLLED_BACK")
                self.log.emit("undo", tr("Installation fully undone", "インストールを完全に取り消しました") if not conflicts else tr("Some items could not be restored. The remaining files were kept.", "一部の項目を復元できませんでした。残りのファイルは保持しています。"), level="SUCCESS" if not conflicts else "ERROR", error_code=code, transaction_id=batch.id, conflicts=conflicts)
                results = [{"id": key, "ok": False, "cancelled": code == "INSTALL_CANCELLED", "error_code": code, "message": tr("Undone. The original state was restored.", "取り消してインストール前の状態に戻しました。") if not conflicts else tr("Undo is incomplete. See Configuration and recovery.", "取り消しが完了していません。「設定と復元」で確認してください。"), "conflicts": conflicts} for key in ids]
            finally:
                self._install_cancel = self._install_batch = None
            for row in results:
                row["batch_id"] = batch.id
        if emit:
            emit(results)
        return results

    def apply_plan(self, operation: str, ids: list[str], digest: str):
        if operation not in {"uninstall", "repair", "adopt", "upgrade"}:
            raise ManagerError("INVALID_OPERATION", tr("Unknown maintenance operation", "不明なメンテナンス操作です"))
        results = []
        with self.lock():
            self._confirm_plan(operation, ids, digest)
            if operation == "upgrade":
                return self._upgrade(ids)
            for index, key in enumerate(ids):
                try:
                    results.append(self._transaction(key, operation, index=index, total=len(ids)))
                except ManagerError as exc:
                    results.append({"id": key, "ok": False, "error_code": exc.code, "message": str(exc)})
        return results

    def _references(self) -> tuple[list[str], list[str]]:
        references, unknown = [], []
        needle = str(self.backend.executable).replace("\\", "/").casefold()
        for key, profile in self.backend.clients.items():
            try:
                config = Configuration(profile, read_file(profile.config))
                text = json.dumps(config.document, ensure_ascii=False).replace("\\\\", "/").replace("\\", "/").casefold()
                if needle in text:
                    references.append(key)
            except (ValueError, OSError, TypeError):
                unknown.append(key)
        # Receipts at old custom locations may still reference this shared runtime.
        for path in (self.backend.data / "receipts").glob("*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
                if row.get("mcp") and str(row.get("config_path")) not in {str(p.config) for p in self.backend.clients.values()}:
                    unknown.append(path.stem)
            except (ValueError, OSError):
                unknown.append(path.stem)
        return references, unknown

    def _cleanup_runtime(self, journal):
        from installer.bundle import BUNDLE_FILE
        references, unknown = self._references()
        if references or unknown:
            self.log.emit("cleanup", tr("Kept the shared runtime because it still has references or its state is unknown", "参照が残っているか状態が不明なため、共有ランタイムを保持しました"), level="INFO", references=references, unknown=unknown)
            return
        if self.backend.executable.exists():
            journal.wrote(self.backend.executable, None)
            try:
                self.backend.executable.unlink()
                if (self.backend.data / BUNDLE_FILE).exists():
                    journal.wrote(self.backend.data / BUNDLE_FILE, None)
                    (self.backend.data / BUNDLE_FILE).unlink()
                self.log.emit("cleanup", tr("Removed the shared runtime with no known references", "参照のない共有ランタイムを整理しました"), level="SUCCESS")
            except PermissionError:
                atomic_write(self.backend.data / "cleanup-pending.json", json.dumps({"path": str(self.backend.executable), "hash": file_hash(self.backend.executable)}).encode())
                self.log.emit("cleanup", tr("The runtime is in use. Cleanup was deferred.", "ランタイムは使用中です。後で整理します。"), level="WARNING")

    def backup(self, ids: list[str]):
        snapshots = []
        with self.lock():
            for key in ids:
                journal = Journal(self.backend.data, key, "backup", self.paths(key))
                journal.commit()
                snapshots.append(journal.id)
                self.report(len(snapshots) / len(ids), tr("Backup created and committed", "バックアップを作成して確定しました"))
                self.log.emit("backup", tr("Configuration and managed files were snapshotted", "設定と管理対象ファイルのスナップショットを作成しました"), level="SUCCESS", target_id=key, transaction_id=journal.id)
        return snapshots

    def backups(self):
        rows = []
        for path in (self.backend.data / "transactions").glob("*/manifest.json"):
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
                rows.append({name: value.get(name) for name in ("id", "profile_id", "profiles", "operation", "time", "state", "batch_id")})
            except (ValueError, OSError):
                continue
        return sorted(rows, key=lambda item: item.get("time", 0), reverse=True)

    def latest_install(self):
        return next((row["id"] for row in self.backups() if row["operation"] == "install_batch" and row["state"] == "committed"), None)

    def _install_journal(self, transaction_id):
        raw = next((row for row in self.backups() if row["id"] == transaction_id), None)
        if not raw or raw["operation"] != "install_batch" or raw["state"] != "committed":
            raise ManagerError("NO_INSTALL_TO_UNDO", tr("The installation was already undone or has no receipt to undo", "取り消し済みか、取り消し可能な連携記録がありません"))
        keys = raw.get("profiles") or [raw["profile_id"]]
        if any(key not in self.backend.clients for key in keys):
            raise ManagerError("INVALID_TARGETS", tr("The installation receipt contains an invalid target", "インストール記録の対象が無効です"))
        allowed = {path for key in keys for path in self.paths(key)}
        return Journal.load(self.backend.data, transaction_id, allowed), keys

    def preview_undo_install(self, transaction_id):
        journal, keys = self._install_journal(transaction_id)
        files, conflicts = {}, []
        for item in journal.record["files"]:
            path = Path(item["path"])
            actual = file_hash(path)
            files[str(path)] = {"current": actual, "before": item["before"], "after": item["after"]}
            if actual not in {item["before"], item["after"]}:
                conflicts.append(str(path))
            if item["before"] is not None and file_hash(journal.root / item["slot"]) != item["before"]:
                raise ManagerError("BACKUP_CORRUPT", tr("The pre-installation backup failed verification. Undo was skipped.", "インストール前のバックアップを検証できなかったため、取り消しを行いませんでした。"))
            if path == self.backend.executable and actual != item["before"]:
                references, unknown = self._references()
                if set(references) - set(keys) or unknown:
                    conflicts.append(tr("Other integrations use the shared service", "共有サービスは他の連携でも使用されています"))
        plan = {"operation": "undo_install", "id": transaction_id, "profiles": keys, "files": files, "conflicts": conflicts}
        plan["digest"] = plan_hash(plan)
        return plan

    def undo_install(self, transaction_id, digest):
        with self.lock():
            plan = self.preview_undo_install(transaction_id)
            if plan["digest"] != digest:
                raise ManagerError("PLAN_CHANGED", tr("Files changed after the undo preview. Preview again.", "取り消しのプレビュー後にファイルが変わりました。プレビューし直してください。"))
            if plan["conflicts"]:
                raise ManagerError("UNDO_CONFLICT", tr("Files changed after installation. Undo was skipped. Review the changed files.", "インストール後にファイルが変更されました。取り消しを行わなかったため、変更したファイルを確認してください。"))
            journal, keys = self._install_journal(transaction_id)
            self.report(0.3, tr("Verified the pre-installation snapshot. Undoing the installation.", "インストール前のスナップショットを検証し、取り消しています。"))
            conflicts = self._rollback_install(journal)
            self.health_results.clear()
            self.report(1, tr("Installation undone", "インストールを取り消しました") if not conflicts else tr("Some files still need restoration", "一部のファイルは復元が必要です"))
            self.log.emit("undo", tr("Installation fully undone", "インストールを完全に取り消しました") if not conflicts else tr("Undo is incomplete because files are in use or have changed", "ファイルが使用中か変更済みのため、取り消しが完了していません"), level="SUCCESS" if not conflicts else "ERROR", transaction_id=transaction_id, conflicts=conflicts)
            return [{"id": key, "ok": not conflicts, "message": tr("Pre-installation state restored", "インストール前の状態に戻しました") if not conflicts else tr("Undo is incomplete. See Configuration and recovery.", "取り消しが完了していません。「設定と復元」で確認してください。"), "conflicts": conflicts} for key in keys]

    def preview_restore(self, transaction_id: str, profile_id: str | None = None):
        raw = next((row for row in self.backups() if row["id"] == transaction_id), None)
        if not raw or raw["profile_id"] not in self.backend.clients:
            raise ManagerError("INVALID_TRANSACTION", tr("No restorable target found", "復元できる対象が見つかりません"))
        permitted = raw.get("profiles") or [raw["profile_id"]]
        key = profile_id or raw["profile_id"]
        if key not in permitted or any(item not in self.backend.clients for item in permitted):
            raise ManagerError("INVALID_TARGETS", tr("The backup does not include this target", "バックアップにこの対象が含まれていません"))
        allowed = {path for item in permitted for path in self.paths(item)}
        journal = Journal.load(self.backend.data, transaction_id, allowed)
        profile = self.backend.clients[key]
        row = next(item for item in journal.record["files"] if item["path"] == str(profile.config))
        original = (journal.root / row["slot"]).read_bytes() if row["before"] else None
        if row["before"] and content_digest(original) != row["before"]:
            raise ManagerError("BACKUP_CORRUPT", tr("Backup hashes differ. Restore was skipped.", "バックアップのハッシュが一致しないため、復元を行いませんでした。"))
        before = Configuration(profile, original).get()
        current = Configuration(profile, read_file(profile.config)).get()
        plan = {"operation": "restore_config", "id": transaction_id, "target": key, "path": str(profile.config), "current_hash": file_hash(profile.config), "current_entry": self.log.redactor.clean(current), "restore_entry": self.log.redactor.clean(before), "scope": tr("Restore this integration's MCP entry and keep the current Skill and other settings", "この連携の MCP エントリーだけを復元し、現在の Skill と他の設定を保持します")}
        plan["digest"] = plan_hash(plan)
        return plan

    def restore(self, transaction_id: str, digest: str, profile_id: str | None = None):
        with self.lock():
            plan = self.preview_restore(transaction_id, profile_id)
            if plan["digest"] != digest:
                raise ManagerError("PLAN_CHANGED", tr("The configuration changed after restore preview", "復元のプレビュー後に設定が変わりました"))
            key = plan["target"]
            profile = self.backend.clients[key]
            raw = next(row for row in self.backups() if row["id"] == transaction_id)
            allowed = {path for item in (raw.get("profiles") or [key]) for path in self.paths(item)}
            old = Journal.load(self.backend.data, transaction_id, allowed)
            row = next(item for item in old.record["files"] if item["path"] == str(profile.config))
            content = (old.root / row["slot"]).read_bytes() if row["before"] else None
            if row["before"] and content_digest(content) != row["before"]:
                raise ManagerError("BACKUP_CORRUPT", tr("Backup hash mismatch", "バックアップのハッシュが一致しません"))
            current_bytes = read_file(profile.config)
            config = Configuration(profile, current_bytes)
            config.set(Configuration(profile, content).get())
            journal = Journal(self.backend.data, key, "restore", [profile.config])
            encoded = config.encode()
            if read_file(profile.config) != current_bytes:
                raise ManagerError("CONCURRENT_CHANGE", tr("Another program changed the configuration during restore", "復元中に別のプログラムが設定を変更しました"))
            journal.wrote(profile.config, content_digest(encoded))
            atomic_write(profile.config, encoded)
            journal.commit()
            self.health_results.clear()
            self.log.emit("restore", tr("Restored the Actilo configuration entry. Detect the state again.", "Actilo の設定を復元しました。状態を再検出してください。"), level="SUCCESS", target_id=key, transaction_id=journal.id)

    def recover(self, transaction_id: str):
        raw = next((row for row in self.backups() if row["id"] == transaction_id), None)
        if not raw or raw["state"] not in {"prepared", "writing", "recovery_required"}:
            raise ManagerError("INVALID_TRANSACTION", tr("This transaction does not require crash recovery", "この処理にクラッシュ後の復元は不要です"))
        with self.lock():
            allowed = set()
            for key in self.backend.clients:
                try:
                    allowed.update(self.paths(key))
                except (ManagerError, ValueError, OSError, TypeError):
                    profile = self.backend.clients[key]
                    allowed.update([profile.config, self.backend.receipt_path(profile), self.backend.executable])
                    allowed.update(profile.skill_root / CURRENT.server / p.relative_to(self.backend.skill) for p in self.backend.skill.rglob("*") if p.is_file())
            journal = Journal.load(self.backend.data, transaction_id, allowed)
            conflicts = self._rollback_install(journal) if journal.record["operation"] == "install_batch" else journal.rollback()
            self.log.emit("recovery", tr("Transaction recovered", "処理を復元しました") if not conflicts else tr("Review recovery details for files in use or changed by the user", "使用中またはユーザーが変更したファイルは、復元の詳細で確認してください"), level="WARNING" if conflicts else "SUCCESS", transaction_id=transaction_id)
            return conflicts

    def process_pending_cleanup(self):
        path = check_path(self.backend.data / "cleanup-pending.json")
        if not path.is_file():
            return False
        with self.lock():
            row = json.loads(path.read_text(encoding="utf-8"))
            if row.get("path") != str(self.backend.executable) or row.get("hash") != file_hash(self.backend.executable):
                raise ManagerError("CLEANUP_CHANGED", tr("The deferred runtime changed and was kept", "後で整理する予定のランタイムが変わったため、保持しました"))
            if any(self._references()):
                return False
            try:
                self.backend.executable.unlink(missing_ok=True)
            except PermissionError:
                return False
            path.unlink()
            self.log.emit("cleanup", tr("Completed deferred cleanup of the unreferenced runtime", "参照のないランタイムを後から整理しました"), level="SUCCESS")
            return True

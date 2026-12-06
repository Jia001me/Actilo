"""Official release verification and an out-of-process, reversible EXE replacement."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

import psutil
import requests
from packaging.version import Version

from installer.i18n import tr
from installer.backend import atomic_write
from installer.models import ManagerError
from installer.distribution import portable_bundle_name, setup_name, uses_pre_17_installer, verify_portable
from installer.bundle import BUNDLE_FILE, load as load_bundle, verify as verify_bundle, stage_support
from installer.storage import ProcessLock, check_path, file_hash, private_directory
from actilo.product import REPOSITORY_SLUG

MAX_SIZE = 600 * 1024 * 1024


def official_url(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc.casefold() != "github.com" or not parsed.path.startswith(f"/{REPOSITORY_SLUG}/releases/download/") or parsed.query or parsed.fragment:
        raise ManagerError("UPDATE_SOURCE_INVALID", tr("Update assets must come from the project's trusted GitHub release feed", "更新ファイルはプロジェクトの信頼済み GitHub リリースから取得してください"))
    return url


class UpdateService:
    def __init__(self, data: Path, version: str, session=None, *, portable=False):
        self.data, self.version = data, version
        self.session = session or requests.Session()
        self.portable = portable

    def check(self, progress=None):
        try:
            response = self.session.get(f"https://api.github.com/repos/{REPOSITORY_SLUG}/releases/latest", timeout=(10, 30), headers={"Accept": "application/vnd.github+json", "User-Agent": "Actilo-Manager/" + self.version})
            response.raise_for_status()
            if progress:
                progress(0.35, tr("Release response received", "リリース情報の応答を受信しました"))
            if len(response.content) > 2 * 1024 * 1024:
                raise ValueError("release metadata too large")
            row = response.json()
            version = str(Version(row["tag_name"].removeprefix("locale-").removeprefix("v")))
            if row.get("draft") or row.get("prerelease"):
                raise ValueError("not a stable release")
            if progress:
                progress(0.55, tr("Verified the stable release metadata", "安定版のリリース情報を検証しました"))
            if Version(version) <= Version(self.version):
                return {"available": False, "current": self.version, "latest": version}
            if uses_pre_17_installer(self.version) and Version(version) >= Version("1.9.10"):
                from actilo.product import RELEASES, installer_name
                return {"available": True, "current": self.version, "latest": version, "kind": "manual",
                        "url": RELEASES, "name": installer_name(version),
                        "notes": tr("""Major update available for Actilo v{0}.
Versions below 1.7.0 require manual installation. Download {1} from GitHub. Setup backs up and migrates components it can verify.""", """Actilo v{0} へのメジャーアップデートがあります。
1.7.0 より前のバージョンは手動で更新してください。GitHub から {1} をダウンロードします。セットアップで所有を確認できたコンポーネントはバックアップして移行します。""", version, installer_name(version))}
            name = portable_bundle_name(version) if self.portable else setup_name(version)
            asset = next((a for a in row["assets"] if a["name"] == name), None)
            kind = "portable" if self.portable else "installer"
            if not asset:
                # Earlier releases published the manager itself as this EXE.
                name = f"Windows-MCP-Setup-{version}.exe"
                asset = next((a for a in row["assets"] if a["name"] == name), None)
                kind = "manager"
            if not asset:
                raise ManagerError("UPDATE_ASSET_MISSING", tr("A complete Windows installer is not available yet. Try again later.", "Windows インストーラーがまだ公開されていません。後で再試行してください。"))
            official_url(asset["browser_download_url"])
            size = asset.get("size")
            if type(size) is not int or not 1024 < size <= MAX_SIZE:
                raise ValueError("invalid size")
            if progress:
                progress(0.75, tr("Verified the release asset and download size", "リリースファイルとダウンロードサイズを検証しました"))
            digest = asset.get("digest") or ""
            expected = digest.removeprefix("sha256:") if digest.startswith("sha256:") else None
            checksum = next((a for a in row["assets"] if a["name"] == "SHA256SUMS.txt"), None)
            if expected is None and checksum:
                url = official_url(checksum["browser_download_url"])
                check = self.session.get(url, timeout=(10, 30))
                check.raise_for_status()
                if len(check.content) > 65536:
                    raise ValueError("checksum manifest too large")
                for line in check.text.splitlines():
                    match = re.fullmatch(r"([a-fA-F0-9]{64})\s+\*?(.+)", line.strip())
                    if match and match[2] == name:
                        expected = match[1].lower()
            if not expected or not re.fullmatch(r"[a-fA-F0-9]{64}", expected):
                raise ManagerError("UPDATE_CHECKSUM_MISSING", tr("The release is missing a SHA-256 checksum. Automatic replacement is blocked.", "リリースに SHA-256 チェックサムがないため、自動で置き換えられません。"))
            if progress:
                progress(1, tr("Verified the release checksum", "リリースのチェックサムを検証しました"))
            return {"available": True, "current": self.version, "latest": version, "kind": kind, "name": name, "size": size, "sha256": expected.lower(), "url": asset["browser_download_url"], "notes": str(row.get("body", ""))[:12000]}
        except ManagerError:
            raise
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            raise ManagerError("UPDATE_CHECK_FAILED", tr("Could not verify the release information. The current version was kept.", "リリース情報を検証できませんでした。現在のバージョンは保持されています。")) from exc

    def download(self, release, progress=None):
        if release.get("kind") == "manual":
            raise ManagerError("MANUAL_UPGRADE_REQUIRED", tr("Download and install Actilo manually from GitHub Releases", "GitHub Releases から Actilo をダウンロードして手動でインストールしてください"))
        official_url(release["url"])
        if not re.fullmatch(r"[a-f0-9]{64}", release["sha256"]):
            raise ManagerError("UPDATE_CHECKSUM_MISSING", tr("Invalid checksum", "チェックサムが無効です"))
        root = self.data / "updates" / uuid.uuid4().hex
        private_directory(root)
        partial, target = root / "download.partial", root / "next.exe"
        try:
            with self.session.get(release["url"], timeout=(10, 30), stream=True) as response:
                response.raise_for_status()
                total, digest, deadline = 0, hashlib.sha256(), time.monotonic() + 600
                with partial.open("wb") as stream:
                    for block in response.iter_content(1024 * 1024):
                        if time.monotonic() > deadline:
                            raise ValueError("download deadline exceeded")
                        total += len(block)
                        if total > min(MAX_SIZE, release["size"]):
                            raise ValueError("download exceeded declared size")
                        stream.write(block)
                        digest.update(block)
                        if progress:
                            progress(0.9 * total / release["size"], tr("Downloaded {0:.1f} / {1:.1f} MB", "ダウンロード済み {0:.1f} / {1:.1f} MB", total / 1048576, release['size'] / 1048576))
            with partial.open("rb") as stream:
                signature = stream.read(2)
            expected_signature = b"PK" if release.get("kind") == "portable" else b"MZ"
            if total != release["size"] or digest.hexdigest() != release["sha256"] or signature != expected_signature:
                raise ManagerError("UPDATE_VERIFY_FAILED", tr("Size, executable format, or SHA-256 mismatch. The current version was kept.", "サイズ、実行形式、SHA-256 のいずれかが一致しません。現在のバージョンは保持されています。"))
            if progress:
                progress(0.95, tr("Download complete. Size, format and SHA-256 verified.", "ダウンロードが完了しました。サイズ、形式、SHA-256 を検証しました。"))
            if release.get("kind") == "portable":
                verified = verify_portable(partial, release["latest"])
                with zipfile.ZipFile(partial) as archive:
                    with archive.open(verified["payload_entry"]) as source, target.open("wb") as destination:
                        shutil.copyfileobj(source, destination)
                    bundle = verified.get("bundle")
                    if bundle:
                        prefix = verified["payload_entry"].removesuffix("Actilo.exe")
                        for name in [BUNDLE_FILE, *bundle["files"]]:
                            destination = check_path(root / name, root)
                            destination.parent.mkdir(parents=True, exist_ok=True)
                            with archive.open(prefix + name) as source, destination.open("wb") as stream:
                                shutil.copyfileobj(source, stream)
                        verify_bundle(root, bundle)
                if file_hash(target) != verified["payload_sha256"]:
                    target.unlink(missing_ok=True)
                    raise ValueError("Portable payload hash mismatch")
                release["archive_sha256"], release["sha256"] = release["sha256"], verified["payload_sha256"]
                return target
            os.replace(partial, target)
            return target
        except (requests.RequestException, ValueError, zipfile.BadZipFile) as exc:
            raise ManagerError("UPDATE_DOWNLOAD_FAILED", tr("The download was incomplete. The current version was kept.", "ダウンロードが未完了です。現在のバージョンは保持されています。")) from exc
        finally:
            partial.unlink(missing_ok=True)

    def prepare(self, staged: Path, release: dict, target: Path, nonce=None):
        if release.get("kind") == "installer":
            raise ManagerError("UPDATE_INSTALLER_REQUIRED", tr("Installed copies update through the verified setup executable", "インストール版の更新には検証済みのセットアップを使用します"))
        staged = check_path(staged, self.data / "updates")
        target = check_path(target)
        if file_hash(staged) != release["sha256"] or not target.is_file() or target == staged:
            raise ManagerError("UPDATE_PLAN_INVALID", tr("The update plan differs from the verified file", "更新計画が検証済みファイルと一致しません"))
        row = {"schema": 1, "nonce": nonce or uuid.uuid4().hex, "staged": str(staged), "target": str(target), "backup": str(staged.parent / "previous.exe"), "sha256": release["sha256"], "old_sha256": file_hash(target), "parent_pid": os.getpid(), "parent_created": psutil.Process().create_time(), "created": time.time(), "data": str(self.data), "version": release["latest"], "state": "prepared"}
        row["parents"] = [{"pid": row["parent_pid"], "created": row["parent_created"]}]
        bundle = load_bundle(staged.parent)
        if bundle:
            verify_bundle(staged.parent, bundle)
            row["bundle_sha256"] = file_hash(staged.parent / BUNDLE_FILE)
        try:
            parent = psutil.Process().parent()
            if parent and Path(parent.exe()).resolve() == target.resolve():
                row["parents"].append({"pid": parent.pid, "created": parent.create_time()})
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        path = staged.parent / "plan.json"
        atomic_write(path, json.dumps(row, indent=2).encode())
        return path, row["nonce"]

    def launch_installer(self, staged: Path, release: dict, target: Path):
        check_path(staged, self.data / "updates")
        if release.get("kind") != "installer" or file_hash(staged) != release["sha256"]:
            raise ManagerError("UPDATE_VERIFY_FAILED", tr("Installer verification failed. Setup was not launched.", "インストーラーの検証に失敗したため、セットアップを起動しませんでした。"))
        target = check_path(target)
        if not target.is_file() or target.name.casefold() != "actilo.exe":
            raise ManagerError("UPDATE_TARGET_INVALID", tr("The current manager path is invalid. Update was not launched.", "管理画面の現在のパスが無効なため、更新を開始しませんでした。"))
        return subprocess.Popen([str(staged), "/SILENT", "/SUPPRESSMSGBOXES", "/SP-", "/NORESTART", "/WMCPUPDATE=1", f"/DIR={target.parent}", f"/LOG={staged.parent / 'installer.log'}"], **background_args())


def load_plan(path: Path, nonce: str):
    path = check_path(path)
    row = json.loads(path.read_text(encoding="utf-8"))
    if row.get("nonce") != nonce or not re.fullmatch(r"[a-f0-9]{32}", nonce) or not 0 <= time.time() - row["created"] < 3600:
        raise ManagerError("UPDATE_PLAN_INVALID", tr("The update plan is invalid or expired", "更新計画が無効または期限切れです"))
    root = check_path(Path(row["data"]) / "updates")
    check_path(path, root)
    if path.parent != Path(row["staged"]).parent or Path(row["backup"]) != path.parent / "previous.exe":
        raise ManagerError("UPDATE_PLAN_INVALID", tr("Update staging path mismatch", "更新の一時パスが一致しません"))
    for key in ("staged", "backup", "target"):
        row[key] = str(check_path(Path(row[key])))
    if Path(row["staged"]) != path.parent / "next.exe" or Path(row["target"]).suffix.casefold() != ".exe":
        raise ManagerError("UPDATE_PLAN_INVALID", tr("Invalid update executable name or destination type", "更新用実行ファイルの名前または対象の種類が無効です"))
    if Path(row["target"]).is_relative_to(root):
        raise ManagerError("UPDATE_PLAN_INVALID", tr("The update destination cannot be inside the update cache", "更新先を更新キャッシュ内に指定できません"))
    if row.get("bundle_sha256"):
        if file_hash(path.parent / BUNDLE_FILE) != row["bundle_sha256"]:
            raise ManagerError("UPDATE_PLAN_INVALID", tr("The update runtime manifest changed", "更新用ランタイムのマニフェストが変更されました"))
        verify_bundle(path.parent)
    return row


def background_args():
    from actilo.infrastructure.process_env import independent_environment

    return {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "close_fds": True, "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0), "env": independent_environment()}


def start_update(path: Path, nonce: str):
    row = load_plan(path, nonce)
    if file_hash(Path(row["staged"])) != row["sha256"]:
        raise ManagerError("UPDATE_VERIFY_FAILED", tr("Staged files changed", "一時ファイルが変更されました"))
    return subprocess.Popen([row["staged"], f"--apply-update={path.absolute()}", f"--update-nonce={nonce}"], **background_args())


def apply_update(path: Path, nonce: str):
    """Runs in the verified *new* EXE; never overwrites a running parent image."""
    if not isinstance(nonce, str) or not re.fullmatch(r"[a-f0-9]{32}", nonce):
        raise ManagerError("UPDATE_PLAN_INVALID", tr("Invalid update verification parameters", "更新の検証パラメーターが無効です"))
    path = check_path(path)
    plan_argument = str(path)
    if not re.fullmatch(r"[A-Za-z]:[\\/][^\x00-\x1f]+", plan_argument):
        raise ManagerError("UPDATE_PLAN_INVALID", tr("The update plan must use absolute Windows paths", "更新計画には Windows の絶対パスが必要です"))
    row = load_plan(path, nonce)
    staged, target, backup = (check_path(Path(row[k])) for k in ("staged", "target", "backup"))
    if Path(sys.executable).resolve() != staged.resolve() or file_hash(staged) != row["sha256"]:
        raise ManagerError("UPDATE_HELPER_INVALID", tr("Update helper identity mismatch", "更新ヘルパーの識別情報が一致しません"))
    result_path = path.parent / "result.json"
    with ProcessLock(path.parent / "update.lock"):
        deadline = time.monotonic() + 90
        while True:
            active = False
            for parent in row.get("parents", [{"pid": row["parent_pid"], "created": row["parent_created"]}]):
                try:
                    if psutil.pid_exists(parent["pid"]) and abs(psutil.Process(parent["pid"]).create_time() - parent["created"]) < 0.01:
                        active = True
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass  # A PID recycled by a protected process is not our parent.
            if not active:
                break
            if time.monotonic() > deadline:
                raise ManagerError("UPDATE_PARENT_BUSY", tr("The previous program is still running. It was kept.", "以前のプログラムは実行中です。置き換えませんでした。"))
            time.sleep(0.2)
        if file_hash(target) != row["old_sha256"] or backup.exists():
            raise ManagerError("UPDATE_TARGET_CHANGED", tr("The previous program or rollback location changed. Update stopped.", "以前のプログラムまたは復元先が変わったため、更新を中止しました。"))
        bundle = load_bundle(staged.parent) if row.get("bundle_sha256") else None
        manifest = check_path(target.parent / BUNDLE_FILE, target.parent)
        old_manifest = manifest.read_bytes() if manifest.exists() else None
        if bundle:
            stage_support(staged.parent, target.parent, bundle)
            if old_manifest is not None:
                manifest_backup = check_path(path.parent / "previous.bundle.json", path.parent)
                if manifest_backup.exists():
                    raise ManagerError("UPDATE_TARGET_CHANGED", tr("The runtime rollback manifest location is occupied", "ランタイムを元に戻すマニフェストの場所が使用中です"))
                atomic_write(manifest_backup, old_manifest)
        os.replace(target, backup)
        try:
            shutil.copyfile(staged, target)
            if file_hash(target) != row["sha256"]:
                raise ManagerError("UPDATE_VERIFY_FAILED", tr("Verification failed after file replacement", "置き換え後にファイルを検証できませんでした"))
            if bundle:
                atomic_write(manifest, (staged.parent / BUNDLE_FILE).read_bytes())
            child = subprocess.Popen([str(target), f"--finish-update={plan_argument}", f"--update-nonce={nonce}"], **background_args())
            deadline = time.monotonic() + 240
            while time.monotonic() < deadline and child.poll() is None and not result_path.exists():
                time.sleep(0.25)
            if not result_path.exists() and child.poll() is None:
                row.update(state="recovery_required", error=tr("Maintenance on the new version is still in progress. Both versions were kept so writes can finish.", "新版でメンテナンス中です。書き込みを中断せず、両方のバージョンを保持しました。"))
                atomic_write(path, json.dumps(row).encode())
                return False
            if not result_path.exists() or not json.loads(result_path.read_text(encoding="utf-8"))["ok"]:
                # A PyInstaller one-file process can have a bootloader child. Wait
                # for its normal exit; never kill it in the middle of a journal.
                if child.poll() is None:
                    try:
                        child.wait(timeout=30)
                    except subprocess.TimeoutExpired:
                        row.update(state="recovery_required", error=tr("The new program is still running. The rollback copy was kept.", "新版のプログラムは実行中です。復元用のコピーは保持されています。"))
                        atomic_write(path, json.dumps(row).encode())
                        return False
                raise ManagerError("UPDATE_POSTCHECK_FAILED", tr("The new version did not finish startup or service verification", "新版の起動またはサービス検証が終わりませんでした"))
            row["state"] = "committed"
        except Exception as exc:
            if bundle and file_hash(manifest) not in {None, row["bundle_sha256"], hashlib.sha256(old_manifest).hexdigest() if old_manifest is not None else None}:
                raise ManagerError("UPDATE_ROLLBACK_CONFLICT", tr("The runtime manifest changed again. The rollback copy was kept.", "ランタイムのマニフェストが再び変更されたため、復元用のコピーを保持しました。")) from exc
            if file_hash(target) not in {None, row["sha256"]}:
                raise ManagerError("UPDATE_ROLLBACK_CONFLICT", tr("The replacement target changed again. The rollback copy was kept.", "置き換え対象が再び変更されたため、復元用のコピーを保持しました。")) from exc
            target.unlink(missing_ok=True)
            os.replace(backup, target)
            if bundle:
                if old_manifest is None:
                    manifest.unlink(missing_ok=True)
                else:
                    atomic_write(manifest, old_manifest)
            row.update(state="rolled_back", error=str(exc))
            atomic_write(path, json.dumps(row).encode())
            try:
                subprocess.Popen([str(target)], **background_args())
            except OSError as restart_error:
                # Rollback is already complete. A missing/blocked/incompatible
                # previous EXE must not turn recovery into a second crash.
                row["rollback_restart_error"] = str(restart_error)
                atomic_write(path, json.dumps(row).encode())
            return False
        atomic_write(path, json.dumps(row).encode())
        return True

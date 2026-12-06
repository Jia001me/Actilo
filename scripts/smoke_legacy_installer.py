"""CI-only actual released installers -> Actilo, with owned receipt fixtures.

The runner must be disposable: every installer intentionally uses the real
project AppId. Never run this against a developer's installed manager.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tempfile
import time
import zipfile

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LEGACY_VERSIONS = ("1.5.0", "1.6.0", "1.7.0", "1.9.13")


class HistoricalReleaseUnavailable(RuntimeError):
    """GitHub no longer serves a release or one of its required files."""


def require_historical_file(response, version, resource):
    if response.status_code in (404, 410):
        raise HistoricalReleaseUnavailable(f"v{version} {resource} returned HTTP {response.status_code}")
    response.raise_for_status()


def run(args, env, *, timeout=300):
    result = subprocess.run([str(item) for item in args], env=env, capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError("Native installer acceptance failed (exit " + str(result.returncode) + "): " + Path(str(args[0])).name)


def previous_release(root, version):
    api = "https://api.github.com/repos/CyanQX/Actilo"
    session = requests.Session()
    if os.environ.get("GITHUB_TOKEN"):
        session.headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    response = session.get(api + "/releases/tags/v" + version, timeout=(10, 60))
    require_historical_file(response, version, "release metadata")
    row = response.json()
    name = f"Windows-MCP-Setup-v{version}-x64.exe"
    asset = next(item for item in row["assets"] if item["name"] == name)
    expected = asset.get("digest", "").removeprefix("sha256:")
    if len(expected) != 64:
        checksum = next(item for item in row["assets"] if item["name"] == "SHA256SUMS.txt")
        manifest = requests.get(checksum["browser_download_url"], timeout=(10, 60))
        require_historical_file(manifest, version, "checksum file")
        expected = next(line.split()[0] for line in manifest.text.splitlines() if line.endswith("  " + name))
    path = root / name
    digest, total = hashlib.sha256(), 0
    with requests.get(asset["browser_download_url"], stream=True, timeout=(10, 90)) as download:
        require_historical_file(download, version, "setup download")
        with path.open("wb") as stream:
            for block in download.iter_content(1048576):
                total += len(block)
                if total > min(asset["size"], 600 * 1048576):
                    raise ValueError("Legacy download exceeded declared size")
                stream.write(block)
                digest.update(block)
    assert total == asset["size"] and digest.hexdigest() == expected
    source = session.get(api + "/zipball/v" + version, timeout=(10, 90))
    require_historical_file(source, version, "source archive")
    if len(source.content) > 64 * 1048576:
        raise ValueError("Legacy source archive exceeds size limit")
    skill = root / "legacy-skill"
    skill.mkdir()
    with zipfile.ZipFile(io.BytesIO(source.content)) as archive:
        prefix = archive.namelist()[0].split("/", 1)[0] + "/"
        manifest = json.loads(archive.read(prefix + "manifest.json"))
        assert manifest["version"] == version
        for item in archive.infolist():
            if not item.filename.startswith(prefix + "skills/windows-mcp/") or item.is_dir():
                continue
            relative = PurePosixPath(item.filename.removeprefix(prefix + "skills/windows-mcp/"))
            if relative.is_absolute() or ".." in relative.parts or "\\" in str(relative) or ":" in str(relative) or item.file_size > 4 * 1048576:
                raise ValueError("Unsafe legacy Skill archive")
            target = skill.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(item))
    assert (skill / "SKILL.md").is_file()
    return path, skill, manifest, expected


def staging_with_current_names(old_dir, destination):
    """Copy the released runtime and give it the current file names.

    The current installer code only understands its own manifest name. The aging step renames
    everything back, so the bytes stay the released program's while the layout becomes the previous one.
    """
    import shutil
    from actilo.product import CURRENT, LEGACY

    shutil.copytree(old_dir, destination, ignore=shutil.ignore_patterns("unins*", "personal-notes.txt"))
    (destination / LEGACY.executable).rename(destination / CURRENT.executable)
    if (destination / LEGACY.bundle_file).is_file():  # Releases before 1.7 are single files
        manifest = json.loads((destination / LEGACY.bundle_file).read_text(encoding="utf-8"))
        manifest["files"][CURRENT.executable] = manifest["files"].pop(LEGACY.executable)
        (destination / CURRENT.bundle_file).write_text(json.dumps(manifest, sort_keys=True, indent=2), encoding="utf-8")
        (destination / LEGACY.bundle_file).unlink()
    return destination / CURRENT.executable


def check(installer, payload, root, version, *, in_place=False):
    from scripts.smoke_actilo import environment
    from actilo.product import CURRENT, LEGACY
    from installer.backend import Configuration
    from installer.settings import SettingsService
    from installer.operations import InstallerService
    from installer.migration import SetupJournal
    from tests.test_generation_migration import age_to_previous_generation

    root.mkdir()
    old_setup, skill, old_manifest, fingerprint = previous_release(root, version)
    home = root / "home"
    home.mkdir()
    env = environment(home)
    old_dir = root / "旧版本 安装"
    new_dir = old_dir if in_place else root / "Actilo 新版"
    run([old_setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/NOICONS", "/TASKS=", "/WMCPNOLAUNCH=1", "/DIR=" + str(old_dir)], env)
    old_exe = old_dir / LEGACY.executable
    assert old_exe.is_file()
    personal = old_dir / "personal-notes.txt"
    personal.write_text("must survive project cleanup", encoding="utf-8")
    # 1.9.13 kept its data in %LOCALAPPDATA%\WindowsMCP, and an upgrade keeps using that directory.
    (Path(env["LOCALAPPDATA"]) / LEGACY.data_dirname).mkdir(parents=True, exist_ok=True)
    settings = SettingsService(home, env=env)
    backend = settings.backend(skill, staging_with_current_names(old_dir, root / "released-runtime"))
    assert backend.data.name == LEGACY.data_dirname
    InstallerService(backend, old_manifest)
    # Ownership fixtures built from the actual released program and Skill, without requiring the old
    # server to be healthy. The aging step renames them to the names that release wrote.
    for key in ("codex", "claude"):
        backend.install(backend.clients[key])
    age_to_previous_generation(backend, ("codex", "claude"), version)
    previous_runtime = backend.data / LEGACY.executable
    assert previous_runtime.is_file()
    old_server = subprocess.Popen([str(previous_runtime), "--serve"], env=env,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        time.sleep(2)
        old_server_was_running = old_server.poll() is None
        # In place, silently and with the switches an installed manager passes, as its own update does.
        flags = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/NOICONS", "/TASKS=", "/WMCPNOLAUNCH=1"]
        flags += ["/WMCPUPDATE=1"] if in_place else ["/ACTILOMANUALMIGRATION=1"]
        run([installer, *flags, "/DIR=" + str(new_dir)], env, timeout=420)
        old_server.wait(timeout=15)
        assert personal.read_text(encoding="utf-8") == "must survive project cleanup"
        assert not old_exe.exists(), "Owned previous-generation program survived cleanup"
        assert (new_dir / CURRENT.executable).is_file()
        if not in_place:
            assert not (old_dir / "unins000.exe").exists(), "Obsolete uninstaller survived cleanup"
        current = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        fresh = InstallerService(SettingsService(home, env=env).backend(ROOT / "skills/actilo", payload), current)
        states = {key: fresh.detector.inspect(key) for key in ("codex", "claude")}
        assert all(state.detected_version == current["version"] and state.receipt_valid for state in states.values())
        plans = list((fresh.backend.data / "setup/transactions").glob("*/manifest.json"))
        committed = [SetupJournal.open(fresh, path).record for path in plans]
        assert any(row["state"] == "committed" and row["phase"] == "verified" for row in committed)
        for key in states:
            profile = fresh.backend.clients[key]
            content = profile.config.read_bytes()
            assert Configuration(profile, content, CURRENT).get() is not None, "Current server entry is missing"
            assert Configuration(profile, content, LEGACY).get() is None, "Previous-generation server entry survived"
        assert (home / CURRENT.config_dirname).is_dir() and not (home / LEGACY.config_dirname).exists()
        assert fresh.backend.data == backend.data, "The data directory must stay where it was"
        assert (fresh.backend.data / CURRENT.executable).is_file() and not previous_runtime.exists()
        run([new_dir / "unins000.exe", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], env)
        return {"from_version": version, "to_version": current["version"], "actual_legacy_setup_sha256": fingerprint,
                "actual_legacy_payload": True, "receipt_fixture": "actual released program and Skill, previous-generation names",
                "managed_profiles": ["codex", "claude"], "old_server_was_running": old_server_was_running,
                "stopped_owned_server": old_server_was_running, "owned_backup": True, "in_place": in_place,
                "user_file_preserved": True, "new_components_consistent": True,
                "client_entries_renamed": True, "state_directory_renamed": True, "data_directory_kept": True, "uninstall": "PASS"}
    finally:
        if old_server.poll() is None:
            old_server.kill()
            old_server.wait(10)
        for stream in (old_server.stdin, old_server.stdout, old_server.stderr):
            stream.close()


def check_matrix(installer, payload, root, *, allow_unavailable=False):
    verified, unavailable = [], []
    for version in LEGACY_VERSIONS:
        # 1.9.13 updates in place, as its manager does during a silent update.
        try:
            verified.append(check(installer, payload, root / version, version, in_place=version == "1.9.13"))
        except HistoricalReleaseUnavailable as failure:
            if not allow_unavailable:
                raise
            unavailable.append({"version": version, "reason": str(failure)})
    return verified, unavailable


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("installer", type=Path)
    parser.add_argument("--payload", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allow-unavailable-releases", action="store_true",
                        help="Run the migration fixtures if GitHub no longer serves old installers.")
    args = parser.parse_args()
    if os.environ.get("GITHUB_ACTIONS") != "true":
        parser.error("Use only on a disposable GitHub runner; this test writes the real project AppId")
    with tempfile.TemporaryDirectory(prefix="actilo-legacy-matrix-", ignore_cleanup_errors=True) as directory:
        rows, unavailable = check_matrix(args.installer.resolve(), args.payload.resolve(), Path(directory),
                                         allow_unavailable=args.allow_unavailable_releases)
    version = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))["version"]
    record = {"version": version, "actual_legacy_installers": rows, "unavailable_releases": unavailable}
    if unavailable:
        reasons = ", ".join(item["reason"] for item in unavailable)
        print(f"::warning title=Historical installers unavailable::{reasons}", flush=True)
        subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/test_actilo_migration.py",
                        "tests/test_generation_migration.py"], cwd=ROOT, check=True)
        record["migration_fixture_tests"] = "PASS"
        if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(summary).open("a", encoding="utf-8") as stream:
                stream.write(f"Historical installer downloads unavailable ({reasons}). Migration fixture tests passed.\n")
    args.output.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(json.dumps({"actual_legacy_versions": [row["from_version"] for row in rows], "unavailable_releases": unavailable}))


if __name__ == "__main__":
    main()

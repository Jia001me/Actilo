"""Upgrading from the product generation before 1.9.14 (windows-mcp names) to the current names.

The old installation is produced by installing with the current code and then renaming it to what
1.9.13 left on disk, inside fake homes only. Real released installers are covered by the CI smoke test.
The data directory is never renamed: existing installs keep theirs, and receipts name their own layout.
"""
import json
import re
import shutil
from pathlib import Path

import pytest

from actilo.infrastructure.runtime_paths import relocate_directory
from actilo.product import CURRENT, LEGACY
from installer.backend import Configuration, Installer, read_file
from installer.bundle import create
from installer.migration import SetupJournal, commit, prepare, rollback
from installer.models import IntegrationStatus, ManagerError
from installer.operations import InstallerService
from installer.settings import SettingsService
from installer.storage import file_hash
from tests.installer_helpers import FoundClients, Healthy

KEYS = ("codex", "claude")
SUPPORT = "_runtime-" + "a" * 20


def build_service(tmp_path, version, data_dirname=LEGACY.data_dirname):
    """1.9.13 kept its data in %LOCALAPPDATA%\\WindowsMCP, and an upgrade keeps using that directory."""
    home = tmp_path / "home"
    skill = tmp_path / "skill-source"
    skill.mkdir(exist_ok=True)
    (skill / "SKILL.md").write_text("---\nname: actilo\ndescription: Test\n---\nUse connected MCP.\n", encoding="utf-8")
    executable = tmp_path / "setup.exe"
    executable.write_bytes(b"MZ isolated test binary")
    manifest = json.loads((Path(__file__).resolve().parents[1] / "manifest.json").read_text(encoding="utf-8"))
    manifest["version"] = version
    backend = Installer(home, home / "AppData" / "Local" / data_dirname, skill, executable, {})
    return InstallerService(backend, manifest, discovery=FoundClients(), health=Healthy())


def retarget(value, pairs):
    """Apply substitutions to every string inside a parsed JSON document."""
    if isinstance(value, str):
        for old, new in pairs:
            value = value.replace(old, new)
        return value
    if isinstance(value, dict):
        return {retarget(key, pairs): retarget(item, pairs) for key, item in value.items()}
    if isinstance(value, list):
        return [retarget(item, pairs) for item in value]
    return value


def age_to_previous_generation(backend, keys=KEYS, version="1.9.13"):
    """Rename an installation made by the current code to what 1.9.13 left on disk.

    Returns the client configuration bytes as the previous generation wrote them.
    """
    home, data = backend.home, backend.data
    pairs = [(CURRENT.executable, LEGACY.executable)]
    (data / CURRENT.executable).rename(data / LEGACY.executable)
    bundle = json.loads((data / CURRENT.bundle_file).read_text(encoding="utf-8")) if (data / CURRENT.bundle_file).exists() else None
    if bundle:
        bundle["files"][LEGACY.executable] = bundle["files"].pop(CURRENT.executable)
        (data / LEGACY.bundle_file).write_text(json.dumps(bundle, sort_keys=True, indent=2), encoding="utf-8")
        (data / CURRENT.bundle_file).unlink()
    originals = {}
    for key in keys:
        profile = backend.clients[key]
        receipt_path = backend.receipt_path(profile)
        row = retarget(json.loads(receipt_path.read_text(encoding="utf-8")), pairs)
        row.pop("layout")
        row["version"] = version
        if bundle:
            row["bundle_sha256"] = file_hash(data / LEGACY.bundle_file)
        receipt_path.write_text(json.dumps(row), encoding="utf-8")
        text = profile.config.read_text(encoding="utf-8")
        for old, new in pairs:
            text = text.replace(old, new)
        text = re.sub(r"(?<![A-Za-z0-9_.-])actilo(?![A-Za-z0-9_.-])|(?<=mcp_servers\.)actilo(?=[.\]])", LEGACY.server, text)
        profile.config.write_text(text, encoding="utf-8")
        originals[key] = profile.config.read_bytes()
        (profile.skill_root / CURRENT.server).rename(profile.skill_root / LEGACY.server)
    authority = home / LEGACY.config_dirname
    if (home / CURRENT.config_dirname).exists():  # Created by the install above
        (home / CURRENT.config_dirname).rename(authority)
    (authority / "approvals").mkdir(parents=True, exist_ok=True)
    (authority / "approvals" / "trust.json").write_text("operator grant", encoding="utf-8")
    return originals


def age_install(tmp_path):
    """Install with the current code, then rename everything to what 1.9.13 left on disk."""
    service = build_service(tmp_path, "1.9.13")
    # 1.9.13 installs a runtime bundle: the program, its manifest and an immutable support directory.
    runtime = tmp_path / "previous-runtime"
    runtime.mkdir()
    (runtime / CURRENT.executable).write_bytes(b"MZ previous release")
    (runtime / SUPPORT).mkdir()
    (runtime / SUPPORT / "python312.dll").write_bytes(b"previous dependency")
    create(runtime, SUPPORT, "1.9.13")
    service.backend.source_executable = runtime / CURRENT.executable
    service.install_targets(list(KEYS))
    return age_to_previous_generation(service.backend)


def new_payload(tmp_path, version):
    root = tmp_path / "new-payload"
    root.mkdir()
    (root / CURRENT.executable).write_bytes(b"MZ Actilo replacement")
    contents = "_runtime-" + "c" * 20
    (root / contents).mkdir()
    (root / contents / "python312.dll").write_bytes(b"isolated dependency")
    create(root, contents, version)
    return root


def entry(profile, layout):
    return Configuration(profile, read_file(profile.config), layout).get()


def prepared(tmp_path, version="1.9.14"):
    originals = age_install(tmp_path)
    service = build_service(tmp_path, version)  # Same data directory: the saved setting carries it over.
    payload = new_payload(tmp_path, version)
    service.backend.source_executable = payload / CURRENT.executable
    target = tmp_path / "program"
    plan = prepare(service, target, payload / CURRENT.executable, registered=False, stop=lambda _: [])
    return service, payload, target, plan, originals


def test_aged_fixture_really_looks_like_the_previous_generation(tmp_path):
    originals = age_install(tmp_path)
    home = tmp_path / "home"
    assert (home / LEGACY.config_dirname).is_dir() and not (home / CURRENT.config_dirname).exists()
    data = home / "AppData" / "Local" / LEGACY.data_dirname
    assert (data / LEGACY.executable).is_file() and (data / LEGACY.bundle_file).is_file()
    assert (data / SUPPORT / "python312.dll").is_file() and not (data / CURRENT.executable).exists()
    for key, content in originals.items():
        assert b"windows-mcp" in content and b"Actilo.exe" not in content


@pytest.mark.parametrize("version", ["1.9.14", "1.2.919"])
def test_previous_generation_is_migrated_to_the_current_names(tmp_path, version):
    service, payload, target, plan, originals = prepared(tmp_path, version)
    home, data = service.backend.home, service.backend.data
    record = SetupJournal.open(service, plan).record
    assert record["legacy"] == ["claude", "codex"] and len(record["relocated"]) == 1
    # The state directory was renamed, never copied: the operator's trust data moved with it.
    assert not (home / LEGACY.config_dirname).exists()
    assert (home / CURRENT.config_dirname / "approvals" / "trust.json").read_text(encoding="utf-8") == "operator grant"
    # The data directory stays where it is: it keeps its name and only its contents are migrated.
    assert data.name == LEGACY.data_dirname and data.is_dir()
    assert not (data / LEGACY.executable).exists() and not (data / LEGACY.bundle_file).exists()
    assert not (data / SUPPORT).exists()  # The old immutable support directory was retired with its manifest.
    for key in KEYS:
        profile = service.backend.clients[key]
        assert entry(profile, LEGACY) is None
        assert not [path for path in (profile.skill_root / LEGACY.server).rglob("*") if path.is_file()]
    shutil.copytree(payload, target)
    assert commit(service, plan)["phase"] == "committed"
    for key in KEYS:
        profile = service.backend.clients[key]
        state = service.detector.inspect(key)
        assert state.status == IntegrationStatus.INSTALLED_MANAGED and state.detected_version == version
        assert entry(profile, CURRENT) is not None and entry(profile, LEGACY) is None
        assert (profile.skill_root / CURRENT.server / "SKILL.md").is_file()
    assert (data / CURRENT.executable).is_file() and not (data / LEGACY.executable).exists()


def test_failed_migration_restores_every_previous_generation_name(tmp_path):
    service, _, _, plan, originals = prepared(tmp_path)
    home, data = service.backend.home, service.backend.data
    assert rollback(service, plan) == []
    assert (home / LEGACY.config_dirname / "approvals" / "trust.json").read_text(encoding="utf-8") == "operator grant"
    assert not (home / CURRENT.config_dirname).exists()
    assert (data / LEGACY.executable).is_file() and (data / LEGACY.bundle_file).is_file()
    assert (data / SUPPORT / "python312.dll").read_bytes() == b"previous dependency"
    for key, content in originals.items():
        assert service.backend.clients[key].config.read_bytes() == content


def test_program_and_data_in_one_directory_are_upgraded_in_place(tmp_path):
    """Installers before 1.7 put the program and the data in one directory, and updates kept using it."""
    originals = age_install(tmp_path)
    service = build_service(tmp_path, "1.9.14")
    data = service.backend.data
    (data / "unins000.exe").write_bytes(b"MZ uninstaller")
    (data / "personal-notes.txt").write_text("keep", encoding="utf-8")
    payload = new_payload(tmp_path, "1.9.14")
    service.backend.source_executable = payload / CURRENT.executable
    registered = {"root": str(data), "version": "1.9.13", "registry": {}}
    plan = prepare(service, data, payload / CURRENT.executable, registered=registered, stop=lambda _: [])
    assert not (data / LEGACY.executable).exists() and not (data / SUPPORT).exists()
    shutil.copytree(payload, data, dirs_exist_ok=True)  # What the installer then writes into the same directory
    assert commit(service, plan)["phase"] == "committed"
    assert (data / CURRENT.executable).is_file() and not (data / LEGACY.executable).exists()
    assert (data / "personal-notes.txt").read_text(encoding="utf-8") == "keep"
    assert (data / "unins000.exe").is_file()
    for key in KEYS:
        profile = service.backend.clients[key]
        assert service.detector.inspect(key).status == IntegrationStatus.INSTALLED_MANAGED
        assert entry(profile, CURRENT) is not None and entry(profile, LEGACY) is None
        assert profile.config.read_bytes() != originals[key]


def test_migration_stops_when_both_state_directories_hold_data(tmp_path):
    age_install(tmp_path)
    service = build_service(tmp_path, "1.9.14")
    home = service.backend.home
    (home / CURRENT.config_dirname).mkdir()
    (home / CURRENT.config_dirname / "unrelated.txt").write_text("new", encoding="utf-8")
    payload = new_payload(tmp_path, "1.9.14")
    with pytest.raises(ManagerError, match="STATE_RELOCATION_CONFLICT"):
        prepare(service, tmp_path / "program", payload / CURRENT.executable, registered=False, stop=lambda _: [])
    assert (home / LEGACY.config_dirname / "approvals" / "trust.json").is_file()
    assert (service.backend.data / LEGACY.executable).is_file()


def test_interrupted_old_setup_blocks_the_migration_before_anything_moves(tmp_path):
    age_install(tmp_path)
    service = build_service(tmp_path, "1.9.14")
    home = service.backend.home
    (home / LEGACY.config_dirname / "setup-active.json").write_text("{}", encoding="utf-8")
    payload = new_payload(tmp_path, "1.9.14")
    with pytest.raises(ManagerError, match="SETUP_RECOVERY_REQUIRED"):
        prepare(service, tmp_path / "program", payload / CURRENT.executable, registered=False, stop=lambda _: [])
    assert (home / LEGACY.config_dirname).is_dir() and not (home / CURRENT.config_dirname).exists()


def test_manager_synchronisation_replaces_old_entries_instead_of_duplicating_them(tmp_path):
    age_install(tmp_path)
    service = build_service(tmp_path, "1.9.14")
    home = service.backend.home
    assert relocate_directory(home / LEGACY.config_dirname, home / CURRENT.config_dirname) == "moved"
    service.synchronize_installed()
    for key in KEYS:
        profile = service.backend.clients[key]
        assert entry(profile, CURRENT) is not None and entry(profile, LEGACY) is None
        assert service.detector.inspect(key).status == IntegrationStatus.INSTALLED_MANAGED


def test_relocate_directory_only_renames(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    assert relocate_directory(old, new) == "absent"
    old.mkdir()
    (old / "keep.txt").write_text("data", encoding="utf-8")
    new.mkdir()  # An empty placeholder is replaced; nothing inside it can be lost.
    (new / "logs").mkdir()
    assert relocate_directory(old, new) == "moved"
    assert (new / "keep.txt").read_text(encoding="utf-8") == "data" and not old.exists()
    old.mkdir()
    (old / "other.txt").write_text("other", encoding="utf-8")
    assert relocate_directory(old, new) == "conflict"  # Both hold data: nothing is merged or overwritten.
    assert (old / "other.txt").is_file() and (new / "keep.txt").is_file()
    link = tmp_path / "link"
    try:
        link.symlink_to(tmp_path / "new", target_is_directory=True)
    except OSError:  # Creating symbolic links needs a privilege; a directory junction does not.
        import subprocess
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(tmp_path / "new")], check=True, capture_output=True)
    assert relocate_directory(link, tmp_path / "elsewhere") == "conflict"  # Links are never followed or renamed.
    assert (tmp_path / "new" / "keep.txt").is_file()


def test_receipts_are_recognised_by_their_layout_field_not_a_version(tmp_path):
    from actilo.product import layout_of_receipt

    assert layout_of_receipt({"version": "1.9.13"}) == LEGACY
    assert layout_of_receipt({}) == LEGACY
    assert layout_of_receipt({"version": "0.0.1", "layout": CURRENT.server}) == CURRENT
    service = build_service(tmp_path, "1.5.0", CURRENT.data_dirname)
    service.install_targets(["codex"])
    receipt = json.loads(service.backend.receipt_path(service.backend.clients["codex"]).read_text(encoding="utf-8"))
    assert receipt["layout"] == CURRENT.server and file_hash(service.backend.executable) is not None


def test_default_data_directory_keeps_an_existing_previous_directory(tmp_path):
    home = tmp_path / "home"
    local = home / "AppData" / "Local"
    env = {"LOCALAPPDATA": str(local)}
    assert SettingsService(home, env=env).value["data_dir"] == str(local / CURRENT.data_dirname)  # A new install
    (local / LEGACY.data_dirname).mkdir(parents=True)
    assert SettingsService(home, env=env).value["data_dir"] == str(local / LEGACY.data_dirname)  # Data stays in place
    (local / CURRENT.data_dirname).mkdir()
    assert SettingsService(home, env=env).value["data_dir"] == str(local / CURRENT.data_dirname)


def test_settings_saved_before_1_9_14_are_read_from_the_previous_state_directory(tmp_path):
    home = tmp_path / "home"
    previous = home / LEGACY.config_dirname
    previous.mkdir(parents=True)
    saved = home / "AppData" / "Local" / LEGACY.data_dirname  # What 1.9.13 saved, also its install directory
    (previous / "manager.json").write_text(json.dumps({"schema": 1, "theme": "dark", "data_dir": str(saved)}), encoding="utf-8")
    settings = SettingsService(home, env={"LOCALAPPDATA": str(home / "AppData" / "Local")})
    assert settings.value["theme"] == "dark"
    assert settings.value["data_dir"] == str(saved)  # A saved location is never rewritten
    assert not (home / CURRENT.config_dirname).exists()  # Read only: the installer renames the directory

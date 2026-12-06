"""Product identity and the on-disk naming of each product generation.

pyproject.toml is the sole release-version source. Frozen builds carry its
generated package metadata, so runtime never depends on a writable version file.
"""
from dataclasses import dataclass
from importlib.metadata import version


@dataclass(frozen=True)
class Layout:
    """File and directory names that identify one generation of the product."""

    executable: str
    bundle_file: str
    server: str  # MCP server name and Skill directory name inside client configurations
    data_dirname: str  # Per-user service data directory under %LOCALAPPDATA%
    config_dirname: str  # Per-user state directory under the home directory


CURRENT = Layout("Actilo.exe", "Actilo.bundle.json", "actilo", "Actilo", ".actilo")
# Names used up to 1.9.13. They are kept only to recognise, migrate and bridge older installations.
LEGACY = Layout("Windows-MCP.exe", "WindowsMCP.bundle.json", "windows-mcp", "WindowsMCP", ".windows-mcp")

NAME = "Actilo"
PACKAGE = CURRENT.server
PROTOCOL = CURRENT.server
EXECUTABLE = CURRENT.executable
APP_ID = "B52D94AA-CB15-4BC1-BE81-8AD6A19A0C99"  # Unchanged: it is the identity of the installed program
MAINTAINER = "Jia001me"
LEGACY_SETUP_PUBLISHER = "CyanQX"  # Stored in the uninstall entries written by older installers.
REPOSITORY_SLUG = f"{MAINTAINER}/Actilo"
REPOSITORY = f"https://github.com/{REPOSITORY_SLUG}"
RELEASES = REPOSITORY + "/releases/latest"


def layout_of_receipt(receipt: dict) -> Layout:
    """Receipts written since 1.9.14 name their layout; every older receipt used the previous names."""
    return CURRENT if receipt.get("layout") == CURRENT.server else LEGACY


def release_version():
    return version(PACKAGE)


def installer_name(value):
    return f"{NAME}_{value}_setup.exe"

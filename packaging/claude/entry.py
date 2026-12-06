"""Executed by the plugin's isolated Windows CPython; its ._pth binds the package paths."""

import sys
import pywin32_bootstrap  # noqa: F401 -- the wheel's documented DLL registration, without running .pth files
from actilo.claude_runtime import run

if __name__ == "__main__":
    run("directory", sys.argv[1:])

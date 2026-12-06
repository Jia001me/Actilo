"""Run the bundled source with the isolated Windows interpreter, including for helpers."""

import sys
from pathlib import Path

if __name__ == "__main__":
    import pywin32_bootstrap  # noqa: F401 -- register the wheel's native DLL directories

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from actilo.claude_runtime import run

    run("directory", sys.argv[1:])

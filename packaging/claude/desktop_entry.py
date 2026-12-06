"""Windowed frozen entry. A desktop extension has no Manager or update command."""

import sys
from actilo.claude_runtime import run

if __name__ == "__main__":
    run("desktop", sys.argv[1:])

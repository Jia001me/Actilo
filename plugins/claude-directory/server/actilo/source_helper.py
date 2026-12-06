"""Private helper entry for ordinary source installations, including editable installs."""

if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from actilo.claude_runtime import run_helper

    run_helper(sys.argv[1:])

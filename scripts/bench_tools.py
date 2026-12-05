"""Measure real Win32 actions on the opt-in fixture, with the normal policy and input checks."""

import argparse
import json
import os
from pathlib import Path
import sys

import pytest
from actilo.infrastructure.config import SPEEDS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument("--speed", choices=tuple(SPEEDS), default="balanced")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--baseline", type=Path, help="Compare P50/P95 against a run of the same speed")
    args = parser.parse_args()
    if os.getenv("ACTILO_DESKTOP_TESTS") != "1" or not 1 <= args.samples <= 200:
        parser.error("set ACTILO_DESKTOP_TESTS=1 and choose 1..200 samples; this moves the real pointer")
    root = Path(__file__).resolve().parents[1]
    result = {}

    class Benchmark:
        @pytest.fixture
        def benchmark_run(self):
            return args, result

    code = pytest.main([str(root / "tests/desktop/bench_tools_case.py"), "--fixture-cursor",
                        "-q", "-p", "no:cacheprovider"], plugins=[Benchmark()])
    if code or not result:
        return int(code or 1)
    regressions = []
    if args.baseline:
        prior = json.loads(args.baseline.read_text(encoding="utf-8"))
        if prior["speed"] != result["speed"]:
            parser.error("baseline must use the same speed")
        for name, metrics in result["tools"].items():
            for key in ("p50_ms", "p95_ms"):
                if metrics[key] > 1.2 * prior["tools"][name][key]:
                    regressions.append(f"{name} {key}")
    result["regressions_over_20_percent"] = regressions
    report = json.dumps(result, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report + "\n", encoding="utf-8")
    print(report)
    return int(bool(regressions))


if __name__ == "__main__":
    sys.exit(main())

"""Run Glyph's offline runtime checks with Python 3.10+ and Node on PATH.

Usage: python scripts/verify_project.py

Runs full unittest discovery (including the Node-based reader UI checks), then
verifies the committed portable reader matches current source. Diagnostics stream
directly to the terminal. This does not install dependencies, run inference,
contact providers, rebuild archives, or validate project memory. Existing tests
may use local loopback services and report platform-specific skips.
"""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def _run_check(label: str, command: list[str], *, timeout: int | None = None) -> bool:
    print(f"\n[offline runtime] {label}", flush=True)
    try:
        result = subprocess.run(command, cwd=ROOT, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"FAILED: {label}: {exc}", file=sys.stderr, flush=True)
        return False
    if result.returncode != 0:
        print(f"FAILED: {label} (exit {result.returncode})", file=sys.stderr, flush=True)
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    node = shutil.which("node")
    if node is None:
        print("verify_project: Node must be on PATH; reader UI checks must not be skipped.",
              file=sys.stderr)
        return 2
    if not _run_check("Node prerequisite", [node, "--version"], timeout=10):
        return 2

    tests_passed = _run_check(
        "Full unittest discovery, including reader UI checks",
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"])
    archive_passed = _run_check(
        "Portable reader freshness",
        [sys.executable, str(ROOT / "scripts" / "build_reader.py"),
         "--check", str(ROOT / "examples" / "reader" / "glyph-reader.pyz")])
    if tests_passed and archive_passed:
        print("\nOffline runtime checks passed.", flush=True)
        return 0
    print("\nOffline runtime checks failed; see diagnostics above.", file=sys.stderr, flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

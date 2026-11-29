"""Start the local agent without depending on the caller's working directory."""

from pathlib import Path
import runpy
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
runpy.run_module("reader.codex_worker", run_name="__main__")

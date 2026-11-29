"""Inspect a Glyph and report its current opening route without running it.

Optional executable checks search PATH only. No authentication, model, GPU,
generation, download, installation, registry, browser or worker probe is run.
"""

import argparse
import json
from pathlib import Path
import shutil
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from glyph.inspection import inspect_file


def diagnose(path: str | Path, *, check_executables: bool = False) -> dict:
    inspected = inspect_file(path)
    neural = inspected.header.kind == "neural"
    route = {
        "desktop_reader": "unsupported" if neural else "supported_container",
        "receiver": "experimental-neural-receiver" if neural else "connected-capable-agent",
        "runtime_readiness": "unverified",
        "reason": (
            "This valid experimental neural-state file requires the explicit pinned neural "
            "receiver (scripts/neural_probe.py receive). The desktop reader and Codex worker "
            "do not execute this profile. Model, tensor compatibility and GPU readiness "
            "have not been checked."
            if neural else
            "The desktop reader accepts this description container. Realization requires "
            "a connected agent compatible with the selected form and profile; availability, "
            "authentication and per-form capability have not been checked."
        ),
    }
    executable_checks = {"checked": check_executables, "method": "PATH presence only"}
    if check_executables:
        executable_checks["found"] = {name: shutil.which(name) is not None
                                       for name in ("codex", "blender")}
    return {
        "schema_version": 1,
        "file": inspected.as_dict(),
        "route": route,
        "runtime": {
            "python_version": ".".join(map(str, sys.version_info[:3])),
            "python_supported": sys.version_info >= (3, 10),
            "executables": executable_checks,
            "authentication": "unverified",
            "model": "unverified",
            "gpu": "unverified",
        },
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--json", action="store_true", help="emit structured diagnostics")
    parser.add_argument("--check-executables", action="store_true",
                        help="check only whether Codex and Blender are present on PATH")
    args = parser.parse_args(argv)
    try:
        report = diagnose(args.file, check_executables=args.check_executables)
    except (OSError, ValueError, UnicodeError) as exc:
        if args.json:
            print(json.dumps({"schema_version": 1, "error": str(exc)}, ensure_ascii=True))
        else:
            print(f"glyph doctor: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=True, indent=2))
    else:
        artifact = report["file"]
        print(f"Valid GLF v{artifact['wire_version']} {artifact['kind']} container "
              f"({artifact['file_bytes']} bytes).")
        if artifact["forms"]:
            print("Declared forms: " + ", ".join(artifact["forms"]))
        print(report["route"]["reason"])
        print("Integrity verified; authenticity and semantic fidelity remain unverified.")
        if args.check_executables:
            for name, found in report["runtime"]["executables"]["found"].items():
                print(f"{name}: {'found' if found else 'not found'} on PATH; execution not tested.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

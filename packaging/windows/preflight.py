"""Non-generating package smoke check; no browser, worker or registry access."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from glyph.inspection import inspect_file
from glyph.interpreter import realization_request


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    report = {"schema_version": 1, "status": "failed", "generated": False,
              "browser_opened": False, "registry_changed": False,
              "python_version": sys.version.split()[0],
              "executable": str(Path(sys.executable).resolve())}
    try:
        inspected = inspect_file(args.file)
        report.update(inspection=inspected.as_dict(), artifact_sha256=inspected.sha256)
        if inspected.header.kind == "description":
            request = realization_request(inspected.records)
            report.update(request_sha256=hashlib.sha256(request.encode("utf-8")).hexdigest(),
                          route="local-reader", status="inspected")
        else:
            report.update(route="explicit-compatible-neural-receiver", status="unsupported",
                          reason="The portable desktop package inspects this profile but does not run its model-pinned neural receiver.")
    except (OSError, ValueError, UnicodeError) as error:
        report["error"] = str(error)
    try:
        with args.report.open("x", encoding="utf-8", newline="\n") as target:
            json.dump(report, target, ensure_ascii=False, indent=2)
    except OSError as error:
        print(f"Glyph package check: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=True))
    return 0 if report["status"] == "inspected" else 2


if __name__ == "__main__":
    raise SystemExit(main())

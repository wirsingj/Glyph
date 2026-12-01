"""Inspect a GLF artifact or write its decoded realization request."""

import argparse
import json
from pathlib import Path
import sys

from .codec import GlyphError, MAX_FILE_BYTES
from .inspection import inspect_file
from .interpreter import realization_request
from . import neural_state
from .work_state import branch_state, continuation_request, load_state, read_staging, save_state, verify_parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="show validated records or neural-state metadata")
    inspect.add_argument("file", type=Path)
    inspect.add_argument("--json", action="store_true", help="show validated diagnostic metadata as JSON")
    run = commands.add_parser("run", help="write a realization request without generating media")
    run.add_argument("file", type=Path)
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--as", dest="kind", help="Select a declared realization form; the first is the default.")
    save = commands.add_parser("save-state", help="save explicitly supplied work-state staging JSON as binary GLF")
    save.add_argument("file", type=Path)
    save.add_argument("--output", type=Path, required=True)
    reopen = commands.add_parser("open-state", help="write a saved work-state continuation request without running an agent")
    reopen.add_argument("file", type=Path)
    reopen.add_argument("--output", type=Path, required=True)
    branch = commands.add_parser("branch-state", help="save explicit continued content linked to exact parent bytes")
    branch.add_argument("parent", type=Path)
    branch.add_argument("--state", type=Path, required=True, help="proposed v1 content staging, without supplied lineage")
    branch.add_argument("--operation", required=True, help="describe the completed transition, separate from the saved next operation")
    branch.add_argument("--output", type=Path, required=True)
    verify = commands.add_parser("verify-parent", help="check parent-byte identity and change attribution, not authenticity")
    verify.add_argument("child", type=Path)
    verify.add_argument("parent", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command in ("branch-state", "verify-parent"):
            with args.parent.open("rb") as source:
                parent_bytes = source.read(MAX_FILE_BYTES + 1)
            if args.command == "branch-state":
                child = branch_state(parent_bytes, read_staging(args.state), operation=args.operation)
                save_state(child, args.output)
                print(f"Saved continued state linked to its parent: {args.output}")
            else:
                with args.child.open("rb") as source:
                    child_bytes = source.read(MAX_FILE_BYTES + 1)
                print(json.dumps(verify_parent(child_bytes, parent_bytes), sort_keys=True))
            return 0
        if args.command == "save-state":
            save_state(read_staging(args.file), args.output)
            print(f"Saved binary work state: {args.output}")
            return 0
        if args.command == "open-state":
            request = continuation_request(load_state(args.file))
            with args.output.open("x", encoding="utf-8", newline="\n") as target:
                target.write(request)
            print(f"Wrote continuation request only: {args.output}")
            return 0
        inspected = inspect_file(args.file)
        if args.command == "inspect":
            if args.json:
                print(json.dumps(inspected.as_dict(), ensure_ascii=True, indent=2))
            else:
                sys.stdout.write(inspected.text())
        else:
            if inspected.header.kind == "neural":
                raise GlyphError("neural state requires the experimental neural receiver; "
                                 "it cannot be translated into a description prompt")
            request = realization_request(inspected.records, kind=args.kind)
            # Exclusive creation protects existing files, including the input artifact.
            with args.output.open("x", encoding="utf-8", newline="\n") as target:
                target.write(request)
            print(f"Wrote realization request only: {args.output}")
        return 0
    except (GlyphError, neural_state.NeuralStateError, OSError, UnicodeError) as exc:
        print(f"glyph: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

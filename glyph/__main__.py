"""Inspect a GLF artifact or write its decoded realization request."""

import argparse
import json
from pathlib import Path
import sys

from .codec import GlyphError
from .inspection import inspect_file
from .interpreter import realization_request
from . import neural_state
from .work_state import continuation_request, load_state, read_staging, save_state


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
    args = parser.parse_args(argv)
    try:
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

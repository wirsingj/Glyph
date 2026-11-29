"""Inspect a GLF artifact or write its decoded realization request."""

import argparse
from pathlib import Path
import sys

from .codec import GlyphError, MAX_FILE_BYTES, decode
from .interpreter import inspection_text, realization_request


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="show validated scene records")
    inspect.add_argument("file", type=Path)
    run = commands.add_parser("run", help="write a realization request without generating media")
    run.add_argument("file", type=Path)
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--as", dest="kind", help="Select a declared realization form; the first is the default.")
    args = parser.parse_args(argv)
    try:
        # Bound the read even when the on-disk file is unexpectedly large.
        with args.file.open("rb") as source:
            records = decode(source.read(MAX_FILE_BYTES + 1))
        if args.command == "inspect":
            sys.stdout.write(inspection_text(records))
        else:
            request = realization_request(records, kind=args.kind)
            # Exclusive creation protects existing files, including the input artifact.
            with args.output.open("x", encoding="utf-8", newline="\n") as target:
                target.write(request)
            print(f"Wrote realization request only: {args.output}")
        return 0
    except (GlyphError, OSError, UnicodeError) as exc:
        print(f"glyph: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

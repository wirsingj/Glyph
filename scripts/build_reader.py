"""Build a deterministic source-only Glyph reader for Python 3.10+.

Usage: python scripts/build_reader.py --output glyph-reader.pyz
Check: python scripts/build_reader.py --check glyph-reader.pyz
Recipient: python glyph-reader.pyz inspect creation.glf
           python glyph-reader.pyz run creation.glf --output request.txt

The archive needs no pip packages, checkout, capture script or source image.
It prepares requests only; image rendering still needs a separate capable agent.
ZIP_STORED and fixed member metadata produce identical archives from identical
source bytes. Building does not execute bundled code or register file handlers.
"""

import argparse
import io
from pathlib import Path
import stat
import sys
import zipfile


SOURCE_DIR = Path(__file__).resolve().parents[1] / "glyph"
MAX_SOURCE_FILES = 32
MAX_SOURCE_BYTES = 256 * 1024
MAX_TOTAL_SOURCE_BYTES = 1024 * 1024
REQUIRED_MODULES = {"__init__.py", "__main__.py", "codec.py", "interpreter.py", "neural_state.py", "inspection.py", "work_state.py"}
ARCHIVE_TIME = (1980, 1, 1, 0, 0, 0)
ENTRY_POINT = b'''"""Portable Glyph reader; no rendering or automatic tool use."""
import sys

if sys.version_info < (3, 10):
    raise SystemExit("Glyph reader requires Python 3.10 or newer.")

from glyph.__main__ import main

raise SystemExit(main())
'''


def reader_archive() -> bytes:
    """Package bounded local Python source without importing or executing it."""
    if SOURCE_DIR.is_symlink() or not SOURCE_DIR.is_dir():
        raise ValueError("reader source directory must be a real local directory")
    source_root = SOURCE_DIR.resolve()
    sources = []
    for source in SOURCE_DIR.glob("*.py"):
        if len(sources) >= MAX_SOURCE_FILES:
            raise ValueError("too many reader source files")
        if source.is_symlink() or not source.is_file():
            raise ValueError("reader source members must be regular files, not symlinks")
        if source.resolve().parent != source_root:
            raise ValueError("reader source member escapes its package directory")
        sources.append(source)
    if not REQUIRED_MODULES.issubset({source.name for source in sources}):
        raise ValueError("required reader source modules are missing")

    members = {"__main__.py": ENTRY_POINT}
    total = 0
    for source in sorted(sources, key=lambda item: item.name):
        with source.open("rb") as stream:
            data = stream.read(MAX_SOURCE_BYTES + 1)
        if len(data) > MAX_SOURCE_BYTES:
            raise ValueError("reader source member exceeds size limit")
        total += len(data)
        if total > MAX_TOTAL_SOURCE_BYTES:
            raise ValueError("reader sources exceed total size limit")
        data.decode("utf-8", errors="strict")
        members[f"glyph/{source.name}"] = data

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_STORED) as archive:
        for name, data in sorted(members.items()):
            member = zipfile.ZipInfo(name, date_time=ARCHIVE_TIME)
            member.compress_type = zipfile.ZIP_STORED
            member.create_system = 3
            member.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(member, data)
    return buffer.getvalue()


def build_reader(output: Path) -> int:
    """Create the archive exclusively, preserving every existing output path."""
    data = reader_archive()
    with output.open("xb") as target:
        target.write(data)
    return len(data)


def check_reader(archive: Path) -> int:
    """Compare a bounded archive read with current source; never execute it."""
    if archive.is_symlink() or not archive.is_file():
        raise ValueError("reader archive must be an existing regular file, not a symlink")
    expected = reader_archive()
    with archive.open("rb") as stream:
        actual = stream.read(len(expected) + 1)
    if actual != expected:
        raise ValueError(
            f"{archive} does not match current reader sources; rebuild to a new output path")
    return len(expected)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path, help="create a new archive exclusively")
    action.add_argument("--check", type=Path, help="check an existing archive against current source")
    args = parser.parse_args(argv)
    try:
        size = check_reader(args.check) if args.check is not None else build_reader(args.output)
    except (OSError, ValueError) as exc:
        print(f"build_reader: {exc}", file=sys.stderr)
        return 2
    if args.check is not None:
        print(f"Portable reader matches current source: {args.check} ({size} bytes)")
    else:
        print(f"Built portable Python 3.10+ reader: {args.output} ({size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

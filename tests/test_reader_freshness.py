"""Read-only archive freshness checks against the packaged source boundary."""

from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import build_reader


BUILDER = Path(__file__).resolve().parents[1] / "scripts" / "build_reader.py"


class ReaderFreshnessTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.sources = self.base / "glyph"
        self.sources.mkdir()
        # These bytes must be packaged without importing or executing them.
        for name in sorted(build_reader.REQUIRED_MODULES, reverse=True):
            (self.sources / name).write_text(
                f"raise AssertionError('must not execute {name}')\n", encoding="utf-8")
        source_patch = patch.object(build_reader, "SOURCE_DIR", self.sources)
        source_patch.start()
        self.addCleanup(source_patch.stop)
        self.archive = self.base / "reader.pyz"
        build_reader.build_reader(self.archive)
        self.original = self.archive.read_bytes()

    def test_identical_source_bytes_match_across_locations_and_metadata(self):
        copied = self.base / "another-source"
        copied.mkdir()
        for source in sorted(self.sources.iterdir()):
            target = copied / source.name
            target.write_bytes(source.read_bytes())
            os.utime(target, (946684800, 946684800))
        with patch.object(build_reader, "SOURCE_DIR", copied):
            self.assertEqual(build_reader.check_reader(self.archive), len(self.original))
            second = self.base / "second.pyz"
            build_reader.build_reader(second)
        self.assertEqual(second.read_bytes(), self.original)
        self.assertEqual(self.archive.read_bytes(), self.original)

    def test_each_packaged_module_change_is_detected_without_replacing_archive(self):
        for name in sorted(build_reader.REQUIRED_MODULES):
            with self.subTest(module=name):
                source = self.sources / name
                original_source = source.read_bytes()
                source.write_bytes(original_source + b"# changed implementation\n")
                with self.assertRaisesRegex(ValueError, "does not match current reader sources"):
                    build_reader.check_reader(self.archive)
                self.assertEqual(self.archive.read_bytes(), self.original)
                source.write_bytes(original_source)
                self.assertEqual(build_reader.check_reader(self.archive), len(self.original))

    def test_added_packaged_module_is_detected(self):
        (self.sources / "new_module.py").write_text("# new package source\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "does not match current reader sources"):
            build_reader.check_reader(self.archive)
        self.assertEqual(self.archive.read_bytes(), self.original)

    def test_unpackaged_files_do_not_invalidate_archive(self):
        (self.sources / "notes.md").write_text("outside the package boundary", encoding="utf-8")
        nested = self.sources / "__pycache__"
        nested.mkdir()
        (nested / "nested.py").write_text("# not a package member", encoding="utf-8")
        self.assertEqual(build_reader.check_reader(self.archive), len(self.original))

    def test_changed_truncated_and_extended_archive_fail_without_mutation(self):
        for altered in (b"!" + self.original[1:], self.original[:-1], self.original + b"!"):
            with self.subTest(length=len(altered)):
                self.archive.write_bytes(altered)
                with self.assertRaisesRegex(ValueError, "does not match current reader sources"):
                    build_reader.check_reader(self.archive)
                self.assertEqual(self.archive.read_bytes(), altered)

    def test_oversized_archive_read_is_bounded_without_zip_parsing(self):
        self.archive.write_bytes(self.original + b"x" * (2 * 1024 * 1024))
        real_open = Path.open
        reads = []
        read_limit = len(self.original) + 1

        class BoundedReader:
            def __init__(self, stream):
                self.stream = stream

            def read(self, size=-1):
                reads.append(size)
                if size < 0 or size > read_limit:
                    raise AssertionError("archive read exceeded its bound")
                return self.stream.read(size)

        @contextmanager
        def tracked_open(path, mode="r", *args, **kwargs):
            with real_open(path, mode, *args, **kwargs) as stream:
                yield BoundedReader(stream) if path == self.archive else stream

        with patch.object(Path, "open", tracked_open):
            with self.assertRaisesRegex(ValueError, "does not match current reader sources"):
                build_reader.check_reader(self.archive)
        self.assertEqual(reads, [len(self.original) + 1])
        self.assertEqual(self.archive.stat().st_size, len(self.original) + 2 * 1024 * 1024)

    def test_missing_and_directory_archive_fail_without_creating_output(self):
        missing = self.base / "missing.pyz"
        for path in (missing, self.base):
            with self.subTest(path=path):
                with self.assertRaisesRegex(ValueError, "existing regular file"):
                    build_reader.check_reader(path)
        self.assertFalse(missing.exists())

    def test_cli_checks_real_source_and_rejects_mixed_actions(self):
        def invoke(*arguments):
            return subprocess.run(
                [sys.executable, str(BUILDER), *map(str, arguments)], cwd=self.base,
                capture_output=True, text=True, encoding="utf-8", timeout=10)

        # The subprocess uses the checkout's source, independent of our fixture patch.
        actual = self.base / "actual.pyz"
        result = invoke("--output", actual)
        self.assertEqual(result.returncode, 0, result.stderr)
        original = actual.read_bytes()
        result = invoke("--check", actual)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("matches current source", result.stdout)
        self.assertEqual(actual.read_bytes(), original)
        unused = self.base / "never-created.pyz"
        result = invoke("--check", actual, "--output", unused)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(unused.exists())
        result = invoke("--check", unused)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(unused.exists())
        actual.write_bytes(original + b"trailing junk")
        result = invoke("--check", actual)
        self.assertEqual(result.returncode, 2)
        self.assertIn("does not match current reader sources", result.stderr)
        self.assertEqual(actual.read_bytes(), original + b"trailing junk")


if __name__ == "__main__":
    unittest.main()

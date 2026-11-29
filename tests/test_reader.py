"""Portable-reader checks: code-only packaging and execution away from the repo."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from glyph import Record, decode, encode, realization_request


REPO = Path(__file__).resolve().parents[1]
BUILDER = REPO / "scripts" / "build_reader.py"


def independent_artifact():
    return encode((
        Record("TITLE", ("Stone above a narrow plinth",)),
        Record("ENTITY", ("stone", "sculpture", "A smooth oval granite stone")),
        Record("ENTITY", ("plinth", "support", "A narrow red wooden plinth")),
        Record("RELATION", ("stone", "balances upon", "plinth")),
        Record("REQUIRE", ("scene", "Both objects appear in a quiet empty room")),
        Record("REALIZE", ("image", "Daylight architectural photograph")),
    ))


class PortableReaderTests(unittest.TestCase):
    def invoke(self, arguments, cwd):
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        return subprocess.run([sys.executable, *map(str, arguments)], cwd=cwd,
                              env=environment, capture_output=True, text=True,
                              encoding="utf-8", timeout=10)

    def build(self, target, cwd):
        result = self.invoke([BUILDER, "--output", target], cwd)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(target.is_file())

    def test_build_is_reproducible(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            first, second = base / "one.pyz", base / "two.pyz"
            self.build(first, base)
            self.build(second, base)
            self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_archive_contains_only_the_reader(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            reader = base / "reader.pyz"
            self.build(reader, base)
            with zipfile.ZipFile(reader) as archive:
                names = {name for name in archive.namelist() if not name.endswith("/")}
                self.assertEqual(names, {"__main__.py", "glyph/__init__.py",
                                         "glyph/__main__.py", "glyph/codec.py",
                                         "glyph/interpreter.py"})
                self.assertIsNone(archive.testzip())
                for name in names:
                    self.assertNotIn(b"source.png", archive.read(name))
                    self.assertNotIn(b"source-prompt.txt", archive.read(name))
                    self.assertNotIn(b"capture_surfing_cat", archive.read(name))

    def test_builder_does_not_overwrite_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            existing = base / "reader.pyz"
            original = b"existing user-owned file"
            existing.write_bytes(original)
            result = self.invoke([BUILDER, "--output", existing], base)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(existing.read_bytes(), original)

    def test_isolated_reader_and_artifact_reproduce_direct_request(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            reader = base / "reader.pyz"
            self.build(reader, base)
            artifact = base / "independent.glf"
            artifact.write_bytes(independent_artifact())
            self.assertEqual({path.name for path in base.iterdir()},
                             {"reader.pyz", "independent.glf"})
            output = base / "request.txt"
            result = self.invoke(["-I", reader, "run", artifact, "--output", output], base)
            self.assertEqual(result.returncode, 0, result.stderr)
            expected = realization_request(decode(artifact.read_bytes())).encode("utf-8")
            self.assertEqual(output.read_bytes(), expected)
            inspection = self.invoke(["-I", reader, "inspect", artifact], base)
            self.assertEqual(inspection.returncode, 0, inspection.stderr)
            self.assertIn("granite stone", inspection.stdout)
            self.assertIn("balances upon", inspection.stdout)

    def test_packaged_reader_preserves_existing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            reader = base / "reader.pyz"
            self.build(reader, base)
            artifact = base / "independent.glf"
            artifact.write_bytes(independent_artifact())
            output = base / "request.txt"
            output.write_bytes(b"retain this request")
            result = self.invoke(["-I", reader, "run", artifact, "--output", output], base)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(output.read_bytes(), b"retain this request")


if __name__ == "__main__":
    unittest.main()

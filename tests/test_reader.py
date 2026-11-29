"""Portable-reader checks: code-only packaging and execution away from the repo."""

import os
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from glyph import Record, decode, encode, realization_request
from scripts import build_reader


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
                                         "glyph/interpreter.py", "glyph/neural_state.py", "glyph/inspection.py",
                                         "glyph/work_state.py"})
                self.assertIsNone(archive.testzip())
                for name in names:
                    self.assertNotIn(b"source.png", archive.read(name))
                    self.assertNotIn(b"source-prompt.txt", archive.read(name))
                    self.assertNotIn(b"capture_surfing_cat", archive.read(name))

    def test_build_rejects_a_source_tree_missing_required_work_state_module(self):
        with tempfile.TemporaryDirectory() as directory:
            copied = Path(directory) / "glyph"
            copied.mkdir()
            for source in (REPO / "glyph").glob("*.py"):
                if source.name != "work_state.py":
                    (copied / source.name).write_bytes(source.read_bytes())
            output = Path(directory) / "incomplete.pyz"
            with patch.object(build_reader, "SOURCE_DIR", copied):
                with self.assertRaisesRegex(ValueError, "required reader source modules are missing"):
                    build_reader.build_reader(output)
            self.assertFalse(output.exists())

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
            structured = self.invoke(["-I", reader, "inspect", artifact, "--json"], base)
            self.assertEqual(structured.returncode, 0, structured.stderr)
            self.assertEqual(json.loads(structured.stdout)["forms"], ["image"])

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

    def test_isolated_reader_inspects_neural_data_without_a_model_runtime(self):
        from glyph.neural_state import encode_neural
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            reader = base / "reader.pyz"
            self.build(reader, base)
            artifact = base / "state.glf"
            artifact.write_bytes(encode_neural(
                {"profile": "glyph-kv-v1", "model_id": "test-model"}, b"opaque-tensors"))
            result = self.invoke(["-I", reader, "inspect", artifact], base)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("test-model", result.stdout)
            self.assertIn("version 128", result.stdout)
            self.assertNotIn("opaque-tensors", result.stdout)
            structured = self.invoke(["-I", reader, "inspect", artifact, "--json"], base)
            self.assertEqual(structured.returncode, 0, structured.stderr)
            descriptor = json.loads(structured.stdout)
            self.assertEqual(descriptor["profile"], "glyph-kv-v1")
            self.assertEqual(descriptor["tensor_validation"], "not_performed")
            self.assertEqual(descriptor["runtime_readiness"], "unverified")
            output = base / "request.txt"
            run = self.invoke(["-I", reader, "run", artifact, "--output", output], base)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("neural receiver", run.stderr)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()

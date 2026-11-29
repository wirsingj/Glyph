"""Local dependency snapshots and synthetic formal runs; no model execution."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from glyph.neural_state import encode_neural
from scripts import neural_dependencies as dependencies
from scripts import run_neural_experiment as experiment
from scripts.neural_cases import cases


class DependencyClosureTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-local-sources-")
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.root, self.snapshot = self.base / "source", self.base / "snapshot"
        self.root.mkdir()
        self.write("entry.py", "from package.child import value\n")
        self.write("package/__init__.py", "from . import initialize\n")
        self.write("package/initialize.py", "# package startup dependency\n")
        self.write("package/child.py", "from .nested import value\n")
        self.write("package/nested.py", "value = 1\n")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def names(self):
        return dependencies.local_sources(self.root, ("entry.py",))

    def frozen(self):
        hashes = dependencies.source_hashes(self.root, self.names())
        dependencies.snapshot_sources(self.root, self.snapshot, hashes)
        return hashes

    def test_transitive_relative_imports_include_package_initialization(self):
        self.assertEqual(self.names(), ("entry.py", "package/__init__.py", "package/child.py",
                                       "package/initialize.py", "package/nested.py"))

    def test_namespace_conditional_alias_and_parent_relative_imports(self):
        self.write("entry.py", "import namespace.module as alias\nfrom package import child\n")
        self.write("namespace/module.py", "def later():\n    from package.sub import child\n")
        self.write("package/sub/__init__.py", "# inner initializer\n")
        self.write("package/sub/child.py", "from ..nested import value\n")
        names = self.names()
        self.assertIn("namespace/module.py", names)
        self.assertIn("package/sub/__init__.py", names)
        self.assertIn("package/sub/child.py", names)
        self.assertIn("package/nested.py", names)

    def test_source_is_parsed_without_executing_imports_or_statements(self):
        sentinel = self.base / "must-not-exist"
        self.write("entry.py", f"raise RuntimeError('must not import')\nopen({str(sentinel)!r}, 'w')\n"
                              "import torch\nimport package.child\n")
        original_import = __import__

        def guarded_import(name, *args, **kwargs):
            if name.split(".")[0] in ("torch", "package"):
                raise AssertionError("discovery imported inspected code")
            return original_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=guarded_import):
            names = self.names()
        self.assertIn("package/child.py", names)
        self.assertNotIn("torch.py", names)
        self.assertFalse(sentinel.exists())

    def test_new_transitive_import_invalidates_previous_complete_manifest(self):
        hashes = self.frozen()
        self.write("package/child.py", "from .nested import value\nfrom .added import other\n")
        self.write("package/added.py", "other = 2\n")
        with self.assertRaisesRegex(ValueError, "complete import closure"):
            dependencies.verify_sources(self.root, self.snapshot, hashes, self.names())

    def test_changed_and_missing_live_sources_cannot_pass(self):
        hashes = self.frozen()
        for name in ("package/__init__.py", "package/nested.py"):
            path = self.root / name
            original = path.read_bytes()
            for replacement in (None, original + b"\n# changed\n"):
                if replacement is None:
                    path.unlink()
                else:
                    path.write_bytes(replacement)
                with self.subTest(name=name, missing=replacement is None), self.assertRaises(ValueError):
                    dependencies.verify_sources(self.root, self.snapshot, hashes, self.names())
                path.write_bytes(original)

    def test_changed_and_missing_snapshot_dependencies_cannot_pass(self):
        hashes = self.frozen()
        for name in ("package/__init__.py", "package/nested.py"):
            path = self.snapshot / name
            original = path.read_bytes()
            for replacement in (None, original + b"\n# changed\n"):
                if replacement is None:
                    path.unlink()
                else:
                    path.write_bytes(replacement)
                with self.subTest(name=name, missing=replacement is None), \
                        self.assertRaisesRegex(ValueError, "runtime snapshot"):
                    dependencies.verify_sources(self.root, self.snapshot, hashes, self.names())
                path.write_bytes(original)

    def test_snapshot_creation_never_overwrites_existing_evidence(self):
        hashes = self.frozen()
        original = (self.snapshot / "entry.py").read_bytes()
        with self.assertRaises(FileExistsError):
            dependencies.snapshot_sources(self.root, self.snapshot, hashes)
        self.assertEqual((self.snapshot / "entry.py").read_bytes(), original)

    def test_invalid_paths_and_oversized_sources_are_rejected(self):
        for name in ("../outside.py", "package/../entry.py", "/absolute.py", "package\\child.py", 1):
            with self.subTest(name=name), self.assertRaises(ValueError):
                dependencies.read_source(self.root, name)
        self.write("entry.py", "x" * (dependencies.MAX_SOURCE_BYTES + 1))
        with self.assertRaisesRegex(ValueError, "bound"):
            self.names()

    def test_actual_experiment_covers_transitive_codec_and_package_modules(self):
        names = set(experiment.code_paths())
        self.assertTrue({"glyph/__init__.py", "glyph/codec.py", "glyph/interpreter.py",
                         "glyph/neural_state.py", "scripts/neural_dependencies.py",
                         "scripts/prepare_neural_model.py", "scripts/qualify_neural_model.py"} <= names)
        self.assertNotIn("glyph/inspection.py", names)
        self.assertNotIn("reader/server.py", names)


class FormalSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-formal-sources-")
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.output = self.base / "run"
        self.arguments = ["--python", sys.executable, "--model-dir", str(self.base / "synthetic-model"),
                          "--output-dir", str(self.output)]

    def test_complete_snapshot_exists_before_first_capture(self):
        def fail_capture(command, directory):
            protocol = json.loads((self.output / "protocol.json").read_text(encoding="utf-8"))
            self.assertEqual(protocol["local_dependency_scope"], dependencies.SCOPE)
            dependencies.verify_sources(experiment.ROOT, self.output / "runtime",
                                        protocol["code_sha256"], experiment.code_paths())
            return {"exit_code": 2}
        with patch.object(experiment, "invoke", side_effect=fail_capture) as invoked, \
                redirect_stdout(io.StringIO()):
            self.assertEqual(experiment.main(self.arguments), 2)
        invoked.assert_called_once()

    def test_tampered_snapshot_prevents_first_model_invocation(self):
        original = experiment.snapshot_sources

        def alter_snapshot(root, snapshot, hashes):
            original(root, snapshot, hashes)
            (snapshot / "glyph/codec.py").unlink()

        with patch.object(experiment, "snapshot_sources", side_effect=alter_snapshot), \
                patch.object(experiment, "invoke", side_effect=AssertionError("model must not start")) as invoked, \
                self.assertRaisesRegex(ValueError, "runtime snapshot"):
            experiment.main(self.arguments)
        invoked.assert_not_called()

    def test_snapshot_tampering_during_last_receiver_prevents_completion_report(self):
        response = {"text": "synthetic output", "token_ids": [1], "first_logits_sha256": "a" * 64}
        receiver_count = 0

        def child(command, directory):
            nonlocal receiver_count
            mode = command[3]
            if mode == "capture":
                target = Path(command[command.index("--output-dir") + 1])
                target.mkdir(parents=True)
                for kind in ("full", "suffix", "unenriched"):
                    (target / (kind + ".glf")).write_bytes(encode_neural(
                        {"profile": "glyph-kv-v1", "model_id": "synthetic"}, b"opaque fixture"))
                experiment.write_json(target / "live.json", {"results": {"full": response}})
            elif mode == "receive":
                target = Path(command[command.index("--output") + 1])
                experiment.write_json(target, response)
                receiver_count += 1
                if receiver_count == 2:
                    (self.output / "runtime/glyph/interpreter.py").unlink()
            else:
                raise AssertionError(mode)
            return {"exit_code": 0, "timed_out": False}

        with patch.object(experiment, "cases", return_value=cases()[:2]), \
                patch.object(experiment, "CONDITIONS", ("full",)), \
                patch.object(experiment, "invoke", side_effect=child), redirect_stdout(io.StringIO()), \
                self.assertRaisesRegex(ValueError, "runtime snapshot"):
            experiment.main(self.arguments)
        self.assertEqual(receiver_count, 2)
        self.assertFalse((self.output / "report.json").exists())
        self.assertTrue((self.output / "receiver/001/assessment.json").exists())


if __name__ == "__main__":
    unittest.main()

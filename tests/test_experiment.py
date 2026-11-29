"""Manifest identity/input failures with local synthetic evidence; no generation."""

import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import experiment_manifest as ex


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="glyph-manifest-test-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.output = self.root / "frozen.json"
        self.bindings = {}
        for role in ("source", "capture", "request", "adapter", "rubric"):
            path = self.root / f"private-{role}.txt"
            path.write_bytes(f"synthetic {role} evidence\n".encode())
            self.bindings[role] = path
        self.plan = {
            "schema_version": 1, "experiment_id": "synthetic-fixture",
            "origin_mode": "native_authorship", "capture_boundary": "An explicit synthetic fixture.",
            "operation": "Test hashing, not semantic preservation.", "allowed_variation": [],
            "trial_count": 4,
            "assets": [{"id": role, "role": role} for role in self.bindings],
            "conditions": [
                {"id": "captured", "kind": "glyph", "description": "Synthetic capture condition.",
                 "trials": 2, "input_assets": ["capture", "request", "adapter"]},
                {"id": "baseline", "kind": "informed_baseline", "description": "Synthetic baseline condition.",
                 "trials": 2, "input_assets": ["request", "adapter"]},
            ],
        }

    def freeze(self):
        return ex.freeze(self.plan, self.bindings, self.output)

    def test_roundtrip_binds_all_bytes_and_declarations_without_paths_or_contents(self):
        original = copy.deepcopy(self.plan)
        receipt = self.freeze()
        self.assertEqual(ex.verify(self.output, self.bindings, receipt["manifest_sha256"]), receipt)
        self.assertEqual(self.plan, original)
        frozen = json.loads(self.output.read_bytes())
        self.assertEqual(frozen["trial_count"], 4)
        for asset in frozen["assets"]:
            raw = self.bindings[asset["id"]].read_bytes()
            self.assertEqual(asset["bytes"], len(raw))
            self.assertEqual(asset["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertNotIn(raw.strip(), self.output.read_bytes())
        self.assertNotIn(str(self.root), self.output.read_text())
        self.assertNotIn("private-", self.output.read_text())

    def test_each_asset_mutation_and_missing_asset_reject(self):
        receipt = self.freeze()
        for identity, path in self.bindings.items():
            raw = path.read_bytes()
            with self.subTest(asset=identity, failure="same_size_change"):
                path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
                with self.assertRaisesRegex(ex.ExperimentError, "asset bytes or hash changed"):
                    ex.verify(self.output, self.bindings, receipt["manifest_sha256"])
                path.write_bytes(raw)
            with self.subTest(asset=identity, failure="missing"):
                path.unlink()
                with self.assertRaises(ex.ExperimentError):
                    ex.verify(self.output, self.bindings, receipt["manifest_sha256"])
                path.write_bytes(raw)

    def test_manifest_mutation_fails_external_identity(self):
        receipt = self.freeze()
        frozen = json.loads(self.output.read_bytes())
        frozen["allowed_variation"] = ["Different claim after freezing."]
        self.output.write_bytes(ex._canonical(frozen))
        with self.assertRaisesRegex(ex.ExperimentError, "manifest hash changed"):
            ex.verify(self.output, self.bindings, receipt["manifest_sha256"])

    def test_exclusive_and_deterministic_publication(self):
        first = self.freeze()
        frozen_bytes = self.output.read_bytes()
        with self.assertRaisesRegex(ex.ExperimentError, "destination must be new"):
            self.freeze()
        self.assertEqual(self.output.read_bytes(), frozen_bytes)
        second = ex.freeze(self.plan, self.bindings, self.root / "second.json")
        self.assertEqual(first, second)
        self.assertEqual(list(self.root.glob(".glyph-manifest-*")), [])

    def test_publication_failure_leaves_no_partial_manifest(self):
        with patch.object(ex.os, "link", side_effect=OSError("synthetic disk failure")):
            with self.assertRaises(ex.ExperimentError):
                self.freeze()
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob(".glyph-manifest-*")), [])

    def test_invalid_plan_and_unknown_inputs_fail_before_output(self):
        mutations = [
            lambda p: p.update(unknown=True),
            lambda p: p.update(schema_version=True),
            lambda p: p.update(origin_mode="guess"),
            lambda p: p.update(experiment_id="../private"),
            lambda p: p.update(capture_boundary=""),
            lambda p: p.update(operation="\ud800"),
            lambda p: p.update(allowed_variation=[""]),
            lambda p: p.update(trial_count=3),
            lambda p: p["conditions"][0].update(trials=True),
            lambda p: p["conditions"][0].update(input_assets=["unknown", "adapter"]),
            lambda p: p["conditions"][0].update(input_assets=["capture", "request"]),
            lambda p: p["conditions"][0].update(kind="not-a-condition"),
            lambda p: p["assets"][0].update(path="private.png"),
            lambda p: p["assets"][0].update(role="unknown"),
            lambda p: p["assets"].append(dict(p["assets"][0])),
            lambda p: p["assets"].pop(),
            lambda p: p["conditions"].append(dict(p["conditions"][0])),
        ]
        for index, mutation in enumerate(mutations):
            with self.subTest(index=index):
                plan = copy.deepcopy(self.plan)
                mutation(plan)
                with self.assertRaises(ex.ExperimentError):
                    ex.freeze(plan, self.bindings, self.output)
                self.assertFalse(self.output.exists())

    def test_missing_extra_and_invalid_bindings_reject(self):
        for bindings in ({}, {**self.bindings, "extra": self.root},
                         {**self.bindings, "source": None}):
            with self.subTest(bindings=list(bindings)):
                with self.assertRaises(ex.ExperimentError):
                    ex.freeze(self.plan, bindings, self.output)
                self.assertFalse(self.output.exists())

    def test_wrong_state_condition_requires_its_capture_and_bound_inputs(self):
        self.plan["conditions"][0]["kind"] = "wrong_state"
        self.plan["conditions"][0]["input_assets"] = ["request", "adapter"]
        with self.assertRaises(ex.ExperimentError):
            self.freeze()
        self.plan["conditions"][0]["input_assets"] = ["capture", "request", "adapter", "adapter"]
        with self.assertRaises(ex.ExperimentError):
            self.freeze()
        self.assertFalse(self.output.exists())

    def test_frozen_document_schema_validated_even_with_matching_external_hash(self):
        self.freeze()
        original = json.loads(self.output.read_bytes())
        mutations = [
            lambda p: p.update(kind="unknown"),
            lambda p: p.update(extra=True),
            lambda p: p["assets"][0].update(bytes=True),
            lambda p: p["assets"][0].update(sha256="not-a-hash"),
            lambda p: p["assets"][0].update(path="private.png"),
        ]
        for index, mutate in enumerate(mutations):
            with self.subTest(index=index):
                frozen = copy.deepcopy(original)
                mutate(frozen)
                raw = ex._canonical(frozen)
                self.output.write_bytes(raw)
                with self.assertRaises(ex.ExperimentError):
                    ex.verify(self.output, self.bindings, hashlib.sha256(raw).hexdigest())

    def test_symlink_input_is_not_followed(self):
        link = self.root / "input-link"
        try:
            link.symlink_to(self.bindings["source"])
        except OSError:
            self.skipTest("symlink creation unavailable for this account")
        with self.assertRaises(ex.ExperimentError):
            ex.freeze(self.plan, {**self.bindings, "source": link}, self.output)
        self.assertFalse(self.output.exists())

    def test_missing_nonregular_empty_and_oversized_inputs_reject(self):
        for target in (self.root / "missing", self.root):
            with self.subTest(target=target.name):
                with self.assertRaises(ex.ExperimentError):
                    ex.freeze(self.plan, {**self.bindings, "source": target}, self.output)
        self.bindings["source"].write_bytes(b"")
        with self.assertRaises(ex.ExperimentError):
            self.freeze()
        self.bindings["source"].write_bytes(b"x" * 21)
        with patch.object(ex, "MAX_ASSET_BYTES", 20):
            with self.assertRaises(ex.ExperimentError):
                self.freeze()
        with patch.object(ex, "MAX_TOTAL_BYTES", 20):
            with self.assertRaises(ex.ExperimentError):
                self.freeze()
        self.assertFalse(self.output.exists())

    @unittest.skipUnless(hasattr(os, "mkfifo"), "POSIX special file test")
    def test_fifo_rejected_without_blocking(self):
        fifo = self.root / "fifo"
        os.mkfifo(fifo)
        with self.assertRaises(ex.ExperimentError):
            ex.freeze(self.plan, {**self.bindings, "source": fifo}, self.output)

    def test_detects_change_to_earlier_asset_during_later_hash(self):
        original = ex._file_bytes
        def changing(path, maximum, label, collect=False):
            result = original(path, maximum, label, collect)
            if label == "rubric":
                self.bindings["source"].write_bytes(b"changed source after its hash")
            return result
        with patch.object(ex, "_file_bytes", side_effect=changing):
            with self.assertRaisesRegex(ex.ExperimentError, "changed during verification"):
                self.freeze()
        self.assertFalse(self.output.exists())

    def test_strict_bounded_json(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'\xff', b'[' * 2000):
            path = self.root / "input.json"
            path.write_bytes(raw)
            with self.subTest(raw=raw[:20]):
                with self.assertRaises(ex.ExperimentError):
                    ex.read_json(path)
        with patch.object(ex, "MAX_JSON_BYTES", 10):
            with self.assertRaises(ex.ExperimentError):
                ex.read_json(path)

    def test_rebinding_to_same_bytes_is_portable_without_leaking_paths(self):
        receipt = self.freeze()
        relocated = self.root / "relocated"
        relocated.mkdir()
        bindings = {}
        for identity, source in self.bindings.items():
            bindings[identity] = relocated / identity
            bindings[identity].write_bytes(source.read_bytes())
        self.assertEqual(ex.verify(self.output, bindings, receipt["manifest_sha256"]), receipt)

    def test_cli_freeze_verify_and_changed_input_exit(self):
        plan = self.root / "plan.json"
        plan.write_text(json.dumps(self.plan), encoding="utf-8")
        bindings = self.root / "bindings.json"
        bindings.write_text(json.dumps({key: value.name for key, value in self.bindings.items()}), encoding="utf-8")
        base = [sys.executable, "-m", "scripts.experiment_manifest"]
        result = subprocess.run(base + ["freeze", "--plan", str(plan), "--bindings", str(bindings),
                                       "--output", str(self.output)], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        receipt = json.loads(result.stdout)
        command = base + ["verify", "--manifest", str(self.output), "--bindings", str(bindings),
                          "--sha256", receipt["manifest_sha256"]]
        checked = subprocess.run(command, capture_output=True, text=True, timeout=10)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.bindings["rubric"].write_bytes(b"revised scoring")
        failed = subprocess.run(command, capture_output=True, text=True, timeout=10)
        self.assertEqual(failed.returncode, 1)
        self.assertNotIn(str(self.root), failed.stderr)
        self.assertEqual(failed.stdout, "")


if __name__ == "__main__":
    unittest.main()

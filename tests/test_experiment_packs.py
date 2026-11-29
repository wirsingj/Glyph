"""Frozen recipient isolation and blinded evidence packs, without generation."""

import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import experiment_manifest as manifest
from scripts import experiment_packs as packs


ROOT = Path(__file__).resolve().parents[1]


class ExperimentPackTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-pack-test-")
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.bindings = {}
        data = {
            "original": ("source", "private-original.png", b"PRIVATE SOURCE IMAGE" * 12),
            "criteria": ("rubric", "private-criteria.txt", b"Private assessment rubric: keep coat, pose, board and uncertainty.\n" * 3),
            "capture": ("capture", "correct.glf", b"GLF\0captured furry cat and board relations"),
            "altered": ("capture", "wrong.glf", b"GLF\0changed cat and board relation"),
            "opening": ("request", "opening.txt", b"Open the supplied creation faithfully."),
            "baseline": ("request", "baseline.txt", b"A furry cat balances on a board; preserve uncertainty."),
            "adapter": ("adapter", "adapter.txt", b"Use this adapter in one bounded generation attempt."),
            "reader": ("dependency", "reader.pyz", b"Fixture portable interpreter bytes, not executable."),
        }
        self.assets = []
        for identity, (role, filename, raw) in data.items():
            path = self.base / filename
            path.write_bytes(raw)
            self.bindings[identity] = path
            self.assets.append({"id": identity, "role": role})
        self.plan = {"schema_version": 1, "experiment_id": "private-example", "origin_mode": "observational_reconstruction",
                     "capture_boundary": "Observed creation", "operation": "Fresh realization", "allowed_variation": [],
                     "trial_count": 6, "assets": self.assets, "conditions": [
                         {"id": "correct-private-label", "kind": "glyph", "description": "Captured file", "trials": 2,
                          "input_assets": ["capture", "opening", "adapter", "reader"]},
                         {"id": "baseline-private-label", "kind": "informed_baseline", "description": "Equal decoded text", "trials": 2,
                          "input_assets": ["baseline", "adapter", "reader"]},
                         {"id": "wrong-private-label", "kind": "wrong_state", "description": "Changed relationship", "trials": 2,
                          "input_assets": ["altered", "opening", "adapter", "reader"]}]}
        self.manifest = self.base / "manifest.json"
        self.manifest_receipt = manifest.freeze(self.plan, self.bindings, self.manifest)
        self.pack = self.base / "recipients"
        self.pack_receipt = packs.prepare(self.manifest, self.bindings,
                                         self.manifest_receipt["manifest_sha256"], self.pack)
        self.pack_hash = self.pack_receipt["pack_sha256"]
        self.index = json.loads((self.pack / "index.json").read_text(encoding="utf-8"))
        self.results = {}

    def supplied(self, trial):
        return {item["file"]: self.pack / "recipients" / trial["id"] / item["file"] for item in trial["inputs"]}

    def freeze_and_prepare(self, plan=None, name="candidate"):
        frozen = self.base / (name + ".json")
        receipt = manifest.freeze(plan or self.plan, self.bindings, frozen)
        return packs.prepare(frozen, self.bindings, receipt["manifest_sha256"], self.base / name)

    def outcome(self, number, status="success", *, partial=False):
        trial = self.index["trials"][number]
        result = self.base / f"result-input-{number}.txt"
        if status == "success" or partial:
            result.write_bytes(f"Candidate {number}: a furry cat beside a board.".encode())
        else:
            result = None
        output = self.base / f"record-{number}"
        receipt = packs.record(self.pack, self.pack_hash, trial["id"], status, self.supplied(trial), output,
                               result=result, reason="Private reason from C:/private/example", elapsed_seconds=1.25)
        self.results[trial["id"]] = {"directory": output, "sha256": receipt["receipt_sha256"]}
        return output

    def test_recipient_inventory_contains_only_frozen_inputs_and_no_condition_labels(self):
        document, index = packs.verify_pack(self.pack, self.pack_hash)
        self.assertEqual(len(index["trials"]), 6)
        self.assertEqual(len({item["id"] for item in index["trials"]}), 6)
        for trial in index["trials"]:
            directory = self.pack / "recipients" / trial["id"]
            receipt_raw = (directory / "inputs.json").read_bytes()
            self.assertEqual(set(path.name for path in directory.iterdir()),
                             {item["file"] for item in trial["inputs"]} | {"inputs.json"})
            for condition in self.plan["conditions"]:
                self.assertNotIn(condition["id"].encode(), receipt_raw)
            self.assertNotIn(str(self.base).encode(), receipt_raw)
            self.assertNotIn(b"private-original", receipt_raw)
            for item in trial["inputs"]:
                self.assertEqual((directory / item["file"]).read_bytes(), self.bindings[item["id"]].read_bytes())
                self.assertNotIn(item["role"], {"source", "rubric"})
            if trial["condition"] == "baseline-private-label":
                self.assertNotIn("capture", [item["role"] for item in trial["inputs"]])
        self.assertEqual(document["trial_count"], 6)

    def test_pack_is_portable_and_original_inputs_unchanged(self):
        before = {name: path.read_bytes() for name, path in self.bindings.items()}
        relocated = self.base / "relocated"
        shutil.copytree(self.pack, relocated)
        packs.verify_pack(relocated, self.pack_hash)
        for name, raw in before.items():
            self.assertEqual(self.bindings[name].read_bytes(), raw)

    def test_source_or_rubric_declared_as_recipient_input_is_rejected(self):
        for identity in ("original", "criteria"):
            plan = copy.deepcopy(self.plan)
            plan["conditions"][0]["input_assets"].append(identity)
            with self.subTest(identity=identity), self.assertRaisesRegex(manifest.ExperimentError, "source/rubric"):
                self.freeze_and_prepare(plan, identity + "-leak")
            self.assertFalse((self.base / (identity + "-leak")).exists())

    def test_byte_identical_private_alias_cannot_hide_under_dependency_role(self):
        self.bindings["reader"].write_bytes(self.bindings["original"].read_bytes())
        with self.assertRaisesRegex(manifest.ExperimentError, "alias"):
            self.freeze_and_prepare(name="alias-leak")

    def test_complete_raw_or_base64_private_payload_embedding_is_rejected(self):
        for number, encode in enumerate((lambda raw: raw, base64.b64encode)):
            self.bindings["baseline"].write_bytes(b"request prefix " + encode(self.bindings["criteria"].read_bytes()))
            with self.subTest(number=number), self.assertRaisesRegex(manifest.ExperimentError, "embeds complete"):
                self.freeze_and_prepare(name=f"embedded-{number}")

    def test_partial_descriptive_overlap_is_not_rejected_as_semantic_leakage(self):
        self.bindings["baseline"].write_bytes(b"Keep coat, pose, board and uncertainty. A furry cat balances.")
        result = self.freeze_and_prepare(name="overlap-allowed")
        self.assertEqual(len(result["trial_ids"]), 6)

    def test_explicit_private_name_and_path_references_are_rejected(self):
        for number, text in enumerate((self.bindings["original"].name, str(self.bindings["criteria"]))):
            self.bindings["opening"].write_text("Read the file " + text, encoding="utf-8")
            with self.subTest(number=number), self.assertRaisesRegex(manifest.ExperimentError, "explicit"):
                self.freeze_and_prepare(name=f"reference-{number}")

    def test_wrong_state_capture_must_be_frozen_and_different(self):
        self.bindings["altered"].write_bytes(self.bindings["capture"].read_bytes())
        with self.assertRaisesRegex(manifest.ExperimentError, "wrong-state capture"):
            self.freeze_and_prepare(name="same-control")
        self.bindings["altered"].write_bytes(b"changed after freeze")
        with self.assertRaisesRegex(manifest.ExperimentError, "asset bytes"):
            packs.prepare(self.manifest, self.bindings, self.manifest_receipt["manifest_sha256"], self.base / "late-change")

    def test_unknown_pack_file_and_modified_supplied_file_are_rejected(self):
        trial = self.index["trials"][0]
        extra = self.pack / "recipients" / trial["id"] / "private.txt"
        extra.write_bytes(b"not declared")
        with self.assertRaisesRegex(manifest.ExperimentError, "unknown inputs"):
            packs.verify_pack(self.pack, self.pack_hash)
        extra.unlink()
        path = next(iter(self.supplied(trial).values()))
        path.write_bytes(b"changed supplied bytes")
        with self.assertRaisesRegex(manifest.ExperimentError, "bytes or hash"):
            packs.verify_pack(self.pack, self.pack_hash)

    def test_forged_index_requires_matching_external_hash(self):
        index = copy.deepcopy(self.index)
        index["trials"].pop()
        (self.pack / "index.json").write_bytes(manifest._canonical(index))
        with self.assertRaisesRegex(manifest.ExperimentError, "index hash"):
            packs.verify_pack(self.pack, self.pack_hash)

    def test_resealed_index_cannot_omit_a_declared_trial(self):
        index = copy.deepcopy(self.index)
        index["trials"].pop()
        raw = manifest._canonical(index)
        (self.pack / "index.json").write_bytes(raw)
        with self.assertRaisesRegex(manifest.ExperimentError, "omits declared"):
            packs.verify_pack(self.pack, hashlib.sha256(raw).hexdigest())

    def test_record_requires_exact_actual_supplied_inventory(self):
        trial = self.index["trials"][0]
        for supplied in ({}, {**self.supplied(trial), "unknown.txt": self.bindings["original"]}):
            with self.assertRaisesRegex(manifest.ExperimentError, "actual supplied input inventory"):
                packs.record(self.pack, self.pack_hash, trial["id"], "failure", supplied, self.base / "invalid-record")
        altered = dict(self.supplied(trial))
        altered[next(iter(altered))] = self.bindings["original"]
        with self.assertRaisesRegex(manifest.ExperimentError, "bytes or hash"):
            packs.record(self.pack, self.pack_hash, trial["id"], "failure", altered, self.base / "altered-record")

    def test_record_binds_actual_result_partial_failure_and_evidence(self):
        result_dir = self.outcome(0, "failure", partial=True)
        receipt = json.loads((result_dir / "receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt["status"], "failure")
        self.assertEqual(receipt["elapsed_seconds"], 1.25)
        self.assertEqual(receipt["supplied_inputs"], packs._recipient_info(self.index["trials"][0])["inputs"])
        self.assertEqual(receipt["files"][0]["sha256"], hashlib.sha256((result_dir / receipt["files"][0]["file"]).read_bytes()).hexdigest())
        trial = self.index["trials"][1]
        log = self.base / "private-log.txt"
        log.write_bytes(b"private exact generated prompt or process receipt")
        report = packs.record(self.pack, self.pack_hash, trial["id"], "unsupported", self.supplied(trial),
                              self.base / "unsupported", evidence=[log])
        self.assertEqual(report["status"], "unsupported")
        self.assertEqual((self.base / "unsupported/evidence-000.txt").read_bytes(), log.read_bytes())

    def test_success_without_result_and_invalid_duration_fail(self):
        trial = self.index["trials"][0]
        with self.assertRaisesRegex(manifest.ExperimentError, "actual result"):
            packs.record(self.pack, self.pack_hash, trial["id"], "success", self.supplied(trial), self.base / "no-result")
        for elapsed in (-1, True, float("nan"), float("inf"), "private text"):
            with self.subTest(elapsed=elapsed), self.assertRaises(manifest.ExperimentError):
                packs.record(self.pack, self.pack_hash, trial["id"], "failure", self.supplied(trial),
                             self.base / "bad-duration", elapsed_seconds=elapsed)

    def test_no_operation_overwrites_existing_output_or_adds_evidence_inside_pack(self):
        before = (self.pack / "index.json").read_bytes()
        with self.assertRaises(FileExistsError):
            packs.prepare(self.manifest, self.bindings, self.manifest_receipt["manifest_sha256"], self.pack)
        self.assertEqual((self.pack / "index.json").read_bytes(), before)
        self.outcome(0)
        existing = self.base / "record-0"
        receipt_before = (existing / "receipt.json").read_bytes()
        trial = self.index["trials"][0]
        with self.assertRaises(FileExistsError):
            packs.record(self.pack, self.pack_hash, trial["id"], "failure", self.supplied(trial), existing)
        self.assertEqual((existing / "receipt.json").read_bytes(), receipt_before)
        with self.assertRaisesRegex(manifest.ExperimentError, "outside"):
            packs.record(self.pack, self.pack_hash, trial["id"], "failure", self.supplied(trial), self.pack / "new")

    def test_review_shuffles_labels_and_keeps_failures_unsupported_and_missing_trials(self):
        self.outcome(0)
        self.outcome(1, "failure", partial=True)
        self.outcome(2, "unsupported")
        output = self.base / "review"
        with patch.object(packs.secrets.SystemRandom, "shuffle", side_effect=lambda rows: rows.reverse()) as shuffle:
            result = packs.review(self.pack, self.pack_hash, self.bindings, self.results, output)
        shuffle.assert_called_once()
        view = json.loads((output / "reviewers/review.json").read_text(encoding="utf-8"))
        private = json.loads((output / "private-map.json").read_text(encoding="utf-8"))
        self.assertEqual(result["trial_count"], 6)
        self.assertEqual(len(view["items"]), 6)
        self.assertEqual([item["status"] for item in view["items"]],
                         ["not_attempted", "not_attempted", "not_attempted", "unsupported", "failure", "success"])
        self.assertEqual({item["role"] for item in view["references"]}, {"source", "rubric"})
        review_raw = (output / "reviewers/review.json").read_bytes()
        for condition in self.plan["conditions"]:
            self.assertNotIn(condition["id"].encode(), review_raw)
        self.assertNotIn(b"C:/private", review_raw)
        for trial in self.index["trials"]:
            self.assertNotIn(trial["id"].encode(), review_raw)
        self.assertEqual(set(private["mapping"]), {item["id"] for item in view["items"]})
        self.assertFalse((output / "reviewers/private-map.json").exists())
        for reference in view["references"]:
            actual = (output / "reviewers" / reference["file"]).read_bytes()
            self.assertEqual(hashlib.sha256(actual).hexdigest(), reference["sha256"])

    def test_review_refuses_changed_original_or_missing_output_evidence(self):
        recorded = self.outcome(0)
        receipt = json.loads((recorded / "receipt.json").read_text(encoding="utf-8"))
        result_path = recorded / receipt["files"][0]["file"]
        original = result_path.read_bytes()
        result_path.unlink()
        with self.assertRaises(manifest.ExperimentError):
            packs.review(self.pack, self.pack_hash, self.bindings, self.results, self.base / "missing-result")
        result_path.write_bytes(original)
        self.bindings["original"].write_bytes(b"substituted source")
        with self.assertRaisesRegex(manifest.ExperimentError, "asset bytes"):
            packs.review(self.pack, self.pack_hash, self.bindings, self.results, self.base / "changed-source")

    def test_public_export_contains_no_private_asset_bodies_names_ids_or_reasons(self):
        self.outcome(0)
        self.outcome(1, "failure")
        self.outcome(2, "unsupported")
        output = self.base / "public.json"
        result = packs.export_public(self.pack, self.pack_hash, self.results, output)
        raw = output.read_bytes()
        public = json.loads(raw)
        self.assertEqual(public["counts"], {"failure": 1, "not_attempted": 3, "success": 1, "unsupported": 1})
        self.assertEqual(result["trial_count"], 6)
        for forbidden in (b"PRIVATE SOURCE", b"Private assessment", b"Private reason", b"C:/private",
                          b"private-example", b"private-label", b"Candidate 0", str(self.base).encode()):
            self.assertNotIn(forbidden, raw)
        before = raw
        with self.assertRaises(FileExistsError):
            packs.export_public(self.pack, self.pack_hash, self.results, output)
        self.assertEqual(output.read_bytes(), before)

    def test_resealed_receipt_cannot_smuggle_free_text_via_public_numeric_field(self):
        directory = self.outcome(0, "failure")
        path = directory / "receipt.json"
        receipt = json.loads(path.read_text(encoding="utf-8"))
        receipt["elapsed_seconds"] = "PRIVATE SOURCE CONTENT"
        raw = manifest._canonical(receipt)
        path.write_bytes(raw)
        self.results[receipt["trial_id"]]["sha256"] = hashlib.sha256(raw).hexdigest()
        with self.assertRaisesRegex(manifest.ExperimentError, "elapsed_seconds"):
            packs.export_public(self.pack, self.pack_hash, self.results, self.base / "unsafe-public.json")

    def test_bounded_expansion_and_nonregular_inputs_fail_before_output_creation(self):
        with patch.object(packs, "MAX_PACK_BYTES", 10), self.assertRaisesRegex(manifest.ExperimentError, "bound"):
            self.freeze_and_prepare(name="too-large")
        self.assertFalse((self.base / "too-large").exists())
        trial = self.index["trials"][0]
        supplied = self.supplied(trial)
        supplied[next(iter(supplied))] = self.base
        with self.assertRaises(manifest.ExperimentError):
            packs.record(self.pack, self.pack_hash, trial["id"], "failure", supplied, self.base / "directory-input")

    def test_cli_uses_relative_bindings_and_emits_portable_receipt_without_execution(self):
        bindings = self.base / "bindings.json"
        bindings.write_text(json.dumps({key: path.name for key, path in self.bindings.items()}), encoding="utf-8")
        output = self.base / "cli-pack"
        environment = dict(os.environ, PYTHONIOENCODING="ascii")
        command = [sys.executable, "-m", "scripts.experiment_packs", "prepare", "--manifest", str(self.manifest),
                   "--bindings", str(bindings), "--sha256", self.manifest_receipt["manifest_sha256"], "--output", str(output)]
        completed = subprocess.run(command, cwd=ROOT, env=environment, capture_output=True, timeout=15)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        receipt = json.loads(completed.stdout)
        self.assertEqual(len(receipt["trial_ids"]), 6)
        self.assertNotIn(str(self.base).encode(), completed.stdout)
        packs.verify_pack(output, receipt["pack_sha256"])
        repeated = subprocess.run(command, cwd=ROOT, env=environment, capture_output=True, timeout=15)
        self.assertNotEqual(repeated.returncode, 0)
        self.assertNotIn(str(self.base).encode(), repeated.stderr)

    def test_cli_records_reviews_and_exports_without_revealing_binding_paths(self):
        trial = self.index["trials"][0]
        supplied = self.base / "actual-inputs.json"
        supplied.write_text(json.dumps({name: str(path.relative_to(self.base))
                                       for name, path in self.supplied(trial).items()}), encoding="utf-8")
        candidate = self.base / "candidate.txt"
        candidate.write_bytes(b"A faithfully presented synthetic candidate.")
        outcome = self.base / "cli-outcome"

        def invoke(arguments):
            result = subprocess.run([sys.executable, "-m", "scripts.experiment_packs", *map(str, arguments)],
                                    cwd=ROOT, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn(str(self.base).encode(), result.stdout)
            return json.loads(result.stdout)

        recorded = invoke(["record", "--pack", self.pack, "--pack-sha256", self.pack_hash,
                           "--trial", trial["id"], "--status", "success", "--supplied-inputs", supplied,
                           "--result", candidate, "--elapsed-seconds", "2.5", "--output", outcome])
        records = self.base / "records.json"
        records.write_text(json.dumps({trial["id"]: {"directory": outcome.name,
                                                    "sha256": recorded["receipt_sha256"]}}), encoding="utf-8")
        bindings = self.base / "original-bindings.json"
        bindings.write_text(json.dumps({name: path.name for name, path in self.bindings.items()}), encoding="utf-8")
        reviewed = invoke(["review", "--pack", self.pack, "--pack-sha256", self.pack_hash,
                           "--records", records, "--bindings", bindings, "--output", self.base / "cli-review"])
        self.assertEqual(reviewed["trial_count"], 6)
        invoke(["export", "--pack", self.pack, "--pack-sha256", self.pack_hash,
                "--records", records, "--output", self.base / "cli-public.json"])
        public = json.loads((self.base / "cli-public.json").read_text(encoding="utf-8"))
        self.assertEqual(public["counts"]["success"], 1)
        self.assertEqual(public["counts"]["not_attempted"], 5)

    def test_pack_root_symlink_is_rejected_before_index_read(self):
        target = self.base / "linked-pack"
        try:
            target.symlink_to(self.pack, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Directory symlinks unavailable for this account")
        with patch.object(packs, "_raw", side_effect=AssertionError("must not read linked pack")), \
                self.assertRaisesRegex(manifest.ExperimentError, "non-symlink"):
            packs.verify_pack(target, self.pack_hash)


if __name__ == "__main__":
    unittest.main()

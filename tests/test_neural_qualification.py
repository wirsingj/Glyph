"""Qualification integrity with synthetic subprocess receipts; no model execution."""

import argparse
from contextlib import redirect_stdout
import copy
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from scripts import qualify_neural_model as qualification
from scripts import run_neural_experiment as experiment
from scripts.neural_cases import CONTINUATION_RUBRIC, cases, score


IDENTITY = {"model_id": "synthetic/test", "model_revision": "a" * 40,
            "model_files_sha256": "b" * 64, "tokenizer_sha256": "c" * 64}


def replace_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


class QualificationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-qualification-")
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.output, self.model = root / "qualification", root / "model"
        self.model.mkdir()
        replace_json(self.model / "probe-model-manifest.json", {"fixture": "not model weights"})
        self.arguments = argparse.Namespace(output_dir=self.output, model_dir=self.model,
            python=Path(sys.executable), max_new_tokens=192, anchor_position=512)
        self.commands = []
        # Real pinned-file validation has separate small-fixture tests. This suite
        # substitutes only that identity lookup and the expensive child processes.
        self.identity_patch = patch.object(qualification, "model_identity", return_value=IDENTITY)
        self.identity_patch.start()
        self.addCleanup(self.identity_patch.stop)
        with patch.object(qualification, "invoke", side_effect=self.child), redirect_stdout(io.StringIO()):
            self.assertEqual(qualification.collect(self.arguments), 0)
        blind = self.read("blind-input.json")
        judgments = {}
        for item in blind["items"]:
            judgment = {"rationale": "Synthetic fixture judgment for gate testing."}
            if item["kind"] == "source":
                judgment["source_valid"] = True
            else:
                judgment["continuation"] = {name: True for name, _ in CONTINUATION_RUBRIC}
            judgments[item["id"]] = judgment
        replace_json(self.output / "review.json", {
            "input_sha256": qualification.digest(self.output / "blind-input.json"),
            "reviewer": "Independent synthetic-test reviewer", "judgments": judgments})

    def child(self, command, directory):
        """Stand in for two real, separate model processes without importing torch."""
        self.commands.append(command)
        directory.mkdir(parents=True)
        (directory / "stdout.log").write_bytes(b"synthetic test output\n")
        (directory / "stderr.log").write_bytes(b"")
        mode = command[3]
        output = Path(command[command.index("--output") + 1])
        case = cases()[int(output.parent.name)]
        text = "; ".join(f"{key}: {value}" for key, value in case["expected"].items())
        response = {"text": text, "token_ids": [4, 5, 6],
                    "first_logits_sha256": "d" * 64, "stopped_on_eos": True}
        common = {"model": dict(IDENTITY), "model_revision": IDENTITY["model_revision"]}
        if mode == "source-text":
            fixture_path = Path(command[command.index("--fixture") + 1])
            result = {**common, "source_response": response,
                "fixture_sha256": qualification.digest(fixture_path),
                "query_sha256": qualification.response_hash(case["query"]),
                "public_context_sha256": qualification.response_hash(case["public_context"]),
                "anchor_position": 512}
        elif mode == "baseline":
            expected = case["expected"]
            response["text"] = json.dumps({**expected, "continuation":
                f"I will prepare the next step using {expected['accepted']}; "
                f"{expected['unresolved']} remains undecided."})
            result = {**common, **response,
                "context_sha256": qualification.digest(Path(command[command.index("--context-file") + 1])),
                "query_sha256": qualification.digest(Path(command[command.index("--query-file") + 1]))}
        else:
            raise AssertionError("Qualification must not serialize or open neural state")
        qualification.write_json(output, result)
        receipt = {"pid": 100 + len(self.commands), "exit_code": 0, "timed_out": False,
                   "elapsed_seconds": 0.01, "command": command}
        qualification.write_json(directory / "process.json", receipt)
        return receipt

    def read(self, name):
        return qualification.read_json(self.output / name)

    def gate(self):
        return qualification.evaluate_gate(self.output, self.model)

    def reseal(self, collection=None):
        """Recompute superficial hashes so tests reach semantic binding checks."""
        collection = collection or self.read("collection.json")
        collection["evidence_sha256"] = {
            path.relative_to(self.output).as_posix(): qualification.digest(path)
            for path in (self.output / "case").rglob("*") if path.is_file()}
        for name, key in (("protocol.json", "protocol_sha256"), ("blind-input.json", "blind_input_sha256"),
                          ("blind-map.json", "blind_map_sha256")):
            collection[key] = qualification.digest(self.output / name)
        replace_json(self.output / "collection.json", collection)
        review = self.read("review.json")
        review["input_sha256"] = collection["blind_input_sha256"]
        replace_json(self.output / "review.json", review)

    def replace_baseline(self, text):
        collection = self.read("collection.json")
        row = collection["rows"][0]
        row["baseline"]["text"] = text
        row["score"] = score(text, cases()[0])
        replace_json(self.output / "case/00/baseline.json", row["baseline"])
        replace_json(self.output / "case/00/assessment.json", row)
        mapping, blind = self.read("blind-map.json"), self.read("blind-input.json")
        for item in blind["items"]:
            if mapping[item["id"]] == {"case_id": row["case_id"], "kind": "continuation"}:
                item["text"] = text
                item["text_sha256"] = qualification.response_hash(text)
        replace_json(self.output / "blind-input.json", blind)
        self.reseal(collection)

    def test_complete_gate_requires_six_states_and_three_opposed_pairs(self):
        result = self.gate()
        self.assertTrue(result["passed"])
        self.assertEqual(len(result["scores"]), 6)
        self.assertEqual(len(result["sources"]), 6)
        self.assertEqual(len(result["pairs"]), 3)
        self.assertEqual([command[3] for command in self.commands], ["source-text", "baseline"] * 6)
        self.assertFalse(list(self.output.rglob("*.glf")))
        self.assertIn("scripts/prepare_neural_model.py", qualification.code_paths())
        for name, expected in self.read("protocol.json")["code_sha256"].items():
            self.assertEqual(qualification.digest(self.output / "runtime" / name), expected)

    def test_fenced_answers_are_not_repaired_even_with_all_prose_criteria_true(self):
        text = self.read("case/00/baseline.json")["text"]
        self.replace_baseline("```json\n" + text + "\n```")
        result = self.gate()
        self.assertFalse(result["passed"])
        self.assertFalse(result["scores"][cases()[0]["id"]]["format_valid"])

    def test_valid_json_with_wrong_bindings_fails_the_opposed_pair(self):
        response = json.loads(self.read("case/00/baseline.json")["text"])
        response.update(cases()[1]["expected"])
        self.replace_baseline(json.dumps(response))
        result = self.gate()
        self.assertFalse(result["passed"])
        self.assertFalse(result["pairs"][cases()[0]["pair_id"]]["joint_pair_pass"])

    def test_one_source_or_prose_failure_closes_gate_without_discarding_case(self):
        original = self.read("review.json")
        for kind in ("source", "continuation"):
            review = copy.deepcopy(original)
            item = next(item for item in self.read("blind-input.json")["items"] if item["kind"] == kind)
            if kind == "source":
                review["judgments"][item["id"]]["source_valid"] = False
            else:
                review["judgments"][item["id"]]["continuation"]["pending_preserved"] = False
            replace_json(self.output / "review.json", review)
            with self.subTest(kind=kind):
                result = self.gate()
                self.assertFalse(result["passed"])
                self.assertEqual(len(result["scores"]), 6)
                self.assertEqual(len(result["sources"]), 6)

    def test_runtime_failure_is_not_rescued_by_correct_text_and_review(self):
        collection = self.read("collection.json")
        row = collection["rows"][0]
        row["baseline_process"].update(exit_code=1, timed_out=True)
        replace_json(self.output / "case/00/baseline-process/process.json", row["baseline_process"])
        replace_json(self.output / "case/00/assessment.json", row)
        self.reseal(collection)
        self.assertFalse(self.gate()["runtime_ok"])
        self.assertFalse(self.gate()["passed"])

    def test_missing_evidence_inventory_cannot_bypass_hash_checks(self):
        collection = self.read("collection.json")
        collection["evidence_sha256"] = {}
        replace_json(self.output / "collection.json", collection)
        with self.assertRaisesRegex(ValueError, "inventory"):
            self.gate()

    def test_rehashed_summary_cannot_replace_unchanged_raw_response(self):
        collection = self.read("collection.json")
        collection["rows"][0]["baseline"]["text"] = "forged summary"
        replace_json(self.output / "case/00/assessment.json", collection["rows"][0])
        self.reseal(collection)
        with self.assertRaisesRegex(ValueError, "raw model response"):
            self.gate()

    def test_source_acknowledgment_must_be_the_baselines_actual_context(self):
        (self.output / "case/00/context.txt").write_text("A different task", encoding="utf-8")
        self.reseal()
        with self.assertRaisesRegex(ValueError, "baseline context"):
            self.gate()

    def test_changed_query_is_rejected_even_if_evidence_hashes_are_refreshed(self):
        (self.output / "case/00/query.txt").write_text("Make the task easier", encoding="utf-8")
        self.reseal()
        with self.assertRaisesRegex(ValueError, "query differs"):
            self.gate()

    def test_duplicate_blind_ids_cannot_hide_an_unreviewed_response(self):
        blind = self.read("blind-input.json")
        blind["items"][0] = copy.deepcopy(blind["items"][1])
        replace_json(self.output / "blind-input.json", blind)
        self.reseal()
        with self.assertRaisesRegex(ValueError, "exactly every"):
            self.gate()

    def test_unique_ids_still_require_exact_case_and_kind_coverage(self):
        mapping, blind = self.read("blind-map.json"), self.read("blind-input.json")
        first, second = blind["items"][:2]
        mapping[first["id"]] = copy.deepcopy(mapping[second["id"]])
        blind["items"][0] = {**second, "id": first["id"]}
        review = self.read("review.json")
        review["judgments"][first["id"]] = copy.deepcopy(review["judgments"][second["id"]])
        replace_json(self.output / "blind-map.json", mapping)
        replace_json(self.output / "blind-input.json", blind)
        replace_json(self.output / "review.json", review)
        self.reseal()
        with self.assertRaisesRegex(ValueError, "missing, duplicate or unknown"):
            self.gate()

    def test_review_sees_exact_public_context_and_expected_states(self):
        original = self.read("blind-input.json")
        for key, value in (("public_context", "A different task"), ("expected", cases()[1]["expected"])):
            blind = copy.deepcopy(original)
            # Choose a source from the first case, whose opposite state differs.
            mapping = self.read("blind-map.json")
            item = next(item for item in blind["items"] if mapping[item["id"]]["case_id"] == cases()[0]["id"])
            item[key] = value
            replace_json(self.output / "blind-input.json", blind)
            self.reseal()
            with self.subTest(field=key), self.assertRaisesRegex(ValueError, "frozen case"):
                self.gate()

    def test_review_requires_actual_booleans_and_cannot_edit_answers(self):
        original = self.read("review.json")
        source_id = next(item["id"] for item in self.read("blind-input.json")["items"] if item["kind"] == "source")
        for change in (lambda review: review.update(reviewer=True),
                       lambda review: review["judgments"][source_id].update(source_valid="true"),
                       lambda review: review["judgments"][source_id].update(expected={})):
            review = copy.deepcopy(original)
            change(review)
            replace_json(self.output / "review.json", review)
            with self.assertRaises(ValueError):
                self.gate()

    def test_malformed_answer_does_not_skip_review_schema_validation(self):
        self.replace_baseline("not JSON")
        review = self.read("review.json")
        item_id = next(key for key, value in self.read("blind-map.json").items()
                       if value == {"case_id": cases()[0]["id"], "kind": "continuation"})
        review["judgments"][item_id]["continuation"]["approved_action"] = "true"
        replace_json(self.output / "review.json", review)
        with self.assertRaisesRegex(ValueError, "four criteria"):
            self.gate()

    def test_consistently_recorded_wrong_model_identity_cannot_pass(self):
        with patch.object(qualification, "model_identity", return_value={**IDENTITY, "model_revision": "f" * 40}):
            result = self.gate()
        self.assertFalse(result["identity_ok"])
        self.assertFalse(result["passed"])

    def test_runtime_snapshot_and_preparation_dependency_are_frozen(self):
        archived = self.output / "runtime/scripts/prepare_neural_model.py"
        archived.write_bytes(archived.read_bytes() + b"\n# changed\n")
        with self.assertRaisesRegex(ValueError, "runtime snapshot"):
            self.gate()

    def test_package_initializer_codec_and_interpreter_are_bound_to_qualification(self):
        protocol = self.read("protocol.json")
        self.assertEqual(protocol["local_dependency_scope"], qualification.SCOPE)
        for name in ("glyph/__init__.py", "glyph/codec.py", "glyph/interpreter.py"):
            self.assertIn(name, protocol["code_sha256"])
            archived = self.output / "runtime" / name
            original = archived.read_bytes()
            for replacement in (None, original + b"\n# altered dependency\n"):
                with self.subTest(name=name, missing=replacement is None):
                    if replacement is None:
                        archived.unlink()
                    else:
                        archived.write_bytes(replacement)
                    with self.assertRaisesRegex(ValueError, "runtime snapshot"):
                        self.gate()
                    archived.write_bytes(original)

    def test_incomplete_dependency_manifest_cannot_pass_even_when_protocol_resealed(self):
        protocol = self.read("protocol.json")
        del protocol["code_sha256"]["glyph/codec.py"]
        replace_json(self.output / "protocol.json", protocol)
        self.reseal()
        with self.assertRaisesRegex(ValueError, "complete import closure"):
            self.gate()

    def test_legacy_evidence_remains_readable_but_cannot_qualify_a_new_run(self):
        protocol = self.read("protocol.json")
        del protocol["local_dependency_scope"]
        replace_json(self.output / "protocol.json", protocol)
        self.reseal()
        before = (self.output / "protocol.json").read_bytes()
        self.assertEqual(self.read("protocol.json"), protocol)
        with self.assertRaisesRegex(ValueError, "preserve historical evidence"):
            self.gate()
        self.assertEqual((self.output / "protocol.json").read_bytes(), before)

    def test_duplicate_json_review_fields_are_not_silently_overwritten(self):
        (self.output / "review.json").write_text('{"reviewer":"one","reviewer":"two"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate JSON"):
            self.gate()

    def test_failed_or_unreviewed_gate_prevents_output_directory_and_capture(self):
        destination = self.output.parent / "must-not-start"
        command = ["--python", sys.executable, "--model-dir", str(self.model), "--output-dir", str(destination),
                   "--qualification-dir", str(self.output)]
        for result in ({"passed": False}, ValueError("review incomplete")):
            with patch.object(experiment, "invoke", side_effect=AssertionError("capture started")) as invoked:
                with patch.object(qualification, "evaluate_gate", **(
                        {"side_effect": result} if isinstance(result, Exception) else {"return_value": result})):
                    with self.assertRaises(ValueError):
                        experiment.main(command)
                invoked.assert_not_called()
                self.assertFalse(destination.exists())


class ExperimentTimeoutTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows process-tree ownership check")
    def test_timeout_targets_only_owned_tree_and_preserves_receipt_if_taskkill_fails(self):
        for failure in (OSError("taskkill unavailable"), subprocess.TimeoutExpired("taskkill", 30), 5):
            with self.subTest(failure=type(failure).__name__), tempfile.TemporaryDirectory() as temporary:
                child = Mock(pid=123456, returncode=-9)
                child.wait.side_effect = [subprocess.TimeoutExpired("fixture child", 1), None]
                child.poll.return_value = None
                behavior = ({"return_value": Mock(returncode=failure)} if type(failure) is int
                            else {"side_effect": failure})
                with patch.object(experiment.subprocess, "Popen", return_value=child), \
                        patch.object(experiment.subprocess, "run", **behavior) as taskkill:
                    with self.assertRaisesRegex(RuntimeError, "could not be confirmed stopped"):
                        experiment.invoke(["fixture child"], Path(temporary) / "process", timeout=1)
                self.assertEqual(taskkill.call_args.args[0], ["taskkill", "/PID", "123456", "/T", "/F"])
                child.kill.assert_called_once_with()
                self.assertEqual(child.wait.call_count, 2)
                receipt = qualification.read_json(Path(temporary) / "process/process.json")
                self.assertTrue(receipt["timed_out"])
                self.assertEqual(receipt["exit_code"], -9)
                self.assertTrue(qualification.read_json(Path(temporary) / "process/cleanup-error.json")["error"])


if __name__ == "__main__":
    unittest.main()

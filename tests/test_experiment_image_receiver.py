"""Fixed image adapter tests: real portable decoder and fake generation CLI."""

import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from glyph import Record, decode, encode, realization_request
from scripts.build_reader import build_reader
from scripts.experiment_image_receiver import CLI_VERSION, DEPENDENCIES, ROOT, descriptor, run_trial
from scripts.neural_dependencies import local_sources


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII=")


class ImageExperimentReceiverTests(unittest.TestCase):
    def test_frozen_dependencies_cover_actual_static_import_closure(self):
        reachable = local_sources(ROOT, ["scripts/experiment_image_receiver.py"])
        self.assertEqual(set(DEPENDENCIES), set(reachable))
        self.assertEqual(len(DEPENDENCIES), len(set(DEPENDENCIES)))
        self.assertIn("glyph/work_state.py", reachable)
        self.assertEqual(set(descriptor(sys.executable)["dependency_sha256"]), set(reachable))

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-image-adapter-test-")
        self.root = Path(self.temporary.name).resolve()
        self.generated = self.root / "generated"
        self.generated.mkdir()
        self.artifact = self.root / "creation.glf"
        self.artifact.write_bytes(encode((Record("TITLE", ("Independent fixture",)),
            Record("ENTITY", ("lantern", "object", "An amber lantern")),
            Record("REALIZE", ("image", "Photographic")))))
        self.request = self.root / "complete-request.txt"
        self.request.write_bytes(realization_request(decode(self.artifact.read_bytes())).encode("utf-8"))
        self.request_hash = hashlib.sha256(self.request.read_bytes()).hexdigest()
        self.reader = self.root / "reader.pyz"
        build_reader(self.reader)
        self.reader_hash = hashlib.sha256(self.reader.read_bytes()).hexdigest()
        self.frozen = descriptor(sys.executable)

    def tearDown(self):
        self.temporary.cleanup()

    def command(self, mode="success"):
        script = self.root / ("fake_" + mode + ".py")
        script.write_text(
            "import base64,json,os,pathlib,sys,uuid\n"
            f"mode={mode!r}\n"
            f"version={CLI_VERSION!r}\n"
            "if sys.argv[-1:] == ['--version']:\n print('wrong version' if mode=='version' else version);raise SystemExit(0)\n"
            "if sys.argv[-2:] == ['login','status']:\n raise SystemExit(1 if mode=='auth' else 0)\n"
            "prompt=sys.stdin.read()\nthread=str(uuid.uuid4())\n"
            "pathlib.Path('observed.json').write_text(json.dumps({'args':sys.argv[1:],'env_keys':sorted(os.environ),'prompt':prompt}),encoding='utf-8')\n"
            f"directory=pathlib.Path({str(self.generated)!r})/thread\ndirectory.mkdir()\n"
            f"image=directory/'image.png';image.write_bytes(base64.b64decode({base64.b64encode(PNG).decode()!r}))\n"
            "print(json.dumps({'type':'thread.started','thread_id':thread}))\n"
            "print(json.dumps({'type':'turn.completed'}))\n"
            "out={'status':'error' if mode=='error' else 'success','image_path':str(image),'error':'bounded failure' if mode=='error' else ''}\n"
            "pathlib.Path(sys.argv[sys.argv.index('--output-last-message')+1]).write_text(json.dumps(out),encoding='utf-8')\n",
            encoding="utf-8")
        return [sys.executable, str(script)]

    def run_trial(self, trial, *, glyph=False, mode="success", **changes):
        arguments = dict(source=self.artifact if glyph else self.request, mode="glyph" if glyph else "text",
            portable_reader=self.reader if glyph else None, expected_reader_sha256=self.reader_hash if glyph else None,
            expected_request_sha256=self.request_hash, frozen_descriptor=self.frozen,
            work_root=self.root / "runs", trial_id=trial, command=self.command(mode), generated_root=self.generated)
        arguments.update(changes)
        return run_trial(**arguments)

    def test_glyph_and_full_text_produce_the_same_exact_request_in_fresh_processes(self):
        glyph = self.run_trial("opaqueA", glyph=True)
        text = self.run_trial("opaqueB")
        for trial, report in (("opaqueA", glyph), ("opaqueB", text)):
            self.assertEqual(report["status"], "completed", report)
            self.assertEqual(report["generation_attempts"], 1)
            self.assertEqual(report["request_sha256"], self.request_hash)
            self.assertEqual(report["result_sha256"], hashlib.sha256(PNG).hexdigest())
            self.assertEqual((self.root / "runs" / trial / "result.png").read_bytes(), PNG)
            self.assertEqual((self.root / "runs" / trial / "request.txt").read_bytes(), self.request.read_bytes())
        self.assertEqual(glyph["decode_returncode"], 0)
        self.assertIn("-I", glyph["decoder_command"])
        prompts = [json.loads((self.root / "runs" / trial / "codex" / "observed.json").read_bytes())["prompt"]
                   for trial in ("opaqueA", "opaqueB")]
        self.assertEqual(prompts[0], prompts[1])
        self.assertEqual(len(list(self.generated.iterdir())), 2)

    def test_policy_options_are_on_exec_and_parent_context_environment_is_not_inherited(self):
        with patch.dict(os.environ, {"CODEX_ADAPTER_TEST_CONTEXT": "hidden rubric sentinel",
                                     "OPENAI_API_KEY": "test-only-not-a-key"}):
            report = self.run_trial("policy")
        self.assertEqual(report["status"], "completed", report)
        observed = json.loads((self.root / "runs" / "policy" / "codex" / "observed.json").read_bytes())
        args = observed["args"]
        for option in ("--ignore-user-config", "--ignore-rules", "--strict-config", "--model"):
            self.assertGreater(args.index(option), args.index("exec"))
        self.assertIn("--no-daemon", args)
        self.assertIn("project_doc_max_bytes=0", args)
        self.assertIn("shell_tool", args)
        self.assertNotIn("CODEX_ADAPTER_TEST_CONTEXT", observed["env_keys"])
        self.assertNotIn("OPENAI_API_KEY", observed["env_keys"])
        self.assertNotIn("hidden rubric sentinel", observed["prompt"])

    def test_mismatched_request_or_decoder_never_starts_generation_and_keeps_failure_receipt(self):
        for trial, changes in (("request", {"expected_request_sha256": "0" * 64}),
                               ("decoder", {"glyph": True, "expected_reader_sha256": "0" * 64})):
            report = self.run_trial(trial, **changes)
            self.assertEqual(report["status"], "failed", report)
            self.assertEqual(report["generation_attempts"], 0)
            self.assertGreaterEqual(report["elapsed_seconds"], 0)
            self.assertTrue((self.root / "runs" / trial / "receipt.json").is_file())
            self.assertFalse((self.root / "runs" / trial / "codex").exists())

    def test_changed_adapter_and_runtime_auth_fail_before_generation(self):
        changed = {**self.frozen, "attempts": 2}
        for trial, changes in (("adapter", {"frozen_descriptor": changed}),
                               ("runtime", {"mode": "version"}), ("auth", {"mode": "auth"})):
            report = self.run_trial(trial, **changes)
            self.assertEqual(report["status"], "failed", report)
            self.assertEqual(report["generation_attempts"], 0)
            self.assertFalse((self.root / "runs" / trial / "result.png").exists())

    def test_generation_failure_is_retained_once_and_trial_cannot_be_overwritten(self):
        report = self.run_trial("failed", mode="error")
        self.assertEqual(report["status"], "failed", report)
        self.assertEqual(report["generation_attempts"], 1)
        self.assertIn("bounded failure", report["error"])
        receipt = self.root / "runs" / "failed" / "receipt.json"
        original = receipt.read_bytes()
        self.assertTrue((receipt.parent / "codex" / "invocation.json").is_file())
        self.assertFalse((receipt.parent / "result.png").exists())
        with self.assertRaises(FileExistsError):
            self.run_trial("failed")
        self.assertEqual(receipt.read_bytes(), original)
        self.assertEqual(len(list(self.generated.iterdir())), 1)

    def test_checkout_cannot_be_the_receiver_working_root(self):
        with self.assertRaisesRegex(Exception, "outside"):
            self.run_trial("forbidden", work_root=ROOT / ".glyph-demos" / "receiver-must-not-create")


if __name__ == "__main__":
    unittest.main()

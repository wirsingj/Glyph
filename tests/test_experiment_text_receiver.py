"""Fresh text receiver contract checks using real subprocesses with a fake CLI."""

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.experiment_text_receiver import CLI_VERSION, ROOT, descriptor, run_trial
from scripts.neural_dependencies import local_sources


class TextExperimentReceiverTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-text-adapter-test-")
        self.root = Path(self.temporary.name).resolve()
        self.request = self.root / "selected.txt"
        self.request.write_bytes("Continue the draft. Keep the door closed.\r\nCafé — exact wording.\n".encode("utf-8"))
        self.request_hash = hashlib.sha256(self.request.read_bytes()).hexdigest()
        self.frozen = descriptor(sys.executable)

    def tearDown(self):
        self.temporary.cleanup()

    def command(self, mode="success"):
        script = self.root / ("fake_" + mode + ".py")
        script.write_text(
            "import json,os,pathlib,sys,time,uuid\n"
            f"mode={mode!r}\nversion={CLI_VERSION!r}\n"
            "if sys.argv[-1:] == ['--version']:\n print('wrong version' if mode=='version' else version);raise SystemExit(0)\n"
            "if sys.argv[-2:] == ['login','status']:\n raise SystemExit(1 if mode=='auth' else 0)\n"
            "raw=sys.stdin.buffer.read()\nthread=str(uuid.uuid4())\n"
            "pathlib.Path('observed-prompt.txt').write_bytes(raw)\n"
            "pathlib.Path('observed.json').write_text(json.dumps({'args':sys.argv[1:],'env_keys':sorted(os.environ)}),encoding='utf-8')\n"
            "if mode=='timeout': time.sleep(5)\n"
            "print(json.dumps({'type':'thread.started','thread_id':thread}))\n"
            "print(json.dumps({'type':'turn.completed'}))\n"
            "out={'status':'error' if mode=='error' else 'success','text':'The door remained closed.','error':'bounded failure' if mode=='error' else ''}\n"
            "pathlib.Path(sys.argv[sys.argv.index('--output-last-message')+1]).write_text(json.dumps(out),encoding='utf-8')\n",
            encoding="utf-8")
        return [sys.executable, str(script)]

    def run_trial(self, trial, *, mode="success", **changes):
        arguments = dict(source=self.request, expected_request_sha256=self.request_hash,
                         frozen_descriptor=self.frozen, work_root=self.root / "runs",
                         trial_id=trial, command=self.command(mode))
        arguments.update(changes)
        return run_trial(**arguments)

    def test_exact_request_is_preserved_and_new_threads_return_markdown(self):
        reports = [self.run_trial(trial) for trial in ("a", "b")]
        self.assertNotEqual(reports[0]["thread_id"], reports[1]["thread_id"])
        for trial, report in zip(("a", "b"), reports):
            self.assertEqual(report["status"], "completed", report)
            self.assertEqual(report["generation_attempts"], 1)
            directory = self.root / "runs" / trial
            self.assertEqual((directory / "request.txt").read_bytes(), self.request.read_bytes())
            prompt = (directory / "codex" / "prompt.txt").read_bytes()
            self.assertIn(self.request.read_bytes(), prompt)
            self.assertEqual(prompt, (directory / "codex" / "observed-prompt.txt").read_bytes())
            self.assertEqual(report["prompt_sha256"], hashlib.sha256(prompt).hexdigest())
            self.assertEqual((directory / "result.md").read_bytes(), b"The door remained closed.")
            self.assertEqual(report["result_sha256"], hashlib.sha256(b"The door remained closed.").hexdigest())

    def test_descriptor_covers_complete_static_local_runtime(self):
        self.assertEqual(set(self.frozen["dependency_sha256"]),
                         set(local_sources(ROOT, ["scripts/experiment_text_receiver.py"])))
        self.assertIn("reader/codex_worker.py", self.frozen["dependency_sha256"])
        self.assertIn("scripts/neural_dependencies.py", self.frozen["dependency_sha256"])
        self.assertEqual(self.frozen["timeout_seconds"], 180)

    def test_exec_restrictions_and_parent_context_environment(self):
        with patch.dict(os.environ, {"UNRELATED_PRIVATE_CONTEXT": "rubric sentinel",
                                     "OPENAI_API_KEY": "not-a-real-key"}):
            report = self.run_trial("policy")
        self.assertEqual(report["status"], "completed", report)
        directory = self.root / "runs" / "policy" / "codex"
        observed = json.loads((directory / "observed.json").read_bytes())
        args = observed["args"]
        self.assertGreater(args.index("--ignore-rules"), args.index("exec"))
        self.assertIn("--ephemeral", args)
        self.assertEqual(args[args.index("--sandbox") + 1], "read-only")
        self.assertIn("image_generation", args)
        self.assertIn("shell_tool", args)
        self.assertNotIn("UNRELATED_PRIVATE_CONTEXT", observed["env_keys"])
        self.assertNotIn("OPENAI_API_KEY", observed["env_keys"])
        self.assertNotIn(b"rubric sentinel", (directory / "prompt.txt").read_bytes())

    def test_invalid_or_changed_request_stops_before_generation(self):
        cases = [(b"valid", "0" * 64), (b"nul\0", None), (b"\xff", None), (b" ", None)]
        for index, (raw, expected) in enumerate(cases):
            self.request.write_bytes(raw)
            report = self.run_trial("invalid" + str(index), expected_request_sha256=expected or hashlib.sha256(raw).hexdigest())
            self.assertEqual(report["status"], "failed", report)
            self.assertEqual(report["generation_attempts"], 0)
            directory = self.root / "runs" / ("invalid" + str(index))
            self.assertFalse((directory / "codex").exists())
            self.assertEqual((directory / "request.txt").read_bytes(), raw)

    def test_frozen_adapter_version_and_authentication_gate_generation(self):
        for trial, changes in (("adapter", {"frozen_descriptor": {**self.frozen, "attempts": 2}}),
                               ("version", {"mode": "version"}), ("auth", {"mode": "auth"})):
            report = self.run_trial(trial, **changes)
            self.assertEqual(report["status"], "failed", report)
            self.assertEqual(report["generation_attempts"], 0)
            self.assertFalse((self.root / "runs" / trial / "result.md").exists())

    def test_failed_attempt_is_retained_and_cannot_be_retried_in_place(self):
        report = self.run_trial("failed", mode="error")
        self.assertEqual(report["status"], "failed", report)
        self.assertEqual(report["generation_attempts"], 1)
        self.assertIn("bounded failure", report["error"])
        directory = self.root / "runs" / "failed"
        original = (directory / "receipt.json").read_bytes()
        self.assertTrue((directory / "codex" / "stdout.jsonl").is_file())
        with self.assertRaises(FileExistsError):
            self.run_trial("failed")
        self.assertEqual((directory / "receipt.json").read_bytes(), original)
        self.assertFalse((directory / "result.md").exists())

    def test_timeout_is_a_single_failed_attempt_with_logs(self):
        with patch("scripts.experiment_text_receiver.TIMEOUT_SECONDS", .2):
            report = self.run_trial("timeout", mode="timeout", frozen_descriptor=descriptor(sys.executable))
        self.assertEqual(report["status"], "failed", report)
        self.assertEqual(report["generation_attempts"], 1)
        self.assertIn("time limit", report["error"])
        self.assertLess(report["elapsed_seconds"], 5)
        self.assertTrue((self.root / "runs" / "timeout" / "codex" / "invocation.json").is_file())

    def test_work_root_and_trial_names_cannot_escape_experiment_boundary(self):
        for arguments in ({"work_root": ROOT / ".glyph-demos"}, {"trial_id": "../escape"}):
            with self.assertRaisesRegex(Exception, "outside|opaque"):
                run_trial(source=self.request, expected_request_sha256=self.request_hash,
                          frozen_descriptor=self.frozen, command=self.command(),
                          **{"work_root": self.root / "runs", "trial_id": "trial", **arguments})


if __name__ == "__main__":
    unittest.main()

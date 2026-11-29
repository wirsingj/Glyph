"""Worker boundaries exercised without credentials or real image generation."""

import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock

from glyph import Record, decode, encode, realization_request
from reader.codex_worker import Worker, WorkerError, WorkerLock, run_generation, validate_generated_image


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII=")
THREAD = "12345678-1234-1234-1234-123456789abc"
JOB = "1234567890abcdef1234567890abcdef"


class CodexWorkerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-worker-test-")
        self.base = Path(self.temporary.name)
        self.generated = self.base / "generated_images"
        self.generated.mkdir()

    def tearDown(self):
        self.temporary.cleanup()

    def fake_cli(self, mode="success"):
        script = self.base / ("fake_" + mode + ".py")
        script.write_text(
            "import base64,json,pathlib,sys,time\n"
            f"mode={mode!r}\nroot=pathlib.Path({str(self.generated)!r})\n"
            f"thread={THREAD!r}\npng=base64.b64decode({base64.b64encode(PNG).decode()!r})\n"
            "if sys.argv[1:]==['login','status']:\n print('Logged in using ChatGPT'); raise SystemExit(0)\n"
            "prompt=sys.stdin.read()\n"
            "if mode=='timeout': time.sleep(60)\n"
            "if mode=='large_stderr': sys.stderr.write('x'*(8*1024*1024+1))\n"
            "directory=root/thread; directory.mkdir()\n"
            "image=directory/'image.png'; image.write_bytes(png)\n"
            "if mode=='outside': image=root/'outside.png'; image.write_bytes(png)\n"
            "print(json.dumps({'type':'thread.started','thread_id':thread}))\n"
            "print(json.dumps({'type':'turn.failed' if mode=='failed_turn' else 'turn.completed'}))\n"
            "out={'status':'error' if mode=='reported_error' else 'success','image_path':str(image),"
            "'error':'image tool unavailable' if mode=='reported_error' else ''}\n"
            "target=pathlib.Path(sys.argv[sys.argv.index('--output-last-message')+1])\n"
            "target.write_text(json.dumps(out),encoding='utf-8')\n"
            "raise SystemExit(3 if mode=='nonzero' else 0)\n", encoding="utf-8")
        return [sys.executable, str(script)]

    def test_real_subprocess_delivers_fresh_thread_scoped_png_and_keeps_evidence_limit(self):
        request = "The only creative input: a lantern above a paper boat."
        work = self.base / "work"
        result = run_generation(self.fake_cli(), work, request, self.generated, timeout=5)
        self.assertEqual(result, PNG)
        self.assertEqual((work / "result.png").read_bytes(), PNG)
        self.assertIn(request, (work / "prompt.txt").read_text(encoding="utf-8"))
        evidence = json.loads((work / "generation.json").read_bytes())
        self.assertFalse(evidence["explicit_image_tool_event"])
        self.assertEqual(evidence["thread_id"], THREAD)

    def test_exit_zero_does_not_turn_reported_failure_into_success(self):
        with self.assertRaisesRegex(WorkerError, "image tool unavailable"):
            run_generation(self.fake_cli("reported_error"), self.base / "work", "request", self.generated, timeout=5)
        self.assertFalse((self.base / "work" / "result.png").exists())

    def test_failed_turn_and_nonzero_exit_are_rejected(self):
        for mode in ("failed_turn", "nonzero"):
            with self.subTest(mode=mode):
                root = self.generated / mode
                root.mkdir()
                self.generated = root
                with self.assertRaises(WorkerError):
                    run_generation(self.fake_cli(mode), self.base / mode, "request", self.generated, timeout=5)

    def test_returned_path_outside_exact_thread_is_rejected(self):
        with self.assertRaisesRegex(WorkerError, "exact CLI thread"):
            run_generation(self.fake_cli("outside"), self.base / "work", "request", self.generated, timeout=5)

    def test_fast_exit_cannot_bypass_stderr_size_limit(self):
        with self.assertRaisesRegex(WorkerError, "log limit"):
            run_generation(self.fake_cli("large_stderr"), self.base / "work", "request", self.generated, timeout=5)

    def test_timeout_terminates_actual_subprocess_without_retry(self):
        started = time.monotonic()
        with self.assertRaisesRegex(WorkerError, "time limit"):
            run_generation(self.fake_cli("timeout"), self.base / "work", "request", self.generated, timeout=0.2)
        self.assertLess(time.monotonic() - started, 5)
        self.assertFalse((self.base / "work" / "result.png").exists())

    def test_cached_image_corrupt_image_and_wrong_thread_are_rejected(self):
        directory = self.generated / THREAD
        directory.mkdir()
        image = directory / "image.png"
        image.write_bytes(PNG)
        now = time.time()
        os.utime(image, (now - 10, now - 10))
        with self.assertRaisesRegex(WorkerError, "not fresh"):
            validate_generated_image(str(image), self.generated, THREAD, now, now + 1)
        image.write_bytes(b"not a PNG")
        with self.assertRaises(ValueError):
            validate_generated_image(str(image), self.generated, THREAD, now - 1, now + 1)
        with self.assertRaises(WorkerError):
            validate_generated_image(str(image), self.generated, "../other", now - 1, now + 1)

    def test_duplicate_owner_cannot_change_status_and_lock_is_released(self):
        state = self.base / "state"
        state.mkdir()
        status = state / "codex-worker.json"
        status.write_bytes(b"original owner")
        with WorkerLock(state):
            with self.assertRaises(WorkerError):
                Worker(state, ["unused"]).run(check_auth=False)
            self.assertEqual(status.read_bytes(), b"original owner")
        with WorkerLock(state):
            pass

    def make_job(self):
        state = self.base / "state"
        directory = state / "jobs" / JOB
        directory.mkdir(parents=True)
        raw = encode((Record("TITLE", ("A lantern and boat",)),
            Record("ENTITY", ("lantern", "object", "An amber lantern")),
            Record("REALIZE", ("image", "Photographic"))))
        (directory / "artifact.glf").write_bytes(raw)
        (directory / "request.txt").write_text(realization_request(decode(raw)), encoding="utf-8", newline="\n")
        job = {"id": JOB, "kind": "image", "artifact_path": str(directory / "artifact.glf"),
               "creation_id": hashlib.sha256(raw).hexdigest(),
               "request_path": str(directory / "request.txt"), "lease_token": "a" * 48,
               "lease_until": time.time() + 300}
        return state, job, raw

    def test_startup_and_passive_poll_do_not_generate_and_shutdown_goes_offline(self):
        calls = []
        runner = Mock()
        worker = None

        def call(state, action, body):
            calls.append(action)
            if action == "next":
                worker.stop.set()
                return {"job": None}
            return {}

        worker = Worker(self.base / "state", ["unused"], call=call, runner=runner)
        self.assertEqual(worker.run(check_auth=False), 0)
        runner.assert_not_called()
        self.assertEqual(calls, ["register", "next", "offline"])
        status = json.loads((worker.state_dir / "codex-worker.json").read_bytes())
        self.assertEqual(status["status"], "offline")
        self.assertFalse(status["registered"])

    def test_heartbeats_continue_during_job_and_completion_preserves_glyph(self):
        state, job, original = self.make_job()
        calls, completions = [], []
        worker = None

        def call(state, action, body):
            calls.append(action)
            if action == "next":
                return {"job": job}
            if action == "complete":
                completions.append(body)
                worker.stop.set()
            return {}

        def runner(*args, **kwargs):
            time.sleep(0.09)
            return PNG

        worker = Worker(state, ["unused"], call=call, runner=runner, heartbeat_seconds=0.01)
        self.assertEqual(worker.run(check_auth=False), 0)
        self.assertGreaterEqual(calls.count("register"), 2)
        self.assertEqual(calls.count("next"), 1)
        self.assertEqual(base64.b64decode(completions[0]["result_base64"]), PNG)
        self.assertEqual(completions[0]["lease_token"], job["lease_token"])
        self.assertEqual(Path(job["artifact_path"]).read_bytes(), original)

    def test_failed_generation_is_failed_once_then_worker_goes_offline(self):
        state, job, _ = self.make_job()
        calls = []

        def call(state, action, body):
            calls.append(action)
            return {"job": job} if action == "next" else {}

        runner = Mock(side_effect=WorkerError("No native image tool"))
        worker = Worker(state, ["unused"], call=call, runner=runner)
        self.assertEqual(worker.run(check_auth=False), 2)
        self.assertEqual(runner.call_count, 1)
        self.assertEqual(calls, ["register", "next", "fail", "offline"])
        status = json.loads((state / "codex-worker.json").read_bytes())
        self.assertEqual(status["status"], "error")
        self.assertIn("No native image tool", status["error"])
        self.assertFalse(status["registered"])

    def test_mismatched_request_and_exhausted_lease_never_start_generator(self):
        state, job, _ = self.make_job()
        runner = Mock()
        worker = Worker(state, ["unused"], runner=runner)
        request = Path(job["request_path"])
        original = request.read_bytes()
        request.write_text("Substituted request", encoding="utf-8")
        with self.assertRaisesRegex(WorkerError, "does not match"):
            worker.handle_job(job)
        request.write_bytes(original)
        job["lease_until"] = time.time() + 10
        with self.assertRaisesRegex(WorkerError, "lease time"):
            worker.handle_job(job)
        runner.assert_not_called()

    def test_valid_other_creation_substituted_before_generation_is_rejected(self):
        state, job, _ = self.make_job()
        replacement = encode((Record("TITLE", ("Different creation",)),
            Record("ENTITY", ("boat", "object", "A red paper boat")),
            Record("REALIZE", ("image", "Photographic"))))
        Path(job["artifact_path"]).write_bytes(replacement)
        Path(job["request_path"]).write_text(realization_request(decode(replacement)), encoding="utf-8", newline="\n")
        runner = Mock()
        with self.assertRaisesRegex(WorkerError, "creation identity"):
            Worker(state, ["unused"], runner=runner).handle_job(job)
        runner.assert_not_called()

    def test_lost_heartbeat_cancels_generation_without_delivering_a_late_result(self):
        state, job, _ = self.make_job()
        calls = []
        registrations = 0

        def call(state, action, body):
            nonlocal registrations
            calls.append(action)
            if action == "register":
                registrations += 1
                if registrations > 1:
                    raise OSError("reader disconnected")
            return {"job": job} if action == "next" else {}

        def runner(*args, stop_event, **kwargs):
            self.assertTrue(stop_event.wait(2))
            return PNG

        worker = Worker(state, ["unused"], call=call, runner=runner, heartbeat_seconds=0.01)
        self.assertEqual(worker.run(check_auth=False), 2)
        self.assertNotIn("complete", calls)
        self.assertEqual(calls[-2:], ["fail", "offline"])
        status = json.loads((state / "codex-worker.json").read_bytes())
        self.assertFalse(status["registered"])
        self.assertIn("reader disconnected", status["error"])


if __name__ == "__main__":
    unittest.main()

"""Recipient readiness and non-blocking optional video setup, without inference."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from reader.codex_worker import StartupError, Worker, find_blender
from reader.readiness import project_readiness, read_status_bytes, session_fingerprint


class WorkerReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-worker-readiness-")
        self.root = Path(self.temporary.name)
        self.token = "private-reader-session-identity"
        (self.root / "connection.json").write_text(json.dumps({"token": self.token}))

    def tearDown(self):
        self.temporary.cleanup()

    def status(self):
        return json.loads(read_status_bytes(self.root / "codex-worker.json"))

    def wait_for(self, condition, seconds=3):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if condition():
                return
            time.sleep(.005)
        self.fail("The bounded readiness condition did not occur.")

    def test_startup_faults_have_specific_codes_and_never_register(self):
        cases = [
            (FileNotFoundError("private executable path"), "software_missing"),
            (PermissionError("private path denied"), "software_incompatible"),
            (OSError("private incompatible executable"), "software_incompatible"),
            (ValueError("private malformed command"), "software_incompatible"),
            (subprocess.TimeoutExpired(["secret-auth-command"], 15), "check_timed_out"),
        ]
        for failure, code in cases:
            with self.subTest(code=code, failure=type(failure).__name__):
                bridge, generation = Mock(return_value={}), Mock()
                worker = Worker(self.root, ["receiver"], call=bridge, runner=generation)
                with patch("reader.codex_worker.subprocess.run", side_effect=failure), \
                        patch("reader.codex_worker.find_blender") as video:
                    self.assertEqual(worker.run(), 2)
                status = self.status()
                self.assertEqual(status["readiness"], {"code": code, "video": "not_checked"})
                self.assertFalse(status["registered"])
                self.assertEqual(status["reader_session"], session_fingerprint(self.token))
                self.assertNotIn(self.token, json.dumps(status))
                self.assertNotIn("private", status["error"])
                self.assertEqual([call.args[1] for call in bridge.call_args_list], ["offline"])
                video.assert_not_called()
                generation.assert_not_called()

    def test_auth_failure_and_unsupported_auth_check_are_distinct(self):
        for returncode, code in ((1, "sign_in_required"), (2, "software_incompatible")):
            with self.subTest(returncode=returncode):
                bridge = Mock(return_value={})
                worker = Worker(self.root, ["receiver"], call=bridge)
                with patch("reader.codex_worker.subprocess.run", return_value=Mock(returncode=returncode)), \
                        patch("reader.codex_worker.find_blender") as video:
                    self.assertEqual(worker.run(), 2)
                self.assertEqual(self.status()["readiness"]["code"], code)
                self.assertFalse(self.status()["registered"])
                self.assertEqual([call.args[1] for call in bridge.call_args_list], ["offline"])
                video.assert_not_called()

    def test_public_projection_never_contains_private_error_or_unknown_fields(self):
        worker = Worker(self.root, ["receiver"], call=Mock(return_value={}))
        with patch("reader.codex_worker.subprocess.run", side_effect=RuntimeError("SECRET startup error")):
            self.assertEqual(worker.run(), 2)
        status = self.status()
        self.assertIn("SECRET", status["error"])
        self.assertEqual(project_readiness(status["readiness"]),
                         {"code": "startup_failed", "video": "not_checked"})
        self.assertNotIn("SECRET", json.dumps(project_readiness(status["readiness"])))
        for value in (None, [], {"code": "SECRET", "video": "ready"},
                      {"code": "ready", "video": {}},
                      {"code": "ready", "video": "ready", "error": "SECRET"}):
            self.assertIsNone(project_readiness(value))

    def test_basic_readiness_and_claim_polling_precede_slow_video_probe(self):
        entered, release, upgraded = threading.Event(), threading.Event(), threading.Event()
        actions, registrations, owned = [], [], []
        generation = Mock()

        def bridge(directory, action, body):
            actions.append(action)
            if action == "register":
                registrations.append(list(body["capabilities"]))
                if "video" in body["capabilities"]:
                    upgraded.set()
            return {"job": None} if action == "next" else {}

        def probe(explicit, *, stop_event):
            owned.append(threading.current_thread())
            entered.set()
            self.assertTrue(release.wait(3))
            return ["verified-video-runtime"]

        worker = Worker(self.root, ["receiver"], call=bridge, runner=generation,
                        text_runner=generation, video_runner=generation,
                        poll_seconds=.005, heartbeat_seconds=.02)
        outcome = []
        with patch("reader.codex_worker.subprocess.run", return_value=Mock(returncode=0)), \
                patch("reader.codex_worker.find_blender", side_effect=probe):
            thread = threading.Thread(target=lambda: outcome.append(worker.run()))
            thread.start()
            try:
                self.assertTrue(entered.wait(3))
                self.wait_for(lambda: "next" in actions)
                status = self.status()
                self.assertTrue(status["registered"])
                self.assertEqual(status["readiness"], {"code": "ready", "video": "checking"})
                self.assertEqual(registrations[0], ["image", "text", "conversation"])
                self.assertTrue(all("video" not in row for row in registrations))
                release.set()
                self.assertTrue(upgraded.wait(3), repr(self.status()))
                self.wait_for(lambda: self.status()["readiness"]["video"] == "ready")
            finally:
                release.set()
                worker.stop.set()
                thread.join(4)
        self.assertFalse(thread.is_alive())
        self.assertTrue(all(not thread.is_alive() for thread in owned))
        self.assertEqual(outcome, [0])
        self.assertEqual(actions[-1], "offline")
        self.assertEqual(self.status()["readiness"]["code"], "offline")
        generation.assert_not_called()

    def test_heartbeat_publishes_video_while_main_work_waits(self):
        blocked, release_work, release_probe, upgraded = (threading.Event() for _ in range(4))

        def bridge(directory, action, body):
            if action == "register" and "video" in body["capabilities"]:
                upgraded.set()
            if action == "next":
                blocked.set()
                release_work.wait(3)
            return {"job": None} if action == "next" else {}

        def probe(explicit, *, stop_event):
            release_probe.wait(3)
            return ["verified-video-runtime"]

        worker = Worker(self.root, ["receiver"], call=bridge, poll_seconds=.005, heartbeat_seconds=.01)
        with patch("reader.codex_worker.subprocess.run", return_value=Mock(returncode=0)), \
                patch("reader.codex_worker.find_blender", side_effect=probe):
            thread = threading.Thread(target=worker.run)
            thread.start()
            try:
                self.assertTrue(blocked.wait(3))
                release_probe.set()
                self.assertTrue(upgraded.wait(3))
                self.assertFalse(release_work.is_set())
            finally:
                worker.stop.set()
                release_probe.set()
                release_work.set()
                thread.join(4)
        self.assertFalse(thread.is_alive())

    def test_optional_probe_failure_leaves_basic_readiness_available(self):
        ready = threading.Event()
        registrations = []

        def bridge(directory, action, body):
            if action == "register":
                registrations.append(body["capabilities"])
            if action == "next" and worker.status["readiness"]["video"] == "unavailable":
                ready.set()
                worker.stop.set()
            return {"job": None} if action == "next" else {}

        worker = Worker(self.root, ["receiver"], call=bridge, poll_seconds=.005, heartbeat_seconds=.02)
        with patch("reader.codex_worker.subprocess.run", return_value=Mock(returncode=0)), \
                patch("reader.codex_worker.find_blender", side_effect=RuntimeError("private probe detail")):
            self.assertEqual(worker.run(), 0)
        self.assertTrue(ready.is_set())
        self.assertTrue(all(row == ["image", "text", "conversation"] for row in registrations))
        self.assertEqual(self.status()["readiness"], {"code": "offline", "video": "unavailable"})

    def test_stop_during_probe_does_not_publish_late_capability(self):
        entered, returned = threading.Event(), threading.Event()
        actions, registrations = [], []

        def bridge(directory, action, body):
            actions.append(action)
            if action == "register":
                registrations.append(body["capabilities"])
            return {"job": None} if action == "next" else {}

        def probe(explicit, *, stop_event):
            entered.set()
            stop_event.wait(3)
            returned.set()
            return ["must-not-be-registered"]

        worker = Worker(self.root, ["receiver"], call=bridge, poll_seconds=.005, heartbeat_seconds=.02)
        with patch("reader.codex_worker.subprocess.run", return_value=Mock(returncode=0)), \
                patch("reader.codex_worker.find_blender", side_effect=probe):
            thread = threading.Thread(target=worker.run)
            thread.start()
            try:
                self.assertTrue(entered.wait(3))
            finally:
                worker.stop.set()
                thread.join(4)
        self.assertFalse(thread.is_alive())
        self.assertTrue(returned.is_set())
        self.assertTrue(all("video" not in row for row in registrations))
        self.assertEqual(actions[-1], "offline")
        self.assertFalse(self.status()["registered"])

    def test_cancellation_skips_optional_runtime_execution(self):
        runtime = self.root / "test-blender"
        runtime.write_bytes(b"not executable")
        stop = threading.Event()
        stop.set()
        with patch("reader.codex_worker.subprocess.run") as process:
            self.assertIsNone(find_blender(runtime, stop_event=stop))
        process.assert_not_called()

    def test_session_binding_refreshes_on_registration_and_never_copies_token(self):
        worker = Worker(self.root, ["receiver"], call=Mock(return_value={}))
        worker.register()
        self.assertEqual(worker.status["reader_session"], session_fingerprint(self.token))
        next_token = "new-private-reader-session"
        (self.root / "connection.json").write_text(json.dumps({"token": next_token}))
        worker.register()
        self.assertEqual(worker.status["reader_session"], session_fingerprint(next_token))
        self.assertNotIn(next_token, json.dumps(worker.status))
        (self.root / "connection.json").write_text("malformed")
        worker.register()
        self.assertIsNone(worker.status["reader_session"])

    def test_reader_change_during_claim_or_job_stops_without_rebinding(self):
        bridge = Mock(return_value={})
        worker = Worker(self.root, ["receiver"], call=bridge)
        worker.register()
        worker.work_in_flight = True
        (self.root / "connection.json").write_text(json.dumps({"token": "new-reader-session"}))
        with self.assertRaises(StartupError):
            worker.register()
        self.assertTrue(worker.stop.is_set())
        self.assertEqual(worker.status["reader_session"], session_fingerprint(self.token))
        self.assertEqual(bridge.call_count, 1)

    @unittest.skipUnless(os.name == "nt", "Windows sharing-violation semantics")
    def test_transient_status_sharing_failure_retries_identical_bytes(self):
        worker = Worker(self.root, ["receiver"], call=Mock(return_value={}))
        failure = PermissionError("temporarily shared status")
        failure.winerror = 32
        with patch("reader.codex_worker.atomic_write", side_effect=[failure, failure, None]) as write, \
                patch("reader.codex_worker.time.sleep") as pause:
            worker.update_status(status="ready")
        self.assertEqual(write.call_count, 3)
        self.assertEqual(len({call.args[1] for call in write.call_args_list}), 1)
        self.assertEqual([call.args[0] for call in pause.call_args_list], [.01, .03])

    @unittest.skipUnless(os.name == "nt", "Windows sharing-violation semantics")
    def test_persistent_status_sharing_failure_still_propagates_bounded(self):
        worker = Worker(self.root, ["receiver"], call=Mock(return_value={}))
        failure = PermissionError("persistently shared status")
        failure.winerror = 5
        with patch("reader.codex_worker.atomic_write", side_effect=failure) as write, \
                patch("reader.codex_worker.time.sleep") as pause:
            with self.assertRaises(PermissionError):
                worker.update_status(status="ready")
        self.assertEqual(write.call_count, 4)
        self.assertAlmostEqual(sum(call.args[0] for call in pause.call_args_list), .1)

    def test_other_status_write_failures_do_not_retry(self):
        worker = Worker(self.root, ["receiver"], call=Mock(return_value={}))
        for failure in (PermissionError("not a Windows sharing failure"), OSError("disk full")):
            with self.subTest(failure=type(failure).__name__):
                with patch("reader.codex_worker.atomic_write", side_effect=failure) as write, \
                        patch("reader.codex_worker.time.sleep") as pause:
                    with self.assertRaises(OSError):
                        worker.update_status(status="ready")
                self.assertEqual(write.call_count, 1)
                pause.assert_not_called()

    def test_concurrent_status_reader_and_heartbeat_keep_ready_without_partial_json(self):
        worker = Worker(self.root, ["receiver"], call=Mock(return_value={}))
        worker.update_status(status="ready", registered=True,
                             readiness={"code": "ready", "video": "unavailable"})
        stop, reads, errors = threading.Event(), [], []

        def read_status():
            while not stop.is_set():
                try:
                    # No worker lock: the recipient reader is a separate process.
                    reads.append(json.loads(read_status_bytes(self.root / "codex-worker.json"))["status"])
                except Exception as exc:
                    errors.append(exc)
                # Accelerated polling still releases the file between reads;
                # a continuously held sharing lock is a persistent failure.
                time.sleep(.001)

        thread = threading.Thread(target=read_status)
        thread.start()
        try:
            for _ in range(50):
                worker.update_status()
        finally:
            stop.set()
            thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertFalse(errors, repr(errors))
        self.assertGreater(len(reads), 0)
        self.assertEqual(set(reads), {"ready"})
        self.assertEqual(self.status()["readiness"]["code"], "ready")

    def test_readiness_read_is_bounded_and_releases_files_after_failure(self):
        path = self.root / "bounded-status.json"
        path.write_bytes(b"x" * 8193)
        with self.assertRaises(ValueError):
            read_status_bytes(path)
        path.unlink()
        path.write_bytes(b"exact")
        self.assertEqual(read_status_bytes(path, 5), b"exact")
        for invalid in (0, -1, 8193, True, "8192"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                read_status_bytes(path, invalid)
        path.unlink()
        with self.assertRaises(OSError):
            read_status_bytes(path)

    def test_shared_status_reads_observe_only_complete_old_or_new_snapshots(self):
        path = self.root / "codex-worker.json"
        worker = Worker(self.root, ["receiver"], call=Mock(return_value={}))
        with patch("reader.codex_worker.time.time", return_value=123):
            worker.update_status(marker="a", payload="a" * 4000)
        choices = [json.dumps(dict(worker.status, marker=marker, payload=marker * 4000)).encode()
                   for marker in ("a", "b")]
        stop, observations, failures = threading.Event(), [], []

        def observe():
            while not stop.is_set():
                try:
                    observations.append(read_status_bytes(path))
                except Exception as exc:
                    failures.append(exc)
                time.sleep(.001)

        thread = threading.Thread(target=observe)
        thread.start()
        try:
            with patch("reader.codex_worker.time.time", return_value=123):
                for index in range(50):
                    marker = "a" if index % 2 == 0 else "b"
                    worker.update_status(marker=marker, payload=marker * 4000)
        finally:
            stop.set()
            thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertFalse(failures, repr(failures))
        self.assertGreater(len(observations), 0)
        self.assertTrue(all(raw in choices for raw in observations))


if __name__ == "__main__":
    unittest.main()

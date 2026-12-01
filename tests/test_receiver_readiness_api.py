"""Readiness uses local evidence and an explicit non-generating HTTP action."""

from copy import deepcopy
import http.client
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from reader.readiness import session_fingerprint
from reader.server import create_server
from tests.test_desktop_reader import artifact


class ReceiverReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-readiness-api-")
        self.base = Path(self.temporary.name)
        self.input = self.base / "creation.glf"
        self.input.write_bytes(artifact())
        self.server = create_server(self.input, self.base / "state")
        self.app = self.server.app
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": .01}, daemon=True)
        self.thread.start()
        self.pid = 12345

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temporary.cleanup()

    def request(self, method="GET", body=None, *, authenticated=True, path=None, headers=None):
        path = path or ("/api/state" if method == "GET" else "/api/receiver/check")
        request_headers = {"Content-Type": "application/json", **(headers or {})}
        if authenticated:
            request_headers["X-Glyph-Token"] = self.app.token
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=3)
        try:
            connection.request(method, path, None if body is None else json.dumps(body).encode(), request_headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def status_file(self, code="ready", **changes):
        raw = {"version": 1, "pid": self.pid, "agent_id": "codex-local", "status": "ready",
               "registered": True, "updated_at": time.time(), "job_id": None,
               "reader_session": session_fingerprint(self.app.token),
               "readiness": {"code": code, "video": "checking"},
               "error": "private-token-and-user-path", **changes}
        (self.app.state_dir / "codex-worker.json").write_text(json.dumps(raw), encoding="utf-8")
        return raw

    def register(self, identifier="codex-local"):
        self.app.register({"id": identifier, "name": "Receiver", "capabilities": ["image", "text"]})

    def process(self, *, exit_code=None):
        process = Mock(pid=self.pid)
        process.poll.return_value = exit_code
        return process

    def test_public_state_only_projects_fixed_codes_and_never_spawns(self):
        self.status_file("sign_in_required", status="error", registered=False)
        before = self.app.state_path.read_bytes()
        with patch("reader.server.local_process_alive", return_value=False), \
             patch("reader.server.subprocess.Popen") as spawn:
            for _ in range(3):
                status, value = self.request()
                self.assertEqual(status, 200)
                self.assertEqual(value["receiver"], {"code": "sign_in_required", "video_code": "checking",
                    "can_check": True, "checking": False, "agent_available": False})
                self.assertNotIn("private-token-and-user-path", json.dumps(value))
                self.assertNotIn("pid", value["receiver"])
            spawn.assert_not_called()
        self.assertEqual(self.app.state_path.read_bytes(), before)

    def test_ready_requires_registration_live_pid_freshness_and_session(self):
        raw = self.status_file()
        with patch("reader.server.local_process_alive", return_value=True):
            initial = self.request()[1]["receiver"]
            self.assertFalse(initial["agent_available"])
            self.assertEqual(initial["code"], "offline")
            self.register()
            self.assertTrue(self.request()[1]["agents"][0]["online"])
            self.assertTrue(self.request()[1]["receiver"]["agent_available"])
            for change in ({"reader_session": "0" * 64}, {"updated_at": time.time() - 60},
                           {"registered": False}, {"status": "starting"},
                           {"readiness": {"code": "sign_in_required", "video": "not_checked"}}):
                self.status_file(**{**raw, **change})
                value = self.request()[1]
                self.assertFalse(value["agents"][0]["online"], change)
                self.assertFalse(value["receiver"]["agent_available"], change)
        self.status_file()
        with patch("reader.server.local_process_alive", return_value=False):
            self.assertFalse(self.request()[1]["agents"][0]["online"])

    def test_external_receiver_stays_available_without_local_status(self):
        self.register("different-agent")
        with patch("reader.server.subprocess.Popen") as spawn:
            value = self.request()[1]
            self.assertTrue(value["receiver"]["agent_available"])
            self.assertFalse(value["receiver"]["can_check"])
            self.assertTrue(value["agents"][0]["online"])
            self.assertEqual(self.request("POST", self.app.view_context())[0], 202)
            spawn.assert_not_called()

    def test_malformed_oversized_and_old_session_status_do_not_break_state(self):
        path = self.app.state_dir / "codex-worker.json"
        raw = self.status_file()
        invalid = [b"bad", b"x" * 8193, b"[]", json.dumps({**raw, "reader_session": "0" * 64}).encode(),
                   json.dumps({**raw, "updated_at": 10 ** 400}).encode(),
                   json.dumps({**raw, "updated_at": float("nan")}).encode(),
                   json.dumps({**raw, "readiness": {"code": "secret", "video": "ready"}}).encode()]
        for value in invalid:
            with self.subTest(size=len(value)):
                path.write_bytes(value)
                status, state = self.request()
                self.assertEqual(status, 200)
                self.assertEqual(state["receiver"]["code"], "unknown")
                self.assertFalse(state["receiver"]["agent_available"])

    def test_action_requires_token_origin_and_exact_current_view(self):
        context = self.app.view_context()
        with patch("reader.server.subprocess.Popen") as spawn:
            self.assertEqual(self.request("POST", context, authenticated=False)[0], 403)
            self.assertEqual(self.request("POST", context, headers={"Origin": "https://example.invalid"})[0], 403)
            self.assertEqual(self.request("POST", {**context, "expected_view": "old"})[0], 409)
            self.assertEqual(self.request("POST", {**context, "command": "untrusted"})[0], 400)
            self.assertEqual(self.request("POST", {})[0], 400)
            spawn.assert_not_called()

    def test_check_starts_only_trusted_worker_and_preserves_creation_history(self):
        before, disk = deepcopy(self.app.data), self.app.state_path.read_bytes()
        view, outcome = self.app.view, self.app.open_outcome
        process = self.process()
        with patch("reader.server.subprocess.Popen", return_value=process) as spawn:
            status, value = self.request("POST", self.app.view_context())
            self.assertEqual(status, 202)
            self.assertTrue(value["receiver"]["checking"])
            self.assertFalse(value["receiver"]["can_check"])
            arguments, options = spawn.call_args
            command = arguments[0]
            self.assertEqual(command[1:3], ["-I", "-B"])
            self.assertEqual(Path(command[3]), Path(__file__).resolve().parents[1] / "scripts/start_worker.py")
            self.assertEqual(command[4:], ["--state-dir", str(self.app.state_dir)])
            self.assertFalse(options.get("shell", False))
            self.assertNotIn(str(self.input), command)
            self.assertEqual(self.request("POST", self.app.view_context())[0], 202)
            self.request()
            spawn.assert_called_once()
        self.assertEqual(self.app.data, before)
        self.assertEqual(self.app.state_path.read_bytes(), disk)
        self.assertEqual((self.app.view, self.app.open_outcome), (view, outcome))
        self.assertEqual(list((self.app.state_dir / "jobs").iterdir()), [])

    def test_failed_spawn_has_safe_code_and_cooldown_without_retry_on_get(self):
        with patch("reader.server.subprocess.Popen", side_effect=OSError("secret-file-path")) as spawn:
            with patch("reader.server.time.monotonic", return_value=100):
                value = self.request("POST", self.app.view_context())[1]
                self.assertEqual(value["receiver"]["code"], "startup_failed")
                self.assertNotIn("secret-file-path", json.dumps(value))
                self.assertFalse(value["receiver"]["can_check"])
                self.request("POST", self.app.view_context())
                self.request()
                spawn.assert_called_once()
            with patch("reader.server.time.monotonic", return_value=104):
                self.assertTrue(self.request()[1]["receiver"]["can_check"])
                self.request("POST", self.app.view_context())
                self.assertEqual(spawn.call_count, 2)

    def test_concurrent_checks_coalesce_and_do_not_generate(self):
        process = self.process()
        barrier = threading.Barrier(3)
        results = []
        def check():
            barrier.wait()
            results.append(self.request("POST", self.app.view_context())[0])
        with patch("reader.server.subprocess.Popen", return_value=process) as spawn:
            threads = [threading.Thread(target=check) for _ in range(2)]
            for thread in threads: thread.start()
            barrier.wait()
            for thread in threads: thread.join(timeout=3)
            self.assertEqual(results, [202, 202])
            spawn.assert_called_once()
        self.assertEqual(self.app.data["jobs"], {})

    def test_new_check_replaces_old_failure_then_exposes_new_outcome(self):
        self.status_file("software_missing", status="error", registered=False, updated_at=time.time() - 10)
        process = self.process()
        with patch("reader.server.local_process_alive", return_value=False), \
             patch("reader.server.subprocess.Popen", return_value=process):
            state = self.request("POST", self.app.view_context())[1]
            self.assertEqual(state["receiver"]["code"], "checking_sign_in")
            self.status_file("sign_in_required", status="error", registered=False)
            process.poll.return_value = 2
            self.assertEqual(self.request()[1]["receiver"]["code"], "sign_in_required")

    def test_silent_exit_and_nonreporting_live_process_do_not_wait_forever(self):
        process = self.process()
        with patch("reader.server.subprocess.Popen", return_value=process), \
             patch("reader.server.time.monotonic", return_value=100):
            self.assertTrue(self.request("POST", self.app.view_context())[1]["receiver"]["checking"])
        self.status_file("checking_sign_in", status="starting", registered=False)
        with patch("reader.server.local_process_alive", return_value=True), \
             patch("reader.server.time.monotonic", return_value=131):
            self.assertEqual(self.request()[1]["receiver"]["code"], "check_timed_out")
        (self.app.state_dir / "codex-worker.json").unlink()
        with patch("reader.server.time.monotonic", return_value=131):
            state = self.request()[1]["receiver"]
            self.assertEqual(state["code"], "check_timed_out")
            self.assertFalse(state["checking"])
            self.assertFalse(state["can_check"])
        process.poll.return_value = 2
        self.assertEqual(self.request()[1]["receiver"]["code"], "startup_failed")

    def test_check_does_not_restart_pending_or_unconfirmed_delivery(self):
        self.register()
        self.status_file()
        with patch("reader.server.local_process_alive", return_value=True):
            self.app.realize(self.app.view_context())
        (self.app.state_dir / "codex-worker.json").unlink()
        self.app.open_artifact(artifact(title="A different open creation"), "different.glf")
        before = deepcopy(self.app.data)
        with patch("reader.server.subprocess.Popen") as spawn:
            status, state = self.request("POST", self.app.view_context())
            self.assertEqual(status, 202)
            self.assertEqual(state["receiver"]["code"], "work_pending")
            self.assertIsNone(state["latest_job"])
            spawn.assert_not_called()
        self.assertEqual(self.app.data, before)
        self.app.data["jobs"] = {}
        self.app.save()
        self.status_file("delivery_unconfirmed", status="delivery-unconfirmed", registered=False,
                         job_id="a" * 32, reader_session="0" * 64)
        with patch("reader.server.subprocess.Popen") as spawn:
            state = self.request("POST", self.app.view_context())[1]
            self.assertEqual(state["receiver"]["code"], "delivery_unconfirmed")
            self.assertFalse(state["receiver"]["can_check"])
            spawn.assert_not_called()

    def test_quarantine_refuses_check_before_process_or_log_mutation(self):
        self.app._persistence_unavailable = True
        with patch("reader.server.subprocess.Popen") as spawn:
            self.assertEqual(self.request("POST", self.app.view_context())[0], 503)
            spawn.assert_not_called()
        self.assertFalse((self.app.state_dir / "codex-worker.log").exists())

    def test_prior_session_live_worker_is_not_killed_or_duplicated(self):
        self.status_file(reader_session="0" * 64)
        with patch("reader.server.local_process_alive", return_value=True), \
             patch("reader.server.subprocess.Popen") as spawn:
            state = self.request("POST", self.app.view_context())[1]
            self.assertEqual(state["receiver"]["code"], "unknown")
            self.assertFalse(state["receiver"]["agent_available"])
            self.assertFalse(state["receiver"]["can_check"])
            spawn.assert_not_called()


if __name__ == "__main__":
    unittest.main()

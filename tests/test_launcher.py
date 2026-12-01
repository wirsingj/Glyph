"""Launcher HTTP behavior without opening windows or changing associations."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.parse import unquote
from glyph import Record, encode
from glyph.neural_state import encode_neural


SPEC = importlib.util.spec_from_file_location(
    "glyph_launcher", Path(__file__).resolve().parents[1] / "scripts" / "open_glyph.py")
launcher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(launcher)


@contextmanager
def endpoint(redirect=None):
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.respond()

        def do_POST(self):
            self.respond()

        def respond(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            calls.append((self.command, self.path, dict(self.headers), body))
            self.send_response(302 if redirect else 200)
            if redirect:
                self.send_header("Location", redirect)
            payload = json.dumps({"token": "test-token"}).encode()
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", calls
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="glyph-launcher-test-")
        self.state = Path(self.temp.name)
        self.patch = patch.object(launcher, "STATE", self.state)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def connection(self, url, token="test-token"):
        info = {"url": url, "token": token}
        (self.state / "connection.json").write_text(json.dumps(info), encoding="utf-8")
        return info

    def test_neural_profile_is_validated_and_explained_without_starting_anything(self):
        path = self.state / "neural.glf"
        # Bigger than the description limit, valid within the neural envelope.
        raw = encode_neural({"profile": "glyph-kv-v1", "model_id": "test-model"}, b"x" * (1024 * 1024 + 1))
        path.write_bytes(raw)
        with patch.object(launcher.sys, "argv", ["open_glyph.py", str(path)]), \
             patch.object(launcher, "show_error") as error, \
             patch.object(launcher, "connect") as connect, \
             patch.object(launcher, "ensure_local_agent") as worker, \
             patch.object(launcher.subprocess, "Popen") as spawn, \
             patch.object(launcher.webbrowser, "open") as browser:
            self.assertEqual(launcher.main(), 1)
        self.assertIn("valid experimental neural-state", error.call_args.args[0])
        self.assertIn("compatible neural receiver", error.call_args.args[0])
        for action in (connect, worker, spawn, browser):
            action.assert_not_called()
        self.assertEqual(path.read_bytes(), raw)

    def test_corrupt_neural_file_is_not_reported_as_valid_or_dispatched(self):
        path = self.state / "corrupt.glf"
        raw = bytearray(encode_neural({"profile": "glyph-kv-v1"}, b"tensor-data"))
        raw[-1] ^= 1
        path.write_bytes(raw)
        with patch.object(launcher.sys, "argv", ["open_glyph.py", str(path)]), \
             patch.object(launcher, "show_error") as error, \
             patch.object(launcher, "connect") as connect, \
             patch.object(launcher.subprocess, "Popen") as spawn:
            self.assertEqual(launcher.main(), 1)
        self.assertIn("integrity check failed", error.call_args.args[0])
        self.assertNotIn("valid experimental", error.call_args.args[0])
        connect.assert_not_called()
        spawn.assert_not_called()

    def test_redirect_never_receives_connection_request_or_artifact_token(self):
        with endpoint() as (target, leaked), endpoint(target) as (redirect, calls):
            info = self.connection(redirect)
            self.assertIsNone(launcher.connect())
            with self.assertRaisesRegex(RuntimeError, "HTTP 302"):
                launcher.send_artifact(info, Path("creation.glf"), b"private-creation")
            self.assertEqual([call[0] for call in calls], ["GET", "POST"])
            self.assertEqual(leaked, [])

    def test_direct_loopback_preserves_bytes_and_unicode_name_despite_proxy(self):
        with endpoint() as (target, calls), endpoint() as (proxy, proxy_calls):
            info = self.connection(target)
            with patch.dict("os.environ", {"http_proxy": proxy, "HTTP_PROXY": proxy,
                                           "no_proxy": "", "NO_PROXY": ""}):
                self.assertEqual(launcher.connect(), info)
                launcher.send_artifact(info, Path("Fiona’s moment.glf"), b"exact-glyph-bytes", kind="text")
            self.assertEqual(proxy_calls, [])
            method, path, headers, body = calls[-1]
            self.assertEqual((method, path, body), ("POST", "/api/open", b"exact-glyph-bytes"))
            self.assertEqual(unquote(headers["X-Filename"]), "Fiona’s moment.glf")
            self.assertEqual(headers["X-Glyph-Token"], "test-token")
            self.assertEqual(headers["X-Glyph-Form"], "text")

    def test_missing_mismatched_and_malformed_connection_are_unavailable(self):
        self.assertIsNone(launcher.connect())
        with endpoint() as (target, _):
            self.connection(target, "wrong-token")
            self.assertIsNone(launcher.connect())
        for raw in ('[]', '{"url": 42}', 'x' * 8193):
            (self.state / "connection.json").write_text(raw, encoding="utf-8")
            self.assertIsNone(launcher.connect())

    def test_user_open_submits_creation_for_both_existing_and_new_reader(self):
        creation = self.state / "input.glf"
        raw = encode((Record("TITLE", ("An amber lamp",)),
                      Record("ENTITY", ("lamp", "object", "An amber lamp")),
                      Record("REALIZE", ("image", "Photographic"))))
        creation.write_bytes(raw)
        info = {"url": "http://127.0.0.1:8765", "token": "test-token"}
        for already_running in (True, False):
            with self.subTest(already_running=already_running):
                order = Mock()
                with patch.object(launcher.sys, "argv", ["open_glyph.py", str(creation)]), \
                     patch.object(launcher, "connect", side_effect=[info] if already_running else [None, info]), \
                     patch.object(launcher, "ensure_local_agent", order.ensure), \
                     patch.object(launcher, "send_artifact", order.send), \
                     patch.object(launcher, "show_reader", order.show), \
                     patch.object(launcher, "show_error") as error, \
                     patch.object(launcher.subprocess, "Popen") as spawn:
                    self.assertEqual(launcher.main(), 0)
                    error.assert_not_called()
                    self.assertEqual(spawn.call_count, 0 if already_running else 1)
                order.send.assert_called_once_with(info, creation, raw)
                order.ensure.assert_called_once_with(info, "image", profile="description")
                order.show.assert_called_once_with(info["url"], raw)
                self.assertEqual([call[0] for call in order.mock_calls], ["ensure", "send", "show"])

    def test_connected_agent_is_reused_without_spawning_a_worker(self):
        with patch.object(launcher, "has_capable_agent", return_value=True), \
             patch.object(launcher.subprocess, "Popen") as spawn:
            for kind in ("image", "text", "video", "conversation"):
                self.assertTrue(launcher.ensure_local_agent({}, kind))
            spawn.assert_not_called()

    def test_missing_image_agent_starts_hidden_worker_before_open_request(self):
        with patch.object(launcher, "has_capable_agent", side_effect=[False, True]), \
             patch.object(launcher.subprocess, "Popen") as spawn:
            self.assertTrue(launcher.ensure_local_agent({}, "image"))
            self.assertIn(str(launcher.ROOT / "scripts" / "start_worker.py"), spawn.call_args.args[0])
            self.assertIn("creationflags", spawn.call_args.kwargs)
            self.assertNotIn("--open", spawn.call_args.args[0])

    def test_unsupported_kinds_do_not_start_a_local_worker(self):
        with patch.object(launcher.subprocess, "Popen") as spawn:
            self.assertFalse(launcher.ensure_local_agent({}, "audio"))
            spawn.assert_not_called()

    def simple_creation(self):
        path = self.state / "an actual creation.glf"
        data = encode((Record("TITLE", ("A lamp",)),
                       Record("ENTITY", ("lamp", "object", "An amber lamp")),
                       Record("REALIZE", ("image", "Photographic"))))
        path.write_bytes(data)
        return path, data

    def opened_state(self, data, status="no_capable_agent", job_id=None):
        identity = hashlib.sha256(data).hexdigest()
        return {"creation": {"id": identity, "kind": "image"}, "view_id": "view-a",
                "open_outcome": {"creation_id": identity, "kind": "image", "status": status,
                                 "job_id": job_id, "message": "No capable agent"}}

    def test_association_free_headless_open_reports_missing_agent_without_generation(self):
        path, data = self.simple_creation()
        report = self.state / "receipt.json"
        info = {"url": "http://127.0.0.1:8765", "token": "secret"}
        with patch.object(launcher, "connect", return_value=info), \
             patch.object(launcher, "send_artifact", return_value=self.opened_state(data)), \
             patch.object(launcher, "ensure_local_agent") as worker, \
             patch.object(launcher, "show_reader") as browser:
            self.assertEqual(launcher.main([str(path), "--no-browser", "--no-worker", "--report", str(report)]), 0)
        value = json.loads(report.read_bytes())
        self.assertEqual(value["status"], "no_capable_agent")
        self.assertFalse(value["browser_requested"])
        self.assertEqual(value["artifact_sha256"], hashlib.sha256(data).hexdigest())
        self.assertNotIn("secret", report.read_text())
        worker.assert_not_called()
        browser.assert_not_called()
        self.assertEqual(path.read_bytes(), data)

    def test_existing_receipt_is_not_overwritten_and_prevents_dispatch(self):
        path, data = self.simple_creation()
        report = self.state / "receipt.json"
        report.write_bytes(b"keep evidence")
        with patch.object(launcher, "connect") as connect:
            self.assertEqual(launcher.main([str(path), "--no-browser", "--report", str(report)]), 1)
        connect.assert_not_called()
        self.assertEqual(report.read_bytes(), b"keep evidence")
        self.assertEqual(path.read_bytes(), data)

    def test_http_dispatch_failure_retains_bounded_detail_without_retry(self):
        import io
        import urllib.error
        path, data = self.simple_creation()
        info = {"url": "http://127.0.0.1:8765", "token": "secret"}
        for body, expected in ((b'{"error":"Storage replacement failed"}', "Storage replacement failed"),
                               (b'x' * 8193, "HTTP 400"), (b'not-json', "HTTP 400")):
            with self.subTest(body_bytes=len(body)):
                failure = urllib.error.HTTPError(info["url"], 400, "Bad Request", {}, io.BytesIO(body))
                with patch.object(launcher.HTTP, "open", side_effect=failure) as opened:
                    with self.assertRaisesRegex(RuntimeError, expected) as caught:
                        launcher.send_artifact(info, path, data)
                opened.assert_called_once()
                self.assertIn("partly accepted", str(caught.exception))
                self.assertIn("No retry", str(caught.exception))
                self.assertLess(len(str(caught.exception)), 2300)

    def test_export_handoff_is_exact_and_never_starts_reader_or_agent(self):
        from glyph import decode, realization_request
        path, data = self.simple_creation()
        target = self.state / "handoff.txt"
        with patch.object(launcher, "connect") as connect, \
             patch.object(launcher, "ensure_local_agent") as worker, \
             patch.object(launcher, "show_reader") as browser:
            self.assertEqual(launcher.main([str(path), "--no-browser", "--export-request", str(target)]), 0)
        self.assertEqual(target.read_bytes(), realization_request(decode(data)).encode())
        for action in (connect, worker, browser):
            action.assert_not_called()

    def test_unsupported_form_fails_before_touching_live_reader(self):
        path, _ = self.simple_creation()
        with patch.object(launcher, "connect") as connect:
            self.assertEqual(launcher.main([str(path), "--no-browser", "--as", "video"]), 1)
        connect.assert_not_called()

    def test_wait_follows_exact_job_and_rejects_changed_selection(self):
        _, data = self.simple_creation()
        info = {"url": "http://127.0.0.1:8765", "token": "secret"}
        state = self.opened_state(data, "requested", "job-a")
        report = launcher.opening_report(state, info, data, "image")
        state["history"] = [{"id": "job-a", "status": "completed", "result": {"url": "/media/job-a"}}]
        with patch.object(launcher, "read_state", return_value=state):
            self.assertEqual(launcher.wait_for_result(info, report, 1)["status"], "completed")
        state["view_id"] = "another-opening"
        with patch.object(launcher, "read_state", return_value=state):
            with self.assertRaisesRegex(RuntimeError, "selection changed"):
                launcher.wait_for_result(info, report, 1)

    def test_wait_timeout_preserves_pending_job_without_retry(self):
        _, data = self.simple_creation()
        info = {"url": "http://127.0.0.1:8765", "token": "secret"}
        state = self.opened_state(data, "requested", "job-a")
        state["history"] = [{"id": "job-a", "status": "claimed"}]
        report = launcher.opening_report(state, info, data, "image")
        with patch.object(launcher, "read_state", return_value=state), \
             patch.object(launcher, "send_artifact") as send:
            self.assertEqual(launcher.wait_for_result(info, report, 0)["status"], "pending")
        send.assert_not_called()

    def test_process_liveness_is_read_only_and_rejects_invalid_ids(self):
        self.assertTrue(launcher.process_alive(os.getpid()))
        self.assertFalse(launcher.process_alive(0))
        self.assertFalse(launcher.process_alive(None))
        self.assertFalse(launcher.process_alive(True))

    def test_stale_agent_registration_does_not_make_starting_worker_ready(self):
        payload = json.dumps({"token": "test-token", "agents": [{
            "id": "codex-local", "online": True, "capabilities": ["video"]}]}).encode()
        info = {"url": "http://127.0.0.1:8765", "token": "test-token"}
        for status, registered, expected in (("starting", False, False),
                ("ready", False, False), ("ready", True, True), ("busy", True, True)):
            with self.subTest(status=status, registered=registered), \
                 patch.object(launcher.HTTP, "open") as opened, \
                 patch.object(launcher, "worker_status", return_value={
                     "pid": 123, "status": status, "registered": registered}), \
                 patch.object(launcher, "process_alive", return_value=True):
                opened.return_value.__enter__.return_value.read.return_value = payload
                self.assertEqual(launcher.has_capable_agent(info, "video"), expected)

    def test_dead_worker_is_restarted_even_with_a_recent_ready_status(self):
        (self.state / "codex-worker.json").write_text(json.dumps({
            "status": "ready", "registered": True, "updated_at": time.time(), "pid": 1234}), encoding="utf-8")
        with patch.object(launcher, "has_capable_agent", side_effect=[False, True]), \
             patch.object(launcher, "process_alive", return_value=False), \
             patch.object(launcher.subprocess, "Popen") as spawn:
            self.assertTrue(launcher.ensure_local_agent({}, "text"))
            spawn.assert_called_once()

    def test_malformed_status_does_not_prevent_starting_a_new_worker(self):
        (self.state / "codex-worker.json").write_text("{broken", encoding="utf-8")
        with patch.object(launcher, "has_capable_agent", side_effect=[False, True]), \
             patch.object(launcher.subprocess, "Popen") as spawn:
            self.assertTrue(launcher.ensure_local_agent({}, "image"))
            spawn.assert_called_once()


if __name__ == "__main__":
    unittest.main()

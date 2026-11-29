"""Launcher HTTP behavior without opening windows or changing associations."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.parse import unquote
from glyph import Record, encode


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

    def test_redirect_never_receives_connection_request_or_artifact_token(self):
        with endpoint() as (target, leaked), endpoint(target) as (redirect, calls):
            info = self.connection(redirect)
            self.assertIsNone(launcher.connect())
            with self.assertRaises(HTTPError):
                launcher.send_artifact(info, Path("creation.glf"), b"private-creation")
            self.assertEqual([call[0] for call in calls], ["GET", "POST"])
            self.assertEqual(leaked, [])

    def test_direct_loopback_preserves_bytes_and_unicode_name_despite_proxy(self):
        with endpoint() as (target, calls), endpoint() as (proxy, proxy_calls):
            info = self.connection(target)
            with patch.dict("os.environ", {"http_proxy": proxy, "HTTP_PROXY": proxy,
                                           "no_proxy": "", "NO_PROXY": ""}):
                self.assertEqual(launcher.connect(), info)
                launcher.send_artifact(info, Path("Fiona’s moment.glf"), b"exact-glyph-bytes")
            self.assertEqual(proxy_calls, [])
            method, path, headers, body = calls[-1]
            self.assertEqual((method, path, body), ("POST", "/api/open", b"exact-glyph-bytes"))
            self.assertEqual(unquote(headers["X-Filename"]), "Fiona’s moment.glf")
            self.assertEqual(headers["X-Glyph-Token"], "test-token")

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
                order.ensure.assert_called_once_with(info, "image")
                order.show.assert_called_once_with(info["url"], raw)
                self.assertEqual([call[0] for call in order.mock_calls], ["ensure", "send", "show"])

    def test_connected_agent_is_reused_without_spawning_a_worker(self):
        with patch.object(launcher, "has_capable_agent", return_value=True), \
             patch.object(launcher.subprocess, "Popen") as spawn:
            self.assertTrue(launcher.ensure_local_agent({}, "image"))
            spawn.assert_not_called()

    def test_missing_image_agent_starts_hidden_worker_before_open_request(self):
        with patch.object(launcher, "has_capable_agent", side_effect=[False, True]), \
             patch.object(launcher.subprocess, "Popen") as spawn:
            self.assertTrue(launcher.ensure_local_agent({}, "image"))
            self.assertIn(str(launcher.ROOT / "scripts" / "start_worker.py"), spawn.call_args.args[0])
            self.assertIn("creationflags", spawn.call_args.kwargs)
            self.assertNotIn("--open", spawn.call_args.args[0])

    def test_other_kinds_do_not_start_an_image_worker(self):
        with patch.object(launcher.subprocess, "Popen") as spawn:
            self.assertFalse(launcher.ensure_local_agent({}, "video"))
            spawn.assert_not_called()


if __name__ == "__main__":
    unittest.main()

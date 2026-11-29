"""Launcher HTTP behavior without opening windows or changing associations."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import unquote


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


if __name__ == "__main__":
    unittest.main()

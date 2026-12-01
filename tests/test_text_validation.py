"""Shared text acceptance through a real local bridge and synthetic worker CLI."""

import base64
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError

from glyph import Record, encode
from reader.agent import invoke
from reader.codex_worker import WorkerError, run_text_generation, validate_text as worker_text
from reader.server import MAX_TEXT_BYTES, ReaderError, create_server, validate_text


class TextDeliveryValidationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        self.store = self.base / "state"
        self.server = create_server(None, self.store, port=0)
        self.app = self.server.app
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": .01}, daemon=True)
        self.thread.start()
        invoke(self.store, "register", {"id": "fixture", "name": "Fixture writer",
                                        "capabilities": ["text", "conversation"],
                                        "profiles": {"text": ["description"], "conversation": ["description"]}})
        self.serial = 0

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temporary.cleanup()

    def claim(self, kind):
        self.serial += 1
        raw = encode((Record("TITLE", (f"Text acceptance fixture {self.serial}",)),
                      Record("ENTITY", ("idea", "concept", "Retain the exact developed idea.")),
                      Record("REALIZE", (kind, "Continue faithfully."))))
        with self.app.lock:
            self.app.open_artifact(raw, "fixture.glf")
            self.app.realize(self.app.view_context())
        return invoke(self.store, "next", {"id": "fixture"})["job"]

    def deliver(self, claim, raw):
        return invoke(self.store, "complete", {
            "id": "fixture", "job_id": claim["id"], "lease_token": claim["lease_token"],
            "result_base64": base64.b64encode(raw).decode("ascii")})

    def assert_rejected_without_mutation(self, claim, raw):
        before = deepcopy(self.app.data)
        persisted = self.app.state_path.read_bytes()
        directory = self.store / "jobs" / claim["id"]
        files = {path.name: path.read_bytes() for path in directory.iterdir()}
        with self.assertRaises(HTTPError) as rejected:
            self.deliver(claim, raw)
        error = rejected.exception
        try:
            self.assertIn(error.code, (400, 413))
            explanation = json.loads(error.read())["error"]
            self.assertLess(len(explanation), 150)
        finally:
            error.close()
        self.assertEqual(self.app.data, before)
        self.assertEqual(self.app.state_path.read_bytes(), persisted)
        self.assertEqual({path.name: path.read_bytes() for path in directory.iterdir()}, files)
        self.assertEqual(self.app.data["jobs"][claim["id"]]["status"], "claimed")
        self.assertFalse((directory / "result.txt").exists())
        self.assertFalse((directory / "receipt.json").exists())
        return explanation

    def fake_cli(self, text, identifier):
        payload = self.base / f"outcome-{identifier}.json"
        payload.write_text(json.dumps({"status": "success", "text": text, "error": ""}),
                           encoding="utf-8")
        script = self.base / "synthetic_text_cli.py"
        script.write_text(
            "import json, pathlib, sys\n"
            "sys.stdin.buffer.read()\n"
            "target = pathlib.Path(sys.argv[sys.argv.index('--output-last-message') + 1])\n"
            "target.write_bytes(pathlib.Path(sys.argv[1]).read_bytes())\n"
            "print(json.dumps({'type':'thread.started',"
            "'thread_id':'01234567-89ab-cdef-0123-456789abcdef'}))\n"
            "print(json.dumps({'type':'turn.completed'}))\n", encoding="utf-8")
        return [sys.executable, str(script), str(payload)]

    def test_bridge_and_worker_reject_the_same_invalid_text(self):
        cases = ("", " \t\r\n\v\f", "\u00a0\u2003\u2028\u2029\u3000",
                 "private source\x00after", "\ud800", "é" * (MAX_TEXT_BYTES // 2 + 1))
        for kind in ("text", "conversation"):
            for index, text in enumerate(cases):
                with self.subTest(kind=kind, case=index):
                    with self.assertRaises(WorkerError):
                        worker_text(text)
                    raw = text.encode("utf-8", errors="surrogatepass")
                    message = self.assert_rejected_without_mutation(self.claim(kind), raw)
                    self.assertNotIn("private source", message)

    def test_bridge_invalid_utf8_has_bounded_diagnostic_and_no_side_effect(self):
        for raw in (b"\xff", b"\xe2\x82", b"\xc0\x80"):
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(ReaderError, "must be valid UTF-8"):
                    validate_text(raw)
                message = self.assert_rejected_without_mutation(self.claim("text"), raw)
                self.assertEqual(message, "Text result must be valid UTF-8.")

    def test_exact_utf8_byte_limit_passes_worker_and_both_delivery_kinds(self):
        text = "é" * (MAX_TEXT_BYTES // 2)
        raw = worker_text(text)
        self.assertEqual(len(raw), MAX_TEXT_BYTES)
        for kind in ("text", "conversation"):
            with self.subTest(kind=kind):
                claim = self.claim(kind)
                completed = self.deliver(claim, raw)
                self.assertEqual(completed["receipt"]["bytes"], MAX_TEXT_BYTES)
                self.assertEqual(completed["receipt"]["sha256"], hashlib.sha256(raw).hexdigest())
                self.assertEqual(self.app.media(claim["id"])[0], raw)

    def test_actual_worker_cli_rejects_invalid_success_payload_before_writing_result(self):
        for index, text in enumerate(("\u00a0\u2003\u3000\n", "x\x00y", "\ud800",
                                      "é" * (MAX_TEXT_BYTES // 2 + 1))):
            with self.subTest(case=index):
                directory = self.base / f"rejected-worker-{index}"
                with self.assertRaises(WorkerError):
                    run_text_generation(self.fake_cli(text, index), directory,
                                        "Continue the retained idea.", self.base / "unused-images", timeout=10)
                self.assertTrue((directory / "final.json").is_file())
                self.assertFalse((directory / "result.txt").exists())
                self.assertFalse((directory / "generation.json").exists())

    def test_actual_worker_and_bridge_preserve_unicode_whitespace_and_newline_bytes(self):
        text = "  Café e\u0301 — 雪 🐈\r\n\tA second line.\n\u2003\n"
        expected = text.encode("utf-8")
        directory = self.base / "accepted-worker"
        raw = run_text_generation(self.fake_cli(text, "valid"), directory,
                                  "Continue the retained idea.", self.base / "unused-images", timeout=10)
        self.assertEqual(raw, expected)
        self.assertEqual((directory / "result.txt").read_bytes(), expected)
        for kind in ("text", "conversation"):
            with self.subTest(kind=kind):
                claim = self.claim(kind)
                completed = self.deliver(claim, raw)
                self.assertEqual(completed["job"]["status"], "completed")
                self.assertEqual(self.app.media(claim["id"])[0], expected)
                self.assertEqual(completed["receipt"]["sha256"], hashlib.sha256(expected).hexdigest())


if __name__ == "__main__":
    unittest.main()

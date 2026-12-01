"""Offline handoff reads must preserve file identity and never create work."""

from copy import deepcopy
import hashlib
import http.client
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest

from glyph import GlyphError, Record, decode, encode, realization_request
from glyph.work_state import encode_state
from reader.server import create_server


ROOT = Path(__file__).resolve().parents[1]


def artifact(*kinds, title="A retained idea"):
    return encode((
        Record("TITLE", (title,)),
        Record("ENTITY", ("cat", "character", "Fiona <script>alert('not markup')</script>")),
        Record("REQUIRE", ("cat", "Keep Fiona the sheriff; Luna has not accepted the deputy role.")),
        *(Record("REALIZE", (kind, "Preserve the retained relationships.")) for kind in kinds),
    ))


class RequestHandoffTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-handoff-")
        self.server = create_server(None, Path(self.temporary.name) / "state", port=0)
        self.app = self.server.app
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temporary.cleanup()

    def get(self, path, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=5)
        try:
            connection.request("GET", path, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def open(self, raw, filename="creation.glf", kind=None):
        with self.app.lock:
            self.app.open_artifact(raw, filename, kind)
        return hashlib.sha256(raw).hexdigest()

    def snapshot(self):
        return (deepcopy(self.app.data), self.app.current_kind, self.app.view,
                deepcopy(self.app.open_outcome),
                {str(path.relative_to(self.app.state_dir)): path.read_bytes()
                 for path in self.app.state_dir.rglob("*")
                 if path.is_file() and path.name != "reader.lock"})

    def test_four_declared_forms_export_exact_context_without_mutation(self):
        raw = artifact("image", "video", "text", "conversation")
        identifier = self.open(raw)
        before = self.snapshot()
        for kind in ("image", "video", "text", "conversation"):
            with self.subTest(kind=kind):
                status, headers, body = self.get(f"/request/{identifier}/{kind}.txt")
                self.assertEqual(status, 200, body)
                self.assertEqual(body, realization_request(decode(raw), kind=kind).encode("utf-8"))
                self.assertEqual(headers["Content-Type"], "text/plain; charset=utf-8")
                self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
                self.assertEqual(headers["Content-Disposition"], 'attachment; filename="glyph-handoff.txt"')
                self.assertEqual(headers["X-Glyph-Creation"], identifier)
                self.assertEqual(headers["X-Glyph-Form"], kind)
                self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.app.data["jobs"])

    def test_old_link_stays_bound_after_another_file_and_form_are_opened(self):
        original = artifact("image", "text", title="Original creation")
        original_id = self.open(original, 'name-with-"quotes".glf', kind="image")
        other = artifact("video", title="Different creation")
        other_id = self.open(other, "other.glf")
        before = self.snapshot()
        for kind in ("text", "image"):
            status, headers, body = self.get(f"/request/{original_id}/{kind}.txt?filename=other.glf")
            self.assertEqual(status, 200, body)
            self.assertEqual(body, realization_request(decode(original), kind=kind).encode("utf-8"))
            self.assertEqual(headers["X-Glyph-Creation"], original_id)
            self.assertNotIn("Location", headers)
            self.assertEqual(headers["Content-Disposition"], 'attachment; filename="glyph-handoff.txt"')
        self.assertEqual(self.app.data["current"], other_id)
        self.assertEqual(self.snapshot(), before)

    def test_invalid_identity_or_undeclared_form_never_falls_back_to_current(self):
        identifier = self.open(artifact("image"))
        before = self.snapshot()
        cases = [(f"/request/{identifier}/text.txt", 400),
                 (f"/request/{'0' * 64}/image.txt", 404),
                 ("/request/current/image.txt", 404),
                 (f"/request/{identifier}/executable.txt", 404),
                 (f"/request/{identifier}/image.txt/extra", 404)]
        for path, expected in cases:
            with self.subTest(path=path):
                status, headers, body = self.get(path)
                self.assertEqual(status, expected, body)
                self.assertIn("error", json.loads(body))
                self.assertNotIn("Location", headers)
        self.assertEqual(self.snapshot(), before)

    def test_modified_stored_artifact_is_rejected(self):
        identifier = self.open(artifact("text"))
        (self.app.state_dir / "artifacts" / (identifier + ".glf")).write_bytes(artifact("text", title="Changed"))
        before = self.snapshot()
        status, _, body = self.get(f"/request/{identifier}/text.txt")
        self.assertEqual(status, 409, body)
        self.assertEqual(self.snapshot(), before)

    def test_work_state_export_keeps_decisions_and_open_issues(self):
        state = {
            "profile": "glyph.work-state/1", "title": "Sheriff scene review", "work_kind": "writing",
            "artifact": {"media_type": "text/plain", "text": "Fiona waited for Luna.\n"},
            "decisions": [{"id": "voice", "status": "accepted", "decision": "Use Fiona's viewpoint.",
                           "reason": "Luna's intentions remain unknown."},
                          {"id": "deputy", "status": "rejected", "decision": "Make Luna deputy.",
                           "reason": "She has not accepted the role."}],
            "relationships": [{"subject": "voice", "predicate": "constrains", "object": "artifact"}],
            "open_issues": [{"id": "arrival", "question": "Will Luna arrive?", "context": "No arrival observed."}],
            "next_operation": "Continue one paragraph without resolving the arrival.",
            "provenance": {"origin": "authored", "source": "Test-only invented decisions.",
                           "boundary": "Before the next paragraph."},
        }
        raw = encode_state(state)
        identifier = self.open(raw)
        before = self.snapshot()
        status, _, body = self.get(f"/request/{identifier}/conversation.txt")
        self.assertEqual(status, 200, body)
        self.assertEqual(body, realization_request(decode(raw), kind="conversation").encode("utf-8"))
        self.assertIn(b'REJECTED "deputy"', body)
        self.assertIn(b"Will Luna arrive?", body)
        self.assertEqual(self.snapshot(), before)

    def test_future_profile_reports_unavailable_instead_of_a_lossy_handoff(self):
        raw = encode((Record("TITLE", ("Future state",)),
                      Record("ENTITY", ("work_state", "glyph.work-state/999", "Future state")),
                      Record("REALIZE", ("conversation", "Continue"))))
        current = self.open(artifact("text", title="Current supported creation"))
        before_import = self.snapshot()
        with self.assertRaisesRegex(GlyphError, "unsupported work-state profile"):
            self.open(raw)
        self.assertEqual(self.snapshot(), before_import)
        # Older readers could retain this valid envelope before profile-aware
        # import existed. Its handoff route must still refuse lossy translation.
        identifier = hashlib.sha256(raw).hexdigest()
        with self.app.lock:
            (self.app.state_dir / "artifacts" / (identifier + ".glf")).write_bytes(raw)
            self.app.data["creations"][identifier] = {
                "id": identifier, "title": "Future state", "kind": "conversation",
                "forms": ["conversation"], "filename": "future.glf"}
            self.app.save()
        before = self.snapshot()
        status, _, body = self.get(f"/request/{identifier}/conversation.txt")
        self.assertEqual(status, 400, body)
        self.assertIn("unsupported work-state profile", json.loads(body)["error"])
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.app.data["current"], current)

    def test_cross_site_reads_cannot_export_captured_context(self):
        identifier = self.open(artifact("image"))
        before = self.snapshot()
        status, _, body = self.get(f"/request/{identifier}/image.txt", {"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(status, 403, body)
        self.assertEqual(self.snapshot(), before)


class HandoffInterfaceTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is needed to exercise the reader's JavaScript")
    def test_untrusted_text_and_stale_async_reads(self):
        result = subprocess.run([shutil.which("node"), str(ROOT / "tests/fixtures/request_handoff_browser.cjs"),
                                 str(ROOT / "reader/web/app.js")],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()

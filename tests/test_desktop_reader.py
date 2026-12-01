"""Exercise the desktop reader through actual loopback HTTP, without a provider."""

import base64
import hashlib
import http.client
import json
from pathlib import Path
import subprocess
import struct
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from glyph import Record, decode, encode, realization_request
from reader.server import ReaderError, create_server, validate_mp4, MAX_RESULT_BYTES, LEASE_SECONDS, VIDEO_JOB_SECONDS


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
)


def mp4_box(kind, payload):
    return struct.pack(">I4s", len(payload) + 8, kind) + payload


def mp4_fixture(*, external=False, handler=b"vide", codec=b"avc1", media=b"sample fixture",
                fragmented=False, reference_index=1):
    """Synthetic container framing, deliberately not a decodable movie fixture."""
    file_type = mp4_box(b"ftyp", b"isom" + b"\0" * 4 + b"isomavc1")
    reference = (b"\0" * 4 + b"https://example.invalid/media\0") if external else b"\0\0\0\1"
    references = mp4_box(b"dref", b"\0" * 4 + struct.pack(">I", 1) + mp4_box(b"url ", reference))
    sample = bytearray(78 if handler == b"vide" else 28)
    struct.pack_into(">H", sample, 6, reference_index)
    if handler == b"vide":
        struct.pack_into(">HH", sample, 24, 16, 16)
        sample.extend(mp4_box(b"avcC", b"\1\x64\0\x1f\xff\xe1\0"))
    else:
        codec = b"mp4a"
    descriptions = mp4_box(b"stsd", b"\0" * 4 + struct.pack(">I", 1) + mp4_box(codec, sample))
    info = mp4_box(b"minf", mp4_box(b"dinf", references) + mp4_box(b"stbl", descriptions))
    media_handler = mp4_box(b"hdlr", b"\0" * 8 + handler + b"\0" * 12)
    movie = mp4_box(b"moov", mp4_box(b"trak", mp4_box(b"mdia", media_handler + info)))
    return file_type + movie + (mp4_box(b"moof", b"") if fragmented else b"") + mp4_box(b"mdat", media)


def artifact(kind="image", title="Lantern suspended above a paper boat"):
    return encode((
        Record("TITLE", (title,)),
        Record("ENTITY", ("lantern", "object", "An amber-glass lantern")),
        Record("ENTITY", ("boat", "object", "A folded paper boat")),
        Record("RELATION", ("lantern", "hangs above", "boat")),
        Record("REQUIRE", ("scene", "Retain the relationship unless explicitly revising it")),
        Record("REALIZE", (kind, "Preserve the stated relationships and qualifications")),
    ))


def multi_form_artifact():
    shared = decode(artifact())[:-1]
    return encode(shared + (
        Record("REALIZE", ("image", "A natural photograph")),
        Record("REALIZE", ("text", "A short reflective story")),
        Record("REALIZE", ("video", "A brief animation of the same relationship")),
    ))


class DesktopReaderTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-http-test-")
        self.base = Path(self.temporary.name)
        self.input = self.base / "independent.glf"
        self.input.write_bytes(artifact())
        self.server = create_server(self.input, self.base / "state", port=0)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]
        self.origin = f"http://127.0.0.1:{self.port}"
        status, state = self.request("GET", "/api/state", authenticated=False)
        self.assertEqual(status, 200, state)
        self.token = state["token"]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temporary.cleanup()

    def restart(self, preview=None):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.server = create_server(self.input if preview else None, self.base / "state",
                                    port=0, preview=preview)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]
        self.origin = f"http://127.0.0.1:{self.port}"
        status, state = self.request("GET", "/api/state", authenticated=False)
        self.assertEqual(status, 200, state)
        self.token = state["token"]

    def request(self, method, path, data=None, *, raw=None, headers=None,
                authenticated=True, context=True):
        request_headers = dict(headers or {})
        if authenticated:
            request_headers.setdefault("X-Glyph-Token", self.token)
        body = raw
        if data is not None:
            if context and path in ("/api/realize", "/api/form") and isinstance(data, dict):
                current = self.state()
                data = {"expected_creation_id": current["creation"]["id"],
                        "expected_kind": current["creation"]["kind"],
                        "expected_view": current["view_id"], **data}
            body = json.dumps(data).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/json")
        if raw is not None:
            request_headers.setdefault("Content-Type", "application/octet-stream")
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=request_headers)
            response = connection.getresponse()
            content = response.read()
            if response.getheader("Content-Type", "").startswith("application/json"):
                content = json.loads(content)
            return response.status, content
        finally:
            connection.close()

    def state(self):
        status, state = self.request("GET", "/api/state")
        self.assertEqual(status, 200, state)
        return state

    def register(self, identity, capabilities):
        # These synthetic receivers explicitly accept this fixture's generic
        # description profile; media-kind declarations alone do not prove that.
        status, response = self.request("POST", "/api/agent/register", {
            "id": identity, "name": identity, "capabilities": capabilities,
            "profiles": {kind: ["description"] for kind in capabilities}})
        self.assertTrue(200 <= status < 300, response)

    def realize(self, identity=None):
        data = {} if identity is None else {"agent_id": identity}
        status, state = self.request("POST", "/api/realize", data)
        self.assertEqual(status, 202, state)
        return state["latest_job"]

    def claim(self, identity):
        status, response = self.request("POST", "/api/agent/next", {"id": identity})
        self.assertEqual(status, 200, response)
        return response["job"]

    def complete(self, identity, job, result=PNG, **changes):
        data = {"id": identity, "job_id": job["id"],
                "lease_token": job["lease_token"],
                "result_base64": base64.b64encode(result).decode("ascii")}
        data.update(changes)
        return self.request("POST", "/api/agent/complete", data)

    def video_job(self, claim=True):
        incoming = artifact("video", "A short animated relationship")
        status, response = self.request("POST", "/api/open", raw=incoming,
                                        headers={"X-Filename": "animation.glf"})
        self.assertEqual(status, 200, response)
        self.register("video-worker", ["video"])
        queued = self.realize("video-worker")
        return incoming, self.claim("video-worker") if claim else queued

    def assert_rejected(self, status, response):
        self.assertTrue(400 <= status < 500, (status, response))

    def test_browser_entry_assets_are_served_with_their_expected_types(self):
        expected = {"/": ("text/html",), "/style.css": ("text/css",),
                    "/app.js": ("application/javascript", "text/javascript")}
        for path, mime_types in expected.items():
            with self.subTest(path=path):
                connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
                try:
                    connection.request("GET", path)
                    response = connection.getresponse()
                    body = response.read()
                    self.assertEqual(response.status, 200, body)
                    self.assertTrue(response.getheader("Content-Type", "").startswith(mime_types))
                    self.assertTrue(body)
                    if path == "/":
                        self.assertIn(b"/style.css", body)
                        self.assertIn(b"/app.js", body)
                finally:
                    connection.close()

    def test_browser_upload_filename_is_decoded_for_display(self):
        status, response = self.request("POST", "/api/open", raw=artifact(),
                                        headers={"X-Filename": "my%20creation.glf"})
        self.assertEqual(status, 200, response)
        self.assertEqual(self.state()["creation"]["filename"], "my creation.glf")

    def test_import_and_job_request_come_from_the_uploaded_artifact(self):
        incoming = artifact(title="Changed creation from a different source")
        status, response = self.request("POST", "/api/open", raw=incoming,
                                        headers={"X-Filename": "incoming.glf"})
        self.assertEqual(status, 200, response)
        self.assertEqual(self.state()["creation"]["title"],
                         "Changed creation from a different source")
        self.register("image-worker", ["image"])
        queued = self.realize()
        claimed = self.claim("image-worker")
        self.assertEqual(claimed["id"], queued["id"])
        self.assertEqual(claimed["creation_id"], hashlib.sha256(incoming).hexdigest())
        self.assertEqual(Path(claimed["artifact_path"]).read_bytes(), incoming)
        request_path = Path(claimed["request_path"])
        self.assertTrue(request_path.resolve().is_relative_to((self.base / "state").resolve()))
        self.assertEqual(request_path.read_bytes(),
                         realization_request(decode(incoming)).encode("utf-8"))
        self.assertIsNone(self.claim("image-worker"))

    def test_preference_selects_an_eligible_agent_and_explicit_choice_works(self):
        self.register("first", ["image"])
        self.register("second", ["image"])
        status, response = self.request("POST", "/api/preference", {"agent_id": "second"})
        self.assertEqual(status, 200, response)
        preferred = self.realize()
        self.assertIsNone(self.claim("first"))
        claimed = self.claim("second")
        self.assertEqual(claimed["id"], preferred["id"])
        status, response = self.complete("second", claimed)
        self.assertTrue(200 <= status < 300, response)
        explicit = self.realize("first")
        self.assertEqual(self.claim("first")["id"], explicit["id"])

    def test_missing_or_ineligible_agent_does_not_claim_success(self):
        before = self.state()
        status, response = self.request("POST", "/api/realize", {})
        self.assert_rejected(status, response)
        self.assertIn("agent", json.dumps(response).lower())
        self.assertEqual(self.state()["latest_job"], before["latest_job"])
        self.register("text-only", ["text"])
        status, response = self.request("POST", "/api/realize", {"agent_id": "text-only"})
        self.assert_rejected(status, response)
        self.assertEqual(self.state()["latest_job"], before["latest_job"])

    def test_claim_complete_is_bound_to_the_job_and_new_job_is_not_cached_completion(self):
        self.register("worker", ["image"])
        first = self.realize()
        claimed = self.claim("worker")
        status, response = self.complete("worker", claimed)
        self.assertTrue(200 <= status < 300, response)
        finished = self.state()
        self.assertIsNotNone(finished["result"])
        self.assertEqual(finished["result"]["kind"], "image")
        self.assertFalse(finished["result"]["cached"])
        self.assertEqual(finished["result"]["job_id"], first["id"])
        status, media = self.request("GET", finished["result"]["url"])
        self.assertEqual(status, 200)
        self.assertEqual(media, PNG)
        status, response = self.complete("worker", claimed)
        self.assertEqual(status, 200, response)
        self.assertEqual(response["job"]["id"], first["id"])
        self.assertEqual(response["job"]["status"], "completed")
        second = self.realize()
        self.assertNotEqual(first["id"], second["id"])
        self.assertNotEqual(second["status"], finished["latest_job"]["status"])
        pending = self.state()
        self.assertTrue(pending["result"]["cached"])
        self.assertEqual(pending["result"]["job_id"], first["id"])
        self.assertIsNone(pending["latest_job"]["result"])
        self.assertEqual(self.claim("worker")["id"], second["id"])

    def test_wrong_claim_or_unknown_job_cannot_write_a_result(self):
        self.register("owner", ["image"])
        self.register("other", ["image"])
        self.realize("owner")
        job = self.claim("owner")
        for changes in ({"id": "other"}, {"job_id": "unknown"},
                        {"lease_token": "wrong-lease"}, {"result_base64": "%%%"},
                        {"result_base64": base64.b64encode(PNG[:-1]).decode("ascii")}):
            with self.subTest(changes=changes):
                status, response = self.complete("owner", job, **changes)
                self.assert_rejected(status, response)
                self.assertIsNone(self.state()["result"])

    def test_all_claim_mutations_require_a_token_without_changing_the_job(self):
        self.register("owner", ["image"])
        self.realize("owner")
        job = self.claim("owner")
        before = self.server.app.data["jobs"][job["id"]].copy()
        directory = Path(job["artifact_path"]).parent
        original_files = {path.name: path.read_bytes() for path in directory.iterdir()}
        for action, fields in (("complete", {"result_base64": base64.b64encode(PNG).decode("ascii")}),
                               ("fail", {"error": "must not fail this claim"}), ("renew", {})):
            for token in (None, "", "incorrect", "\u00e9", 123, True, [], {}):
                with self.subTest(action=action, token=token):
                    body = {"id": "owner", "job_id": job["id"], "lease_token": token, **fields}
                    status, response = self.request("POST", "/api/agent/" + action, body)
                    self.assert_rejected(status, response)
                    self.assertEqual(self.server.app.data["jobs"][job["id"]], before)
            status, response = self.request("POST", "/api/agent/" + action,
                                            {"id": "owner", "job_id": job["id"], **fields})
            self.assert_rejected(status, response)
            self.assertEqual(self.server.app.data["jobs"][job["id"]], before)
        self.assertEqual({path.name: path.read_bytes() for path in directory.iterdir()}, original_files)
        status, response = self.request("POST", "/api/agent/fail", {
            "id": "owner", "job_id": job["id"], "lease_token": job["lease_token"],
            "error": "A legitimate owner failure"})
        self.assertEqual(status, 200, response)
        self.assertEqual(response["job"]["status"], "failed")

    def test_stale_creation_actions_cannot_target_a_different_opening(self):
        old = self.state()
        expected = {"expected_creation_id": old["creation"]["id"],
                    "expected_kind": old["creation"]["kind"], "expected_view": old["view_id"]}
        status, opened = self.request("POST", "/api/open", raw=multi_form_artifact(),
                                      headers={"X-Filename": "second.glf"})
        self.assertEqual(status, 200, opened)
        self.register("worker", ["image", "text"])
        before = self.state()
        for route, fields in (("realize", {"agent_id": "worker"}), ("form", {"kind": "text"})):
            status, response = self.request("POST", "/api/" + route, {**expected, **fields}, context=False)
            self.assertEqual(status, 409, response)
            self.assertEqual(self.state(), before)
        self.assertEqual(list((self.base / "state" / "jobs").iterdir()), [])
        self.assertEqual(self.realize("worker")["creation_id"], opened["creation"]["id"])

    def test_same_creation_form_changes_and_reopens_invalidate_old_actions(self):
        incoming = multi_form_artifact()
        status, original = self.request("POST", "/api/open", raw=incoming,
                                        headers={"X-Filename": "forms.glf"})
        self.assertEqual(status, 200, original)
        old = {"expected_creation_id": original["creation"]["id"],
               "expected_kind": "image", "expected_view": original["view_id"]}
        status, text = self.request("POST", "/api/form", {"kind": "text"})
        self.assertEqual(status, 200, text)
        for body in (old, {**old, "expected_view": text["view_id"]}):
            status, response = self.request("POST", "/api/realize", body, context=False)
            self.assertEqual(status, 409, response)
        status, reopened = self.request("POST", "/api/open", raw=incoming,
                                        headers={"X-Filename": "forms.glf"})
        self.assertEqual(status, 200, reopened)
        self.assertEqual(reopened["creation"], original["creation"])
        self.assertNotEqual(reopened["view_id"], original["view_id"])
        status, response = self.request("POST", "/api/form", {**old, "kind": "text"}, context=False)
        self.assertEqual(status, 409, response)
        self.assertEqual(self.state(), reopened)

    def test_actions_require_complete_well_typed_view_preconditions(self):
        self.register("worker", ["image"])
        expected = self.server.app.view_context()
        before = self.state()
        for path, fields in (("/api/realize", {"agent_id": "worker"}), ("/api/form", {"kind": "image"})):
            for key in expected:
                for invalid in (None, 3, [], {}):
                    body = {**expected, **fields, key: invalid}
                    status, response = self.request("POST", path, body, context=False)
                    self.assertEqual(status, 400, response)
                    self.assertEqual(self.state(), before)
                body = {**expected, **fields}
                del body[key]
                status, response = self.request("POST", path, body, context=False)
                self.assertEqual(status, 400, response)
                self.assertEqual(self.state(), before)

    def test_completed_media_rejects_changed_or_missing_bytes_without_changing_evidence(self):
        self.register("worker", ["image"])
        self.realize()
        job = self.claim("worker")
        status, response = self.complete("worker", job)
        self.assertEqual(status, 200, response)
        directory = Path(job["artifact_path"]).parent
        result = directory / "result.png"
        receipt = (directory / "receipt.json").read_bytes()
        before = self.state()
        for damaged in (PNG[:-1], PNG[:-1] + bytes([PNG[-1] ^ 1])):
            result.write_bytes(damaged)
            status, response = self.request("GET", "/media/" + job["id"])
            self.assertEqual(status, 409, response)
            self.assertEqual(self.state(), before)
            self.assertEqual((directory / "receipt.json").read_bytes(), receipt)
        result.unlink()
        status, response = self.request("GET", "/media/" + job["id"])
        self.assertEqual(status, 409, response)
        result.write_bytes(PNG)
        self.assertEqual(self.request("GET", "/media/" + job["id"]), (200, PNG))

    def test_completed_media_requires_its_committed_receipt_and_exact_identity(self):
        self.register("worker", ["image"])
        self.realize()
        job = self.claim("worker")
        status, completed = self.complete("worker", job)
        self.assertEqual(status, 200, completed)
        receipt_path = Path(job["artifact_path"]).parent / "receipt.json"
        original = receipt_path.read_bytes()
        before = self.state()
        for invalid in (b"{", b"[]", b"x" * 8193,
                        json.dumps(completed["receipt"], indent=2).encode("utf-8")):
            receipt_path.write_bytes(invalid)
            status, response = self.request("GET", "/media/" + job["id"])
            self.assertEqual(status, 409, response)
            self.assertEqual(self.state(), before)
        receipt_path.unlink()
        status, response = self.request("GET", "/media/" + job["id"])
        self.assertEqual(status, 409, response)
        receipt_path.write_bytes(original)
        self.assertEqual(self.request("GET", "/media/" + job["id"]), (200, PNG))
        # Receipts from before receipt pinning remain readable, but must still
        # bind the bytes, identity and completion to the retained job.
        del self.server.app.data["jobs"][job["id"]]["receipt_sha256"]
        del self.server.app.data["jobs"][job["id"]]["prepared_delivery"]
        self.assertEqual(self.request("GET", "/media/" + job["id"]), (200, PNG))
        for field, value in (("job_id", "0" * 32), ("creation_id", "0" * 64),
                             ("agent_id", "other"), ("kind", "text"),
                             ("completed_at", 0), ("bytes", len(PNG) + 1), ("bytes", True),
                             ("sha256", "0" * 64)):
            with self.subTest(field=field):
                receipt_path.write_text(json.dumps({**completed["receipt"], field: value}), encoding="utf-8")
                status, response = self.request("GET", "/media/" + job["id"])
                self.assertEqual(status, 409, response)
        receipt_path.write_bytes(original)
        self.assertEqual(self.request("GET", "/media/" + job["id"]), (200, PNG))

    def test_http_completion_does_not_accept_a_filesystem_path(self):
        self.register("owner", ["image"])
        self.realize()
        job = self.claim("owner")
        outside = self.base / "private.txt"
        outside.write_text("private file must not be read", encoding="utf-8")
        status, response = self.request("POST", "/api/agent/complete", {
            "id": "owner", "job_id": job["id"], "lease_token": job["lease_token"],
            "result_path": str(outside)})
        self.assert_rejected(status, response)
        self.assertIsNone(self.state()["result"])
        for path in ("/media/../../private.txt", "/media/%2e%2e%2fprivate.txt",
                     "/media/" + "0" * 32, "/../private.txt", "/%2e%2e/private.txt"):
            with self.subTest(path=path):
                status, response = self.request("GET", path)
                self.assert_rejected(status, response)
                self.assertNotIn(b"private file must not be read", response if isinstance(response, bytes) else b"")

    def test_host_origin_and_token_checks_protect_mutations(self):
        initial = self.state()["creation"]
        cases = ({"Host": "attacker.invalid"},
                 {"Origin": "https://attacker.invalid"},
                 {"X-Glyph-Token": "incorrect"})
        for headers in cases:
            with self.subTest(headers=headers):
                status, response = self.request("POST", "/api/open", raw=artifact(title="Must not open"),
                                                headers={"X-Filename": "blocked.glf", **headers})
                self.assertEqual(status, 403, response)
                self.assertEqual(self.state()["creation"], initial)
        status, response = self.request("POST", "/api/realize", {}, authenticated=False)
        self.assertEqual(status, 403, response)
        status, response = self.request("GET", "/api/state", headers={"Host": "attacker.invalid"})
        self.assertEqual(status, 403, response)

    def test_rejected_upload_preserves_the_current_creation(self):
        status, response = self.request("POST", "/api/open", raw=self.input.read_bytes(),
                                        headers={"X-Filename": "current.glf"})
        self.assertEqual(status, 200, response)
        before = self.state()
        for invalid in (b"", b"not a glyph", self.input.read_bytes()[:-1]):
            with self.subTest(size=len(invalid)):
                status, response = self.request("POST", "/api/open", raw=invalid,
                                                headers={"X-Filename": "invalid.glf", "Origin": self.origin})
                self.assert_rejected(status, response)
                after = self.state()
                self.assertEqual(after["creation"], before["creation"])
                self.assertEqual(after["latest_job"], before["latest_job"])
                self.assertEqual(after["result"], before["result"])
                self.assertEqual(after["open_outcome"], before["open_outcome"])

    def test_failed_open_writes_preserve_previous_view_and_saved_state(self):
        import reader.server as server_module
        status, opened = self.request("POST", "/api/open", raw=self.input.read_bytes(),
                                      headers={"X-Filename": "original.glf"})
        self.assertEqual(status, 200, opened)
        before = self.state()
        original_state = self.server.app.state_path.read_bytes()
        original_write, original_replace = server_module.atomic_write, server_module.os.replace
        incoming = artifact(title="This open must not become current on write failure")
        new_id = hashlib.sha256(incoming).hexdigest()

        def fail_artifact(path, raw):
            if path.name == new_id + ".glf":
                raise OSError("simulated artifact write failure")
            return original_write(path, raw)

        def fail_state(path, raw):
            if path == self.server.app.state_path:
                raise OSError("simulated state write failure")
            return original_write(path, raw)

        def fail_replace(source, destination):
            if destination == self.server.app.state_path:
                raise OSError("simulated state replacement failure")
            return original_replace(source, destination)

        for target, failure in (("reader.server.atomic_write", fail_artifact),
                                ("reader.server.atomic_write", fail_state),
                                ("reader.server.os.replace", fail_replace)):
            with self.subTest(failure=failure.__name__), patch(target, side_effect=failure):
                status, response = self.request("POST", "/api/open", raw=incoming,
                                                headers={"X-Filename": "failed.glf"})
                self.assert_rejected(status, response)
            self.assertEqual(self.state(), before)
            self.assertEqual(self.server.app.state_path.read_bytes(), original_state)
            self.assertNotIn(new_id, self.server.app.data["creations"])
        # The unindexed artifact is preserved for later explicit reconciliation;
        # this narrow fix deliberately does not claim multi-file transactions.
        self.assertEqual((self.base / "state" / "artifacts" / (new_id + ".glf")).read_bytes(), incoming)
        self.restart()
        self.assertEqual(self.state()["creation"]["id"], before["creation"]["id"])

    def test_text_request_and_result_use_text_capability(self):
        incoming = artifact("text", "A qualified relationship")
        status, response = self.request("POST", "/api/open", raw=incoming,
                                        headers={"X-Filename": "text.glf"})
        self.assertEqual(status, 200, response)
        self.register("writer", ["text"])
        self.realize()
        job = self.claim("writer")
        request = Path(job["request_path"]).read_text(encoding="utf-8")
        self.assertNotIn("Create one image", request)
        self.assertIn("unless explicitly revising", request)
        self.assertEqual(request, realization_request(decode(incoming)))
        output = "The lantern hangs above the boat unless that relation is explicitly revised.\n"
        status, response = self.complete("writer", job, result=output.encode("utf-8"))
        self.assertTrue(200 <= status < 300, response)
        result = self.state()["result"]
        self.assertEqual(result["kind"], "text")
        status, body = self.request("GET", result["url"])
        self.assertEqual(status, 200)
        self.assertEqual(body.decode("utf-8"), output)

    def test_video_state_requires_a_capable_agent_even_with_delivery_support(self):
        incoming = artifact("video", "An event sequence")
        status, response = self.request("POST", "/api/open", raw=incoming,
                                        headers={"X-Filename": "video.glf"})
        self.assertEqual(status, 200, response)
        self.assertEqual(self.state()["creation"]["kind"], "video")
        self.assertIn("video", self.state()["supported_kinds"])
        self.assertEqual(self.state()["open_outcome"]["status"], "no_capable_agent")
        self.assertIsNone(self.state()["open_outcome"]["job_id"])
        self.register("image-only", ["image"])
        status, response = self.request("POST", "/api/realize", {"agent_id": "image-only"})
        self.assert_rejected(status, response)
        self.assertIn("capable agent", json.dumps(response).lower())
        self.assertIsNone(self.state()["latest_job"])
        self.assertIsNone(self.state()["result"])

    def test_video_delivery_preserves_glyph_and_exact_container_bytes(self):
        incoming, job = self.video_job()
        payload = mp4_fixture()
        status, response = self.complete("video-worker", job, result=payload)
        self.assertEqual(status, 200, response)
        self.assertEqual(response["receipt"]["sha256"], hashlib.sha256(payload).hexdigest())
        state = self.state()
        self.assertEqual(state["result"]["kind"], "video")
        self.assertFalse(state["result"]["cached"])
        status, received = self.request("GET", state["result"]["url"])
        self.assertEqual((status, received), (200, payload))
        status, saved = self.request("GET", f"/glyph/{job['creation_id']}.glf")
        self.assertEqual((status, saved), (200, incoming))

    def test_video_rejects_malformed_external_fragmented_or_audio_only_containers(self):
        _, job = self.video_job()
        malformed = (b"not an mp4", PNG, mp4_fixture()[:-1],
                     mp4_fixture(external=True), mp4_fixture(handler=b"soun"),
                     mp4_fixture(fragmented=True), mp4_fixture(codec=b"encv"),
                     mp4_fixture(reference_index=2), mp4_fixture(media=b""))
        for index, payload in enumerate(malformed):
            with self.subTest(case=index):
                status, response = self.complete("video-worker", job, result=payload)
                self.assert_rejected(status, response)
                self.assertIsNone(self.state()["result"])
                self.assertEqual(self.state()["latest_job"]["status"], "claimed")
        with patch("reader.server.MAX_RESULT_BYTES", len(mp4_fixture()) - 1):
            status, response = self.complete("video-worker", job, result=mp4_fixture())
        self.assertEqual(status, 413, response)

    def test_mp4_parser_bounds_box_lengths_brand_count_and_total_size(self):
        valid = mp4_fixture()
        first_size = struct.unpack_from(">I", valid)[0]
        cases = [struct.pack(">I4s", 4, b"ftyp") + valid[8:],
                 struct.pack(">I4s", 0xFFFFFFFF, b"ftyp") + valid[8:],
                 mp4_box(b"ftyp", b"isom" + b"\0" * 4 + b"isom" * 65) + valid[first_size:],
                 mp4_box(b"ftyp", b"isom" + b"\0" * 4) + mp4_box(b"free", b"") * 4096]
        for index, payload in enumerate(cases):
            with self.subTest(case=index), self.assertRaises(ReaderError):
                validate_mp4(payload)
        with self.assertRaises(ReaderError):
            validate_mp4(b"x" * (MAX_RESULT_BYTES + 1))

    def test_video_http_ranges_have_exact_bytes_and_consistent_headers(self):
        _, job = self.video_job()
        payload = mp4_fixture()
        status, response = self.complete("video-worker", job, result=payload)
        self.assertEqual(status, 200, response)
        url = self.state()["result"]["url"]
        cases = (({}, 200, payload, None),
                 ({"Range": "bytes=0-7"}, 206, payload[:8], f"bytes 0-7/{len(payload)}"),
                 ({"Range": "bytes=8-"}, 206, payload[8:], f"bytes 8-{len(payload)-1}/{len(payload)}"),
                 ({"Range": "bytes=-5"}, 206, payload[-5:], f"bytes {len(payload)-5}-{len(payload)-1}/{len(payload)}"),
                 ({"Range": "bytes=0-99999"}, 206, payload, f"bytes 0-{len(payload)-1}/{len(payload)}"),
                 ({"Range": "items=0-1"}, 200, payload, None),
                 ({"Range": "items=" + "1" * 300}, 200, payload, None),
                 ({"Range": "bytes=0-1,4-5"}, 200, payload, None),
                 ({"Range": "bytes=0-1", "If-Range": '"unknown"'}, 200, payload, None),
                 ({"Range": "bytes=99999-"}, 416, b"", f"bytes */{len(payload)}"),
                 ({"Range": "bytes=9-2"}, 416, b"", f"bytes */{len(payload)}"),
                 ({"Range": "bytes=-0"}, 416, b"", f"bytes */{len(payload)}"))
        for headers, expected_status, expected_body, content_range in cases:
            with self.subTest(headers=headers):
                connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
                try:
                    connection.request("GET", url, headers=headers)
                    response = connection.getresponse()
                    body = response.read()
                    self.assertEqual((response.status, body), (expected_status, expected_body))
                    self.assertEqual(response.getheader("Content-Type"), "video/mp4")
                    self.assertEqual(response.getheader("Content-Length"), str(len(body)))
                    self.assertEqual(response.getheader("Accept-Ranges"), "bytes")
                    self.assertEqual(response.getheader("Content-Range"), content_range)
                    self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
                finally:
                    connection.close()

    def test_video_claim_renewal_is_bounded_by_one_original_hard_deadline(self):
        _, job = self.video_job()
        claimed_at = job["hard_deadline"] - VIDEO_JOB_SECONDS
        self.assertAlmostEqual(job["lease_until"], claimed_at + LEASE_SECONDS)
        body = {"id": "video-worker", "job_id": job["id"], "lease_token": job["lease_token"]}
        previous_lease = job["lease_until"]
        for elapsed in range(250, VIDEO_JOB_SECONDS, 250):
            with patch("reader.server.time.time", return_value=claimed_at + elapsed):
                status, renewed = self.request("POST", "/api/agent/renew", body)
                self.assertEqual(status, 200, renewed)
                self.assertEqual(renewed["hard_deadline"], job["hard_deadline"])
                self.assertGreaterEqual(renewed["lease_until"], previous_lease)
                self.assertEqual(renewed["lease_until"],
                                 min(claimed_at + elapsed + LEASE_SECONDS, job["hard_deadline"]))
                self.assertEqual(self.state()["latest_job"]["status"], "claimed")
                previous_lease = renewed["lease_until"]
        self.assertEqual(previous_lease, job["hard_deadline"])
        with patch("reader.server.time.time", return_value=job["hard_deadline"]):
            status, response = self.request("POST", "/api/agent/renew", body)
            self.assertEqual(status, 409, response)
            self.assertEqual(self.state()["latest_job"]["status"], "failed")
        status, response = self.request("POST", "/api/agent/renew", body)
        self.assertEqual(status, 409, response)
        self.assertEqual(len(self.state()["history"]), 1)
        self.assertIsNone(self.state()["result"])

    def test_renewal_requires_exact_claim_owner_token_and_fields(self):
        _, job = self.video_job()
        good = {"id": "video-worker", "job_id": job["id"], "lease_token": job["lease_token"]}
        invalid = ({"id": "video-worker", "job_id": job["id"]},
                   {**good, "id": "other"}, {**good, "job_id": "unknown"},
                   {**good, "lease_token": "wrong"}, {**good, "lease_token": None},
                   {**good, "seconds": 999999})
        before = self.server.app.data["jobs"][job["id"]].copy()
        for body in invalid:
            with self.subTest(body=body):
                status, response = self.request("POST", "/api/agent/renew", body)
                self.assert_rejected(status, response)
                self.assertEqual(self.server.app.data["jobs"][job["id"]], before)
        status, response = self.request("POST", "/api/agent/renew", good, authenticated=False)
        self.assertEqual(status, 403, response)
        status, response = self.complete("video-worker", job, result=mp4_fixture())
        self.assertEqual(status, 200, response)
        status, response = self.request("POST", "/api/agent/renew", good)
        self.assertEqual(status, 409, response)

    def test_queued_video_job_cannot_be_renewed_without_a_claim(self):
        _, queued = self.video_job(claim=False)
        status, response = self.request("POST", "/api/agent/renew", {
            "id": "video-worker", "job_id": queued["id"], "lease_token": "not-a-claim"})
        self.assertEqual(status, 409, response)
        self.assertEqual(self.state()["latest_job"]["status"], "queued")

    def test_image_and_text_renewal_cannot_extend_their_original_lifetime(self):
        self.register("worker", ["image", "text"])
        for kind in ("image", "text"):
            with self.subTest(kind=kind):
                status, response = self.request("POST", "/api/open", raw=artifact(kind, kind + " lifetime"),
                                                headers={"X-Filename": kind + ".glf"})
                self.assertEqual(status, 200, response)
                job = self.claim("worker")
                self.assertEqual(job["lease_until"], job["hard_deadline"])
                with patch("reader.server.time.time", return_value=job["hard_deadline"] - 10):
                    status, renewed = self.request("POST", "/api/agent/renew", {
                        "id": "worker", "job_id": job["id"], "lease_token": job["lease_token"]})
                    self.assertEqual(status, 200, renewed)
                    self.assertEqual(renewed["lease_until"], job["hard_deadline"])
                    self.assertEqual(renewed["hard_deadline"], job["hard_deadline"])

    def test_glyph_download_is_the_uploaded_artifact_before_and_after_realization(self):
        incoming = artifact(title="The artifact stays primary")
        status, response = self.request("POST", "/api/open", raw=incoming,
                                        headers={"X-Filename": "portable.glf"})
        self.assertEqual(status, 200, response)
        identity = self.state()["creation"]["id"]
        path = f"/glyph/{identity}.glf"

        def download():
            connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            try:
                connection.request("GET", path)
                response = connection.getresponse()
                body = response.read()
                self.assertEqual(response.status, 200, body)
                self.assertEqual(response.getheader("Content-Type"), "application/octet-stream")
                self.assertEqual(response.getheader("Content-Disposition"),
                                 'attachment; filename="creation.glf"')
                self.assertEqual(body, incoming)
            finally:
                connection.close()

        download()
        self.register("worker", ["image"])
        self.realize()
        job = self.claim("worker")
        status, response = self.complete("worker", job)
        self.assertEqual(status, 200, response)
        download()
        self.assertEqual((self.base / "state" / "artifacts" / f"{identity}.glf").read_bytes(),
                         incoming)

    def test_glyph_download_rejects_unknown_identifiers_and_path_traversal(self):
        secret = self.base / "private.txt"
        secret.write_bytes(b"reader must not export this")
        paths = ("/glyph/" + "0" * 64 + ".glf", "/glyph/../../private.txt",
                 "/glyph/%2e%2e%2fprivate.txt", "/glyph/not-an-id.glf")
        for path in paths:
            with self.subTest(path=path):
                status, response = self.request("GET", path)
                self.assertEqual(status, 404, response)
                self.assertNotEqual(response, secret.read_bytes())

    def test_glyph_download_does_not_serve_changed_storage_as_the_original(self):
        identity = self.state()["creation"]["id"]
        path = self.base / "state" / "artifacts" / f"{identity}.glf"
        corrupted = bytearray(path.read_bytes())
        corrupted[-1] ^= 1
        path.write_bytes(corrupted)
        status, response = self.request("GET", f"/glyph/{identity}.glf")
        self.assertEqual(status, 409, response)
        self.assertNotEqual(response, bytes(corrupted))

    def test_realization_rejects_a_different_valid_artifact_under_the_original_identity(self):
        self.register("worker", ["image"])
        original = self.state()["creation"]
        replacement = artifact(title="A different valid creation")
        self.assertNotEqual(hashlib.sha256(replacement).hexdigest(), original["id"])
        stored = self.base / "state" / "artifacts" / f"{original['id']}.glf"
        stored.write_bytes(replacement)
        status, response = self.request("POST", "/api/realize", {"agent_id": "worker"})
        self.assertEqual(status, 409, response)
        after = self.state()
        self.assertEqual(after["creation"], {**original, "required_profile": None})
        self.assertFalse(after["agents"][0]["compatible"])
        self.assertEqual(after["agents"][0]["compatibility_reason"], "creation_unavailable")
        self.assertIsNone(after["latest_job"])
        self.assertIsNone(after["result"])
        self.assertEqual(list((self.base / "state" / "jobs").iterdir()), [])

    def test_expired_agent_is_ineligible_until_it_sends_a_heartbeat(self):
        self.register("worker", ["image"])
        with self.server.app.lock:
            self.server.app.data["agents"]["worker"]["last_seen"] = 0
        self.assertFalse(self.state()["agents"][0]["online"])
        status, response = self.request("POST", "/api/realize", {})
        self.assert_rejected(status, response)
        self.assertIsNone(self.claim("worker"))
        self.assertTrue(self.state()["agents"][0]["online"])
        self.assertIsNotNone(self.realize())

    def test_explicit_offline_preserves_claims_but_stops_new_dispatch_until_registration(self):
        self.register("worker", ["image"])
        self.realize()
        claimed = self.claim("worker")
        before = self.state()
        status, response = self.request("POST", "/api/agent/offline", {"id": "worker"})
        self.assertEqual(status, 200, response)
        self.assertEqual(response["offline"], "worker")
        offline = self.state()
        self.assertFalse(offline["agents"][0]["online"])
        self.assertEqual(offline["latest_job"], before["latest_job"])
        self.assertEqual(offline["history"], before["history"])
        self.assertIsNone(offline["result"])
        incoming = artifact(title="A different creation opened while worker is offline")
        status, opened = self.request("POST", "/api/open", raw=incoming,
                                      headers={"X-Filename": "offline.glf"})
        self.assertEqual(status, 200, opened)
        self.assertEqual(opened["open_outcome"]["status"], "no_capable_agent")
        self.assertIsNone(opened["latest_job"])
        self.assertEqual(set(self.server.app.data["jobs"]), {claimed["id"]})
        self.assertEqual(self.server.app.data["jobs"][claimed["id"]]["status"], "claimed")
        self.register("worker", ["image"])
        self.assertTrue(self.state()["agents"][0]["online"])
        status, opened = self.request("POST", "/api/open", raw=incoming,
                                      headers={"X-Filename": "revived.glf"})
        self.assertEqual(status, 200, opened)
        self.assertEqual(opened["open_outcome"]["status"], "requested")
        self.assertNotEqual(opened["latest_job"]["id"], claimed["id"])

    def test_offline_rejects_unknown_agents_and_malformed_bodies_without_changes(self):
        self.register("worker", ["image"])
        before = self.state()
        for body in ({}, {"id": "unknown"}, {"id": []}, {"id": "worker", "extra": True}):
            with self.subTest(body=body):
                status, response = self.request("POST", "/api/agent/offline", body)
                self.assert_rejected(status, response)
                after = self.state()
                self.assertEqual(after["agents"], before["agents"])
                self.assertEqual(after["history"], before["history"])
                self.assertEqual(after["latest_job"], before["latest_job"])

    def test_expired_claim_cannot_complete_or_attach_to_a_later_job(self):
        self.register("worker", ["image"])
        self.realize()
        old_claim = self.claim("worker")
        with patch("reader.server.time.time", return_value=old_claim["lease_until"] + 1):
            status, response = self.complete("worker", old_claim)
        self.assert_rejected(status, response)
        self.assertEqual(self.state()["latest_job"]["status"], "failed")
        self.assertIsNone(self.state()["result"])
        newer = self.realize()
        new_claim = self.claim("worker")
        self.assertEqual(newer["id"], new_claim["id"])
        status, response = self.complete("worker", old_claim)
        self.assert_rejected(status, response)
        self.assertEqual(self.state()["latest_job"]["status"], "claimed")
        self.assertIsNone(self.state()["result"])

    def test_unclaimed_job_expires_and_no_longer_blocks_a_new_request(self):
        self.register("worker", ["image"])
        abandoned = self.realize()
        with self.server.app.lock:
            self.server.app.data["jobs"][abandoned["id"]]["created_at"] = 0
        expired = self.state()
        self.assertEqual(expired["latest_job"]["status"], "failed")
        self.assertIn("claim", expired["latest_job"]["error"].lower())
        self.assertIsNone(self.claim("worker"))
        self.assertIsNone(self.state()["result"])
        replacement = self.realize()
        self.assertNotEqual(replacement["id"], abandoned["id"])
        self.assertEqual(self.claim("worker")["id"], replacement["id"])
        status, response = self.request("POST", "/api/agent/complete", {
            "id": "worker", "job_id": abandoned["id"],
            "result_base64": base64.b64encode(PNG).decode("ascii")})
        self.assert_rejected(status, response)
        self.assertEqual(self.state()["latest_job"]["status"], "claimed")

    def test_existing_preview_and_restarted_results_are_labeled_as_existing(self):
        preview = self.base / "existing.png"
        preview.write_bytes(PNG)
        self.restart(preview=preview)
        initial = self.state()["result"]
        self.assertTrue(initial["existing"])
        self.assertTrue(initial["cached"])
        self.register("worker", ["image"])
        status, response = self.request("POST", "/api/preference", {"agent_id": "worker"})
        self.assertEqual(status, 200, response)
        self.realize()
        job = self.claim("worker")
        status, response = self.complete("worker", job)
        self.assertEqual(status, 200, response)
        self.assertFalse(self.state()["result"]["cached"])
        self.restart()
        restarted = self.state()
        self.assertTrue(restarted["result"]["cached"])
        self.assertFalse(restarted["result"]["existing"])
        self.assertEqual(restarted["result"]["job_id"], job["id"])
        self.assertEqual(restarted["preferred_agent"], "worker")
        self.assertFalse(restarted["agents"][0]["online"])
        status, media = self.request("GET", restarted["result"]["url"])
        self.assertEqual(status, 200)
        self.assertEqual(media, PNG)

    def test_restart_ends_unfinished_claim_instead_of_resuming_it(self):
        self.register("worker", ["image"])
        self.realize()
        job = self.claim("worker")
        self.restart()
        state = self.state()
        self.assertEqual(state["latest_job"]["id"], job["id"])
        self.assertEqual(state["latest_job"]["status"], "failed")
        status, response = self.complete("worker", job)
        self.assert_rejected(status, response)
        self.assertIsNone(self.state()["result"])

    def test_reopening_an_artifact_does_not_present_old_work_as_new(self):
        self.register("worker", ["image"])
        self.realize()
        job = self.claim("worker")
        status, response = self.complete("worker", job)
        self.assertEqual(status, 200, response)
        self.assertFalse(self.state()["result"]["cached"])
        status, response = self.request("POST", "/api/open", raw=self.input.read_bytes(),
                                        headers={"X-Filename": "reopened.glf"})
        self.assertEqual(status, 200, response)
        reopened = self.state()
        self.assertTrue(reopened["result"]["cached"])
        self.assertEqual(reopened["result"]["job_id"], job["id"])
        self.assertEqual(reopened["latest_job"]["status"], "queued")
        self.assertNotEqual(reopened["latest_job"]["id"], job["id"])
        self.assertEqual(reopened["open_outcome"]["status"], "requested")
        self.assertEqual(reopened["open_outcome"]["job_id"], reopened["latest_job"]["id"])
        self.assertEqual(len(reopened["history"]), 2)
        fresh = self.claim("worker")
        self.assertEqual(Path(fresh["request_path"]).read_bytes(),
                         Path(job["request_path"]).read_bytes())
        status, response = self.complete("worker", fresh)
        self.assertEqual(status, 200, response)
        self.assertFalse(self.state()["result"]["cached"])
        self.assertEqual(self.state()["result"]["job_id"], fresh["id"])

    def test_explicit_open_queues_a_fresh_request_from_exact_artifact_bytes(self):
        self.register("first", ["image"])
        self.register("preferred", ["image"])
        status, response = self.request("POST", "/api/preference", {"agent_id": "preferred"})
        self.assertEqual(status, 200, response)
        incoming = artifact(title="Deliberate opening is an action")
        status, response = self.request("POST", "/api/open", raw=incoming,
                                        headers={"X-Filename": "new.glf"})
        self.assertEqual(status, 200, response)
        outcome = response["open_outcome"]
        self.assertEqual(outcome["status"], "requested")
        self.assertEqual(outcome["job_status"], "queued")
        self.assertEqual(outcome["creation_id"], hashlib.sha256(incoming).hexdigest())
        self.assertTrue(outcome["open_id"])
        self.assertIsNone(self.claim("first"))
        job = self.claim("preferred")
        self.assertEqual(job["id"], outcome["job_id"])
        self.assertEqual(Path(job["artifact_path"]).read_bytes(), incoming)
        self.assertEqual(Path(job["request_path"]).read_bytes(),
                         realization_request(decode(incoming)).encode("utf-8"))
        status, downloaded = self.request("GET", f"/glyph/{outcome['creation_id']}.glf")
        self.assertEqual(status, 200)
        self.assertEqual(downloaded, incoming)
        self.assertEqual(len(self.state()["history"]), 1)

    def test_repeated_open_coalesces_queued_and_claimed_requests(self):
        self.register("worker", ["image"])
        raw = self.input.read_bytes()

        def open_file():
            status, state = self.request("POST", "/api/open", raw=raw,
                                         headers={"X-Filename": "same.glf"})
            self.assertEqual(status, 200, state)
            return state["open_outcome"]

        first = open_file()
        queued = open_file()
        self.assertEqual(queued["status"], "coalesced")
        self.assertEqual(queued["job_status"], "queued")
        self.assertEqual(first["job_id"], queued["job_id"])
        self.assertNotEqual(first["open_id"], queued["open_id"])
        job = self.claim("worker")
        claimed = open_file()
        self.assertEqual(claimed["status"], "coalesced")
        self.assertEqual(claimed["job_status"], "claimed")
        self.assertEqual(claimed["job_id"], job["id"])
        self.assertNotEqual(claimed["open_id"], queued["open_id"])
        self.assertEqual(len(self.state()["history"]), 1)
        status, response = self.complete("worker", job)
        self.assertEqual(status, 200, response)
        self.assertEqual(self.state()["open_outcome"]["job_status"], "completed")
        self.assertFalse(self.state()["result"]["cached"])

    def test_open_without_a_capable_agent_reports_no_fresh_result_until_manual_request(self):
        self.register("text-only", ["text"])
        status, opened = self.request("POST", "/api/open", raw=self.input.read_bytes(),
                                      headers={"X-Filename": "needs-image.glf"})
        self.assertEqual(status, 200, opened)
        self.assertEqual(opened["open_outcome"]["status"], "no_capable_agent")
        self.assertIn("No fresh realization", opened["open_outcome"]["message"])
        self.assertIsNone(opened["open_outcome"]["job_id"])
        self.assertIsNone(opened["latest_job"])
        self.assertEqual(self.state()["open_outcome"], opened["open_outcome"])
        self.register("image-worker", ["image"])
        self.assertIsNone(self.state()["latest_job"])
        self.realize("image-worker")
        self.assertIsNone(self.state()["open_outcome"])

    def test_open_without_an_online_agent_distinguishes_the_old_completed_result(self):
        self.register("worker", ["image"])
        self.realize()
        job = self.claim("worker")
        status, response = self.complete("worker", job)
        self.assertEqual(status, 200, response)
        with self.server.app.lock:
            self.server.app.data["agents"]["worker"]["last_seen"] = 0
        status, opened = self.request("POST", "/api/open", raw=self.input.read_bytes(),
                                      headers={"X-Filename": "same-without-agent.glf"})
        self.assertEqual(status, 200, opened)
        self.assertEqual(opened["open_outcome"]["status"], "no_capable_agent")
        self.assertIsNone(opened["open_outcome"]["job_id"])
        self.assertEqual(opened["latest_job"]["id"], job["id"])
        self.assertTrue(opened["result"]["cached"])
        self.assertEqual(len(opened["history"]), 1)

    def test_passive_startup_polling_and_saving_do_not_dispatch_jobs(self):
        self.register("worker", ["image"])
        current = self.state()["creation"]
        for path in ("/", "/api/state", "/api/state", f"/glyph/{current['id']}.glf"):
            status, response = self.request("GET", path)
            self.assertEqual(status, 200, response)
        state = self.state()
        self.assertIsNone(state["latest_job"])
        self.assertIsNone(state["open_outcome"])
        self.assertEqual(state["history"], [])

    def test_one_artifact_realizes_multiple_forms_with_separate_jobs_and_history(self):
        incoming = multi_form_artifact()
        self.assertEqual(incoming[4], 2)
        identity = hashlib.sha256(incoming).hexdigest()
        self.register("multi-worker", ["image", "text", "video"])
        status, image_open = self.request("POST", "/api/open", raw=incoming,
                                          headers={"X-Filename": "one-state.glf"})
        self.assertEqual(status, 200, image_open)
        self.assertEqual(image_open["creation"]["forms"], ["image", "text", "video"])
        self.assertEqual(image_open["creation"]["kind"], "image")
        self.assertEqual(image_open["creation"]["default_kind"], "image")
        image_id = image_open["latest_job"]["id"]
        status, text_open = self.request("POST", "/api/form", {"kind": "text"})
        self.assertEqual(status, 200, text_open)
        self.assertEqual(text_open["creation"]["id"], identity)
        self.assertEqual(text_open["creation"]["kind"], "text")
        self.assertEqual(text_open["creation"]["default_kind"], "image")
        self.assertEqual(text_open["open_outcome"]["kind"], "text")
        self.assertEqual(self.server.app.data["creations"][identity]["kind"], "image")
        self.assertNotEqual(text_open["latest_job"]["id"], image_id)
        self.assertEqual([job["kind"] for job in text_open["history"]], ["text"])
        image_job = self.claim("multi-worker")
        text_job = self.claim("multi-worker")
        for kind, job in (("image", image_job), ("text", text_job)):
            self.assertEqual(job["kind"], kind)
            self.assertEqual(job["creation_id"], identity)
            self.assertEqual(Path(job["artifact_path"]).read_bytes(), incoming)
            self.assertEqual(Path(job["request_path"]).read_text(encoding="utf-8"),
                             realization_request(decode(incoming), kind=kind))
        status, response = self.complete("multi-worker", image_job, result=PNG)
        self.assertEqual(status, 200, response)
        self.assertIsNone(self.state()["result"])
        status, response = self.complete("multi-worker", text_job, result=b"One shared idea, realized as text.")
        self.assertEqual(status, 200, response)
        self.assertEqual(self.state()["result"]["kind"], "text")
        status, video_open = self.request("POST", "/api/form", {"kind": "video"})
        self.assertEqual(status, 200, video_open)
        self.assertIsNone(video_open["result"])
        video_job = self.claim("multi-worker")
        self.assertEqual(video_job["creation_id"], identity)
        self.assertEqual(Path(video_job["request_path"]).read_text(encoding="utf-8"),
                         realization_request(decode(incoming), kind="video"))
        status, response = self.complete("multi-worker", video_job, result=mp4_fixture())
        self.assertEqual(status, 200, response)
        self.assertEqual(self.state()["result"]["kind"], "video")
        status, reopened = self.request("POST", "/api/form", {"kind": "image"})
        self.assertEqual(status, 200, reopened)
        self.assertEqual(reopened["latest_job"]["status"], "queued")
        self.assertEqual(reopened["result"]["job_id"], image_job["id"])
        self.assertTrue(reopened["result"]["cached"])
        self.assertEqual({job["kind"] for job in reopened["history"]}, {"image"})
        status, saved = self.request("GET", f"/glyph/{identity}.glf")
        self.assertEqual((status, saved), (200, incoming))

    def test_pending_opens_coalesce_only_within_the_selected_form(self):
        incoming = multi_form_artifact()
        self.register("multi-worker", ["image", "text"])
        status, image_open = self.request("POST", "/api/open", raw=incoming,
                                          headers={"X-Filename": "forms.glf"})
        self.assertEqual(status, 200, image_open)
        status, text_open = self.request("POST", "/api/form", {"kind": "text"})
        self.assertEqual(status, 200, text_open)
        image_id, text_id = image_open["latest_job"]["id"], text_open["latest_job"]["id"]
        self.assertNotEqual(image_id, text_id)
        for kind, expected_id in (("image", image_id), ("text", text_id)):
            status, reopened = self.request("POST", "/api/form", {"kind": kind})
            self.assertEqual(status, 200, reopened)
            self.assertEqual(reopened["open_outcome"]["status"], "coalesced")
            self.assertEqual(reopened["latest_job"]["id"], expected_id)
            self.assertEqual([job["id"] for job in reopened["history"]], [expected_id])
        self.assertEqual(len(self.server.app.data["jobs"]), 2)

    def test_open_header_selects_a_declared_form_and_missing_header_restores_default(self):
        incoming = multi_form_artifact()
        status, selected = self.request("POST", "/api/open", raw=incoming,
                                        headers={"X-Filename": "forms.glf", "X-Glyph-Form": "video"})
        self.assertEqual(status, 200, selected)
        self.assertEqual(selected["creation"]["kind"], "video")
        self.assertEqual(selected["creation"]["default_kind"], "image")
        self.assertEqual(selected["open_outcome"]["status"], "no_capable_agent")
        status, default = self.request("POST", "/api/open", raw=incoming,
                                       headers={"X-Filename": "forms.glf"})
        self.assertEqual(status, 200, default)
        self.assertEqual(default["creation"]["kind"], "image")
        self.assertEqual(default["creation"]["id"], selected["creation"]["id"])

    def test_invalid_form_leaves_current_selection_and_open_outcome_unchanged(self):
        incoming = multi_form_artifact()
        status, response = self.request("POST", "/api/open", raw=incoming,
                                        headers={"X-Filename": "forms.glf", "X-Glyph-Form": "text"})
        self.assertEqual(status, 200, response)
        before = self.state()
        for body in ({"kind": "audio"}, {"kind": None}, {"kind": []}, {},
                     {"kind": "image", "unexpected": True}):
            with self.subTest(body=body):
                status, response = self.request("POST", "/api/form", body)
                self.assert_rejected(status, response)
                self.assertEqual(self.state(), before)
        status, response = self.request("POST", "/api/open", raw=incoming,
                                        headers={"X-Filename": "must-not-change.glf", "X-Glyph-Form": "audio"})
        self.assert_rejected(status, response)
        self.assertIn("not declared", response["error"])
        self.assertEqual(self.state(), before)

    def test_other_forms_do_not_reuse_image_previews_and_restart_is_passive_default(self):
        incoming = multi_form_artifact()
        status, opened = self.request("POST", "/api/open", raw=incoming,
                                      headers={"X-Filename": "forms.glf"})
        self.assertEqual(status, 200, opened)
        preview = self.base / "preview.png"
        preview.write_bytes(PNG)
        self.server.app.set_preview(preview)
        self.assertEqual(self.state()["result"]["kind"], "image")
        status, selected = self.request("POST", "/api/form", {"kind": "text"})
        self.assertEqual(status, 200, selected)
        self.assertIsNone(selected["result"])
        self.restart()
        restarted = self.state()
        self.assertEqual(restarted["creation"]["id"], hashlib.sha256(incoming).hexdigest())
        self.assertEqual(restarted["creation"]["kind"], "image")
        self.assertEqual(restarted["creation"]["forms"], ["image", "text", "video"])
        self.assertIsNone(restarted["open_outcome"])
        self.assertEqual(restarted["history"], [])

    def test_two_servers_cannot_own_one_persisted_store(self):
        with self.assertRaises(ReaderError):
            create_server(None, self.base / "state", port=0)
        self.assertEqual(self.state()["creation"]["title"],
                         "Lantern suspended above a paper boat")

    def test_failed_bind_preserves_persisted_state_and_releases_its_store(self):
        store = self.base / "other-state"
        seed = create_server(self.input, store, port=0)
        try:
            seed.app.register({"id": "saved-worker", "name": "Saved worker",
                               "capabilities": ["image"]})
            seed.app.preference({"agent_id": "saved-worker"})
            seed.app.realize(seed.app.view_context())
            claimed = seed.app.agent_next({"id": "saved-worker"})["job"]
            self.assertIsNotNone(claimed)
        finally:
            seed.server_close()
        original = (store / "state.json").read_bytes()
        connection = (store / "connection.json").read_bytes()
        saved = json.loads(original)
        self.assertEqual(saved["jobs"][claimed["id"]]["status"], "claimed")
        self.assertGreater(saved["agents"]["saved-worker"]["last_seen"], 0)
        other_input = self.base / "new-creation.glf"
        other_input.write_bytes(artifact(title="A failed start must not select this creation"))
        unexpected_server = None
        try:
            with self.assertRaises(OSError):
                unexpected_server = create_server(other_input, store, port=self.port)
        finally:
            if unexpected_server is not None:
                unexpected_server.server_close()
        self.assertEqual((store / "state.json").read_bytes(), original)
        self.assertEqual((store / "connection.json").read_bytes(), connection)
        self.assertEqual(self.state()["creation"]["title"],
                         "Lantern suspended above a paper boat")
        reopened = create_server(None, store, port=0)
        reopened.server_close()

    def test_agent_cli_registers_claims_and_uploads_a_result_to_the_running_reader(self):
        def invoke(*arguments):
            result = subprocess.run([
                sys.executable, "-m", "reader.agent", "--state-dir", str(self.base / "state"),
                *map(str, arguments)], cwd=Path(__file__).resolve().parents[1],
                capture_output=True, text=True, encoding="utf-8", timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

        registered = invoke("register", "--id", "cli-worker", "--name", "CLI worker",
                            "--capabilities", "image")
        self.assertEqual(registered["registered"], "cli-worker")
        queued = self.realize("cli-worker")
        claimed = invoke("next", "--id", "cli-worker")["job"]
        self.assertEqual(claimed["id"], queued["id"])
        self.assertEqual(claimed["creation_id"], queued["creation_id"])
        self.assertRegex(claimed["lease_token"], r"\A[0-9a-f]{48}\Z")
        result_file = self.base / "agent-result.png"
        result_file.write_bytes(PNG)
        completed = invoke("complete", "--id", "cli-worker", "--job", claimed["id"],
                           "--lease-token", claimed["lease_token"], "--result", result_file)
        self.assertEqual(completed["receipt"]["job_id"], queued["id"])
        self.assertEqual(completed["receipt"]["sha256"], hashlib.sha256(PNG).hexdigest())
        self.assertEqual(self.state()["result"]["job_id"], queued["id"])

    def test_agent_cli_requires_claim_token_before_contacting_reader(self):
        for action, fields in (("complete", ["--result", str(self.base / "missing.png")]),
                               ("fail", ["--error", "test failure"])):
            result = subprocess.run([sys.executable, "-m", "reader.agent", "--state-dir", str(self.base / "absent"),
                action, "--id", "owner", "--job", "0" * 32, *fields],
                cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True,
                encoding="utf-8", timeout=10)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("--lease-token", result.stderr)
            self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()

"""Exercise the desktop reader through actual loopback HTTP, without a provider."""

import base64
import hashlib
import http.client
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

from glyph import Record, decode, encode, realization_request
from reader.server import ReaderError, create_server


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
)


def artifact(kind="image", title="Lantern suspended above a paper boat"):
    return encode((
        Record("TITLE", (title,)),
        Record("ENTITY", ("lantern", "object", "An amber-glass lantern")),
        Record("ENTITY", ("boat", "object", "A folded paper boat")),
        Record("RELATION", ("lantern", "hangs above", "boat")),
        Record("REQUIRE", ("scene", "Retain the relationship unless explicitly revising it")),
        Record("REALIZE", (kind, "Preserve the stated relationships and qualifications")),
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
                authenticated=True):
        request_headers = dict(headers or {})
        if authenticated:
            request_headers.setdefault("X-Glyph-Token", self.token)
        body = raw
        if data is not None:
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
        status, response = self.request("POST", "/api/agent/register", {
            "id": identity, "name": identity, "capabilities": capabilities})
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
        self.assert_rejected(status, response)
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

    def test_video_state_is_readable_but_missing_delivery_is_explicit(self):
        incoming = artifact("video", "An event sequence")
        status, response = self.request("POST", "/api/open", raw=incoming,
                                        headers={"X-Filename": "video.glf"})
        self.assertEqual(status, 200, response)
        self.assertEqual(self.state()["creation"]["kind"], "video")
        self.assertEqual(self.state()["open_outcome"]["status"], "unsupported")
        self.assertIsNone(self.state()["open_outcome"]["job_id"])
        self.register("declared-video", ["video"])
        status, response = self.request("POST", "/api/realize", {"agent_id": "declared-video"})
        self.assert_rejected(status, response)
        self.assertIn("video", json.dumps(response).lower())
        self.assertIsNone(self.state()["latest_job"])
        self.assertIsNone(self.state()["result"])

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
        self.assertEqual(after["creation"], original)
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
        with self.server.app.lock:
            self.server.app.data["jobs"][old_claim["id"]]["lease_until"] = 0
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
            seed.app.realize({})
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


if __name__ == "__main__":
    unittest.main()

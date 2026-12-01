"""A saved continuation must bind verified parent/result bytes without new work."""

import base64
from copy import deepcopy
import hashlib
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest

from glyph import Record, encode, realization_request, decode
from glyph.work_state import decode_state, encode_state, verify_parent
from reader.server import create_server


def work_state(kind="writing"):
    return {"profile": "glyph.work-state/1", "title": "The unfinished crossing", "work_kind": kind,
            "artifact": {"media_type": "text/markdown", "text": "# Source\r\n\r\nMara waited. 雪\t  "},
            "decisions": [{"id": "voice", "status": "accepted", "decision": "Keep Mara's close viewpoint.",
                           "reason": "The pilot's knowledge remains unavailable."},
                          {"id": "rescue", "status": "rejected", "decision": "Introduce a hidden rescue boat.",
                           "reason": "That would remove the established cost."}],
            "relationships": [{"subject": "voice", "predicate": "constrains", "object": "artifact"}],
            "open_issues": [{"id": "route", "question": "Is the crossing safe?", "context": "No sounding has occurred."}],
            "next_operation": "Continue the scene while leaving the route uncertain.",
            "provenance": {"origin": "authored", "source": "A test-only draft and decisions.",
                           "boundary": "Before continuation; no actual journey asserted."}}


class ReaderBranchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="glyph-reader-branch-")
        self.base = Path(self.temp.name)
        self.server = create_server(None, self.base / "state", port=0)
        self.app = self.server.app
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        self.thread.start()
        self.app.register({"id": "fixture", "name": "No-model fixture receiver", "capabilities": ["conversation", "text"],
                           "profiles": {"conversation": ["description", "glyph.work-state/1", "glyph.work-state/2"],
                                        "text": ["description"]}})
        self.parent = encode_state(work_state())
        self.app.open_artifact(self.parent, "source.glf")

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temp.cleanup()

    def post(self, path, body, *, authenticate=True, headers=None):
        request_headers = {"Content-Type": "application/json", **(headers or {})}
        if authenticate:
            request_headers["X-Glyph-Token"] = self.app.token
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=5)
        try:
            connection.request("POST", path, json.dumps(body).encode("utf-8"), request_headers)
            response = connection.getresponse()
            raw = response.read()
            payload = json.loads(raw) if response.getheader("Content-Type", "").startswith("application/json") else raw
            return response.status, dict(response.getheaders()), payload
        finally:
            connection.close()

    def completed(self, text="Mara waited by the rail.\r\nThe water gave no answer. 雪  "):
        with self.app.lock:
            job = self.app.realize(self.app.view_context())
            claim = self.app.agent_next({"id": "fixture"})["job"]
            self.assertEqual(claim["id"], job["id"])
            self.app.complete({"id": "fixture", "job_id": job["id"], "lease_token": claim["lease_token"],
                               "result_base64": base64.b64encode(text.encode("utf-8")).decode()})
            job = self.app.data["jobs"][job["id"]]
        return job, text

    def body(self, job, **changes):
        return {**self.app.view_context(), "job_id": job["id"],
                "expected_receipt_sha256": job["receipt_sha256"], "artifact_mode": "replace",
                "next_operation": "Revise the last sentence; preserve the unanswered crossing question.", **changes}

    def snapshot(self):
        return (deepcopy(self.app.data), self.app.current_kind, self.app.view, deepcopy(self.app.open_outcome),
                {p.relative_to(self.app.state_dir).as_posix(): p.read_bytes()
                 for p in self.app.state_dir.rglob("*") if p.is_file() and p.name != "reader.lock"})

    def test_replace_exports_exact_completion_with_parent_and_receipt_without_side_effects(self):
        job, text = self.completed()
        body = self.body(job)
        before = self.snapshot()
        status, headers, raw = self.post("/api/branch", body)
        self.assertEqual(status, 200, raw)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(headers["Content-Type"], "application/octet-stream")
        self.assertIn('filename="continued.glf"', headers["Content-Disposition"])
        self.assertEqual(headers["X-Glyph-Parent"], hashlib.sha256(self.parent).hexdigest())
        self.assertEqual(headers["X-Glyph-Result"], hashlib.sha256(text.encode("utf-8")).hexdigest())
        self.assertEqual(headers["X-Glyph-Receipt"], job["receipt_sha256"])
        self.assertEqual(headers["X-Glyph-Creation"], hashlib.sha256(raw).hexdigest())
        child = decode_state(raw)
        self.assertEqual(child["profile"], "glyph.work-state/2")
        self.assertEqual(child["artifact"]["text"], text)
        self.assertEqual(child["next_operation"], body["next_operation"])
        for field in ("decisions", "relationships", "open_issues"):
            self.assertEqual(child[field], work_state()[field])
        self.assertIn(job["id"], child["provenance"]["source"])
        self.assertIn(job["receipt_sha256"], child["provenance"]["source"])
        self.assertIn("remain unchanged", child["provenance"]["boundary"])
        verify_parent(raw, self.parent)
        repeated, _, again = self.post("/api/branch", body)
        self.assertEqual((repeated, again), (200, raw))
        self.assertEqual(self.snapshot(), before)

    def test_append_preserves_prior_context_and_child_opens_without_parent_store(self):
        original = work_state("agent-work")
        self.parent = encode_state(original)
        self.app.open_artifact(self.parent, "task.glf")
        job, text = self.completed("A new patch proposal. No inspection or acceptance is claimed.")
        before = self.snapshot()
        status, _, raw = self.post("/api/branch", self.body(job, artifact_mode="append"))
        self.assertEqual(status, 200, raw)
        self.assertEqual(self.snapshot(), before)
        child = decode_state(raw)
        self.assertTrue(child["artifact"]["text"].startswith(original["artifact"]["text"] + "\n\n"))
        self.assertTrue(child["artifact"]["text"].endswith(text))
        self.assertIn("not automatically accepted as decisions", child["artifact"]["text"])
        self.assertEqual(child["decisions"], original["decisions"])
        path = self.base / "shared-child.glf"
        path.write_bytes(raw)
        receiver = create_server(path, self.base / "fresh-receiver", port=0)
        try:
            state = receiver.app.state()
            self.assertEqual(state["branch_context"]["work_kind"], "agent-work")
            self.assertEqual(state["branch_context"]["next_operation"], child["next_operation"])
            request = realization_request(decode(receiver.app.artifact(state["creation"]["id"])))
            self.assertIn("REJECTED", request)
            self.assertIn("No inspection or acceptance is claimed", request)
            self.assertEqual(receiver.app.data["jobs"], {})
        finally:
            receiver.server_close()

    def test_history_selection_exports_that_job_and_rejects_mismatched_receipt(self):
        old, first = self.completed("First completed contribution.")
        self.app.open_artifact(self.parent, "source.glf")
        new, second = self.completed("Later completed contribution.")
        self.assertNotEqual(old["view"], self.app.view)
        status, _, raw = self.post("/api/branch", self.body(old))
        self.assertEqual(status, 200, raw)
        self.assertEqual(decode_state(raw)["artifact"]["text"], first)
        before = self.snapshot()
        status, _, error = self.post("/api/branch", self.body(old, expected_receipt_sha256=new["receipt_sha256"]))
        self.assertEqual(status, 409, error)
        self.assertEqual(self.snapshot(), before)
        self.assertNotEqual(first, second)

    def test_stale_view_or_other_creation_job_never_exports_wrong_state(self):
        old, _ = self.completed()
        stale = self.body(old)
        self.app.open_artifact(self.parent, "source.glf")
        status, _, error = self.post("/api/branch", stale)
        self.assertEqual(status, 409, error)
        another = work_state(); another["title"] = "Another creation"
        self.app.open_artifact(encode_state(another), "another.glf")
        before = self.snapshot()
        status, _, error = self.post("/api/branch", self.body(old))
        self.assertEqual(status, 409, error)
        self.assertEqual(self.snapshot(), before)

    def test_changed_parent_result_or_receipt_is_rejected_and_evidence_left_intact(self):
        job, _ = self.completed()
        body = self.body(job)
        directory = self.app.state_dir / "jobs" / job["id"]
        paths = [self.app.state_dir / "artifacts" / (job["creation_id"] + ".glf"),
                 directory / "result.txt", directory / "receipt.json"]
        for path in paths:
            original = path.read_bytes()
            path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
            before = self.snapshot()
            with self.subTest(path=path.name):
                status, _, error = self.post("/api/branch", body)
                self.assertEqual(status, 409, error)
                self.assertEqual(self.snapshot(), before)
            path.write_bytes(original)

    def test_missing_unpinned_and_unfinished_results_cannot_be_saved(self):
        job, _ = self.completed()
        body = self.body(job)
        del self.app.data["jobs"][job["id"]]["receipt_sha256"]
        status, _, error = self.post("/api/branch", body)
        self.assertEqual(status, 409, error)
        self.assertIn("no pinned receipt", error["error"])
        self.app.data["jobs"][job["id"]]["receipt_sha256"] = body["expected_receipt_sha256"]
        pending = self.app.realize(self.app.view_context())
        before = self.snapshot()
        for identifier in (pending["id"], "0" * 32):
            status, _, error = self.post("/api/branch", {**body, "job_id": identifier})
            self.assertEqual(status, 409, error)
            self.assertEqual(self.snapshot(), before)

    def test_generic_conversation_is_not_mislabeled_as_captured_work_state(self):
        generic = encode((Record("TITLE", ("A generic concept",)),
                          Record("ENTITY", ("idea", "concept", "A retained idea")),
                          Record("REALIZE", ("conversation", "Continue this idea."))))
        self.app.open_artifact(generic, "generic.glf")
        self.assertIsNone(self.app.state()["branch_context"])
        job, _ = self.completed()
        before = self.snapshot()
        status, _, error = self.post("/api/branch", self.body(job))
        self.assertEqual(status, 400, error)
        self.assertEqual(self.snapshot(), before)

    def test_export_requires_session_authority_and_rejects_client_artifact_text(self):
        job, _ = self.completed()
        body = self.body(job)
        before = self.snapshot()
        for authenticate, headers, proposed, expected in (
                (False, {}, body, 403),
                (True, {"Origin": "https://example.invalid"}, body, 403),
                (True, {}, {**body, "artifact_text": "forged result"}, 400)):
            status, _, error = self.post("/api/branch", proposed, authenticate=authenticate, headers=headers)
            self.assertEqual(status, expected, error)
            self.assertEqual(self.snapshot(), before)

    def test_operation_mode_and_combined_artifact_bounds_fail_without_truncation(self):
        job, _ = self.completed()
        before = self.snapshot()
        for changes in ({"next_operation": " "}, {"next_operation": "é" * 2049},
                        {"artifact_mode": "guess"}, {"expected_receipt_sha256": "bad"}):
            status, _, error = self.post("/api/branch", self.body(job, **changes))
            self.assertEqual(status, 400, error)
            self.assertEqual(self.snapshot(), before)
        big, _ = self.completed("x" * 65536)
        before = self.snapshot()
        status, _, error = self.post("/api/branch", self.body(big, artifact_mode="append"))
        self.assertEqual(status, 413, error)
        self.assertIn("not truncated", error["error"])
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()

"""A failed queue write must not dispatch work after an HTTP opening error."""

import base64
from copy import deepcopy
import http.client
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from glyph import Record, encode
from reader.server import create_server


def artifact(title="A retained decision"):
    return encode((Record("TITLE", (title,)),
                   Record("ENTITY", ("decision", "commitment", "Keep the existing ending.")),
                   Record("REALIZE", ("conversation", "Continue with the retained decision."))))


class DispatchPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-dispatch-save-")
        self.server = create_server(None, Path(self.temporary.name) / "state", port=0)
        self.app = self.server.app
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": .01}, daemon=True)
        self.thread.start()
        self.app.register({"id": "fixture", "name": "Test-only receiver", "capabilities": ["conversation"],
                           "profiles": {"conversation": ["description"]}})

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temporary.cleanup()

    def post(self, route, body):
        binary = isinstance(body, bytes)
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=5)
        try:
            connection.request("POST", route, body=body if binary else json.dumps(body).encode(), headers={
                "Content-Type": "application/octet-stream" if binary else "application/json",
                "X-Glyph-Token": self.app.token, "X-Filename": "fixture.glf"})
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def fail_queued_save(self, *, real_windows_conflict=False):
        previous_jobs = deepcopy(self.app.data["jobs"])
        original_save = self.app.save
        attempts = []

        def save(candidate=None):
            proposed = self.app.data if candidate is None else candidate
            if not attempts and set(proposed["jobs"]) - set(previous_jobs):
                attempts.append(True)
                if real_windows_conflict:
                    # Windows denies replacing state.json while this read
                    # handle exists. No fabricated filesystem error is needed.
                    with self.app.state_path.open("rb"):
                        return original_save(candidate)
                raise PermissionError("Simulated queued-state persistence failure")
            return original_save(candidate)

        raw = artifact("Opening whose queue persistence fails")
        with patch.object(self.app, "save", side_effect=save):
            status, response = self.post("/api/open", raw)
        self.assertEqual(status, 400, response)
        self.assertIn("error", response)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(self.app.data["jobs"], previous_jobs)
        self.assertEqual(json.loads(self.app.state_path.read_text(encoding="utf-8"))["jobs"], previous_jobs)
        self.assertIsNone(self.app.open_outcome)
        status, response = self.post("/api/agent/next", {"id": "fixture"})
        self.assertEqual(status, 200, response)
        self.assertIsNone(response["job"], "A failed opening must not become worker activity")
        self.assertEqual(self.app.data["jobs"], previous_jobs)
        orphaned = [directory for directory in (self.app.state_dir / "jobs").iterdir()
                    if directory.name not in previous_jobs]
        self.assertEqual(len(orphaned), 1)
        self.assertEqual((orphaned[0] / "artifact.glf").read_bytes(), raw)
        self.assertTrue((orphaned[0] / "request.txt").is_file())
        return previous_jobs

    def test_http_error_leaves_no_claimable_job_and_preserves_request_evidence(self):
        self.fail_queued_save()

    @unittest.skipUnless(os.name == "nt", "Windows sharing semantics are required")
    def test_actual_windows_read_conflict_cannot_dispatch_failed_opening(self):
        self.fail_queued_save(real_windows_conflict=True)

    def test_failure_preserves_existing_completed_job(self):
        status, opened = self.post("/api/open", artifact("Previously completed creation"))
        self.assertEqual(status, 200, opened)
        status, claimed = self.post("/api/agent/next", {"id": "fixture"})
        self.assertEqual(status, 200, claimed)
        job = claimed["job"]
        status, completed = self.post("/api/agent/complete", {"id": "fixture", "job_id": job["id"],
            "lease_token": job["lease_token"], "result_base64": base64.b64encode(b"Test-only completion.").decode()})
        self.assertEqual(status, 200, completed)
        prior = self.fail_queued_save()
        self.assertEqual(prior[job["id"]]["status"], "completed")

    def test_deliberate_open_after_failure_queues_once_and_pending_open_coalesces(self):
        self.fail_queued_save()
        raw = artifact("Opening whose queue persistence fails")
        status, first = self.post("/api/open", raw)
        self.assertEqual(status, 200, first)
        self.assertEqual(first["open_outcome"]["status"], "requested")
        job_id = first["open_outcome"]["job_id"]
        self.assertEqual(set(self.app.data["jobs"]), {job_id})
        self.assertEqual(set(json.loads(self.app.state_path.read_text(encoding="utf-8"))["jobs"]), {job_id})
        status, second = self.post("/api/open", raw)
        self.assertEqual(status, 200, second)
        self.assertEqual(second["open_outcome"]["status"], "coalesced")
        self.assertEqual(second["open_outcome"]["job_id"], job_id)
        self.assertEqual(set(self.app.data["jobs"]), {job_id})
        status, claimed = self.post("/api/agent/next", {"id": "fixture"})
        self.assertEqual(status, 200, claimed)
        self.assertEqual(claimed["job"]["id"], job_id)


if __name__ == "__main__":
    unittest.main()

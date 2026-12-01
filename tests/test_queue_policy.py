"""Queue inactivity, accepted worker progress and failure-safe publication."""

import base64
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from glyph import Record, encode
from reader.server import (ReaderApp, ReaderError, QUEUE_IDLE_SECONDS,
                           MAX_QUEUE_WAIT_SECONDS, LEASE_SECONDS, VIDEO_JOB_SECONDS)
from reader.state import StateValidationError, validate_state
from test_desktop_reader import mp4_fixture


class QueuePolicyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        clock = patch("reader.server.time.time", return_value=1000000)
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        self.started = self.clock.return_value
        self.app = ReaderApp(self.folder)
        self.addCleanup(lambda: self.app.close())
        self.serial = 0
        self.register()

    def at(self, elapsed):
        self.clock.return_value = self.started + elapsed

    def register(self, agent="worker", capabilities=None):
        capabilities = capabilities or ["video", "text", "conversation"]
        self.app.register({"id": agent, "name": agent,
                           "capabilities": capabilities,
                           "profiles": {kind: ["description"] for kind in capabilities}})

    def queue(self, kind="text", agent="worker"):
        self.serial += 1
        raw = encode((Record("TITLE", (f"Queue fixture {self.serial}",)),
                      Record("ENTITY", ("idea", "concept", "Keep the retained decision.")),
                      Record("REALIZE", (kind, "Continue the retained idea."))))
        self.app.open_artifact(raw, "fixture.glf")
        job = self.app.realize({"expected_creation_id": self.app.data["current"],
                               "expected_kind": kind, "expected_view": self.app.view,
                               "agent_id": agent})
        return job["id"]

    def claim(self, agent="worker"):
        return self.app.agent_next({"id": agent})["job"]

    def body(self, claim):
        return {"id": self.job(claim["id"])["agent_id"], "job_id": claim["id"],
                "lease_token": claim["lease_token"]}

    def job(self, identifier):
        return self.app.data["jobs"][identifier]

    def complete(self, claim):
        raw = mp4_fixture() if claim["kind"] == "video" else b"Fixture completion."
        return self.app.complete({**self.body(claim), "result_base64": base64.b64encode(raw).decode()})

    def assert_persisted(self):
        stored = json.loads(self.app.state_path.read_text(encoding="utf-8"))
        self.assertEqual(stored, self.app.data)
        validate_state(stored)

    def assert_failed_save_preserves(self, operation):
        before, raw = deepcopy(self.app.data), self.app.state_path.read_bytes()

        def reject(candidate=None):
            self.assertEqual(self.app.data, before, "candidate mutated published state before persistence")
            raise PermissionError("injected state replacement failure")

        with patch.object(self.app, "save", side_effect=reject):
            with self.assertRaises(PermissionError):
                operation()
        self.assertEqual(self.app.data, before)
        self.assertEqual(self.app.state_path.read_bytes(), raw)

    def test_renewed_video_preserves_text_and_video_then_claims_each_once(self):
        first = self.queue("video")
        active = self.claim()
        text, video = self.queue(), self.queue("video")
        originals = {key: (self.job(key)["creation_id"],
                          (self.folder / "jobs" / key / "request.txt").read_bytes())
                     for key in (text, video)}
        for elapsed in (100, 200, 300, 400, 500, 600):
            self.at(elapsed)
            self.register()
            self.app.renew(self.body(active))
        for key in (text, video):
            self.assertEqual(self.job(key)["status"], "queued")
            self.assertEqual(self.job(key)["queue_deadline"], self.started + 900)
        self.assertEqual(self.job(first)["hard_deadline"], self.started + VIDEO_JOB_SECONDS)
        self.complete(active)
        text_claim = self.claim()
        self.assertEqual(text_claim["id"], text)
        self.assertEqual(text_claim["hard_deadline"], self.started + 600 + LEASE_SECONDS)
        self.complete(text_claim)
        video_claim = self.claim()
        self.assertEqual(video_claim["id"], video)
        self.assertEqual(video_claim["hard_deadline"], self.started + 600 + VIDEO_JOB_SECONDS)
        self.assertIsNone(self.claim())
        for key, (identity, request) in originals.items():
            self.assertEqual(self.job(key)["creation_id"], identity)
            self.assertEqual((self.folder / "jobs" / key / "request.txt").read_bytes(), request)
        self.assert_persisted()

    def test_claim_progress_extends_waiters_without_changing_claim_contract(self):
        first, waiting = self.queue(), self.queue()
        self.assertEqual(self.job(waiting)["queue_deadline"], self.started + QUEUE_IDLE_SECONDS)
        self.at(100)
        claim = self.claim()
        self.assertEqual(claim["id"], first)
        self.assertEqual(claim["lease_until"], self.started + 100 + LEASE_SECONDS)
        self.assertEqual(self.job(waiting)["queue_deadline"], self.started + 100 + QUEUE_IDLE_SECONDS)
        self.assert_persisted()

    def test_heartbeat_alone_cannot_preserve_abandoned_queue(self):
        waiting = self.queue()
        for elapsed in (100, 200, 300):
            self.at(elapsed)
            self.register()
            self.app.state()
        self.assertEqual(self.job(waiting)["status"], "failed")
        self.assertIsNone(self.claim())

    def test_other_agent_and_incompatible_kind_are_not_extended(self):
        self.register("other")
        self.queue("video")
        active = self.claim()
        unsupported = self.queue("conversation")
        other = self.queue(agent="other")
        supported = self.queue()
        self.at(100)
        self.register(capabilities=["video", "text"])
        self.app.renew(self.body(active))
        self.assertEqual(self.job(unsupported)["queue_deadline"], self.started + QUEUE_IDLE_SECONDS)
        self.assertEqual(self.job(other)["queue_deadline"], self.started + QUEUE_IDLE_SECONDS)
        self.assertEqual(self.job(supported)["queue_deadline"], self.started + 100 + QUEUE_IDLE_SECONDS)

    def test_rejected_renewals_do_not_extend_waiting_jobs(self):
        self.register("other")
        self.queue("video")
        active = self.claim()
        waiting = self.queue()
        self.at(100)
        valid = self.body(active)
        for bad in ({**valid, "id": "other"}, {**valid, "lease_token": "wrong"},
                    {**valid, "job_id": waiting}, {**valid, "extra": True}):
            with self.subTest(body=bad):
                before = deepcopy(self.app.data["jobs"])
                with self.assertRaises(ReaderError):
                    self.app.renew(bad)
                self.assertEqual(self.app.data["jobs"], before)

    def test_expired_waiter_is_not_resurrected_by_a_valid_renewal(self):
        self.queue("video")
        active = self.claim()
        waiting = self.queue()
        self.job(waiting)["queue_deadline"] = self.started + 100
        self.app.save()
        self.at(100)
        self.app.renew(self.body(active))
        self.assertEqual(self.job(waiting)["status"], "failed")
        self.assertEqual(self.job(waiting)["queue_deadline"], self.started + 100)
        self.assertEqual(self.job(active["id"])["status"], "claimed")

    def test_progress_stopping_expires_queue_at_its_own_deadline(self):
        self.queue("video")
        active = self.claim()
        waiting = self.queue()
        self.at(100)
        self.app.renew(self.body(active))
        self.at(399)
        self.register()
        self.app.state()
        self.assertEqual(self.job(waiting)["status"], "queued")
        self.at(400)
        self.register()
        self.app.state()
        self.assertEqual(self.job(waiting)["status"], "failed")
        with self.assertRaises(ReaderError):
            self.app.renew(self.body(active))

    def test_passive_reads_new_arrivals_and_empty_claim_polls_do_not_extend_queue(self):
        waiting = self.queue()
        self.register("other")
        self.at(100)
        self.app.state()
        self.queue()
        self.assertIsNone(self.claim("other"))
        self.app.state()
        self.assertEqual(self.job(waiting)["queue_deadline"], self.started + QUEUE_IDLE_SECONDS)

    def test_absolute_wait_cap_survives_valid_progress_and_oversized_saved_deadline(self):
        self.queue("video")
        active = self.claim()
        waiting = self.queue()
        # A long-waiting job near its original cap, independent of today's claim.
        self.job(waiting)["created_at"] = self.started - MAX_QUEUE_WAIT_SECONDS + 100
        self.job(waiting)["queue_deadline"] = self.started + 100
        self.app.save()
        self.at(90)
        self.app.renew(self.body(active))
        self.assertEqual(self.job(waiting)["queue_deadline"], self.started + 100)
        # Even valid numeric persisted data cannot lengthen the fixed horizon.
        self.job(waiting)["queue_deadline"] = self.started + 99999
        self.app.save()
        self.at(100)
        self.app.renew(self.body(active))
        self.assertEqual(self.job(waiting)["status"], "failed")
        self.assertEqual(self.job(active["id"])["status"], "claimed")

    def test_failed_claim_save_preserves_heartbeat_claim_and_waiting_deadline(self):
        first, waiting = self.queue(), self.queue()
        self.at(100)
        self.assert_failed_save_preserves(self.claim)
        self.assertEqual(self.job(first)["status"], "queued")
        self.assertEqual(self.job(waiting)["queue_deadline"], self.started + QUEUE_IDLE_SECONDS)
        self.assertEqual(self.claim()["id"], first)

    def test_failed_renewal_save_preserves_both_claim_and_queue(self):
        self.queue("video")
        active = self.claim()
        self.queue()
        self.at(100)
        self.assert_failed_save_preserves(lambda: self.app.renew(self.body(active)))
        self.app.renew(self.body(active))
        self.assert_persisted()

    def test_failed_expiry_save_preserves_previous_view_but_cannot_dispatch(self):
        self.queue("video")
        self.claim()
        waiting = self.queue()
        self.at(QUEUE_IDLE_SECONDS)
        self.assert_failed_save_preserves(self.claim)
        self.assertEqual(self.job(waiting)["status"], "queued")
        self.assertIsNone(self.claim())
        self.assertEqual(self.job(waiting)["status"], "failed")
        self.assert_persisted()

    def test_legacy_deadline_and_invalid_saved_deadlines(self):
        waiting = self.queue()
        original = deepcopy(self.app.data)
        del self.job(waiting)["queue_deadline"]
        validate_state(self.app.data)
        self.app.save()
        self.at(QUEUE_IDLE_SECONDS)
        self.app.expire()
        self.assertEqual(self.job(waiting)["status"], "failed")
        for invalid in (None, True, "later", -1, self.started - 1,
                        float("nan"), float("inf"), 10 ** 400):
            with self.subTest(deadline=repr(invalid)[:30]):
                value = deepcopy(original)
                value["jobs"][waiting]["queue_deadline"] = invalid
                with self.assertRaises(StateValidationError):
                    validate_state(value)

    def test_restart_keeps_deadlines_but_never_revives_unfinished_dispatch(self):
        self.queue("video")
        active = self.claim()
        waiting = self.queue()
        self.at(100)
        self.app.renew(self.body(active))
        deadline = self.job(waiting)["queue_deadline"]
        self.app.close()
        self.app = ReaderApp(self.folder)
        self.assertEqual(self.job(waiting)["queue_deadline"], deadline)
        self.assertEqual(self.job(waiting)["status"], "failed")
        self.assertIsNone(self.claim())
        self.assert_persisted()


if __name__ == "__main__":
    unittest.main()

"""The local adapter declares and enforces its actual per-form profile scope."""

import hashlib
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock

from glyph import Record, decode, encode, realization_request
from glyph.work_state import branch_state, editable_state, encode_state, records_for_state
from reader.codex_worker import Worker, WorkerError


class ReachedGenerationBoundary(RuntimeError):
    pass


class WorkerCompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-worker-compatibility-")
        self.root = Path(self.temporary.name)
        self.sequence = 0

    def tearDown(self):
        self.temporary.cleanup()

    def writing_state(self):
        return {"profile": "glyph.work-state/1", "title": "The sealed letter", "work_kind": "writing",
                "artifact": {"media_type": "text/plain", "text": "Mara left the letter unopened."},
                "decisions": [{"id": "sealed", "status": "accepted", "decision": "Keep the sender unknown.",
                               "reason": "The next scene cannot establish the sender."}],
                "relationships": [{"subject": "sealed", "predicate": "governs", "object": "artifact"}],
                "open_issues": [{"id": "sender", "question": "Who sent the letter?", "context": "Unresolved."}],
                "next_operation": "Continue one paragraph, preserving the unknown sender.",
                "provenance": {"origin": "authored", "source": "Compatibility fixture", "boundary": "Explicit writing state."}}

    def description(self, kind, style="Preserve the captured scene."):
        return encode((Record("TITLE", ("A lantern",)),
                       Record("ENTITY", ("lantern", "object", "An amber lantern")),
                       Record("REALIZE", (kind, style))))

    def fixture(self, raw, kind, *, profile=None, include_profile=False):
        self.sequence += 1
        state = self.root / str(self.sequence)
        identifier = "b" * 32
        directory = state / "jobs" / identifier
        directory.mkdir(parents=True)
        (directory / "artifact.glf").write_bytes(raw)
        try:
            request = realization_request(decode(raw), kind=kind).encode()
        except ValueError:
            request = b"Unsupported profiles must be refused before using this request."
        (directory / "request.txt").write_bytes(request)
        job = {"id": identifier, "kind": kind, "creation_id": hashlib.sha256(raw).hexdigest(),
               "artifact_path": str(directory / "artifact.glf"), "request_path": str(directory / "request.txt"),
               "lease_token": "a" * 48, "lease_until": time.time() + 300, "hard_deadline": time.time() + 1800}
        if include_profile:
            job["required_profile"] = profile
        runner, bridge = Mock(side_effect=ReachedGenerationBoundary()), Mock()
        worker = Worker(state, ["must-not-run"], call=bridge, runner=runner,
                        text_runner=runner, video_runner=runner, blender_command=["verified-test-runtime"])
        return state, job, worker, runner, bridge, request

    def test_base_registration_declares_bounded_profiles_and_no_video(self):
        bridge = Mock(return_value={})
        worker = Worker(self.root, ["must-not-run"], call=bridge)
        worker.register()
        declaration = bridge.call_args.args[2]
        self.assertEqual(declaration["capabilities"], ["image", "text", "conversation"])
        self.assertEqual(declaration["profiles"], {
            "image": ["description"], "text": ["description"],
            "conversation": ["glyph.work-state/1", "glyph.work-state/2"],
        })

    def test_confirmed_video_upgrade_advertises_only_the_stage_profile(self):
        bridge = Mock(return_value={})
        worker = Worker(self.root, ["must-not-run"], call=bridge)
        worker.video_probe_result = ["verified-test-runtime"]
        worker.video_probe_done.set()
        self.assertTrue(worker.publish_optional_video())
        declaration = bridge.call_args.args[2]
        self.assertEqual(declaration["profiles"]["video"], ["glyph-stage-plan-1"])
        self.assertEqual(declaration["profiles"]["image"], ["description"])
        self.assertEqual(declaration["profiles"]["text"], ["description"])
        self.assertEqual(declaration["profiles"]["conversation"], ["glyph.work-state/1", "glyph.work-state/2"])
        self.assertNotIn("description", declaration["profiles"]["video"])

    def test_supported_profiles_and_legacy_jobs_reach_only_the_exact_request(self):
        parent = encode_state(self.writing_state())
        proposed = editable_state(parent)
        proposed["artifact"]["text"] += " The room grew quiet."
        child = encode_state(branch_state(parent, proposed, operation="Continue the scene."))
        cases = [(self.description("image"), "image", "description"),
                 (self.description("text"), "text", "description"),
                 (parent, "conversation", "glyph.work-state/1"),
                 (child, "conversation", "glyph.work-state/2"),
                 (self.description("video", "glyph-stage-plan-1; A quiet stage"), "video", "glyph-stage-plan-1")]
        for raw, kind, profile in cases:
            for include_profile in (False, True):
                with self.subTest(kind=kind, profile=profile, pinned=include_profile):
                    state, job, worker, runner, bridge, request = self.fixture(
                        raw, kind, profile=profile, include_profile=include_profile)
                    with self.assertRaises(ReachedGenerationBoundary):
                        worker.handle_job(job)
                    runner.assert_called_once()
                    self.assertEqual(runner.call_args.args[2].encode(), request)
                    bridge.assert_not_called()
                    self.assertEqual(Path(job["artifact_path"]).read_bytes(), raw)
                    self.assertFalse((state / "jobs" / job["id"] / "codex").exists())

    def test_unsupported_and_mismatched_profiles_are_refused_before_any_work(self):
        work = records_for_state(self.writing_state())
        future = tuple(Record("ENTITY", ("work_state", "glyph.work-state/3", record.args[2]))
                       if record.op == "ENTITY" and record.args[0] == "work_state" else record for record in work)
        malformed = tuple(record for record in work
                          if not (record.op == "ATTRIBUTE" and record.args[:2] == ("sealed", "reason")))
        hidden_future = encode((Record("TITLE", ("Unrecognized work state",)),
                                Record("ENTITY", ("work_state", "glyph.work-state/3", "Future state")),
                                Record("REALIZE", ("image", "Try to render this state as a picture"))))
        cases = [(self.description("conversation"), "conversation", "description", False),
                 (encode(future), "conversation", "glyph.work-state/3", False),
                 (encode(malformed), "conversation", "glyph.work-state/1", False),
                 (self.description("video", "A generic film"), "video", "description", False),
                 (self.description("video", "glyph-stage-plan-2; Future stage"), "video", None, False),
                 (self.description("video", "glyph-stage-plan-1;Missing space"), "video", None, False),
                 (self.description("text"), "text", "glyph-stage-plan-1", True),
                 (hidden_future, "image", "description", False),
                 (encode(work), "conversation", "glyph.work-state/2", True),
                 (self.description("image"), "image", None, True)]
        for raw, kind, profile, pinned in cases:
            with self.subTest(kind=kind, profile=profile, pinned=pinned):
                state, job, worker, runner, bridge, request = self.fixture(
                    raw, kind, profile=profile, include_profile=pinned)
                with self.assertRaises(WorkerError):
                    worker.handle_job(job)
                runner.assert_not_called()
                bridge.assert_not_called()
                self.assertFalse((state / "codex-worker.json").exists())
                self.assertEqual(Path(job["artifact_path"]).read_bytes(), raw)
                self.assertEqual(Path(job["request_path"]).read_bytes(), request)

    def test_unsupported_video_form_does_not_block_image_from_the_same_file(self):
        raw = encode((Record("TITLE", ("A lantern",)),
                      Record("ENTITY", ("lantern", "object", "An amber lantern")),
                      Record("REALIZE", ("image", "A warm illustration")),
                      Record("REALIZE", ("video", "A generic movie"))))
        _, image, worker, runner, _, request = self.fixture(raw, "image", profile="description", include_profile=True)
        with self.assertRaises(ReachedGenerationBoundary):
            worker.handle_job(image)
        self.assertEqual(runner.call_args.args[2].encode(), request)
        _, video, worker, runner, _, _ = self.fixture(raw, "video", profile="description", include_profile=True)
        with self.assertRaises(WorkerError):
            worker.handle_job(video)
        runner.assert_not_called()
        self.assertEqual(image["creation_id"], video["creation_id"])


if __name__ == "__main__":
    unittest.main()

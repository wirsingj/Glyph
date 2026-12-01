"""Declared profile matching is independent of availability and fidelity."""

from copy import deepcopy
import base64
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from glyph import GlyphError, Record, decode, encode
from reader.capabilities import effective_profiles, normalize_profiles, required_profile
from reader.server import ReaderApp, ReaderError
from reader.state import StateValidationError, validate_state
from tests.test_desktop_reader import artifact, multi_form_artifact


ROOT = Path(__file__).resolve().parents[1]


def stage_artifact(style="glyph-stage-plan-1; A brief stage scene"):
    return encode(decode(artifact())[:-1] + (Record("REALIZE", ("video", style)),))


class ProfileCompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-profile-")
        self.root = Path(self.temporary.name)
        self.app = ReaderApp(self.root)

    def tearDown(self):
        self.app.close()
        self.temporary.cleanup()

    def register(self, identifier="agent", kinds=None, profiles=None):
        body = {"id": identifier, "name": "Test receiver", "capabilities": kinds or ["image", "text"]}
        if profiles is not None: body["profiles"] = profiles
        return self.app.register(body)

    def open(self, raw=None, kind=None):
        self.app.open_artifact(raw or artifact(), "creation.glf", kind)

    def queue(self, raw, identifier=None):
        self.open(raw)
        return self.app.realize({**self.app.view_context(), **({"agent_id": identifier} if identifier else {})})

    def test_legacy_image_text_survive_but_advanced_kinds_need_declarations(self):
        self.register(kinds=["image", "text", "video", "conversation"])
        for kind in ("image", "text", "video", "conversation"):
            self.open(artifact(kind))
            agent = self.app.state()["agents"][0]
            self.assertEqual(agent["compatible"], kind in ("image", "text"))
            self.assertEqual(agent["compatibility_reason"], "compatible" if kind in ("image", "text") else "profile_unadvertised")
        self.assertEqual(effective_profiles({"capabilities": ["video"]}), {"video": []})

    def test_stage_only_worker_never_gets_generic_video_and_keeps_image_form(self):
        self.register(kinds=["image", "video"], profiles={"image": ["description"], "video": ["glyph-stage-plan-1"]})
        self.open(multi_form_artifact(), "video")
        state = self.app.state()
        self.assertFalse(state["agents"][0]["compatible"])
        self.assertEqual(state["creation"]["required_profile"], "description")
        self.assertEqual(state["receiver"]["code"], "profile_mismatch")
        with self.assertRaises(ReaderError): self.app.realize(self.app.view_context())
        self.assertEqual(self.app.data["jobs"], {})
        original = self.app.artifact(self.app.data["current"])
        self.app.select_form({**self.app.view_context(), "kind": "image"})
        state = self.app.state()
        self.assertTrue(state["agents"][0]["compatible"])
        self.assertEqual(state["latest_job"]["kind"], "image")
        self.assertEqual(self.app.artifact(self.app.data["current"]), original)

    def test_supported_stage_and_work_state_versions_derive_from_exact_bytes(self):
        self.register(kinds=["video", "conversation"], profiles={"video": ["glyph-stage-plan-1"],
                      "conversation": ["glyph.work-state/1", "glyph.work-state/2"]})
        cases = [(stage_artifact(), "glyph-stage-plan-1"),
                 ((ROOT / "examples/agent-work/text-recovery/text-load-work.glf").read_bytes(), "glyph.work-state/1"),
                 ((ROOT / "examples/agent-work/text-recovery/text-load-continued.glf").read_bytes(), "glyph.work-state/2")]
        for raw, expected in cases:
            job = self.queue(raw)
            self.assertEqual(job["required_profile"], expected)
            claimed = self.app.agent_next({"id": "agent"})["job"]
            self.assertEqual(claimed["id"], job["id"])
            self.assertEqual(claimed["required_profile"], expected)
            self.assertEqual(Path(claimed["artifact_path"]).read_bytes(), raw)

    def test_generic_conversation_is_not_a_work_state_and_explicit_scope_can_receive_it(self):
        self.register(kinds=["conversation"], profiles={"conversation": ["glyph.work-state/1", "glyph.work-state/2"]})
        self.open(artifact("conversation"))
        with self.assertRaises(ReaderError): self.app.realize(self.app.view_context())
        self.register("generic", ["conversation"], {"conversation": ["description"]})
        job = self.app.realize(self.app.view_context())
        self.assertEqual(job["agent_id"], "generic")

    def test_preference_falls_back_but_explicit_incompatible_selection_rejects(self):
        self.register("stage", ["video"], {"video": ["glyph-stage-plan-1"]})
        self.register("generic", ["video"], {"video": ["description"]})
        self.app.preference({"agent_id": "stage"})
        self.open(artifact("video"))
        with self.assertRaises(ReaderError):
            self.app.realize({**self.app.view_context(), "agent_id": "stage"})
        self.assertEqual(self.app.data["jobs"], {})
        self.assertEqual(self.app.realize(self.app.view_context())["agent_id"], "generic")

    def test_external_mismatch_allows_local_discovery_and_preserves_its_progress(self):
        self.register("external", ["conversation"], {"conversation": ["description"]})
        self.open((ROOT / "examples/agent-work/text-recovery/text-load-work.glf").read_bytes())
        state = self.app.state()
        self.assertEqual(state["receiver"]["code"], "profile_mismatch")
        self.assertTrue(state["receiver"]["can_check"])
        with patch("reader.server.subprocess.Popen") as spawn:
            spawn.return_value.poll.return_value = None
            self.app.check_receiver(self.app.view_context())
            self.assertEqual(self.app.state()["receiver"]["code"], "checking_sign_in")
            self.assertEqual(self.app.data["jobs"], {})
            spawn.return_value.poll.return_value = 2
            self.assertEqual(self.app.state()["receiver"]["code"], "startup_failed")

    def test_omission_does_not_widen_existing_explicit_scope(self):
        self.register(kinds=["video"], profiles={"video": ["glyph-stage-plan-1"]})
        self.register(kinds=["video", "conversation", "image"])
        self.assertEqual(self.app.data["agents"]["agent"]["profiles"],
                         {"video": ["glyph-stage-plan-1"], "conversation": [], "image": []})

    def test_invalid_registration_and_failed_save_preserve_existing_agent(self):
        self.register(kinds=["video"], profiles={"video": ["glyph-stage-plan-1"]})
        before, disk = deepcopy(self.app.data), self.app.state_path.read_bytes()
        for profiles in ({"video": ["future-private-profile"]}, {"image": ["description"]},
                         {"video": ["glyph-stage-plan-1", "glyph-stage-plan-1"]}, {"video": "description"}):
            with self.assertRaisesRegex(ReaderError, "Invalid receiver profile declaration"):
                self.register(kinds=["video"], profiles=profiles)
            self.assertEqual(self.app.data, before)
            self.assertEqual(self.app.state_path.read_bytes(), disk)
        with patch.object(self.app, "save", side_effect=OSError("save failed")):
            with self.assertRaises(OSError): self.register(kinds=["video"], profiles={"video": ["description"]})
        self.assertEqual(self.app.data, before)
        self.assertEqual(self.app.state_path.read_bytes(), disk)

    def test_future_or_malformed_work_state_never_mutates_current_opening(self):
        raw = (ROOT / "examples/agent-work/text-recovery/text-load-work.glf").read_bytes()
        records = decode(raw)
        invalid = [encode(tuple(Record(r.op, (r.args[0], "glyph.work-state/99", r.args[2]))
                        if r.op == "ENTITY" and r.args[0] == "work_state" else r for r in records)),
                   encode(tuple(r for r in records if not (r.op == "ATTRIBUTE" and r.args[1] == "work_kind")))]
        self.open()
        before, disk = deepcopy(self.app.data), self.app.state_path.read_bytes()
        artifacts = set((self.root / "artifacts").iterdir())
        for candidate in invalid:
            with self.assertRaises(GlyphError): self.open(candidate)
            self.assertEqual(self.app.data, before)
            self.assertEqual(self.app.state_path.read_bytes(), disk)
            self.assertEqual(set((self.root / "artifacts").iterdir()), artifacts)

    def test_reserved_stage_family_does_not_fall_back_to_description(self):
        for style in ("glyph-stage-plan-2; Future", "glyph-stage-plan-1", "glyph-stage-plan-1;Missing delimiter space"):
            with self.subTest(style=style), self.assertRaises(GlyphError):
                required_profile(decode(stage_artifact(style)), "video")
        self.assertEqual(required_profile(decode(artifact("video")), "video"), "description")

    def test_downgrade_blocks_claim_and_coalescing_but_not_active_lease(self):
        self.register(kinds=["text", "video"], profiles={"text": ["description"], "video": ["glyph-stage-plan-1"]})
        video = self.queue(stage_artifact())
        text = self.queue(artifact("text"))
        claim = self.app.agent_next({"id": "agent"})["job"]
        self.assertEqual(claim["id"], video["id"])
        self.register(kinds=["text", "video"], profiles={"text": [], "video": []})
        self.assertIsNone(self.app.agent_next({"id": "agent"})["job"])
        self.app.open_and_realize(artifact("text"), "same.glf")
        self.assertEqual(self.app.open_outcome["status"], "blocked")
        # Scope changes govern new work, not the authority of an original lease.
        self.assertEqual(self.app.claimed({"id": "agent", "job_id": claim["id"],
                                          "lease_token": claim["lease_token"]})["id"], video["id"])
        self.assertEqual(self.app.data["jobs"][text["id"]]["status"], "queued")

    def test_progress_does_not_extend_incompatible_same_kind_waiter(self):
        self.register(kinds=["video"], profiles={"video": ["description", "glyph-stage-plan-1"]})
        waiting = self.queue(artifact("video"))
        active = self.queue(stage_artifact())
        self.register(kinds=["video"], profiles={"video": ["glyph-stage-plan-1"]})
        before = self.app.data["jobs"][waiting["id"]]["queue_deadline"]
        with patch("reader.server.time.time", return_value=time.time() + 30):
            claim = self.app.agent_next({"id": "agent"})["job"]
        self.assertEqual(claim["id"], active["id"])
        self.assertEqual(self.app.data["jobs"][waiting["id"]]["queue_deadline"], before)
        with patch("reader.server.time.time", return_value=time.time() + 60):
            self.app.renew({"id": "agent", "job_id": claim["id"], "lease_token": claim["lease_token"]})
        self.assertEqual(self.app.data["jobs"][waiting["id"]]["queue_deadline"], before)

    def test_downgrade_preserves_actual_completion_and_exact_receipt_replay(self):
        self.register(kinds=["text"], profiles={"text": ["description"]})
        queued = self.queue(artifact("text"))
        claim = self.app.agent_next({"id": "agent"})["job"]
        self.register(kinds=["text"], profiles={"text": []})
        body = {"id": "agent", "job_id": queued["id"], "lease_token": claim["lease_token"],
                "result_base64": base64.b64encode(b"A faithful synthetic completion.").decode()}
        first = self.app.complete(body)
        disk = self.app.state_path.read_bytes()
        receipt_path = self.root / "jobs" / queued["id"] / "receipt.json"
        receipt = receipt_path.read_bytes()
        self.assertEqual(self.app.complete(body), first)
        self.assertEqual(receipt_path.read_bytes(), receipt)
        self.assertEqual(self.app.state_path.read_bytes(), disk)
        self.assertEqual(self.app.media(queued["id"])[0], b"A faithful synthetic completion.")

    def test_claim_rederives_legacy_profile_from_its_own_artifact(self):
        self.register(kinds=["text", "video"], profiles={"text": ["description"], "video": ["glyph-stage-plan-1"]})
        queued = self.queue(stage_artifact())
        del self.app.data["jobs"][queued["id"]]["required_profile"]
        self.app.save()
        self.open(artifact("text"))
        claim = self.app.agent_next({"id": "agent"})["job"]
        self.assertEqual(claim["required_profile"], "glyph-stage-plan-1")
        self.assertEqual(self.app.data["jobs"][claim["id"]]["required_profile"], "glyph-stage-plan-1")

    def test_changed_pin_or_artifact_cannot_be_claimed(self):
        self.register(kinds=["video"], profiles={"video": ["description", "glyph-stage-plan-1"]})
        queued = self.queue(stage_artifact())
        self.app.data["jobs"][queued["id"]]["required_profile"] = "description"
        self.app.save()
        self.assertIsNone(self.app.agent_next({"id": "agent"})["job"])
        self.app.data["jobs"][queued["id"]]["required_profile"] = "glyph-stage-plan-1"
        self.app.save()
        (self.root / "jobs" / queued["id"] / "artifact.glf").write_bytes(artifact("video"))
        self.assertIsNone(self.app.agent_next({"id": "agent"})["job"])

    def test_persisted_profiles_validate_without_rewriting_legacy_history(self):
        self.register(kinds=["text"])
        self.queue(artifact("text"))
        value = deepcopy(self.app.data)
        validate_state(value)
        value["agents"]["agent"]["profiles"] = {"text": ["glyph-stage-plan-1"]}
        with self.assertRaises(StateValidationError): validate_state(value)
        del value["agents"]["agent"]["profiles"]
        for job in value["jobs"].values(): del job["required_profile"]
        validate_state(value)
        self.assertNotIn("profiles", value["agents"]["agent"])


if __name__ == "__main__":
    unittest.main()

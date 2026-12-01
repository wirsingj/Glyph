"""Startup waiting and reports must not hide stalls or expose private errors."""

import json
import unittest
from unittest.mock import patch

from tests import test_launcher as fixtures

launcher = fixtures.launcher


class LauncherReadinessTests(unittest.TestCase):
    setUp = fixtures.LauncherTests.setUp
    tearDown = fixtures.LauncherTests.tearDown
    simple_creation = fixtures.LauncherTests.simple_creation
    opened_state = fixtures.LauncherTests.opened_state

    def test_incoming_file_profile_takes_precedence_over_previous_view_compatibility(self):
        info = {"url": "http://127.0.0.1:8765", "token": "test-token"}
        for previous_match, profiles, expected in (
                (True, ["description"], False),
                (False, ["glyph-stage-plan-1"], True)):
            payload = json.dumps({"token": info["token"], "agents": [{"id": "another-agent",
                "online": True, "capabilities": ["video"], "profiles": {"video": profiles},
                "compatible": previous_match}]}).encode()
            with self.subTest(previous_match=previous_match), patch.object(launcher.HTTP, "open") as opened:
                opened.return_value.__enter__.return_value.read.return_value = payload
                self.assertEqual(launcher.has_capable_agent(info, "video", "glyph-stage-plan-1"), expected)

    def test_slow_valid_startup_within_auth_budget_is_accepted(self):
        clock = [0.0]
        def sleep(seconds):
            clock[0] += seconds
        with patch.object(launcher.time, "monotonic", side_effect=lambda: clock[0]), \
             patch.object(launcher.time, "sleep", side_effect=sleep), \
             patch.object(launcher, "has_capable_agent", side_effect=lambda *_: clock[0] >= 12), \
             patch.object(launcher.subprocess, "Popen") as spawn:
            spawn.return_value.poll.return_value = None
            self.assertTrue(launcher.ensure_local_agent({}, "text"))
        self.assertGreaterEqual(clock[0], 12)
        self.assertLess(clock[0], 20)
        spawn.assert_called_once()

    def test_slow_state_probes_count_toward_total_wait(self):
        clock = [0.0]
        calls = []
        def probe(*_):
            clock[0] += 2.0
            calls.append(clock[0])
            return False
        def sleep(seconds):
            clock[0] += seconds
        with patch.object(launcher.time, "monotonic", side_effect=lambda: clock[0]), \
             patch.object(launcher.time, "sleep", side_effect=sleep), \
             patch.object(launcher, "has_capable_agent", side_effect=probe), \
             patch.object(launcher.subprocess, "Popen") as spawn:
            spawn.return_value.poll.return_value = None
            self.assertFalse(launcher.ensure_local_agent({}, "text"))
        self.assertLessEqual(len(calls), 11)
        self.assertLessEqual(clock[0], 22)
        spawn.assert_called_once()

    def test_public_report_uses_projected_readiness_not_private_worker_error(self):
        path, data = self.simple_creation()
        target = self.state / "readiness-report.json"
        info = {"url": "http://127.0.0.1:8765", "token": "private-token"}
        state = self.opened_state(data)
        state["receiver"] = {"code": "sign_in_required", "checking": False,
            "can_check": True, "agent_available": False, "video_code": "not_checked"}
        with patch.object(launcher, "connect", return_value=info), \
             patch.object(launcher, "send_artifact", return_value=state), \
             patch.object(launcher, "worker_status", return_value={"error": "private-token private-path"}) as private:
            self.assertEqual(launcher.main([str(path), "--no-browser", "--no-worker", "--report", str(target)]), 0)
        report = json.loads(target.read_bytes())
        self.assertEqual(report["receiver"]["code"], "sign_in_required")
        self.assertNotIn("private-", target.read_text())
        private.assert_not_called()

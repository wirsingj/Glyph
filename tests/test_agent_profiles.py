"""The developer bridge must transmit explicit scopes without widening them."""

import contextlib
import io
import unittest
from unittest.mock import patch

from reader import agent


class AgentProfileCliTests(unittest.TestCase):
    def command(self, *arguments):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return agent.main(["--state-dir", "unused-test-store", "register",
                               "--id", "friend", "--name", "Another receiver", *arguments])

    def test_explicit_multiple_profiles_reach_the_bridge_exactly(self):
        with patch.object(agent, "invoke", return_value={"registered": "friend"}) as call:
            self.assertEqual(self.command("--capabilities", "conversation", "video",
                "--profile", "conversation=glyph.work-state/1",
                "--profile", "conversation=glyph.work-state/2",
                "--profile", "video=glyph-stage-plan-1"), 0)
        call.assert_called_once()
        self.assertEqual(call.call_args.args[1], "register")
        self.assertEqual(call.call_args.args[2], {"id": "friend", "name": "Another receiver",
            "capabilities": ["conversation", "video"], "profiles": {
                "conversation": ["glyph.work-state/1", "glyph.work-state/2"],
                "video": ["glyph-stage-plan-1"]}})

    def test_incomplete_or_malformed_declaration_never_reaches_reader(self):
        for flags in (("text",), ("video=",), ("sound=description",), ("text=description",)):
            with self.subTest(flags=flags), patch.object(agent, "invoke") as call:
                self.assertEqual(self.command("--capabilities", "text", "video", "--profile", *flags), 2)
                call.assert_not_called()

    def test_legacy_omission_does_not_invent_explicit_profiles(self):
        with patch.object(agent, "invoke", return_value={"registered": "friend"}) as call:
            self.assertEqual(self.command("--capabilities", "image", "text"), 0)
        self.assertNotIn("profiles", call.call_args.args[2])

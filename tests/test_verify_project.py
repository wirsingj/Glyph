"""Verify offline orchestration without recursively running the project suite."""

from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from scripts import verify_project


class OfflineVerificationTests(unittest.TestCase):
    def invoke(self, *, node="/tools/node", results=(0, 0, 0)):
        output, errors = io.StringIO(), io.StringIO()
        commands = []
        remaining = iter(results)

        def run(command, **kwargs):
            commands.append((command, kwargs))
            outcome = next(remaining)
            if isinstance(outcome, Exception):
                raise outcome
            return subprocess.CompletedProcess(command, outcome)

        with (patch.object(verify_project.shutil, "which", return_value=node) as which,
              patch.object(verify_project.subprocess, "run", side_effect=run),
              redirect_stdout(output), redirect_stderr(errors)):
            status = verify_project.main([])
        which.assert_called_once_with("node")
        return status, commands, output.getvalue(), errors.getvalue()

    def test_success_runs_all_checks_from_repo_with_uncaptured_diagnostics(self):
        foreign_repo = Path("workspace with spaces") / "Glyph"
        with patch.object(verify_project, "ROOT", foreign_repo):
            status, calls, output, errors = self.invoke()
        self.assertEqual(status, 0, errors)
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[0][0], ["/tools/node", "--version"])
        self.assertEqual(calls[0][1]["timeout"], 10)
        self.assertEqual(calls[1][0],
                         [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"])
        self.assertEqual(calls[2][0],
                         [sys.executable, str(foreign_repo / "scripts" / "build_reader.py"),
                          "--check", str(foreign_repo / "examples" / "reader" / "glyph-reader.pyz")])
        for _, options in calls:
            self.assertEqual(options["cwd"], foreign_repo)
            self.assertFalse(options["check"])
            for forbidden in ("capture_output", "stdout", "stderr", "shell"):
                self.assertNotIn(forbidden, options)
        self.assertIn("Offline runtime checks passed", output)
        self.assertEqual(errors, "")

    def test_missing_node_fails_before_tests_can_silently_skip_ui(self):
        status, calls, output, errors = self.invoke(node=None, results=())
        self.assertEqual(status, 2)
        self.assertEqual(calls, [])
        self.assertIn("Node must be on PATH", errors)
        self.assertNotIn("checks passed", output)

    def test_broken_node_is_a_prerequisite_failure(self):
        for outcome in (7, OSError("node could not start"),
                        subprocess.TimeoutExpired(["node", "--version"], 10)):
            with self.subTest(outcome=outcome):
                status, calls, _, errors = self.invoke(results=(outcome,))
                self.assertEqual(status, 2)
                self.assertEqual(len(calls), 1)
                self.assertIn("FAILED: Node prerequisite", errors)

    def test_test_failure_still_checks_archive_and_returns_failure(self):
        status, calls, output, errors = self.invoke(results=(0, 1, 0))
        self.assertEqual(status, 1)
        self.assertEqual(len(calls), 3)
        self.assertIn("--check", calls[2][0])
        self.assertIn("FAILED: Full unittest discovery", errors)
        self.assertNotIn("checks passed", output)

    def test_stale_archive_fails_even_when_tests_pass(self):
        status, calls, output, errors = self.invoke(results=(0, 0, 2))
        self.assertEqual(status, 1)
        self.assertEqual(len(calls), 3)
        self.assertIn("FAILED: Portable reader freshness (exit 2)", errors)
        self.assertNotIn("checks passed", output)

    def test_process_start_failure_is_reported_and_other_check_still_runs(self):
        status, calls, _, errors = self.invoke(results=(0, OSError("python unavailable"), 0))
        self.assertEqual(status, 1)
        self.assertEqual(len(calls), 3)
        self.assertIn("python unavailable", errors)

    def test_both_failures_remain_visible(self):
        status, calls, _, errors = self.invoke(results=(0, 1, 2))
        self.assertEqual(status, 1)
        self.assertEqual(len(calls), 3)
        self.assertIn("FAILED: Full unittest discovery", errors)
        self.assertIn("FAILED: Portable reader freshness", errors)


if __name__ == "__main__":
    unittest.main()

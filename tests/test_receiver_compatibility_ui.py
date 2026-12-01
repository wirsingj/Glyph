"""Exercise declared compatibility routing without a receiver or inference."""
from pathlib import Path
import json
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ReceiverCompatibilityUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is needed to exercise reader JavaScript")
    def test_profile_routing_preserves_deliberate_actions_and_original_file(self):
        result = subprocess.run(
            [shutil.which("node"), str(ROOT / "tests/fixtures/receiver_compatibility.cjs"),
             str(ROOT / "reader/web/app.js")], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "passed")
        self.assertGreaterEqual(len(report["cases"]), 8)
        self.assertEqual(report["automatic_mutations"], 0)
        self.assertEqual(report["receiver_checks"], 1)
        self.assertEqual(report["model_requests"], 0)

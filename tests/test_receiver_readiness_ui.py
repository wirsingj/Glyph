"""Check recipient readiness controls without a browser, agent or generation."""
from pathlib import Path
import json
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ReceiverReadinessUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is needed to exercise reader JavaScript")
    def test_readiness_checks_preserve_opening_and_never_generate(self):
        result = subprocess.run(
            [shutil.which("node"), str(ROOT / "tests/fixtures/receiver_readiness.cjs"),
             str(ROOT / "reader/web/app.js")], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "passed")
        self.assertGreaterEqual(len(report["cases"]), 10)
        self.assertEqual(report["generation_or_model_requests"], 0)

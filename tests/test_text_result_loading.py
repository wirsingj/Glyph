"""Exercise settled text-load recovery with the fixture from the saved child state."""
from pathlib import Path
import json
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class TextResultLoadingTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is needed to exercise reader JavaScript")
    def test_recovery_preserves_result_identity_and_never_regenerates(self):
        result = subprocess.run(
            [shutil.which("node"), str(ROOT / "tests/fixtures/text_result_loading.cjs"),
             str(ROOT / "reader/web/app.js")], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["non_get_requests"], 0)
        self.assertEqual(report["generation_or_model_requests"], 0)

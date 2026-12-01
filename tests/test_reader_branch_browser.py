"""Browser-side export identity and user intent, without provider work."""
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]

class BranchBrowserTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is needed to exercise reader JavaScript")
    def test_selected_result_and_stale_response_binding(self):
        result = subprocess.run([shutil.which("node"), str(ROOT / "tests/fixtures/branch_browser.cjs"),
                                 str(ROOT / "reader/web/app.js")], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

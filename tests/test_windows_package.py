"""Package selection and publication boundaries; fake compilation is not a launch."""

from pathlib import Path
import base64
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from scripts import build_windows_package as package


class WindowsPackageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-package-test-")
        self.base = Path(self.temporary.name)
        self.root = self.base / "repo"
        self.root.mkdir()
        for name in package.APP_FILES + package.SUPPORT_FILES:
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(("trusted source " + name).encode())
        self.compiler = self.base / "csc.exe"
        self.compiler.write_bytes(b"fake compiler fixture")
        self.runtime = self.base / "runtime.zip"
        self.members = {name: name.encode() for name in (
            "python.exe", "pythonw.exe", "python315.dll", "python315.zip", "python315._pth", "LICENSE.txt")}
        self.make_runtime(self.members)

    def tearDown(self):
        self.temporary.cleanup()

    def make_runtime(self, members):
        with zipfile.ZipFile(self.runtime, "w") as archive:
            for name, raw in members.items():
                archive.writestr(name, raw)
        self.runtime_hash = package.digest(self.runtime.read_bytes())

    @staticmethod
    def fake_compile(command, **kwargs):
        path = Path(next(arg[5:] for arg in command if arg.startswith("/out:")))
        path.write_bytes(b"fake native launcher fixture")
        return subprocess.CompletedProcess(command, 0, b"", b"")

    def build(self, **kwargs):
        with patch.object(package, "RUNTIME_SHA256", self.runtime_hash), patch.object(package.subprocess, "run", self.fake_compile):
            return package.build_package(self.runtime, self.base / "delivered", self.base / "delivered.zip",
                                         compiler=self.compiler, root=self.root, **kwargs)

    def test_explicit_allowlist_preserves_bytes_and_omits_unrelated_data(self):
        private = self.root / ".codex/auth.json"
        private.parent.mkdir()
        private.write_bytes(b"do not distribute")
        (self.root / "reader/developer-secret.txt").write_bytes(b"do not distribute")
        result = self.build()
        out = Path(result["directory"])
        manifest = json.loads((out / "PACKAGE.json").read_bytes())
        self.assertEqual(manifest["source_sha256"], {
            name: package.digest((self.root / name).read_bytes()) for name in package.APP_FILES + package.SUPPORT_FILES})
        for name in package.APP_FILES:
            self.assertEqual((out / "app" / name).read_bytes(), (self.root / name).read_bytes())
        self.assertEqual((out / "runtime/LICENSE.txt").read_bytes(), self.members["LICENSE.txt"])
        self.assertEqual(set(manifest["files"]), {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()} - {"PACKAGE.json"})
        self.assertFalse(any("secret" in name or "auth.json" in name for name in manifest["files"]))
        with zipfile.ZipFile(result["archive"]) as archive:
            self.assertEqual(set(archive.namelist()), {"delivered/" + p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()})
            self.assertEqual(archive.read("delivered/PACKAGE.json"), (out / "PACKAGE.json").read_bytes())

    def test_existing_directory_or_archive_is_never_overwritten(self):
        output = self.base / "delivered"
        output.mkdir()
        (output / "keep").write_bytes(b"original")
        with self.assertRaisesRegex(ValueError, "new directory"):
            self.build()
        self.assertEqual((output / "keep").read_bytes(), b"original")
        alternate = self.base / "new"
        archive = self.base / "existing.zip"
        archive.write_bytes(b"original")
        with self.assertRaisesRegex(ValueError, "new path"):
            package.build_package(self.runtime, alternate, archive, compiler=self.compiler, root=self.root)
        self.assertFalse(alternate.exists())
        self.assertEqual(archive.read_bytes(), b"original")

    def test_runtime_hash_mismatch_stops_before_output(self):
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            package.build_package(self.runtime, self.base / "delivered", compiler=self.compiler, root=self.root)
        self.assertFalse((self.base / "delivered").exists())

    def test_missing_source_and_runtime_notice_fail_closed(self):
        (self.root / "reader/web/app.js").unlink()
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse((self.base / "delivered").exists())
        self.members.pop("LICENSE.txt")
        self.make_runtime(self.members)
        with patch.object(package, "RUNTIME_SHA256", self.runtime_hash), self.assertRaisesRegex(ValueError, "notices"):
            package.runtime_members(self.runtime)

    def test_archive_paths_and_case_collisions_are_rejected(self):
        for extra in ("../outside", "nested/file", "C:outside", "python.EXE"):
            with self.subTest(extra=extra):
                self.make_runtime({**self.members, extra: b"bad"})
                with patch.object(package, "RUNTIME_SHA256", self.runtime_hash), self.assertRaisesRegex(ValueError, "unsupported member"):
                    package.runtime_members(self.runtime)

    def test_sample_selection_excludes_private_sources_and_colliding_names(self):
        private = self.root / "private.glf"
        private.write_bytes(b"private")
        with self.assertRaisesRegex(ValueError, "public examples"):
            package.sample_inputs([private], self.root)
        first, second = self.root / "examples/one/a.glf", self.root / "examples/two/A.glf"
        for p in (first, second):
            p.parent.mkdir(parents=True)
            p.write_bytes(b"public fixture")
        with self.assertRaisesRegex(ValueError, "collide"):
            package.sample_inputs([first, second], self.root)
        result = self.build(samples=[first])
        self.assertEqual((Path(result["directory"]) / "samples/a.glf").read_bytes(), first.read_bytes())

    def test_compile_failure_retains_incomplete_directory_without_manifest(self):
        with patch.object(package, "RUNTIME_SHA256", self.runtime_hash), patch.object(package.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, b"failed", b"")):
            with self.assertRaisesRegex(ValueError, "compilation failed"):
                package.build_package(self.runtime, self.base / "delivered", compiler=self.compiler, root=self.root)
        self.assertTrue((self.base / "delivered").is_dir())
        self.assertFalse((self.base / "delivered/PACKAGE.json").exists())

    def test_concurrent_source_change_cannot_claim_frozen_manifest(self):
        def change_source(command, **kwargs):
            result = self.fake_compile(command, **kwargs)
            (self.root / "scripts/open_glyph.py").write_bytes(b"changed while compiling")
            return result
        with patch.object(package, "RUNTIME_SHA256", self.runtime_hash), patch.object(package.subprocess, "run", change_source):
            with self.assertRaisesRegex(ValueError, "changed during"):
                package.build_package(self.runtime, self.base / "delivered", compiler=self.compiler, root=self.root)
        self.assertFalse((self.base / "delivered/PACKAGE.json").exists())


class PackagePreflightTests(unittest.TestCase):
    def test_receipt_binds_to_validated_bytes_without_rereading_changed_path(self):
        spec = importlib.util.spec_from_file_location("package_preflight_test",
            package.ROOT / "packaging/windows/preflight.py")
        preflight = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(preflight)
        original_inspect = preflight.inspect_file
        original = (package.ROOT / "examples/surfing-cat/surfing-cat.glf").read_bytes()
        with tempfile.TemporaryDirectory(prefix="glyph-preflight-race-test-") as directory:
            artifact, report = Path(directory) / "creation.glf", Path(directory) / "report.json"
            artifact.write_bytes(original)

            def replace_after_validation(path):
                inspected = original_inspect(path)
                Path(path).write_bytes(b"replacement after inspection")
                return inspected

            with patch.object(preflight, "inspect_file", replace_after_validation), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(preflight.main([str(artifact), "--report", str(report)]), 0)
            value = json.loads(report.read_bytes())
            self.assertEqual(value["artifact_sha256"], package.digest(original))
            self.assertEqual(value["artifact_sha256"], value["inspection"]["sha256"])
            self.assertNotEqual(value["artifact_sha256"], package.digest(artifact.read_bytes()))


@unittest.skipUnless(os.name == "nt", "Native launcher regression checks require Windows.")
class NativeLauncherTests(unittest.TestCase):
    """Run the compiled launcher against an argument recorder, never a model/UI."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="glyph-native-launcher-test-")
        cls.base = Path(cls.temporary.name)
        try:
            compiler = package.compiler_path()
        except ValueError as error:
            cls.temporary.cleanup()
            raise unittest.SkipTest(str(error))
        cls.launcher = cls.base / "Glyph.exe"
        commands = [[str(compiler), "/nologo", "/target:winexe", "/platform:x64",
            "/reference:System.Windows.Forms.dll", "/out:" + str(cls.launcher),
            str(package.ROOT / "packaging/windows/GlyphLauncher.cs")]]
        recorder = cls.base / "Recorder.cs"
        recorder.write_text('''using System;
using System.Text;
internal static class Recorder {
    private static void Main(string[] args) {
        foreach (string arg in args) Console.WriteLine(Convert.ToBase64String(Encoding.UTF8.GetBytes(arg)));
    }
}''', encoding="utf-8")
        cls.recorder = cls.base / "Recorder.exe"
        commands.append([str(compiler), "/nologo", "/target:exe", "/platform:x64",
                         "/out:" + str(cls.recorder), str(recorder)])
        for command in commands:
            result = subprocess.run(command, capture_output=True, timeout=60,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode:
                raise AssertionError(result.stdout.decode(errors="replace"))

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def setUp(self):
        self.test_directory = tempfile.TemporaryDirectory(prefix="case-", dir=self.base)
        self.folder = Path(self.test_directory.name)
        shutil.copyfile(self.launcher, self.folder / "Glyph.exe")

    def tearDown(self):
        self.test_directory.cleanup()

    def complete_fixture(self):
        (self.folder / "runtime").mkdir()
        (self.folder / "app/scripts").mkdir(parents=True)
        shutil.copyfile(self.recorder, self.folder / "runtime/python.exe")
        for script in ("open_glyph.py", "package_preflight.py"):
            (self.folder / "app/scripts" / script).write_text("# recorder only", encoding="utf-8")
        (self.folder / "PACKAGE.json").write_bytes(b'{"package":"one"}')

    def run_launcher(self, arguments, folder=None):
        folder = folder or self.folder
        return subprocess.run([str(folder / "Glyph.exe"), *arguments], cwd=self.base,
            capture_output=True, text=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)

    def forwarded(self, arguments, folder=None):
        result = self.run_launcher(arguments, folder)
        self.assertEqual(result.returncode, 0, result.stderr)
        return [base64.b64decode(line).decode("utf-8") for line in result.stdout.splitlines()]

    def test_default_state_tracks_manifest_not_location_or_legacy_reader(self):
        self.complete_fixture()
        forwarded = self.forwarded(["a creation.glf", "--no-browser"])
        state = Path(forwarded[forwarded.index("--state-dir") + 1])
        identity = package.digest((self.folder / "PACKAGE.json").read_bytes())
        self.assertEqual(state.parts[-4:], ("Glyph", "portable", identity, "reader"))
        self.assertFalse(state.exists())  # Launcher only forwards; recorder cannot start a reader.
        moved = self.folder / "moved package"
        moved.mkdir()
        for name in ("Glyph.exe", "PACKAGE.json"):
            shutil.copyfile(self.folder / name, moved / name)
        for name in ("runtime", "app"):
            shutil.copytree(self.folder / name, moved / name)
        moved_args = self.forwarded(["a creation.glf", "--no-browser"], moved)
        self.assertEqual(moved_args[-2:], ["--state-dir", str(state)])
        (moved / "PACKAGE.json").write_bytes(b'{"package":"two"}')
        changed = self.forwarded(["a creation.glf", "--no-browser"], moved)
        self.assertNotEqual(changed[-1], str(state))

    def test_explicit_state_options_and_arguments_are_preserved(self):
        self.complete_fixture()
        special = 'a name with "quotes" and a trailing slash\\'
        for state_args in (["--state-dir", special], ["--state-dir=" + special]):
            with self.subTest(state_args=state_args):
                expected = ["creation.glf", "--no-browser", *state_args]
                forwarded = self.forwarded(expected)
                self.assertEqual(forwarded[5:], expected)
        checked = self.forwarded(["--check", "creation.glf", "--report", "new.json"])
        self.assertEqual(checked[5:], ["creation.glf", "--report", "new.json"])

    def test_missing_runtime_has_exclusive_persistent_failure_receipt(self):
        report = self.folder / "failure.json"
        arguments = ["--check", "creation.glf", "--report", str(report)]
        result = self.run_launcher(arguments)
        self.assertEqual(result.returncode, 2)
        value = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(value, json.loads(result.stdout))
        self.assertEqual((value["status"], value["phase"]), ("failed", "launcher"))
        self.assertFalse(value["browser_requested"])
        self.assertFalse(value["generated"])
        self.assertIn("Extract the whole ZIP", value["error"])
        report.write_bytes(b"preserve prior evidence")
        result = self.run_launcher(arguments)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(report.read_bytes(), b"preserve prior evidence")
        self.assertIn("could not create the failure receipt", result.stderr)
        equals_report = self.folder / "equals.json"
        result = self.run_launcher(["creation.glf", "--no-browser", "--report=" + str(equals_report)])
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(equals_report.read_text())["phase"], "launcher")


if __name__ == "__main__":
    unittest.main()

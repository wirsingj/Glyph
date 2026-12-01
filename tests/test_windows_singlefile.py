"""Single EXE packaging and actual native bootstrap checks without model work."""

import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from scripts import build_windows_singlefile as single


ROOT = Path(__file__).resolve().parents[1]


def fixture_package(base, entrypoint=b"synthetic entry point"):
    directory = base / "Fixture"
    directory.mkdir()
    (directory / "app").mkdir()
    (directory / "Glyph.exe").write_bytes(entrypoint)
    (directory / "app" / "data.txt").write_bytes(b"Exact fixture data.\n")
    files = {p.relative_to(directory).as_posix(): {"bytes": p.stat().st_size, "sha256": single.sha(p.read_bytes())}
             for p in directory.rglob("*") if p.is_file()}
    manifest = {"schema_version": 1, "kind": "glyph-portable-windows-opener", "entrypoint": "Glyph.exe", "files": files}
    (directory / "PACKAGE.json").write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
    archive = base / "payload.zip"
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as target:
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                target.write(path, directory.name + "/" + path.relative_to(directory).as_posix())
    return directory, archive


class SingleFileBuilderTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-singlefile-build-")
        self.base = Path(self.temporary.name)
        self.directory, self.archive = fixture_package(self.base)

    def tearDown(self):
        self.temporary.cleanup()

    def test_payload_index_pins_manifest_and_every_staged_file(self):
        payload = single.inspect_payload(self.directory, self.archive)
        self.assertEqual(set(payload["files"]), {"Glyph.exe", "PACKAGE.json", "app/data.txt"})
        self.assertEqual(payload["manifest_sha256"], single.sha((self.directory / "PACKAGE.json").read_bytes()))
        self.assertEqual(payload["archive_sha256"], single.sha(self.archive.read_bytes()))
        generated = single.payload_source(payload)
        self.assertIn(payload["manifest_sha256"].encode(), generated)
        self.assertIn(b'new PayloadFile("app/data.txt"', generated)

    def test_windows_unsafe_names_are_rejected_without_device_io(self):
        for name in ("../outside", "/rooted", "C:/outside", "a\\b", "a//b", "a/./b", "a/../b",
                     "x:stream", "NUL", "CON.txt", "COM1.bin", "LPT9", "COM\u00b9.txt", "LPT\u00b2", "COM\u00b3",
                     "dot.", "space ", "app/bad?file", "app/bad\x00file"):
            with self.subTest(name=name):
                self.assertFalse(single.safe_name(name))

    def test_changed_extra_and_redirected_package_members_fail_before_compilation(self):
        (self.directory / "app" / "data.txt").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            single.inspect_payload(self.directory, self.archive)
        (self.directory / "app" / "data.txt").write_bytes(b"Exact fixture data.\n")
        (self.directory / "extra.dll").write_bytes(b"unexpected")
        with self.assertRaises(ValueError):
            single.inspect_payload(self.directory, self.archive)
        (self.directory / "extra.dll").unlink()
        (self.directory / "extra-folder").mkdir()
        with self.assertRaises(ValueError):
            single.inspect_payload(self.directory, self.archive)

    def test_missing_entrypoint_cannot_be_declared_verified(self):
        path = self.directory / "PACKAGE.json"
        manifest = json.loads(path.read_bytes())
        del manifest["files"]["Glyph.exe"]
        path.write_text(json.dumps(manifest), encoding="utf-8")
        (self.directory / "Glyph.exe").unlink()
        with self.assertRaisesRegex(ValueError, "index"):
            single.inspect_payload(self.directory, self.archive)

    def test_archive_traversal_and_wrong_bytes_are_rejected_before_extraction(self):
        outside = self.base / "outside.txt"
        outside.write_bytes(b"untouched")
        for index, name in enumerate(("Fixture/../outside.txt", "Fixture/app/data.txt", "Fixture/APP/DATA.TXT")):
            archive = self.base / f"invalid-{index}.zip"
            with zipfile.ZipFile(archive, "x") as target:
                target.writestr("Fixture/Glyph.exe", (self.directory / "Glyph.exe").read_bytes())
                target.writestr("Fixture/PACKAGE.json", (self.directory / "PACKAGE.json").read_bytes())
                target.writestr(name, b"wrong bytes")
            with self.subTest(name=name), self.assertRaises(ValueError):
                single.inspect_payload(self.directory, archive)
        self.assertEqual(outside.read_bytes(), b"untouched")

    def test_existing_output_and_work_directory_are_preserved(self):
        output = self.base / "Glyph.exe"
        output.write_bytes(b"keep existing executable")
        with self.assertRaises(ValueError):
            single.compile_bootstrap(self.directory, self.archive, output, self.base / "generated.cs")
        self.assertEqual(output.read_bytes(), b"keep existing executable")
        self.assertFalse((self.base / "generated.cs").exists())
        work = self.base / "work"
        work.mkdir()
        with self.assertRaises(ValueError):
            single.build_singlefile(self.base / "unused.zip", self.base / "new.exe", work)
        self.assertFalse((self.base / "new.exe").exists())

    def test_source_change_during_compile_is_not_reported_as_a_complete_build(self):
        root = self.base / "root"
        source = root / single.BOOTSTRAP_SOURCE
        source.parent.mkdir(parents=True)
        source.write_bytes((ROOT / single.BOOTSTRAP_SOURCE).read_bytes())
        compiler = self.base / "fixture-csc.exe"
        compiler.write_bytes(b"compiler fixture")
        output = self.base / "new.exe"
        generated = self.base / "generated.cs"

        def compile(command, **options):
            output.write_bytes(b"synthetic executable")
            generated.write_bytes(generated.read_bytes() + b"// changed\n")
            return subprocess.CompletedProcess(command, 0, b"", b"")

        with patch.object(single.subprocess, "run", side_effect=compile), self.assertRaisesRegex(ValueError, "changed"):
            single.compile_bootstrap(self.directory, self.archive, output, generated, compiler=compiler, root=root)
        self.assertEqual(output.read_bytes(), b"synthetic executable")


@unittest.skipUnless(os.name == "nt", "Windows native execution required")
class NativeSingleFileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            compiler = single.portable.compiler_path()
        except ValueError as exc:
            raise unittest.SkipTest(str(exc))
        cls.shared = tempfile.TemporaryDirectory(prefix="glyph-native-singlefile-")
        cls.build = Path(cls.shared.name)
        recorder = cls.build / "recorder.exe"
        source = cls.build / "recorder.cs"
        source.write_text('''using System; using System.Text;
internal class Recorder {
 static int Main(string[] args) {
  Console.WriteLine("CWD:" + Convert.ToBase64String(Encoding.UTF8.GetBytes(Environment.CurrentDirectory)));
  foreach (string arg in args) Console.WriteLine("ARG:" + Convert.ToBase64String(Encoding.UTF8.GetBytes(arg)));
  Console.Error.WriteLine("recorder-stderr"); return 7;
 }
}''', encoding="utf-8")
        compiled = subprocess.run([str(compiler), "/nologo", "/target:exe", "/platform:x64", "/out:" + str(recorder), str(source)],
                                  capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
        if compiled.returncode:
            raise AssertionError(compiled.stdout.decode(errors="replace"))
        cls.directory, cls.archive = fixture_package(cls.build, recorder.read_bytes())
        cls.executable = cls.build / "Glyph-Reader.exe"
        cls.metadata = single.compile_bootstrap(cls.directory, cls.archive, cls.executable,
                                                cls.build / "GlyphPayload.cs", compiler=compiler)

    @classmethod
    def tearDownClass(cls):
        cls.shared.cleanup()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-singlefile-native-case-")
        self.base = Path(self.temporary.name)
        self.cache = self.base / "cache with spaces 雪"
        self.cwd = self.base / "unrelated working directory"
        self.cwd.mkdir()
        self.env = os.environ.copy()
        self.env["PATH"] = str(Path(os.environ["WINDIR"]) / "System32")

    def tearDown(self):
        self.temporary.cleanup()

    def launch(self, args, *, executable=None, cache=None):
        return subprocess.run([str(executable or self.executable), "--cache-dir", str(cache or self.cache), *args],
                              cwd=self.cwd, env=self.env, capture_output=True, text=True, timeout=40,
                              creationflags=subprocess.CREATE_NO_WINDOW)

    def arguments(self, result):
        self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(base64.b64decode(lines[0][4:]).decode(), str(self.cwd))
        self.assertEqual(result.stderr.strip(), "recorder-stderr")
        return [base64.b64decode(line[4:]).decode() for line in lines[1:]]

    def copies(self):
        return sorted((self.cache / self.metadata["payload"]["manifest_sha256"]).glob("copy-*"))

    def test_exact_argument_cwd_stream_and_exit_forwarding(self):
        args = ["a file 雪.glf", "--no-browser", "--state-dir", str(self.base / "explicit state"),
                'embedded"quote', "", "trailing\\", "--report=relative report.json"]
        self.assertEqual(self.arguments(self.launch(args)), args)
        self.assertEqual(len(self.copies()), 1)

    def test_preflight_does_not_receive_a_state_override(self):
        args = ["--check", "a file.glf"]
        self.assertEqual(self.arguments(self.launch(args)), args)

    def test_default_state_reuses_valid_copy_and_repairs_into_separate_preserved_state(self):
        args = ["creation.glf", "--no-browser"]
        first = self.arguments(self.launch(args))
        self.assertEqual(first[:2], args)
        self.assertEqual(first[2], "--state-dir")
        self.assertEqual(first, self.arguments(self.launch(args)))
        old = self.copies()[0]
        damaged = old / "app" / "data.txt"
        damaged.write_bytes(b"changed cached file")
        second = self.arguments(self.launch(args))
        self.assertNotEqual(first[3], second[3])
        self.assertEqual(damaged.read_bytes(), b"changed cached file")
        self.assertEqual(len(self.copies()), 2)
        self.assertEqual(second, self.arguments(self.launch(args)))
        self.assertIn(str(self.cache / "state"), second[3])

    def test_extra_cached_dll_or_changed_manifest_is_never_used(self):
        args = ["creation.glf", "--no-browser"]
        original = self.arguments(self.launch(args))
        copy = self.copies()[0]
        (copy / "unexpected.dll").write_bytes(b"must not be loaded")
        changed = self.arguments(self.launch(args))
        self.assertNotEqual(original[-1], changed[-1])
        self.assertEqual((copy / "unexpected.dll").read_bytes(), b"must not be loaded")
        good = next(path for path in self.copies() if path != copy)
        (good / "PACKAGE.json").write_bytes(b"changed manifest")
        third = self.arguments(self.launch(args))
        self.assertNotEqual(changed[-1], third[-1])
        self.assertEqual((good / "PACKAGE.json").read_bytes(), b"changed manifest")

    def test_changed_embedded_archive_fails_before_cache_or_child_and_preserves_report(self):
        binary, payload = self.executable.read_bytes(), self.archive.read_bytes()
        self.assertEqual(binary.count(payload), 1)
        index = binary.index(payload) + len(payload) // 2
        damaged = bytearray(binary)
        damaged[index] ^= 1
        executable = self.base / "damaged.exe"
        executable.write_bytes(damaged)
        report = self.base / "existing.json"
        report.write_bytes(b"keep existing report")
        result = self.launch(["creation.glf", "--no-browser", "--report", str(report)], executable=executable)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["phase"], "bootstrap")
        self.assertNotIn("CWD:", result.stdout)
        self.assertFalse(self.cache.exists())
        self.assertEqual(report.read_bytes(), b"keep existing report")

    def test_concurrent_first_launches_publish_one_complete_copy(self):
        command = [str(self.executable), "--cache-dir", str(self.cache), "--check", "file.glf"]
        processes = [subprocess.Popen(command, cwd=self.cwd, env=self.env, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
                     for _ in range(2)]
        try:
            for process in processes:
                stdout, stderr = process.communicate(timeout=40)
                self.arguments(subprocess.CompletedProcess(command, process.returncode, stdout, stderr))
        finally:
            for process in processes:
                if process.poll() is None:
                    process.kill(); process.wait(timeout=5)
        self.assertEqual(len(self.copies()), 1)
        self.assertFalse(list(self.copies()[0].parent.glob("partial-*")))

    def test_cache_capacity_refuses_work_without_deleting_preserved_entries(self):
        version = self.cache / self.metadata["payload"]["manifest_sha256"]
        version.mkdir(parents=True)
        for index in range(32):
            (version / f"preserved-{index}").write_bytes(b"preserved")
        result = self.launch(["--check", "file.glf"])
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["phase"], "bootstrap")
        self.assertEqual(len(list(version.glob("preserved-*"))), 32)
        self.assertFalse(self.copies())

    def test_damaged_copy_capacity_preserves_all_copies_without_launch(self):
        version = self.cache / self.metadata["payload"]["manifest_sha256"]
        version.mkdir(parents=True)
        for index in range(8):
            copy = version / ("copy-" + f"{index:032x}")
            copy.mkdir()
            (copy / "keep.txt").write_bytes(b"damaged copy evidence")
        result = self.launch(["--check", "file.glf"])
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["phase"], "bootstrap")
        self.assertEqual(len(self.copies()), 8)
        self.assertTrue(all((copy / "keep.txt").read_bytes() == b"damaged copy evidence" for copy in self.copies()))

    def test_redirected_or_dangling_cache_ancestor_never_creates_outside_files(self):
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "keep.txt").write_bytes(b"outside sentinel")
        environment = os.environ.copy()
        environment.update(GLYPH_TEST_LINK=str(self.cache), GLYPH_TEST_TARGET=str(outside))
        powershell = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        command = "New-Item -ItemType Junction -Path $env:GLYPH_TEST_LINK -Target $env:GLYPH_TEST_TARGET -ErrorAction Stop | Out-Null"
        created = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", command],
                                 env=environment, capture_output=True, text=True, timeout=15,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        if created.returncode:
            self.skipTest("Creating a local test junction is unavailable: " + created.stderr[:300])
        result = self.launch(["--check", "file.glf"])
        self.assertEqual(result.returncode, 2)
        self.assertEqual(set(path.name for path in outside.iterdir()), {"keep.txt"})
        # Both move endpoints are owned by this disposable test directory.
        moved = self.base / "moved target"
        self.assertTrue(outside.resolve().is_relative_to(self.base.resolve()))
        self.assertTrue(moved.resolve().is_relative_to(self.base.resolve()))
        outside.rename(moved)
        result = self.launch(["--check", "file.glf"])
        self.assertEqual(result.returncode, 2)
        self.assertFalse(outside.exists())
        self.assertEqual((moved / "keep.txt").read_bytes(), b"outside sentinel")
        self.cache.rmdir()


if __name__ == "__main__":
    unittest.main()

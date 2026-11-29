"""Registry ownership regressions using only fake winreg/ctypes modules.

No test reads or writes the real Windows registry or opens a window.
"""

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "install_windows_reader.py"
spec = importlib.util.spec_from_file_location("glyph_windows_registration", SCRIPT)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class FakeKey:
    def __init__(self, hive, path):
        self.hive, self.path = hive, path

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeRegistry(types.ModuleType):
    HKEY_CURRENT_USER = "HKCU"
    HKEY_LOCAL_MACHINE = "HKLM"
    HKEY_CLASSES_ROOT = "HKCR"
    REG_SZ = 1
    REG_EXPAND_SZ = 2
    REG_NONE = 0
    KEY_SET_VALUE = 2

    def __init__(self):
        super().__init__("winreg")
        self.values = {}
        self.keys = set()
        self.reads = []
        self.mutations = []
        self.fail_path = None
        self.fail_after_write = False

    def put(self, hive, path, name, value, kind=REG_SZ):
        self.keys.add((hive, path))
        self.values[hive, path, name] = (value, kind)

    def OpenKey(self, hive, path, *args):
        self.reads.append((hive, path))
        if hive == self.HKEY_CLASSES_ROOT:
            # Explicit merged-view fixtures are allowed; otherwise expose the
            # per-user class key first, then a machine-only class key.
            if (hive, path) not in self.keys:
                path = installer.CLASSES + path
                hive = self.HKEY_CURRENT_USER if (self.HKEY_CURRENT_USER, path) in self.keys else self.HKEY_LOCAL_MACHINE
        if (hive, path) not in self.keys:
            raise FileNotFoundError(path)
        return FakeKey(hive, path)

    def QueryValueEx(self, key, name):
        try:
            return self.values[key.hive, key.path, name]
        except KeyError as exc:
            raise FileNotFoundError(name) from exc

    def CreateKey(self, hive, path):
        self.mutations.append(("create", hive, path))
        self.keys.add((hive, path))
        return FakeKey(hive, path)

    def SetValueEx(self, key, name, reserved, kind, value):
        fail = key.path == self.fail_path
        if fail:
            self.fail_path = None
            if not self.fail_after_write:
                raise OSError("simulated registry write failure")
        self.mutations.append(("set", key.hive, key.path, name, value, kind))
        self.put(key.hive, key.path, name, value, kind)
        if fail:
            raise OSError("simulated failure after writing")

    def DeleteValue(self, key, name):
        self.mutations.append(("delete", key.hive, key.path, name))
        try:
            del self.values[key.hive, key.path, name]
        except KeyError as exc:
            raise FileNotFoundError(name) from exc


class WindowsRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.appdata = self.base / "local-appdata"
        self.python = self.base / "python" / "python.exe"
        self.python.parent.mkdir()
        self.python.with_name("pythonw.exe").write_bytes(b"not an executable; fixture only")
        self.checkout = self.make_checkout("first checkout")
        self.registry = FakeRegistry()
        self.notify = mock.Mock()
        self.ctypes = types.SimpleNamespace(windll=types.SimpleNamespace(shell32=types.SimpleNamespace(SHChangeNotify=self.notify)))
        self.fake_os = types.SimpleNamespace(name="nt", environ={"LOCALAPPDATA": str(self.appdata)},
                                             fsync=os.fsync, replace=os.replace)
        self.fake_sys = types.SimpleNamespace(executable=str(self.python))

    def make_checkout(self, name):
        root = self.base / name
        (root / "scripts").mkdir(parents=True)
        (root / "reader").mkdir()
        (root / "scripts" / "open_glyph.py").write_text("# fixture only", encoding="utf-8")
        (root / "reader" / "__main__.py").write_text("# fixture only", encoding="utf-8")
        return root

    @property
    def backup(self):
        return self.appdata / "Glyph" / "association-backup.json"

    def run_action(self, action, checkout=None):
        output = io.StringIO()
        with mock.patch.dict(sys.modules, {"winreg": self.registry, "ctypes": self.ctypes}), \
             mock.patch.object(installer, "os", self.fake_os), \
             mock.patch.object(installer, "sys", self.fake_sys), \
             mock.patch.object(installer, "__file__", str((checkout or self.checkout) / "scripts" / "install_windows_reader.py")), \
             contextlib.redirect_stdout(output):
            result = installer.main([action])
        return result, output.getvalue()

    def seed_original_metadata(self):
        path, name = installer.ENTRIES[2]
        self.registry.put("HKCU", path, name, "%OLD_DESCRIPTION%", self.registry.REG_EXPAND_SZ)

    def test_machine_association_is_not_shadowed_by_new_user_default(self):
        self.registry.put("HKLM", installer.CLASSES + ".glf", "", "Other.App")
        before = dict(self.registry.values)
        with self.assertRaisesRegex(ValueError, "effective.*another application"):
            self.run_action("install")
        self.assertEqual(self.registry.values, before)
        self.assertEqual(self.registry.mutations, [])
        self.assertIn(("HKCR", ".glf"), self.registry.reads)
        self.assertFalse(self.backup.exists())
        self.notify.assert_not_called()

    def test_effective_classes_root_choice_is_preserved(self):
        self.registry.put("HKCR", ".glf", "", "Other.App")
        with self.assertRaisesRegex(ValueError, "another application"):
            self.run_action("install")
        self.assertEqual(self.registry.mutations, [])

    def test_protected_user_choice_is_never_changed(self):
        path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.glf\UserChoice"
        self.registry.put("HKCU", path, "ProgId", "Other.App")
        before = dict(self.registry.values)
        with self.assertRaisesRegex(ValueError, "existing user choice"):
            self.run_action("install")
        self.assertEqual(self.registry.values, before)
        self.assertEqual(self.registry.mutations, [])

    def test_fresh_install_and_remove_restore_original_values_and_types(self):
        self.seed_original_metadata()
        before = dict(self.registry.values)
        self.assertEqual(self.run_action("install")[0], 0)
        self.assertEqual(self.registry.values["HKCU", installer.ENTRIES[0][0], ""][0], installer.PROGID)
        self.assertEqual(self.run_action("remove")[0], 0)
        self.assertEqual(self.registry.values, before)
        self.assertTrue(self.backup.exists())
        self.assertEqual(self.notify.call_count, 2)

    def test_move_reinstall_tracks_new_command_and_preserves_original_undo(self):
        self.seed_original_metadata()
        before = dict(self.registry.values)
        self.run_action("install")
        old_saved = json.loads(self.backup.read_text(encoding="utf-8"))
        moved = self.make_checkout("moved checkout")
        self.run_action("install", moved)
        new_saved = json.loads(self.backup.read_text(encoding="utf-8"))
        self.assertEqual(new_saved["entries"], old_saved["entries"])
        self.assertNotEqual(new_saved["installed_command"], old_saved["installed_command"])
        self.assertIn(str(moved / "scripts" / "open_glyph.py"), new_saved["installed_command"])
        self.assertEqual(self.registry.values["HKCU", installer.ENTRIES[3][0], ""][0], new_saved["installed_command"])
        self.run_action("remove", moved)
        self.assertEqual(self.registry.values, before)

    def test_changed_registration_cannot_be_reclaimed_by_reinstall(self):
        self.run_action("install")
        backup_before = self.backup.read_bytes()
        self.registry.put("HKCU", installer.ENTRIES[3][0], "", '"other-reader.exe" "%1"')
        before = dict(self.registry.values)
        self.registry.mutations.clear()
        with self.assertRaisesRegex(ValueError, "unowned"):
            self.run_action("install", self.make_checkout("moved"))
        self.assertEqual(self.registry.values, before)
        self.assertEqual(self.registry.mutations, [])
        self.assertEqual(self.backup.read_bytes(), backup_before)

    def test_retained_backup_allows_install_after_clean_removal(self):
        self.seed_original_metadata()
        before = dict(self.registry.values)
        self.run_action("install")
        original_entries = json.loads(self.backup.read_text(encoding="utf-8"))["entries"]
        self.run_action("remove")
        moved = self.make_checkout("reinstalled")
        self.run_action("install", moved)
        self.assertEqual(json.loads(self.backup.read_text(encoding="utf-8"))["entries"], original_entries)
        self.run_action("remove", moved)
        self.assertEqual(self.registry.values, before)

    def test_failed_reinstall_write_does_not_claim_new_command(self):
        self.run_action("install")
        before = dict(self.registry.values)
        backup_before = self.backup.read_bytes()
        moved = self.make_checkout("moved")
        for after_write in (False, True):
            with self.subTest(failure_after_write=after_write):
                self.registry.fail_path = installer.ENTRIES[3][0]
                self.registry.fail_after_write = after_write
                with self.assertRaises(OSError):
                    self.run_action("install", moved)
                self.assertEqual(self.registry.values, before)
                self.assertEqual(self.backup.read_bytes(), backup_before)
        self.run_action("remove")

    def test_metadata_failure_rolls_back_to_previously_owned_command(self):
        self.run_action("install")
        before = dict(self.registry.values)
        backup_before = self.backup.read_bytes()
        with mock.patch.object(installer, "replace_backup", side_effect=OSError("simulated disk failure")):
            with self.assertRaises(OSError):
                self.run_action("install", self.make_checkout("moved"))
        self.assertEqual(self.registry.values, before)
        self.assertEqual(self.backup.read_bytes(), backup_before)

    def test_remove_leaves_another_app_later_default_untouched(self):
        self.run_action("install")
        self.registry.put("HKCU", installer.ENTRIES[0][0], "", "Other.App")
        self.run_action("remove")
        self.assertEqual(self.registry.values, {("HKCU", installer.ENTRIES[0][0], ""): ("Other.App", self.registry.REG_SZ)})

    def test_status_reports_effective_default_without_mutation(self):
        self.registry.put("HKLM", installer.CLASSES + ".glf", "", "Other.App")
        _, output = self.run_action("status")
        report = json.loads(output)
        self.assertIsNone(report["extension"])
        self.assertEqual(report["effective_extension"]["value"], "Other.App")
        self.assertEqual(self.registry.mutations, [])


if __name__ == "__main__":
    unittest.main()

"""Register the project reader for this Windows user, preserving prior choices.

Run with install, status, or remove. This never changes protected UserChoice or
an extension already owned by a different application. The checkout must remain
at its installed path; reinstall after moving it.
"""

from pathlib import Path
import argparse
import json
import os
import sys
import tempfile


PROGID = "Glyph.Creation.1"
CLASSES = "Software\\Classes\\"
ENTRIES = [(CLASSES + ".glf", ""),
           (CLASSES + r".glf\OpenWithProgids", PROGID),
           (CLASSES + PROGID, ""),
           (CLASSES + PROGID + r"\shell\open\command", "")]


def load_backup(path):
    saved = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(saved, dict)
            or not isinstance(saved.get("installed_command"), str)
            or not saved["installed_command"]
            or not isinstance(saved.get("entries"), list)
            or len(saved["entries"]) != len(ENTRIES)
            or any(entry is not None and (not isinstance(entry, dict)
                   or "value" not in entry or not isinstance(entry.get("kind"), int))
                   for entry in saved["entries"])):
        raise ValueError("The registration backup is invalid; refusing to replace it.")
    return saved


def replace_backup(path, saved):
    """Publish new ownership metadata atomically, retaining the original undo data."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".association-", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(saved, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "status", "remove"))
    args = parser.parse_args(argv)
    if os.name != "nt":
        parser.error("Windows registration is only available on Windows")
    import winreg
    import ctypes

    root = Path(__file__).resolve().parents[1]
    launcher = root / "scripts" / "open_glyph.py"
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    backup = Path(os.environ["LOCALAPPDATA"]) / "Glyph" / "association-backup.json"
    command = f'"{pythonw}" -I "{launcher}" "%1"'

    def read(path, name, hive=winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, path) as key:
                value, kind = winreg.QueryValueEx(key, name)
                return {"value": value, "kind": kind}
        except FileNotFoundError:
            return None

    def write(path, name, value, kind=winreg.REG_SZ):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
            winreg.SetValueEx(key, name, 0, kind, value)

    def restore(path, name, before):
        if before is None:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
                    winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass
        else:
            write(path, name, before["value"], before["kind"])

    current = [read(path, name) for path, name in ENTRIES]
    # HKCR is the merged per-user/per-machine view. Checking HKCU alone can
    # silently override an inherited machine-wide association by creating HKCU.
    effective_extension = read(".glf", "", winreg.HKEY_CLASSES_ROOT)
    user_choice = read(r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.glf\UserChoice", "ProgId")
    if args.action == "status":
        print(json.dumps({"extension": current[0], "effective_extension": effective_extension,
                          "command": current[3], "user_choice": user_choice}, indent=2))
        return 0
    if args.action == "install":
        if current[0] and current[0]["value"] not in ("", PROGID):
            raise ValueError(".glf already belongs to another application; choose Glyph through Windows Open with.")
        if effective_extension and effective_extension["value"] not in ("", PROGID):
            raise ValueError("The effective .glf association belongs to another application; choose Glyph through Windows Open with.")
        if user_choice and user_choice["value"] != PROGID:
            raise ValueError("Windows has an existing user choice; select Glyph through Open with instead of overriding it.")
        if not pythonw.is_file() or not launcher.is_file() or not (root / "reader" / "__main__.py").is_file():
            raise ValueError("Build the reader and ensure Python is installed before registration.")
        saved = load_backup(backup) if backup.exists() else None
        if saved is not None:
            previously_installed = [{"value": value, "kind": winreg.REG_SZ} for value in
                                    [PROGID, "", "Glyph creation", saved["installed_command"]]]
            # Removal retains the backup. Its fully restored original snapshot
            # is also a valid baseline for a later installation.
            if current != previously_installed and current != saved["entries"]:
                raise ValueError("The registration has changed; refusing to replace unowned values.")
        elif current[3] and current[3]["value"] != command:
            raise ValueError("An untracked Glyph command already exists; refusing to replace it.")
        backup.parent.mkdir(parents=True, exist_ok=True)
        created_backup = saved is None
        if created_backup:
            saved = {"entries": current, "installed_command": command}
            with backup.open("x", encoding="utf-8") as stream:
                json.dump(saved, stream, indent=2)
        values = [PROGID, "", "Glyph creation", command]
        attempted = []
        try:
            for index, ((path, name), value) in enumerate(zip(ENTRIES, values)):
                attempted.append(index)
                write(path, name, value)
            if not created_backup:
                updated = dict(saved)
                updated["installed_command"] = command
                replace_backup(backup, updated)
        except (OSError, ValueError):
            # Best-effort rollback of values still equal to what we attempted
            # to install. Never replace a concurrently changed third-party value.
            for index in reversed(attempted):
                path, name = ENTRIES[index]
                if read(path, name) == {"value": values[index], "kind": winreg.REG_SZ}:
                    restore(path, name, current[index])
            if created_backup:
                backup.unlink()
            raise
        print("Registered .glf for the current user. Double-click a Glyph to open its reader.")
    else:
        saved = load_backup(backup)
        if not current[3] or current[3]["value"] != saved["installed_command"]:
            raise ValueError("The registered command has changed; refusing to alter someone else's registration.")
        for (path, name), before, now, installed in zip(ENTRIES, saved["entries"], current,
                                                       [PROGID, "", "Glyph creation", saved["installed_command"]]):
            if not now or now["value"] != installed:
                continue
            restore(path, name, before)
        print("Restored values still owned by this reader. Backup retained.")
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as exc:
        print(f"Glyph registration: {exc}", file=sys.stderr)
        raise SystemExit(2)

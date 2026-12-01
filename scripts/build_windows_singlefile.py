"""Build one Windows EXE containing the existing verified portable reader.

The recipient launches the EXE; it prepares a verified per-user local copy.
Building it performs no install, association change, download, authentication
or generation; ordinary opening retains the reader's existing realization flow.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import build_windows_package as portable

MAX_FILES = 256
MAX_ARCHIVE_BYTES = 32 * 1024 * 1024
MAX_EXPANDED_BYTES = 96 * 1024 * 1024
BOOTSTRAP_SOURCE = "packaging/windows/GlyphBootstrap.cs"


def safe_name(name):
    if type(name) is not str or not name or "\\" in name or ":" in name:
        return False
    path = PurePosixPath(name)
    if path.is_absolute() or str(path) != name:
        return False
    for part in name.split("/"):
        stem = part.split(".")[0].upper()
        if (part in ("", ".", "..") or part.endswith((".", " "))
                or any(ord(char) < 32 or char in '<>"|?*' for char in part)
                or stem in {"CON", "PRN", "AUX", "NUL"}
                or re.fullmatch(r"(?:COM|LPT)[1-9\u00b9\u00b2\u00b3]", stem)):
            return False
    return True


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def plain_inventory(directory):
    """Reject redirected ancestry before reading manifest or payload bytes."""
    directory = Path(directory).absolute()
    for ancestor in (*reversed(directory.parents), directory):
        attributes = ancestor.lstat()
        if stat.S_ISLNK(attributes.st_mode) or getattr(attributes, "st_file_attributes", 0) & 0x400:
            raise ValueError("Portable package must not contain redirected ancestry.")
    files, folders, pending, count = set(), set(), [directory], 0
    while pending:
        folder = pending.pop()
        with os.scandir(folder) as entries:
            for entry in entries:
                count += 1
                if count > MAX_FILES * 4:
                    raise ValueError("Portable package contains too many entries.")
                attributes = entry.stat(follow_symlinks=False)
                if stat.S_ISLNK(attributes.st_mode) or getattr(attributes, "st_file_attributes", 0) & 0x400:
                    raise ValueError("Portable package must not contain redirected paths.")
                path = Path(entry.path)
                relative = path.relative_to(directory).as_posix()
                if not safe_name(relative):
                    raise ValueError("Portable package contains an invalid path.")
                if stat.S_ISDIR(attributes.st_mode):
                    folders.add(relative)
                    pending.append(path)
                elif stat.S_ISREG(attributes.st_mode):
                    files.add(relative)
                else:
                    raise ValueError("Portable package members must be regular files.")
    return files, folders


def inspect_payload(directory, archive):
    """Freeze the exact manifest and file index; reject unexpected staged bytes."""
    directory, archive = Path(directory), Path(archive)
    actual, folders = plain_inventory(directory)
    manifest_raw = portable.regular_bytes(directory / "PACKAGE.json", 1024 * 1024)
    manifest = json.loads(manifest_raw)
    if manifest.get("kind") != "glyph-portable-windows-opener" or manifest.get("entrypoint") != "Glyph.exe":
        raise ValueError("Single-file input must be a portable Glyph package.")
    declared = manifest.get("files")
    if (type(declared) is not dict or not 0 < len(declared) < MAX_FILES or "Glyph.exe" not in declared
            or any(type(name) is not str or name.casefold() == "package.json" for name in declared)):
        raise ValueError("Portable package file index is invalid.")
    index = dict(declared)
    index["PACKAGE.json"] = {"bytes": len(manifest_raw), "sha256": sha(manifest_raw)}
    folded, total = set(), 0
    for name, entry in index.items():
        if (not safe_name(name) or name.casefold() in folded or type(entry) is not dict
                or set(entry) != {"bytes", "sha256"} or type(entry["bytes"]) is not int
                or not 0 <= entry["bytes"] <= MAX_EXPANDED_BYTES
                or type(entry["sha256"]) is not str or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])):
            raise ValueError("Portable package contains an invalid indexed path or digest.")
        folded.add(name.casefold())
        total += entry["bytes"]
        if total > MAX_EXPANDED_BYTES:
            raise ValueError("Portable package exceeds the expanded size limit.")
        data = portable.regular_bytes(directory / name, entry["bytes"])
        if len(data) != entry["bytes"] or sha(data) != entry["sha256"]:
            raise ValueError("Portable package bytes do not match its manifest.")
    expected_folders = {parent.as_posix() for name in index for parent in PurePosixPath(name).parents
                        if parent.as_posix() != "."}
    if actual != set(index) or folders != expected_folders:
        raise ValueError("Portable package contains missing or extra files/folders.")
    raw = portable.regular_bytes(archive, MAX_ARCHIVE_BYTES)
    root_name = directory.name
    if not safe_name(root_name) or "/" in root_name:
        raise ValueError("Portable package root name is invalid.")
    with zipfile.ZipFile(archive) as package_zip:
        entries = package_zip.infolist()
        if len(entries) != len(index):
            raise ValueError("Portable archive file count does not match.")
        seen = set()
        for member in entries:
            prefix = root_name + "/"
            relative = member.filename[len(prefix):] if member.filename.startswith(prefix) else ""
            if (member.is_dir() or not safe_name(relative) or relative not in index
                    or relative.casefold() in seen or stat.S_ISLNK(member.external_attr >> 16)
                    or member.file_size != index[relative]["bytes"]):
                raise ValueError("Portable archive contains an unsupported member.")
            seen.add(relative.casefold())
            with package_zip.open(member) as source:
                data = source.read(index[relative]["bytes"] + 1)
            if len(data) != index[relative]["bytes"] or sha(data) != index[relative]["sha256"]:
                raise ValueError("Portable archive bytes do not match its manifest.")
    return {"root_name": root_name, "archive_bytes": len(raw), "archive_sha256": sha(raw),
            "manifest_sha256": sha(manifest_raw), "files": index, "expanded_bytes": total}


def payload_source(payload):
    quote = lambda value: json.dumps(value, ensure_ascii=True)
    rows = ["internal static class GlyphPayload {",
            f"internal const long ArchiveBytes = {payload['archive_bytes']}L;",
            f"internal const string ArchiveSha256 = {quote(payload['archive_sha256'])};",
            f"internal const string ManifestSha256 = {quote(payload['manifest_sha256'])};",
            f"internal const string RootName = {quote(payload['root_name'])};",
            "internal static readonly PayloadFile[] Files = new PayloadFile[] {"]
    for name, entry in sorted(payload["files"].items()):
        rows.append(f"new PayloadFile({quote(name)}, {entry['bytes']}L, {quote(entry['sha256'])}),")
    return ("\n".join(rows) + "\n};\n}\n").encode("utf-8")


def compile_bootstrap(directory, archive, output, generated_source, *, compiler=None, root=ROOT):
    """Compile a new wrapper around an already-built and fully verified package."""
    root, output, generated_source = Path(root).resolve(), Path(output).absolute(), Path(generated_source).absolute()
    if output.exists() or output.is_symlink() or generated_source.exists() or generated_source.is_symlink():
        raise ValueError("Bootstrap output and generated source must use new paths.")
    source_path = root / BOOTSTRAP_SOURCE
    source = portable.regular_bytes(source_path, 2 * 1024 * 1024)
    payload = inspect_payload(directory, archive)
    csc = portable.compiler_path(compiler)
    generated = payload_source(payload)
    with generated_source.open("xb") as stream:
        stream.write(generated)
    # Reserve the output before the compiler writes; never replace a prior EXE.
    with output.open("xb"):
        pass
    command = [str(csc), "/nologo", "/target:winexe", "/platform:x64", "/optimize+",
               "/reference:System.Windows.Forms.dll", "/reference:System.IO.Compression.dll",
               "/out:" + str(output), "/resource:" + str(Path(archive).resolve()) + ",Glyph.Payload.zip",
               str(source_path), str(generated_source)]
    completed = subprocess.run(command, capture_output=True, timeout=60,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if completed.returncode or not output.is_file() or output.stat().st_size == 0:
        raise ValueError("Single-file bootstrap compilation failed: " + completed.stdout.decode("utf-8", errors="replace")[:2000])
    if (portable.regular_bytes(source_path, 2 * 1024 * 1024) != source
            or portable.regular_bytes(generated_source, 2 * 1024 * 1024) != generated
            or inspect_payload(directory, archive) != payload):
        raise ValueError("Single-file source or payload changed during compilation; retain the incomplete build and rebuild.")
    result = {"schema_version": 1, "kind": "glyph-single-file-windows-opener", "target": "Windows 10/11 x64",
              "executable": str(output), "executable_bytes": output.stat().st_size,
              "executable_sha256": sha(output.read_bytes()), "payload_directory": str(Path(directory).resolve()),
              "payload_archive": str(Path(archive).resolve()), "embedded_resource": "Glyph.Payload.zip",
              "payload": payload, "bootstrap_source_sha256": sha(source),
              "generated_source_sha256": sha(generated_source.read_bytes()),
              "compiler_sha256": sha(portable.regular_bytes(csc, MAX_ARCHIVE_BYTES)),
              "cache": "%LOCALAPPDATA%/Glyph/packages/<manifest-sha256>/copy-<identity>",
              "default_state": "<cache-root>/state/<manifest-sha256>/<copy-identity>/reader",
              "developer_cache_override": "--cache-dir PATH (explicit, removed before inner launch)",
              "limits": ["Unsigned local experimental build; integrity checks are not publisher authentication",
                         "Requires Windows .NET Framework 4.5+; runtime files are extracted automatically",
                         "No hostile same-user process isolation or protection against post-verification replacement",
                         "Damaged and incomplete copies are preserved; automatic sibling repair has bounded capacity",
                         "No account, Codex installation, Blender installation or model is bundled",
                         "Moving the same EXE/cache reuses a verified copy and its history; repairing uses separate state and preserves earlier history",
                         "An explicit developer --state-dir override can intentionally reuse another reader store"]}
    return result


def build_singlefile(runtime_zip, output, work_dir, *, samples=(), compiler=None, root=ROOT):
    output, work_dir, root = Path(output).absolute(), Path(work_dir).absolute(), Path(root).resolve()
    if (output.exists() or output.is_symlink() or work_dir.exists() or work_dir.is_symlink()
            or output.is_relative_to(work_dir)):
        raise ValueError("Single-file output and work directory must be new separate paths.")
    source_files = (BOOTSTRAP_SOURCE, "scripts/build_windows_singlefile.py")
    frozen = {name: portable.regular_bytes(root / name, 2 * 1024 * 1024) for name in source_files}
    work_dir.mkdir()
    directory, archive = work_dir / "Glyph-Windows-x64", work_dir / "Glyph-Windows-x64.zip"
    portable.build_package(runtime_zip, directory, archive, samples=samples, compiler=compiler, root=root)
    result = compile_bootstrap(directory, archive, output, work_dir / "GlyphPayload.cs", compiler=compiler, root=root)
    if any(portable.regular_bytes(root / name, 2 * 1024 * 1024) != raw for name, raw in frozen.items()):
        raise ValueError("Single-file build sources changed; retain the incomplete build and rebuild.")
    result["source_sha256"] = {name: sha(raw) for name, raw in frozen.items()}
    with (work_dir / "SINGLEFILE.json").open("x", encoding="utf-8", newline="\n") as target:
        json.dump(result, target, ensure_ascii=False, sort_keys=True, indent=2)
        target.write("\n")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-zip", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--sample", action="append", default=[], type=Path)
    parser.add_argument("--compiler", type=Path)
    args = parser.parse_args(argv)
    try:
        result = build_singlefile(args.runtime_zip, args.output, args.work_dir,
                                  samples=args.sample, compiler=args.compiler)
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.TimeoutExpired) as exc:
        print("Single-file build failed: " + str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

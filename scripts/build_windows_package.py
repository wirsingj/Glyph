"""Build a portable Windows x64 opener from explicit sources and pinned Python.

Build-time requirements: Python 3.10+, Windows .NET Framework csc, and the
official CPython embeddable ZIP specified below. No system installation,
association mutation, account copying or generation occurs during this build.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PYTHON_VERSION = "3.15.2"
RUNTIME_URL = "https://www.python.org/ftp/python/3.15.2/python-3.15.2-embed-amd64.zip"
RUNTIME_SHA256 = "d012f3aa29cf07436dae8aea1fec0fd195c2612a0b059b1f915ae0afb9ad1f62"
RELEASE_URL = "https://www.python.org/downloads/release/python-3152/"
MAX_RUNTIME_BYTES = 32 * 1024 * 1024
MAX_EXPANDED_BYTES = 96 * 1024 * 1024
APP_FILES = (
    "glyph/__init__.py", "glyph/__main__.py", "glyph/codec.py", "glyph/inspection.py",
    "glyph/interpreter.py", "glyph/neural_state.py", "glyph/work_state.py",
    "reader/__init__.py", "reader/__main__.py", "reader/agent.py", "reader/server.py",
    "reader/state.py", "reader/readiness.py", "reader/capabilities.py", "reader/codex_worker.py", "reader/film_plan.py", "reader/blender_film.py",
    "reader/web/index.html", "reader/web/app.js", "reader/web/style.css",
    "scripts/open_glyph.py", "scripts/start_reader.py", "scripts/start_worker.py",
)
SUPPORT_FILES = ("packaging/windows/GlyphLauncher.cs", "packaging/windows/preflight.py", "packaging/windows/OPEN.txt",
                 "scripts/build_windows_package.py")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def regular_bytes(path, maximum):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > maximum:
        raise ValueError("Package inputs must be bounded regular files.")
    with path.open("rb") as source:
        raw = source.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError("Package input exceeds its size limit.")
    return raw


def source_inputs(root=ROOT):
    root = Path(root).resolve()
    result = {}
    for name in APP_FILES + SUPPORT_FILES:
        path = root / name
        if not path.resolve().is_relative_to(root):
            raise ValueError("A package source escapes its repository.")
        result[name] = regular_bytes(path, 2 * 1024 * 1024)
    return result


def runtime_members(runtime_zip):
    raw = regular_bytes(runtime_zip, MAX_RUNTIME_BYTES)
    if digest(raw) != RUNTIME_SHA256:
        raise ValueError("The runtime ZIP does not match the pinned official SHA-256.")
    members = {}
    total = 0
    with zipfile.ZipFile(runtime_zip) as archive:
        for member in archive.infolist():
            name = PurePosixPath(member.filename)
            mode = member.external_attr >> 16
            if (member.is_dir() or len(name.parts) != 1 or name.is_absolute()
                    or "\\" in member.filename or ":" in member.filename
                    or member.filename in (".", "..") or stat.S_ISLNK(mode)
                    or member.filename.casefold() in {key.casefold() for key in members}):
                raise ValueError("The runtime archive has an unsupported member.")
            total += member.file_size
            if total > MAX_EXPANDED_BYTES or len(members) >= 128:
                raise ValueError("The runtime archive exceeds package limits.")
            members[member.filename] = archive.read(member)
    required = {"python.exe", "pythonw.exe", "python315.dll", "python315.zip", "python315._pth", "LICENSE.txt"}
    if not required.issubset(members):
        raise ValueError("The runtime archive lacks required files or notices.")
    return members


def compiler_path(explicit=None):
    if explicit:
        candidate = Path(explicit)
    else:
        candidate = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    if candidate.is_symlink() or not candidate.is_file():
        raise ValueError("Windows .NET Framework csc.exe is required to build the native launcher.")
    return candidate.resolve()


def sample_inputs(samples, root=ROOT):
    root = Path(root).resolve()
    result = {}
    for value in samples:
        if Path(value).is_symlink():
            raise ValueError("Bundled samples must be regular files, not symlinks.")
        path = Path(value).resolve()
        if not path.is_relative_to(root / "examples") or path.suffix.lower() != ".glf":
            raise ValueError("Bundled samples must be explicitly selected public examples/*.glf files.")
        name = path.name
        if name.casefold() in {key.casefold() for key in result}:
            raise ValueError("Bundled sample names collide.")
        result[name] = regular_bytes(path, 1024 * 1024 + 41)
    return result


def build_package(runtime_zip, output, archive_path=None, *, samples=(), compiler=None, root=ROOT):
    root, output = Path(root).resolve(), Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise ValueError("Package output must be a new directory.")
    archive_path = Path(archive_path).absolute() if archive_path else None
    if archive_path and (archive_path.exists() or archive_path.is_symlink() or archive_path.is_relative_to(output)):
        raise ValueError("Archive must be a new path outside the package directory.")
    sources, runtime, selected = source_inputs(root), runtime_members(runtime_zip), sample_inputs(samples, root)
    csc = compiler_path(compiler)
    output.mkdir()

    def put(name, raw):
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as target:
            target.write(raw)

    for name, raw in runtime.items():
        put("runtime/" + name, raw)
    for name in APP_FILES:
        put("app/" + name, sources[name])
    put("app/scripts/package_preflight.py", sources["packaging/windows/preflight.py"])
    put("OPEN.txt", sources["packaging/windows/OPEN.txt"])
    for name, raw in selected.items():
        put("samples/" + name, raw)
    # Compile only trusted project code; no source from a Glyph is executed.
    compiled = subprocess.run([str(csc), "/nologo", "/target:winexe", "/platform:x64", "/optimize+",
        "/reference:System.Windows.Forms.dll", "/out:" + str(output / "Glyph.exe"),
        str(root / "packaging/windows/GlyphLauncher.cs")], capture_output=True, timeout=60,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if compiled.returncode or not (output / "Glyph.exe").is_file():
        raise ValueError("Native launcher compilation failed: " + compiled.stdout.decode("utf-8", errors="replace")[:2000])
    if source_inputs(root) != sources:
        raise ValueError("A package source changed during the build; retain this incomplete directory and build again from stable inputs.")
    files = {path.relative_to(output).as_posix(): {"bytes": path.stat().st_size, "sha256": digest(path.read_bytes())}
             for path in sorted(output.rglob("*")) if path.is_file()}
    package = {"schema_version": 1, "kind": "glyph-portable-windows-opener", "target": "Windows 10/11 x64",
        "entrypoint": "Glyph.exe", "runtime": {"version": PYTHON_VERSION, "url": RUNTIME_URL,
            "sha256": RUNTIME_SHA256, "release": RELEASE_URL, "license": "runtime/LICENSE.txt"},
        "compiler_sha256": digest(regular_bytes(csc, MAX_RUNTIME_BYTES)),
        "source_sha256": {name: digest(raw) for name, raw in sources.items()}, "files": files,
        "recipient_requirements": ["Windows .NET Framework 4.x", "A browser for the local reader view",
            "A capable agent for fresh realization; current adapter needs the recipient's own Codex installation/authentication",
            "Compatible Blender for the bounded video adapter"],
        "excluded": ["Credentials and accounts", "Codex", "Blender", "Models", "Private source media", "Development checkout"],
        "limits": ["Unsigned local experimental build; no release/signing or universal portability claim",
            "No model is bundled; successful inspection is not fresh realization",
            "Build recipe is repeatable; native compiler bytes may vary across builds",
            "Glyph distribution license remains an owner decision"]}
    put("PACKAGE.json", json.dumps(package, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8"))
    result = {"directory": str(output), "package_sha256": digest((output / "PACKAGE.json").read_bytes()),
              "files": len(files) + 1, "bytes": sum(item["bytes"] for item in files.values()) + (output / "PACKAGE.json").stat().st_size}
    if archive_path:
        with archive_path.open("xb") as target, zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in sorted(output.rglob("*")):
                if path.is_file():
                    archive.write(path, output.name + "/" + path.relative_to(output).as_posix())
        result.update(archive=str(archive_path), archive_sha256=digest(archive_path.read_bytes()), archive_bytes=archive_path.stat().st_size)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-zip", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--sample", type=Path, action="append", default=[])
    parser.add_argument("--compiler", type=Path)
    args = parser.parse_args(argv)
    try:
        result = build_package(args.runtime_zip, args.output, args.archive, samples=args.sample, compiler=args.compiler)
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.SubprocessError) as error:
        print(f"build_windows_package: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

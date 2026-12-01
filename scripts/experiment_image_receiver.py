"""One fixed image attempt from an isolated Glyph or exact text recipient input.

This is a trusted experiment adapter, not an OS isolation/security boundary.
The supervising process reads only the selected input, decoder and frozen code;
the fresh model receives the derived request, never source pixels or rubric.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from glyph.codec import MAX_FILE_BYTES
from reader.codex_worker import JOB_TIMEOUT, WorkerError, run_generation
from reader.server import atomic_write, read_bounded


CLI_VERSION = "codex-cli 0.171.0-alpha.13.2"
EXEC_OPTIONS = ["--ignore-user-config", "--ignore-rules", "--strict-config", "--model", "gpt-6-astra"]
CONFIG = ["model_reasoning_effort=\"low\"", "service_tier=\"default\"", "project_doc_max_bytes=0",
          "skills.include_instructions=false", "skills.bundled.enabled=false", "developer_instructions=\"\"",
          "web_search=\"disabled\""]
DISABLED = ["shell_tool", "plugins", "apps", "hooks", "browser_use", "browser_use_external",
            "computer_use", "memories", "multi_agent", "multi_agent_v2", "view_image", "skill_search"]
ENABLED = ["image_generation", "skip_host_skill_discovery", "omit_skill_descriptions"]
DEPENDENCIES = ["scripts/experiment_image_receiver.py", "reader/codex_worker.py", "reader/server.py",
                "reader/state.py", "reader/readiness.py", "reader/capabilities.py", "reader/agent.py", "reader/film_plan.py", "reader/__init__.py",
                "glyph/__init__.py", "glyph/codec.py", "glyph/interpreter.py", "glyph/work_state.py"]
ENVIRONMENT = {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "PATHEXT", "USERPROFILE", "HOMEDRIVE",
               "HOMEPATH", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "PROGRAMFILES", "PROGRAMFILES(X86)",
               "PROGRAMDATA", "COMMONPROGRAMFILES", "PROCESSOR_ARCHITECTURE", "OS", "NUMBER_OF_PROCESSORS",
               "USERNAME", "USERDOMAIN", "CODEX_HOME"}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def file_hash(path):
    hasher = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def descriptor(codex):
    return {"schema_version": 1, "adapter": "glyph-fixed-image-receiver-1", "cli_version": CLI_VERSION,
            "codex_binary_sha256": file_hash(codex), "exec_options": EXEC_OPTIONS, "config": CONFIG,
            "disabled_features": DISABLED, "enabled_features": ENABLED, "no_daemon": True,
            "timeout_seconds": JOB_TIMEOUT, "attempts": 1, "python_version": sys.version.split()[0],
            "dependency_sha256": {name: file_hash(ROOT / name) for name in DEPENDENCIES},
            "environment_allowlist": sorted(ENVIRONMENT),
            "isolation_limit": "Fresh process, external working directory, selected input only and requested instruction/tool restrictions; not an OS isolation guarantee.",
            "tool_evidence_limit": "CLI completion and fresh thread-local PNG; JSONL may omit image-tool arguments and cannot certify exact forwarding or semantic fidelity."}


def command_prefix(command):
    result = list(command) + ["--no-daemon"]
    for value in CONFIG:
        result += ["-c", value]
    for feature in DISABLED:
        result += ["--disable", feature]
    for feature in ENABLED:
        result += ["--enable", feature]
    return result


def child_environment():
    return {key: value for key, value in os.environ.items() if key.upper() in ENVIRONMENT}


def selected_file(path, limit):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise WorkerError("Recipient input must be a regular file.")
    return read_bounded(path, limit)


def run_trial(*, source, mode, portable_reader, expected_request_sha256, frozen_descriptor,
              work_root, trial_id, command, generated_root=None, expected_reader_sha256=None):
    work_root = Path(work_root).resolve()
    if work_root == ROOT or ROOT in work_root.parents:
        raise WorkerError("The receiver working root must be outside the project checkout.")
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", trial_id) is None:
        raise WorkerError("Use a simple opaque trial identifier.")
    if re.fullmatch(r"[0-9a-f]{64}", expected_request_sha256) is None:
        raise WorkerError("A frozen expected request SHA-256 is required.")
    work_root.mkdir(parents=True, exist_ok=True)
    directory = work_root / trial_id
    directory.mkdir()  # Never overwrite/retry an existing attempted trial.
    started = time.monotonic()
    report = {"schema_version": 1, "trial_id": trial_id, "input_mode": mode, "status": "failed",
              "started_at": time.time(), "generation_attempts": 0, "error": None}
    env = child_environment()
    try:
        current = descriptor(command[0])
        if frozen_descriptor != current:
            raise WorkerError("The fixed adapter or runtime changed after freezing its descriptor.")
        descriptor_raw = json.dumps(current, sort_keys=True, ensure_ascii=False).encode("utf-8")
        atomic_write(directory / "adapter.json", descriptor_raw)
        report["adapter_sha256"] = digest(descriptor_raw)
        version = subprocess.run(list(command) + ["--version"], cwd=directory, env=env,
                                 capture_output=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if version.returncode or version.stdout.decode("utf-8").strip() != CLI_VERSION:
            raise WorkerError("The installed CLI does not match the frozen receiver version.")
        auth = subprocess.run(list(command) + ["login", "status"], cwd=directory, env=env,
                              capture_output=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if auth.returncode:
            raise WorkerError("The existing local CLI authentication is unavailable.")
        report["cli_version"] = CLI_VERSION
        report["environment_keys"] = sorted(env)
        request_path = directory / "request.txt"
        if mode == "glyph":
            if portable_reader is None:
                raise WorkerError("A frozen portable reader is required for a Glyph input.")
            incoming = selected_file(source, MAX_FILE_BYTES)
            decoder = selected_file(portable_reader, 2 * 1024 * 1024)
            if digest(decoder) != expected_reader_sha256:
                raise WorkerError("The portable reader does not match its frozen SHA-256.")
            artifact_path, decoder_path = directory / "creation.glf", directory / "reader.pyz"
            atomic_write(artifact_path, incoming)
            atomic_write(decoder_path, decoder)
            decode_command = [sys.executable, "-I", str(decoder_path), "run", str(artifact_path),
                              "--as", "image", "--output", str(request_path)]
            decoded = subprocess.run(decode_command, cwd=directory, env=env, capture_output=True, timeout=15,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            atomic_write(directory / "decoder.stdout.log", decoded.stdout)
            atomic_write(directory / "decoder.stderr.log", decoded.stderr)
            report.update(decoder_sha256=digest(decoder), decode_returncode=decoded.returncode,
                          decoder_command=decode_command, input_sha256=digest(incoming))
            if decoded.returncode:
                raise WorkerError("The frozen portable reader could not decode the selected input.")
        elif mode == "text":
            incoming = selected_file(source, 4 * MAX_FILE_BYTES)
            atomic_write(request_path, incoming)
            report["input_sha256"] = digest(incoming)
        else:
            raise WorkerError("Unsupported recipient input mode.")
        request_raw = read_bounded(request_path, 4 * MAX_FILE_BYTES)
        request = request_raw.decode("utf-8", errors="strict")
        if not request.strip() or "\0" in request or digest(request_raw) != expected_request_sha256:
            raise WorkerError("The actual recipient request does not match its frozen UTF-8 input.")
        report["request_sha256"] = digest(request_raw)
        report["generation_attempts"] = 1
        images = Path(generated_root) if generated_root else Path(env.get("CODEX_HOME", str(Path.home() / ".codex"))) / "generated_images"
        raw = run_generation(command_prefix(command), directory / "codex", request, images,
                             timeout=JOB_TIMEOUT, exec_options=EXEC_OPTIONS, env=env)
        if read_bounded(request_path, 4 * MAX_FILE_BYTES) != request_raw:
            raise WorkerError("The isolated request changed during generation.")
        if mode == "glyph" and read_bounded(artifact_path, MAX_FILE_BYTES) != incoming:
            raise WorkerError("The isolated Glyph changed during generation.")
        atomic_write(directory / "result.png", raw)
        report.update(status="completed", result_sha256=digest(raw), result_bytes=len(raw),
                      tool_evidence_limit=current["tool_evidence_limit"], isolation_limit=current["isolation_limit"])
    except (OSError, ValueError, WorkerError, subprocess.SubprocessError) as exc:
        report["error"] = str(exc)[:1600] or type(exc).__name__
    finally:
        report.update(finished_at=time.time(), elapsed_seconds=time.monotonic() - started)
        atomic_write(directory / "receipt.json", json.dumps(report, indent=2, ensure_ascii=False).encode("utf-8"))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    describe = commands.add_parser("describe")
    describe.add_argument("--output", type=Path, required=True)
    run = commands.add_parser("run")
    inputs = run.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--glyph", type=Path)
    inputs.add_argument("--request", type=Path)
    run.add_argument("--reader", type=Path)
    run.add_argument("--reader-sha256")
    run.add_argument("--request-sha256", required=True)
    run.add_argument("--descriptor", type=Path, required=True)
    run.add_argument("--work-root", type=Path, required=True)
    run.add_argument("--trial-id", required=True)
    args = parser.parse_args(argv)
    try:
        codex = args.codex.resolve() if args.codex else Path(shutil.which("codex") or "codex").resolve()
        if args.action == "describe":
            with args.output.open("x", encoding="utf-8") as target:
                json.dump(descriptor(codex), target, sort_keys=True, indent=2)
            return 0
        frozen = json.loads(selected_file(args.descriptor, 65536))
        result = run_trial(source=args.glyph or args.request, mode="glyph" if args.glyph else "text",
                           portable_reader=args.reader, expected_request_sha256=args.request_sha256,
                           expected_reader_sha256=args.reader_sha256, frozen_descriptor=frozen,
                           work_root=args.work_root, trial_id=args.trial_id, command=[str(codex)])
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result["status"] == "completed" else 2
    except (OSError, ValueError, WorkerError) as exc:
        print(f"experiment_image_receiver: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

"""One fixed fresh-agent text attempt from a frozen UTF-8 continuation request.

This experiment supervisor is not an OS isolation boundary. A caller opening a
Glyph must separately retain the frozen decoder, file and actual decoded request.
Only this selected request is supplied as task data to the generation process.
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

from reader.codex_worker import WorkerError, run_generation
from reader.server import atomic_write, read_bounded
from scripts.neural_dependencies import local_sources


CLI_VERSION = "codex-cli 0.171.0-alpha.13.2"
TIMEOUT_SECONDS = 180
MAX_REQUEST_BYTES = 4 * 1024 * 1024
EXEC_OPTIONS = ["--ignore-user-config", "--ignore-rules", "--strict-config", "--model", "gpt-6-astra"]
CONFIG = ["model_reasoning_effort=\"low\"", "service_tier=\"default\"", "project_doc_max_bytes=0",
          "skills.include_instructions=false", "skills.bundled.enabled=false", "developer_instructions=\"\"",
          "web_search=\"disabled\""]
DISABLED = ["shell_tool", "plugins", "apps", "hooks", "browser_use", "browser_use_external",
            "computer_use", "memories", "multi_agent", "multi_agent_v2", "view_image", "skill_search",
            "image_generation"]
ENABLED = ["skip_host_skill_discovery", "omit_skill_descriptions"]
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
    sources = local_sources(ROOT, ["scripts/experiment_text_receiver.py"])
    return {"schema_version": 1, "adapter": "glyph-fixed-text-receiver-1", "cli_version": CLI_VERSION,
            "codex_binary_sha256": file_hash(codex), "exec_options": EXEC_OPTIONS, "config": CONFIG,
            "disabled_features": DISABLED, "enabled_features": ENABLED, "no_daemon": True,
            "timeout_seconds": TIMEOUT_SECONDS, "attempts": 1, "python_version": sys.version.split()[0],
            "dependency_scope": "static-python-import-closure-v1",
            "dependency_sha256": {name: file_hash(ROOT / name) for name in sources},
            "environment_allowlist": sorted(ENVIRONMENT),
            "isolation_limit": "Fresh process, external working directory, selected request and requested instruction/tool restrictions; not an OS isolation guarantee or proof of every model-visible token.",
            "evidence_limit": "One completed CLI thread and validated text output establish delivery, not preserved meaning or cross-model portability."}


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


def run_trial(*, source, expected_request_sha256, frozen_descriptor, work_root, trial_id, command):
    work_root = Path(work_root).resolve()
    if work_root == ROOT or ROOT in work_root.parents:
        raise WorkerError("The receiver working root must be outside the project checkout.")
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", trial_id) is None:
        raise WorkerError("Use a simple opaque trial identifier.")
    if re.fullmatch(r"[0-9a-f]{64}", expected_request_sha256) is None:
        raise WorkerError("A frozen expected request SHA-256 is required.")
    work_root.mkdir(parents=True, exist_ok=True)
    directory = work_root / trial_id
    directory.mkdir()  # Exclusive: retries must not erase prior attempts.
    started = time.monotonic()
    report = {"schema_version": 1, "trial_id": trial_id, "status": "failed",
              "started_at": time.time(), "generation_attempts": 0, "error": None}
    env = child_environment()
    try:
        current = descriptor(command[0])
        if frozen_descriptor != current:
            raise WorkerError("The fixed adapter or runtime changed after freezing its descriptor.")
        descriptor_raw = json.dumps(current, sort_keys=True, ensure_ascii=False).encode("utf-8")
        atomic_write(directory / "adapter.json", descriptor_raw)
        report["adapter_sha256"] = digest(descriptor_raw)
        request_raw = selected_file(source, MAX_REQUEST_BYTES)
        atomic_write(directory / "request.txt", request_raw)
        request = request_raw.decode("utf-8", errors="strict")
        if not request.strip() or "\0" in request or digest(request_raw) != expected_request_sha256:
            raise WorkerError("The actual recipient request does not match its frozen UTF-8 input.")
        report["request_sha256"] = digest(request_raw)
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
        report["generation_attempts"] = 1
        raw = run_generation(command_prefix(command), directory / "codex", request, None,
                             timeout=TIMEOUT_SECONDS, kind="text", exec_options=EXEC_OPTIONS, env=env)
        if selected_file(directory / "request.txt", MAX_REQUEST_BYTES) != request_raw:
            raise WorkerError("The isolated request changed during generation.")
        if descriptor(command[0]) != current:
            raise WorkerError("The fixed adapter or runtime changed during generation.")
        generation = json.loads(read_bounded(directory / "codex" / "generation.json", 65536))
        atomic_write(directory / "result.md", raw)
        report.update(status="completed", result_sha256=digest(raw), result_bytes=len(raw),
                      thread_id=generation["thread_id"],
                      prompt_sha256=file_hash(directory / "codex" / "prompt.txt"),
                      evidence_limit=current["evidence_limit"], isolation_limit=current["isolation_limit"])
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
    run.add_argument("--request", type=Path, required=True)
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
        result = run_trial(source=args.request, expected_request_sha256=args.request_sha256,
                           frozen_descriptor=frozen, work_root=args.work_root,
                           trial_id=args.trial_id, command=[str(codex)])
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result["status"] == "completed" else 2
    except (OSError, ValueError, WorkerError) as exc:
        print(f"experiment_text_receiver: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

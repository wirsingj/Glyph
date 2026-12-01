"""Windows/open-with entry point; a user file-open requests a fresh realization."""

from pathlib import Path
import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import quote, urlsplit
import webbrowser


ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Glyph" / "reader"
MAX_GLF_BYTES = 1024 * 1024 + 41
AGENT_STARTUP_SECONDS = 20.0


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def connect():
    try:
        with (STATE / "connection.json").open("rb") as stream:
            raw = stream.read(8193)
        if len(raw) > 8192:
            return None
        info = json.loads(raw)
        url = info["url"]
        parsed = urlsplit(url)
        if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port or parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
            return None
        if not isinstance(info.get("token"), str) or not info["token"]:
            return None
        with HTTP.open(url.rstrip("/") + "/api/state", timeout=2) as response:
            raw = response.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            return None
        state = json.loads(raw)
        if state.get("token") != info.get("token"):
            return None
        return info
    except (OSError, ValueError, KeyError, TypeError, AttributeError, urllib.error.URLError):
        return None


def send_artifact(info, artifact, data, kind=None):
    headers = {"Content-Type": "application/octet-stream",
               "X-Glyph-Token": info["token"],
               "X-Filename": quote(artifact.name, safe="")}
    if kind is not None:
        headers["X-Glyph-Form"] = kind
    request = urllib.request.Request(
        info["url"].rstrip("/") + "/api/open", data=data, method="POST",
        headers=headers,
    )
    try:
        with HTTP.open(request, timeout=5) as response:
            raw = response.read(1024 * 1024 + 1)
    except urllib.error.HTTPError as exc:
        # An HTTP error can follow a partially accepted request. Keep bounded
        # diagnostics and never silently repeat a possibly billable dispatch.
        detail = ""
        with exc:
            body = exc.read(8193)
        if len(body) <= 8192:
            try:
                value = json.loads(body)
                if isinstance(value, dict) and isinstance(value.get("error"), str):
                    detail = ": " + value["error"][:2000]
            except (ValueError, UnicodeError):
                pass
        raise RuntimeError(
            f"The reader returned HTTP {exc.code}{detail}. The opening may have been "
            "partly accepted; inspect its history before opening again. No retry was sent."
        ) from exc
    if len(raw) > 1024 * 1024:
        raise RuntimeError("The reader returned an oversized opening response.")
    return json.loads(raw)


def read_state(info):
    with HTTP.open(info["url"].rstrip("/") + "/api/state", timeout=5) as response:
        raw = response.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise RuntimeError("The reader returned an oversized state response.")
    value = json.loads(raw)
    if not isinstance(value, dict) or value.get("token") != info["token"]:
        raise RuntimeError("The reader session changed while opening the file.")
    return value


def process_alive(pid):
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_uint32()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def worker_status():
    try:
        from reader.readiness import read_status_bytes
        status = json.loads(read_status_bytes(STATE / "codex-worker.json"))
        return status if isinstance(status, dict) else {}
    except (OSError, ValueError):
        return {}


def has_capable_agent(info, kind, profile=None):
    from reader.capabilities import supports_profile
    with HTTP.open(info["url"].rstrip("/") + "/api/state", timeout=2) as response:
        raw = response.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        return False
    state = json.loads(raw)
    local = worker_status()
    local_ready = local.get("registered") is True and local.get("status") in ("ready", "busy") \
        and process_alive(local.get("pid"))
    return state.get("token") == info["token"] and any(
        agent.get("online") and kind in agent.get("capabilities", [])
        and (supports_profile(agent, kind, profile) if profile is not None else agent.get("compatible") is not False)
        and (agent.get("id") != "codex-local" or local_ready)
        for agent in state.get("agents", []))


def ensure_local_agent(info, kind, profile=None):
    """Reuse a capable agent or start this checkout's bounded local adapter.

    Missing capability still opens the file; the reader explains that no fresh
    realization was made. This helper never opens or controls a window.
    """
    if kind not in ("image", "text", "video", "conversation"):
        return False
    deadline = time.monotonic() + AGENT_STARTUP_SECONDS
    try:
        if has_capable_agent(info, kind, profile):
            return True
        status = worker_status()
        updated = status.get("updated_at")
        alive = status.get("status") in ("starting", "ready", "busy") \
            and isinstance(updated, (int, float)) and 0 <= time.time() - updated < 45 \
            and process_alive(status.get("pid"))
        process = None
        if not alive:
            STATE.mkdir(parents=True, exist_ok=True)
            python = Path(sys.executable)
            if os.name == "nt":
                python = python.with_name("pythonw.exe")
            command = [str(python), "-I", "-B", str(ROOT / "scripts" / "start_worker.py"),
                       "--state-dir", str(STATE)]
            with (STATE / "codex-worker.log").open("ab") as log:
                process = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=log,
                                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        while time.monotonic() < deadline:
            if has_capable_agent(info, kind, profile):
                return True
            if process is not None and process.poll() is not None:
                # Another opener may already own the worker lock. Check once
                # more, then let the reader report missing capability honestly.
                return has_capable_agent(info, kind, profile)
            time.sleep(min(.1, max(0, deadline - time.monotonic())))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, urllib.error.URLError):
        pass
    return False


def show_reader(url, data):
    if not webbrowser.open(url):
        raise RuntimeError(f"The reader is running at {url}, but Windows could not open the browser.")
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / "last-open.json").write_text(json.dumps({
        "artifact_sha256": hashlib.sha256(data).hexdigest(),
        "reader_url": url, "browser_requested": True, "opened_at": time.time(),
    }), encoding="utf-8")


def show_error(message):
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, "Glyph reader", 0x10)
    elif sys.stderr:
        print(message, file=sys.stderr)


def opening_report(state, info, data, kind):
    identity = hashlib.sha256(data).hexdigest()
    creation = state.get("creation") or {}
    opening = state.get("open_outcome") or {}
    if (creation.get("id") != identity or creation.get("kind") != kind
            or opening.get("creation_id") != identity or opening.get("kind") != kind):
        raise RuntimeError("The reader selection changed; this opening cannot report another creation's result.")
    return {"schema_version": 1, "artifact_sha256": identity, "kind": kind,
            "reader_url": info["url"], "view_id": state.get("view_id"),
            "status": opening.get("status"), "message": opening.get("message"),
            "job_id": opening.get("job_id"), "browser_requested": False}


def wait_for_result(info, report, seconds):
    """Observe only the job created/reused by this explicit opening; never retry."""
    deadline = time.monotonic() + seconds
    while report.get("job_id"):
        state = read_state(info)
        creation = state.get("creation") or {}
        if (creation.get("id") != report["artifact_sha256"] or creation.get("kind") != report["kind"]
                or state.get("view_id") != report["view_id"]):
            raise RuntimeError("The reader selection changed while awaiting this opening.")
        job = next((job for job in state.get("history", []) if job.get("id") == report["job_id"]), None)
        if job is None:
            raise RuntimeError("The reader no longer reports this opening's job.")
        report["job_status"] = job["status"]
        if job["status"] in ("completed", "failed", "expired"):
            report.update(status=job["status"], error=job.get("error"), result=job.get("result"))
            report["message"] = ("A fresh realization completed for this opening." if job["status"] == "completed"
                                 else "This opening's realization did not complete; no retry was sent.")
            return report
        if time.monotonic() >= deadline:
            report.update(status="pending", message="The wait ended; the existing job was not retried or cancelled.")
            return report
        time.sleep(.2)
    return report


def main(argv=None):
    global STATE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--as", dest="kind", choices=("image", "video", "text", "conversation"))
    parser.add_argument("--state-dir", type=Path)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--no-worker", action="store_true", help="Do not start the local worker; existing agents can still be used.")
    parser.add_argument("--wait", type=float, default=0, help="Observe this opening's job for up to this many seconds, without retrying.")
    parser.add_argument("--report", type=Path, help="Exclusively write a structured opening/result receipt.")
    parser.add_argument("--export-request", type=Path, help="Prepare an exact handoff without starting any reader, agent or browser.")
    args = parser.parse_args(argv)
    previous_state = STATE
    report = {"schema_version": 1, "status": "failed", "browser_requested": False}
    report_stream = None
    try:
        if not 0 <= args.wait <= 1800:
            raise ValueError("Wait must be between zero and 1800 seconds.")
        if args.state_dir is not None:
            STATE = args.state_dir.resolve()
        # Reserve the receipt before starting work; never overwrite evidence/input.
        if args.report is not None:
            report_stream = args.report.open("x", encoding="utf-8", newline="\n")
        artifact = args.file.resolve(strict=True)
        if artifact.suffix.lower() != ".glf":
            raise ValueError("Choose a .glf creation.")
        if not artifact.is_file():
            raise ValueError("Choose a regular .glf file.")
        sys.path.insert(0, str(ROOT))
        from glyph import decode, available_forms, realization_request
        from glyph.codec import HEADER
        from glyph.inspection import inspect_file, probe_header
        from reader.capabilities import required_profile
        with artifact.open("rb") as stream:
            profile = probe_header(stream.read(HEADER.size))
            if profile.kind == "neural":
                # Distinguish a valid research profile from corruption or a
                # description file exceeding its much smaller bound. Validation
                # never loads a model, starts a worker, or changes associations.
                checked = inspect_file(artifact)
                if checked.header.kind != "neural":
                    raise ValueError("The Glyph changed while opening; open it again.")
                raise ValueError(
                    "This is a valid experimental neural-state Glyph. It needs a compatible neural receiver, "
                    "which this version of Glyph does not include. Open it with a reader that supports "
                    "this experimental profile. Your file is unchanged; no model or worker was started.")
            stream.seek(0)
            data = stream.read(MAX_GLF_BYTES + 1)
        if len(data) > MAX_GLF_BYTES:
            raise ValueError("This creation exceeds the first reader's size limit.")
        # Validate before starting or changing a live reader.
        records = decode(data)
        forms = available_forms(records)
        kind = args.kind or next(iter(forms))
        profile = required_profile(records, kind)
        # Profile and form validation happen before touching a live reader.
        request = realization_request(records, kind=kind)
        report.update(artifact_sha256=hashlib.sha256(data).hexdigest(), kind=kind)
        if args.export_request is not None:
            with args.export_request.open("x", encoding="utf-8", newline="\n") as target:
                target.write(request)
            report.update(status="request_exported", request_sha256=hashlib.sha256(request.encode()).hexdigest())
            return 0
        info = connect()
        if not info:
            STATE.mkdir(parents=True, exist_ok=True)
            python = Path(sys.executable)
            if os.name == "nt":
                python = python.with_name("pythonw.exe")
            command = [str(python), "-I", "-B", str(ROOT / "scripts" / "start_reader.py"), str(artifact),
                       "--state-dir", str(STATE), "--port", "0"]
            with (STATE / "reader.log").open("ab") as log:
                process = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=log,
                                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            report["started_reader_pid"] = process.pid
            for _ in range(80):
                info = connect()
                if info:
                    break
                if process.poll() is not None:
                    raise RuntimeError(f"The reader could not start. Details: {STATE / 'reader.log'}")
                time.sleep(0.1)
            if not info:
                raise RuntimeError(f"The reader did not become ready. Details: {STATE / 'reader.log'}")
        if not args.no_worker:
            ensure_local_agent(info, kind, profile=profile)
        state = send_artifact(info, artifact, data, kind=args.kind) if args.kind else send_artifact(info, artifact, data)
        if not args.no_browser:
            show_reader(info["url"], data)
        if args.no_browser or args.report is not None or args.wait:
            report.update(opening_report(state, info, data, kind), browser_requested=not args.no_browser)
            if report["status"] == "no_capable_agent":
                report["receiver"] = state.get("receiver")
                report["agent_detail"] = "No fresh realization was made. The reader shows connection readiness and offers Check again; captured state and the original file remain available."
            if args.wait:
                wait_for_result(info, report, args.wait)
                return 0 if report["status"] == "completed" else 2
        return 0
    except (OSError, ValueError, RuntimeError, urllib.error.URLError) as exc:
        report.update(status="failed", error=str(exc))
        if not args.no_browser:
            show_error(str(exc))
        return 1
    finally:
        if report_stream is not None:
            json.dump(report, report_stream, ensure_ascii=False, indent=2)
            report_stream.close()
        if args.no_browser and sys.stdout is not None:
            print(json.dumps(report, ensure_ascii=True))
        STATE = previous_state


if __name__ == "__main__":
    raise SystemExit(main())

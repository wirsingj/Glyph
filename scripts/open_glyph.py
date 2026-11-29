"""Windows/open-with entry point for the local reader; no rendering is implicit."""

from pathlib import Path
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


def send_artifact(info, artifact, data):
    request = urllib.request.Request(
        info["url"].rstrip("/") + "/api/open", data=data, method="POST",
        headers={"Content-Type": "application/octet-stream",
                 "X-Glyph-Token": info["token"],
                 "X-Filename": quote(artifact.name, safe="")},
    )
    with HTTP.open(request, timeout=5) as response:
        response.read(1024 * 1024 + 1)


def has_capable_agent(info, kind):
    with HTTP.open(info["url"].rstrip("/") + "/api/state", timeout=2) as response:
        raw = response.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        return False
    state = json.loads(raw)
    return state.get("token") == info["token"] and any(
        agent.get("online") and kind in agent.get("capabilities", [])
        for agent in state.get("agents", []))


def ensure_local_agent(info, kind):
    """Reuse a capable agent or start this checkout's verified image adapter.

    Missing capability still opens the file; the reader explains that no fresh
    realization was made. This helper never opens or controls a window.
    """
    if kind != "image":
        return False
    try:
        if has_capable_agent(info, kind):
            return True
        status_path = STATE / "codex-worker.json"
        status = {}
        if status_path.is_file():
            with status_path.open("rb") as stream:
                raw = stream.read(8193)
            if len(raw) <= 8192:
                status = json.loads(raw)
        alive = isinstance(status, dict) and status.get("status") in ("starting", "ready", "busy") \
            and time.time() - status.get("updated_at", 0) < 45
        process = None
        if not alive:
            STATE.mkdir(parents=True, exist_ok=True)
            python = Path(sys.executable)
            if os.name == "nt":
                python = python.with_name("pythonw.exe")
            command = [str(python), "-I", str(ROOT / "scripts" / "start_worker.py"),
                       "--state-dir", str(STATE)]
            with (STATE / "codex-worker.log").open("ab") as log:
                process = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=log,
                                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for _ in range(100):
            if has_capable_agent(info, kind):
                return True
            if process is not None and process.poll() is not None:
                # Another opener may already own the worker lock. Check once
                # more, then let the reader report missing capability honestly.
                return has_capable_agent(info, kind)
            time.sleep(.1)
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


def main():
    try:
        if len(sys.argv) != 2 or not sys.argv[1]:
            raise ValueError("Open a .glf file with Glyph reader, or pass its path to this launcher.")
        artifact = Path(sys.argv[1]).resolve(strict=True)
        if artifact.suffix.lower() != ".glf":
            raise ValueError("Choose a .glf creation.")
        with artifact.open("rb") as stream:
            data = stream.read(MAX_GLF_BYTES + 1)
        if len(data) > MAX_GLF_BYTES:
            raise ValueError("This creation exceeds the first reader's size limit.")
        # Validate before starting or changing a live reader.
        sys.path.insert(0, str(ROOT))
        from glyph import decode
        records = decode(data)
        kind = next(record.args[0] for record in records if record.op == "REALIZE")
        info = connect()
        if info:
            ensure_local_agent(info, kind)
            send_artifact(info, artifact, data)
            show_reader(info["url"], data)
            return 0

        STATE.mkdir(parents=True, exist_ok=True)
        python = Path(sys.executable)
        if os.name == "nt":
            python = python.with_name("pythonw.exe")
        command = [str(python), "-I", str(ROOT / "scripts" / "start_reader.py"), str(artifact),
                   "--state-dir", str(STATE), "--port", "0"]
        sample = ROOT / "examples" / "surfing-cat"
        known = sample / "surfing-cat.glf"
        preview = sample / "realized-01.png"
        if known.is_file() and preview.is_file() and hashlib.sha256(data).digest() == hashlib.sha256(known.read_bytes()).digest():
            command += ["--preview", str(preview)]
        with (STATE / "reader.log").open("ab") as log:
            process = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=log,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for _ in range(80):
            info = connect()
            if info:
                ensure_local_agent(info, kind)
                # Loading cached state starts the server; the user's file-open
                # action separately requests a fresh realization.
                send_artifact(info, artifact, data)
                show_reader(info["url"], data)
                return 0
            if process.poll() is not None:
                raise RuntimeError(f"The reader could not start. Details: {STATE / 'reader.log'}")
            time.sleep(0.1)
        raise RuntimeError(f"The reader did not become ready. Details: {STATE / 'reader.log'}")
    except (OSError, ValueError, RuntimeError, urllib.error.URLError) as exc:
        show_error(str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

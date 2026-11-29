"""Loopback-only reader. Artifacts describe creations; they never select OS actions.

All mutable job state belongs to this process. Agent clients use authenticated
HTTP, not direct state edits. A file lock prevents two servers owning one store.
Registered capabilities are agent declarations, not independent certification.
"""

import argparse
import base64
import binascii
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit
import webbrowser
import zlib

from glyph import GlyphError, decode, realization_request
from glyph.codec import MAX_FILE_BYTES


AGENT_TTL = 120
LEASE_SECONDS = 300
MAX_RESULT_BYTES = 32 * 1024 * 1024
MAX_TEXT_BYTES = 2 * 1024 * 1024
MAX_JSON_BYTES = (MAX_RESULT_BYTES * 4 // 3) + 8192
MAX_PENDING = 16
MAX_JOBS = 200
MAX_CREATIONS = 100
MAX_AGENTS = 32
KINDS = {"image", "text", "video", "conversation"}
DELIVERY_KINDS = {"image", "text", "conversation"}
IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z")
WEB_ROOT = Path(__file__).resolve().parent / "web"


class ReaderError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def atomic_write(path: Path, data: bytes) -> None:
    temporary = path.with_name(path.name + "." + secrets.token_hex(8) + ".tmp")
    try:
        with temporary.open("xb") as target:
            target.write(data)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def read_bounded(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ReaderError("File exceeds the supported size limit.", 413)
    return data


def validate_png(data: bytes) -> None:
    """Check complete PNG framing/CRC/dimensions; not semantic image correctness."""
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ReaderError("Image result must be a PNG file.")
    offset, seen_header, seen_data = 8, False, False
    while offset < len(data):
        if len(data) - offset < 12:
            raise ReaderError("Truncated PNG result.")
        size = struct.unpack_from(">I", data, offset)[0]
        kind = data[offset + 4:offset + 8]
        end = offset + 12 + size
        if end > len(data):
            raise ReaderError("Truncated PNG chunk.")
        payload = data[offset + 8:offset + 8 + size]
        expected = struct.unpack_from(">I", data, offset + 8 + size)[0]
        if zlib.crc32(kind + payload) & 0xFFFFFFFF != expected:
            raise ReaderError("PNG chunk integrity check failed.")
        if not seen_header:
            if kind != b"IHDR" or size != 13:
                raise ReaderError("PNG must start with its image header.")
            width, height = struct.unpack_from(">II", payload)
            if not width or not height or width * height > 64 * 1024 * 1024:
                raise ReaderError("PNG dimensions exceed the supported bounds.")
            seen_header = True
        elif kind == b"IHDR":
            raise ReaderError("Duplicate PNG image header.")
        if kind == b"IDAT" and size:
            seen_data = True
        if kind == b"IEND":
            if size or end != len(data) or not seen_data:
                raise ReaderError("Invalid PNG ending or missing image data.")
            return
        offset = end
    raise ReaderError("PNG result has no complete ending.")


class ReaderApp:
    def __init__(self, state_dir: Path):
        self.state_dir = Path(state_dir).resolve()
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.token = secrets.token_urlsafe(32)
        self.session = secrets.token_hex(16)
        self.view = secrets.token_hex(16)
        # The current open action belongs to this server session, not saved intent
        # to dispatch again after a restart or a passive browser refresh.
        self.open_outcome = None
        self.url = ""
        self._file_lock = (self.state_dir / "reader.lock").open("a+b")
        try:
            if os.name == "nt":
                import msvcrt
                self._file_lock.seek(0, os.SEEK_END)
                if not self._file_lock.tell():
                    self._file_lock.write(b"0")
                    self._file_lock.flush()
                self._file_lock.seek(0)
                msvcrt.locking(self._file_lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._file_lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self._file_lock.close()
            raise ReaderError("Another reader already owns this state directory.", 409) from exc
        try:
            self.state_path = self.state_dir / "state.json"
            self.data = {"version": 1, "current": None, "creations": {}, "agents": {},
                         "preferred_agent": None, "jobs": {}, "previews": {}}
            if self.state_path.exists():
                loaded = json.loads(read_bounded(self.state_path, 16 * 1024 * 1024))
                if not isinstance(loaded, dict) or loaded.get("version") != 1:
                    raise ReaderError("Unsupported persisted reader state.")
                for field in ("creations", "agents", "jobs", "previews"):
                    if not isinstance(loaded.get(field), dict):
                        raise ReaderError("Invalid persisted reader state.")
                self.data = loaded
            (self.state_dir / "artifacts").mkdir(exist_ok=True)
            (self.state_dir / "jobs").mkdir(exist_ok=True)
            (self.state_dir / "previews").mkdir(exist_ok=True)
            # A new server must see new heartbeats; unfinished old leases are not resumed.
            for agent in self.data["agents"].values():
                agent["last_seen"] = 0
            for job in self.data["jobs"].values():
                if job["status"] in ("queued", "claimed"):
                    job.update(status="failed", error="Reader restarted before this job completed.", updated_at=time.time())
            self.save()
        except Exception:
            self.close()
            raise

    def close(self):
        if not self._file_lock.closed:
            self._file_lock.close()

    def save(self):
        atomic_write(self.state_path, json.dumps(self.data, ensure_ascii=False, sort_keys=True).encode("utf-8"))

    def expire(self):
        now, changed = time.time(), False
        for job in self.data["jobs"].values():
            if job["status"] == "queued" and job["created_at"] + LEASE_SECONDS <= now:
                job.update(status="failed", error="Agent did not claim this realization before the queue deadline expired.", updated_at=now)
                changed = True
            elif job["status"] == "claimed" and job.get("lease_until", 0) <= now:
                job.update(status="failed", error="Agent claim expired before completion.", updated_at=now)
                changed = True
        if changed:
            self.save()

    def open_artifact(self, raw: bytes, filename: str):
        records = decode(raw)
        if not filename or len(filename) > 255 or any(c in filename for c in "/\\\x00\r\n") or filename in (".", ".."):
            raise ReaderError("Upload filename must be a simple filename.")
        identifier = hashlib.sha256(raw).hexdigest()
        if identifier not in self.data["creations"] and len(self.data["creations"]) >= MAX_CREATIONS:
            raise ReaderError("Reader artifact capacity reached.", 409)
        title = next(r.args[0] for r in records if r.op == "TITLE")
        kind = next(r.args[0] for r in records if r.op == "REALIZE")
        atomic_write(self.state_dir / "artifacts" / (identifier + ".glf"), raw)
        self.data["creations"][identifier] = {"id": identifier, "title": title, "kind": kind, "filename": filename}
        self.data["current"] = identifier
        self.view = secrets.token_hex(16)
        self.open_outcome = None
        self.save()

    def open_and_realize(self, raw: bytes, filename: str):
        """Handle an explicit open action, without treating cached media as output.

        Startup and passive loading use open_artifact instead. The launcher or
        browser deliberately POSTs /api/open when the user opens a creation.
        Repeated opens share an unfinished request; completed work is never
        relabeled as a new realization merely because the file was opened.
        """
        self.open_artifact(raw, filename)
        self.expire()
        current = self.data["current"]
        creation = self.data["creations"][current]

        def outcome(status, message, job=None):
            self.open_outcome = {"open_id": self.view, "creation_id": current,
                                 "status": status, "message": message,
                                 "job_id": job["id"] if job is not None else None}

        if creation["kind"] not in DELIVERY_KINDS:
            outcome("unsupported", "No fresh realization was made: this reader has no video delivery adapter.")
            return
        pending = next((job for job in self.data["jobs"].values()
                        if job["creation_id"] == current and job["status"] in ("queued", "claimed")), None)
        if pending is not None:
            # This same-artifact request now serves the latest open as well.
            # Its original ID and status remain visible; no extra job is invented.
            pending["view"] = self.view
            self.save()
            outcome("coalesced", "This opening is using the existing unfinished realization request.", pending)
            return
        eligible = [agent for agent in self.state()["agents"]
                    if agent["online"] and creation["kind"] in agent["capabilities"]]
        if not eligible:
            outcome("no_capable_agent",
                    f"No fresh realization was made: connect an active agent that supports {creation['kind']}.")
            return
        try:
            job = self.realize({})
        except ReaderError as exc:
            outcome("blocked", "No fresh realization was requested: " + str(exc))
        else:
            outcome("requested", "A fresh realization is queued for the selected agent.", job)

    def set_preview(self, preview: Path):
        raw = read_bounded(preview, MAX_RESULT_BYTES)
        validate_png(raw)
        current = self.data["current"]
        if self.data["creations"][current]["kind"] != "image":
            raise ReaderError("An image preview can only accompany an image creation.")
        identifier = "preview-" + current
        atomic_write(self.state_dir / "previews" / (identifier + ".png"), raw)
        self.data["previews"][current] = {"id": identifier, "kind": "image", "created_at": time.time()}
        self.save()

    def result_view(self, job):
        if job.get("status") != "completed":
            return None
        return {"url": "/media/" + job["id"], "job_id": job["id"], "kind": job["kind"],
                "label": "Agent realization", "existing": False,
                "cached": job.get("session") != self.session or job.get("view") != self.view, "created_at": job["updated_at"]}

    def job_view(self, job):
        return {key: job.get(key) for key in ("id", "creation_id", "agent_id", "kind", "status", "error", "created_at", "updated_at")} | {"result": self.result_view(job)}

    def state(self):
        self.expire()
        current = self.data["current"]
        jobs = sorted((j for j in self.data["jobs"].values() if j["creation_id"] == current), key=lambda j: j["created_at"], reverse=True)
        result = next((self.result_view(j) for j in jobs if j["status"] == "completed"), None)
        if result is not None and jobs and result["job_id"] != jobs[0]["id"]:
            result["cached"] = True
        if result is None and current in self.data["previews"]:
            preview = self.data["previews"][current]
            result = {"url": "/media/" + preview["id"], "kind": "image", "label": "Existing realization",
                      "existing": True, "cached": True, "created_at": preview["created_at"]}
        agents = [{"id": a["id"], "name": a["name"], "capabilities": a["capabilities"],
                   "online": time.time() - a["last_seen"] < AGENT_TTL} for a in self.data["agents"].values()]
        open_outcome = dict(self.open_outcome) if self.open_outcome is not None else None
        if open_outcome is not None:
            job = self.data["jobs"].get(open_outcome["job_id"])
            open_outcome["job_status"] = job["status"] if job is not None else None
        return {"token": self.token, "supported_kinds": sorted(DELIVERY_KINDS), "creation": self.data["creations"].get(current), "agents": agents,
                "preferred_agent": self.data["preferred_agent"], "latest_job": self.job_view(jobs[0]) if jobs else None,
                "result": result, "history": [self.job_view(j) for j in jobs[:50]], "open_outcome": open_outcome}

    @staticmethod
    def fields(body, required, optional=()):
        if not isinstance(body, dict) or not set(required).issubset(body) or set(body) - set(required) - set(optional):
            raise ReaderError("Invalid request fields.")

    def realize(self, body):
        self.fields(body, (), ("agent_id",))
        self.expire()
        current = self.data["current"]
        if current is None:
            raise ReaderError("Open a Glyph creation first.", 409)
        creation = self.data["creations"][current]
        kind = creation["kind"]
        if kind not in DELIVERY_KINDS:
            raise ReaderError("No video delivery adapter is available in this reader.", 409)
        agents = self.state()["agents"]
        eligible = [a for a in agents if a["online"] and kind in a["capabilities"]]
        selected = body.get("agent_id")
        if selected is not None and not isinstance(selected, str):
            raise ReaderError("Agent ID must be a string.")
        if selected is None:
            preferred = self.data["preferred_agent"]
            selected = next((a["id"] for a in eligible if a["id"] == preferred), eligible[0]["id"] if eligible else None)
        if not any(a["id"] == selected for a in eligible):
            raise ReaderError("Connect a capable agent before requesting this realization.", 409)
        jobs = self.data["jobs"]
        if len(jobs) >= MAX_JOBS or sum(j["status"] in ("queued", "claimed") for j in jobs.values()) >= MAX_PENDING:
            raise ReaderError("Reader job capacity reached.", 409)
        if any(j["creation_id"] == current and j["status"] in ("queued", "claimed") for j in jobs.values()):
            raise ReaderError("This creation already has an unfinished realization.", 409)
        raw = self.artifact(current)
        request = realization_request(decode(raw))
        identifier = secrets.token_hex(16)
        directory = self.state_dir / "jobs" / identifier
        directory.mkdir()
        atomic_write(directory / "artifact.glf", raw)
        atomic_write(directory / "request.txt", request.encode("utf-8"))
        now = time.time()
        jobs[identifier] = {"id": identifier, "creation_id": current, "agent_id": selected, "kind": kind,
                            "status": "queued", "error": None, "created_at": now, "updated_at": now, "session": self.session, "view": self.view}
        self.save()
        self.open_outcome = None
        return jobs[identifier]

    def preference(self, body):
        self.fields(body, ("agent_id",))
        identifier = body["agent_id"]
        if identifier is not None and (not isinstance(identifier, str) or identifier not in self.data["agents"]):
            raise ReaderError("Unknown agent.")
        self.data["preferred_agent"] = identifier
        self.save()

    def register(self, body):
        self.fields(body, ("id", "name", "capabilities"))
        identifier, name, capabilities = body["id"], body["name"], body["capabilities"]
        if not isinstance(identifier, str) or not IDENTIFIER.fullmatch(identifier):
            raise ReaderError("Invalid agent ID.")
        if not isinstance(name, str) or not name.strip() or len(name) > 120:
            raise ReaderError("Agent name must contain 1-120 characters.")
        if not isinstance(capabilities, list) or not capabilities or len(capabilities) > len(KINDS) or any(not isinstance(c, str) or c not in KINDS for c in capabilities):
            raise ReaderError("Unsupported agent capabilities.")
        if identifier not in self.data["agents"] and len(self.data["agents"]) >= MAX_AGENTS:
            raise ReaderError("Agent capacity reached.", 409)
        self.data["agents"][identifier] = {"id": identifier, "name": name, "capabilities": sorted(set(capabilities)), "last_seen": time.time()}
        self.save()
        return {"registered": identifier, "heartbeat_ttl": AGENT_TTL}

    def agent_next(self, body):
        self.fields(body, ("id",))
        identifier = body["id"]
        if not isinstance(identifier, str) or identifier not in self.data["agents"]:
            raise ReaderError("Register this agent first.", 409)
        self.expire()
        agent = self.data["agents"][identifier]
        agent["last_seen"] = time.time()
        job = next((j for j in self.data["jobs"].values() if j["agent_id"] == identifier and j["status"] == "queued" and j["kind"] in agent["capabilities"]), None)
        response = None
        if job is not None:
            now = time.time()
            job.update(status="claimed", updated_at=now, lease_until=now + LEASE_SECONDS, lease_token=secrets.token_hex(24))
            directory = self.state_dir / "jobs" / job["id"]
            response = {"id": job["id"], "creation_id": job["creation_id"], "kind": job["kind"], "request_path": str(directory / "request.txt"),
                        "artifact_path": str(directory / "artifact.glf"), "lease_token": job["lease_token"], "lease_until": job["lease_until"]}
        self.save()
        return {"job": response}

    def offline(self, body):
        """Stop new dispatch to an agent without inventing a job outcome."""
        self.fields(body, ("id",))
        identifier = body["id"]
        if not isinstance(identifier, str) or identifier not in self.data["agents"]:
            raise ReaderError("Unknown registered agent.", 409)
        self.data["agents"][identifier]["last_seen"] = 0
        self.save()
        return {"offline": identifier}

    def claimed(self, body):
        self.expire()
        identifier, agent_id = body.get("job_id"), body.get("id")
        if not isinstance(identifier, str) or not isinstance(agent_id, str):
            raise ReaderError("Invalid job or agent identifier.")
        job = self.data["jobs"].get(identifier)
        if job is None or job["agent_id"] != agent_id or job["status"] != "claimed":
            raise ReaderError("This agent has no active claim on that job.", 409)
        if "lease_token" in body and body["lease_token"] != job["lease_token"]:
            raise ReaderError("Invalid job claim token.", 403)
        return job

    def complete(self, body):
        self.fields(body, ("id", "job_id", "result_base64"), ("lease_token",))
        job = self.claimed(body)
        if not isinstance(body["result_base64"], str):
            raise ReaderError("Result must be base64 text.")
        try:
            raw = base64.b64decode(body["result_base64"], validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ReaderError("Invalid result encoding.") from exc
        if not raw or len(raw) > MAX_RESULT_BYTES:
            raise ReaderError("Result size is outside supported bounds.", 413)
        if job["kind"] == "image":
            validate_png(raw)
            suffix, mime = ".png", "image/png"
        elif job["kind"] in ("text", "conversation"):
            if len(raw) > MAX_TEXT_BYTES:
                raise ReaderError("Text result exceeds size limit.", 413)
            raw.decode("utf-8", errors="strict")
            if b"\x00" in raw:
                raise ReaderError("Text result contains binary NUL data.")
            suffix, mime = ".txt", "text/plain; charset=utf-8"
        else:
            raise ReaderError("No delivery adapter supports this result.", 409)
        directory = self.state_dir / "jobs" / job["id"]
        atomic_write(directory / ("result" + suffix), raw)
        receipt = {"job_id": job["id"], "agent_id": job["agent_id"], "creation_id": job["creation_id"],
                   "kind": job["kind"], "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "completed_at": time.time()}
        atomic_write(directory / "receipt.json", json.dumps(receipt, sort_keys=True).encode("utf-8"))
        job.update(status="completed", updated_at=receipt["completed_at"], result_suffix=suffix, result_mime=mime, error=None)
        self.data["agents"][job["agent_id"]]["last_seen"] = time.time()
        self.save()
        return {"job": self.job_view(job), "receipt": receipt}

    def fail(self, body):
        self.fields(body, ("id", "job_id", "error"), ("lease_token",))
        job = self.claimed(body)
        if not isinstance(body["error"], str) or not body["error"].strip() or len(body["error"]) > 2000:
            raise ReaderError("A bounded error explanation is required.")
        job.update(status="failed", error=body["error"], updated_at=time.time())
        self.save()
        return {"job": self.job_view(job)}

    def media(self, identifier):
        job = self.data["jobs"].get(identifier)
        if job and job["status"] == "completed":
            return read_bounded(self.state_dir / "jobs" / identifier / ("result" + job["result_suffix"]), MAX_RESULT_BYTES), job["result_mime"]
        for preview in self.data["previews"].values():
            if preview["id"] == identifier:
                return read_bounded(self.state_dir / "previews" / (identifier + ".png"), MAX_RESULT_BYTES), "image/png"
        raise ReaderError("Unknown completed result.", 404)

    def artifact(self, identifier):
        """Return the original imported creation, never a recaptured realization."""
        if identifier not in self.data["creations"]:
            raise ReaderError("Unknown Glyph creation.", 404)
        try:
            raw = read_bounded(self.state_dir / "artifacts" / (identifier + ".glf"), MAX_FILE_BYTES)
        except FileNotFoundError as exc:
            raise ReaderError("Stored Glyph creation is unavailable.", 404) from exc
        if hashlib.sha256(raw).hexdigest() != identifier:
            raise ReaderError("Stored Glyph creation failed integrity verification.", 409)
        return raw


class ReaderServer(ThreadingHTTPServer):
    # Join bounded-time handlers before releasing the single-owner store lock.
    daemon_threads = False
    allow_reuse_address = False

    def server_bind(self):
        # Windows SO_REUSEADDR permits competing listeners, unlike the desired
        # single-owner reader endpoint. Set exclusivity before the initial bind.
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def server_close(self):
        super().server_close()
        if hasattr(self, "app"):
            self.app.close()


class Handler(BaseHTTPRequestHandler):
    server_version = "GlyphLocal/1"

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, format, *args):
        pass

    def send_bytes(self, status, payload, content_type, extra_headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' blob:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(payload)

    def send_json(self, status, body):
        self.send_bytes(status, json.dumps(body, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def guard(self, post=False):
        app = self.server.app
        if self.headers.get_all("Host") != [urlsplit(app.url).netloc]:
            raise ReaderError("Invalid Host header.", 403)
        origins = self.headers.get_all("Origin") or []
        if origins and origins != [app.url]:
            raise ReaderError("Cross-origin access is not allowed.", 403)
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            raise ReaderError("Cross-site access is not allowed.", 403)
        if post and not secrets.compare_digest(self.headers.get("X-Glyph-Token", ""), app.token):
            raise ReaderError("A valid reader session token is required.", 403)

    def body(self, limit):
        if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length") or []) != 1:
            raise ReaderError("A single Content-Length is required.", 411)
        try:
            size = int(self.headers["Content-Length"])
        except ValueError as exc:
            raise ReaderError("Invalid body length.") from exc
        if not 0 <= size <= limit:
            raise ReaderError("Request body exceeds the supported limit.", 413)
        self.connection.settimeout(10)
        raw = self.rfile.read(size)
        if len(raw) != size:
            raise ReaderError("Incomplete request body.")
        return raw

    def do_GET(self):
        try:
            self.guard()
            path = urlsplit(self.path).path
            if path == "/api/state":
                with self.server.app.lock:
                    self.send_json(200, self.server.app.state())
            elif path.startswith("/glyph/"):
                match = re.fullmatch(r"/glyph/([a-f0-9]{64})\.glf", path)
                if match is None:
                    raise ReaderError("Unknown Glyph creation.", 404)
                with self.server.app.lock:
                    raw = self.server.app.artifact(match.group(1))
                self.send_bytes(200, raw, "application/octet-stream", {"Content-Disposition": 'attachment; filename="creation.glf"'})
            elif path.startswith("/media/"):
                identifier = path[len("/media/"):]
                if not re.fullmatch(r"(?:[a-f0-9]{32}|preview-[a-f0-9]{64})", identifier):
                    raise ReaderError("Unknown result.", 404)
                with self.server.app.lock:
                    data, content_type = self.server.app.media(identifier)
                self.send_bytes(200, data, content_type)
            elif path in ("/", "/index.html", "/app.js", "/style.css"):
                name = "index.html" if path == "/" else path[1:]
                content_type = {"index.html": "text/html; charset=utf-8", "app.js": "text/javascript; charset=utf-8", "style.css": "text/css; charset=utf-8"}[name]
                self.send_bytes(200, read_bounded(WEB_ROOT / name, 1024 * 1024), content_type)
            else:
                raise ReaderError("Not found.", 404)
        except (ReaderError, GlyphError, OSError, UnicodeError, ValueError) as exc:
            self.send_json(getattr(exc, "status", 400), {"error": str(exc)})

    def do_POST(self):
        try:
            self.guard(post=True)
            path = urlsplit(self.path).path
            app = self.server.app
            raw = self.body(MAX_FILE_BYTES if path == "/api/open" else MAX_JSON_BYTES if path == "/api/agent/complete" else 8192)
            with app.lock:
                if path == "/api/open":
                    app.open_and_realize(raw, unquote(self.headers.get("X-Filename", "creation.glf"), errors="strict"))
                    response, status = app.state(), 200
                else:
                    body = json.loads(raw.decode("utf-8"))
                    if path == "/api/realize":
                        app.realize(body)
                        response, status = app.state(), 202
                    elif path == "/api/preference":
                        app.preference(body)
                        response, status = app.state(), 200
                    else:
                        actions = {"/api/agent/register": app.register, "/api/agent/next": app.agent_next,
                                   "/api/agent/offline": app.offline,
                                   "/api/agent/complete": app.complete, "/api/agent/fail": app.fail}
                        if path not in actions:
                            raise ReaderError("Not found.", 404)
                        response, status = actions[path](body), 200
            self.send_json(status, response)
        except (ReaderError, GlyphError, OSError, UnicodeError, ValueError, TypeError, RecursionError) as exc:
            self.send_json(getattr(exc, "status", 400), {"error": str(exc)})


def create_server(artifact: Path | None, state_dir: Path, port: int = 0, preview: Path | None = None) -> ReaderServer:
    # Acquire the listener before ReaderApp performs any restart/state updates.
    # A port conflict must not change a previously persisted creation or job.
    server = ReaderServer(("127.0.0.1", port), Handler)
    try:
        app = ReaderApp(Path(state_dir))
        server.app = app
        if artifact is not None:
            artifact = Path(artifact)
            app.open_artifact(read_bounded(artifact, MAX_FILE_BYTES), artifact.name)
        if preview is not None:
            if artifact is None:
                raise ReaderError("An existing preview needs an explicit artifact.")
            app.set_preview(Path(preview))
        app.url = f"http://127.0.0.1:{server.server_address[1]}"
        atomic_write(app.state_dir / "connection.json", json.dumps({"url": app.url, "token": app.token}).encode("utf-8"))
        return server
    except Exception:
        server.server_close()
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", dest="open_browser")
    parser.add_argument("--preview", type=Path)
    args = parser.parse_args(argv)
    try:
        server = create_server(args.file, args.state_dir, args.port, args.preview)
    except (OSError, ValueError) as exc:
        print(f"reader: {exc}", file=sys.stderr)
        return 2
    print(server.app.url, flush=True)
    if args.open_browser:
        webbrowser.open(server.app.url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0

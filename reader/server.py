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
import math
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit
import webbrowser
import zlib

from glyph import GlyphError, decode, realization_request, available_forms
from glyph import work_state
from glyph.codec import MAX_FILE_BYTES, MAX_FIELD_BYTES
from .state import (AGENT_ID as IDENTIFIER, FORMATS as RESULT_FORMATS, KINDS,
                    StateValidationError, load_state, validate_store_paths, validate_state,
                    validate_prepared_delivery, delivery_receipt, receipt_bytes)
from .readiness import project_readiness, read_status_bytes, session_fingerprint
from .capabilities import (compatibility_reason, effective_profiles, normalize_profiles,
                           required_profile, supports_profile)


AGENT_TTL = 120
LEASE_SECONDS = 300
VIDEO_JOB_SECONDS = 30 * 60
MAX_RESULT_BYTES = 32 * 1024 * 1024
MAX_TEXT_BYTES = 2 * 1024 * 1024
MAX_JSON_BYTES = (MAX_RESULT_BYTES * 4 // 3) + 8192
MAX_PENDING = 16
# Queue inactivity is separate from a claimed job's lease. Accepted work on the
# assigned worker can move it forward, but never beyond this original-enqueue
# horizon: one maximum-duration video per bounded queue slot plus pickup time.
QUEUE_IDLE_SECONDS = 300
MAX_QUEUE_WAIT_SECONDS = MAX_PENDING * VIDEO_JOB_SECONDS + QUEUE_IDLE_SECONDS
MAX_JOBS = 200
MAX_CREATIONS = 100
MAX_AGENTS = 32
DELIVERY_KINDS = {"image", "text", "video", "conversation"}
WEB_ROOT = Path(__file__).resolve().parent / "web"
VIEW_FIELDS = ("expected_creation_id", "expected_kind", "expected_view")
MAX_BRANCH_OPERATION_BYTES = 4096
LOCAL_RECEIVER_ID = "codex-local"
RECEIVER_RECHECK_SECONDS = 3
RECEIVER_STATUS_SECONDS = 45
RECEIVER_CHECK_SECONDS = 30


def local_process_alive(pid):
    """Bounded native probe; never invoke a shell or inspect process arguments."""
    if type(pid) is not int or not 0 < pid <= 2147483647:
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
    except (OSError, OverflowError):
        return False


class ReaderError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _queue_deadline(job):
    return min(job.get("queue_deadline", job["created_at"] + QUEUE_IDLE_SECONDS),
               job["created_at"] + MAX_QUEUE_WAIT_SECONDS)


def _queue_progress(jobs, agent, now, compatible):
    """Return candidate waiting jobs after accepted claim/renew work, not heartbeat."""
    candidate = dict(jobs)
    for identifier, job in jobs.items():
        if (job["status"] != "queued" or job["agent_id"] != agent["id"]
                or not compatible(job, agent) or _queue_deadline(job) <= now):
            continue
        deadline = min(now + QUEUE_IDLE_SECONDS, job["created_at"] + MAX_QUEUE_WAIT_SECONDS)
        if deadline > _queue_deadline(job):
            candidate[identifier] = dict(job, queue_deadline=deadline, updated_at=now)
    return candidate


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


def validate_text(raw: bytes) -> None:
    """Validate bounded UTF-8 text without normalizing its exact delivered bytes."""
    if len(raw) > MAX_TEXT_BYTES:
        raise ReaderError("Text result exceeds the supported UTF-8 byte limit.", 413)
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeError as exc:
        raise ReaderError("Text result must be valid UTF-8.") from exc
    if not text.strip() or "\x00" in text:
        raise ReaderError("Text result must be nonempty text without binary NUL data.")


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


def validate_mp4(data: bytes) -> None:
    """Check a bounded ordinary H.264/AAC MP4 delivery profile.

    This checks box framing, declared video/sample types and self-contained data
    references. It does not decode samples, validate every sample-table offset,
    certify playback, or establish that a video faithfully realizes its Glyph.
    Fragmented/encrypted movies and external data references are unsupported.
    """
    if not data or len(data) > MAX_RESULT_BYTES:
        raise ReaderError("MP4 size is outside supported bounds.", 413)
    box_count = 0

    def boxes(start, end):
        nonlocal box_count
        found = []
        while start < end:
            box_count += 1
            if box_count > 4096 or end - start < 8:
                raise ReaderError("MP4 box count or framing is invalid.")
            size, kind = struct.unpack_from(">I4s", data, start)
            header = 8
            if size == 1:
                if end - start < 16:
                    raise ReaderError("Truncated extended MP4 box.")
                size = struct.unpack_from(">Q", data, start + 8)[0]
                header = 16
            elif size == 0:
                if kind != b"mdat" or end != len(data):
                    raise ReaderError("Only a final media-data box may extend to the file end.")
                size = end - start
            if size < header or size > end - start:
                raise ReaderError("MP4 box extends beyond its containing data.")
            found.append((kind, start + header, start + size))
            start += size
        return found

    def one(items, kind):
        matches = [(start, end) for tag, start, end in items if tag == kind]
        if len(matches) != 1:
            raise ReaderError("MP4 is missing or duplicates a required " + kind.decode("ascii") + " box.")
        return matches[0]

    def full_entries(start, end):
        if end - start < 8 or data[start:start + 4] != b"\x00\x00\x00\x00":
            raise ReaderError("Unsupported MP4 full-box header.")
        count = struct.unpack_from(">I", data, start + 4)[0]
        entries = boxes(start + 8, end)
        if not 1 <= count <= 64 or len(entries) != count:
            raise ReaderError("MP4 entry count does not match its bounded contents.")
        return entries

    top = boxes(0, len(data))
    if not top or top[0][0] != b"ftyp" or any(tag == b"moof" for tag, _, _ in top):
        raise ReaderError("Only an ordinary nonfragmented MP4 file is supported.")
    start, end = one(top, b"ftyp")
    if not 8 <= end - start <= 8 + 4 * 64 or (end - start - 8) % 4:
        raise ReaderError("Invalid MP4 file-type box.")
    brands = {data[start:start + 4]} | {data[p:p + 4] for p in range(start + 8, end, 4)}
    if not brands.intersection({b"isom", b"iso2", b"mp41", b"mp42", b"avc1"}):
        raise ReaderError("Unsupported MP4 brand.")
    if not any(tag == b"mdat" and end > start for tag, start, end in top):
        raise ReaderError("MP4 has no nonempty media-data box.")
    movie = boxes(*one(top, b"moov"))
    if any(tag in (b"mvex", b"pssh") for tag, _, _ in movie):
        raise ReaderError("Fragmented or encrypted MP4 is unsupported.")
    tracks = [(start, end) for tag, start, end in movie if tag == b"trak"]
    if not 1 <= len(tracks) <= 16:
        raise ReaderError("MP4 requires a bounded set of tracks.")
    video_found = False
    for track in tracks:
        media = boxes(*one(boxes(*track), b"mdia"))
        start, end = one(media, b"hdlr")
        if end - start < 24 or data[start:start + 4] != b"\x00\x00\x00\x00":
            raise ReaderError("Invalid MP4 media-handler box.")
        handler = data[start + 8:start + 12]
        if handler not in (b"vide", b"soun"):
            raise ReaderError("Only video and audio tracks are supported.")
        info = boxes(*one(media, b"minf"))
        references = full_entries(*one(boxes(*one(info, b"dinf")), b"dref"))
        if any(tag != b"url " or data[start:end] != b"\x00\x00\x00\x01"
               for tag, start, end in references):
            raise ReaderError("MP4 must use self-contained media data references.")
        samples = full_entries(*one(boxes(*one(info, b"stbl")), b"stsd"))
        for tag, start, end in samples:
            if end - start < 8 or not 1 <= struct.unpack_from(">H", data, start + 6)[0] <= len(references):
                raise ReaderError("Invalid MP4 sample data-reference index.")
            if handler == b"vide":
                if tag not in (b"avc1", b"avc3") or end - start < 78:
                    raise ReaderError("Only ordinary H.264 video sample entries are supported.")
                width, height = struct.unpack_from(">HH", data, start + 24)
                if not width or not height or width * height > 64 * 1024 * 1024:
                    raise ReaderError("MP4 video dimensions exceed supported bounds.")
                config_start, config_end = one(boxes(start + 78, end), b"avcC")
                if config_end - config_start < 7 or data[config_start] != 1:
                    raise ReaderError("MP4 has no supported AVC decoder configuration.")
                video_found = True
            elif tag != b"mp4a" or end - start < 28:
                raise ReaderError("Only ordinary MPEG-4 audio sample entries are supported.")
    if not video_found:
        raise ReaderError("MP4 contains no video track.")


def video_range(header: str | None, size: int):
    """Return one inclusive byte range, or None when ignoring an unsupported unit/set."""
    if header is None:
        return None
    header = header.strip()
    if not header.startswith("bytes="):
        return None
    if len(header) > 256:
        raise ReaderError("Video byte range is too long.", 416)
    if "," in header:
        return None  # No multipart ranges; send the complete bounded representation.
    match = re.fullmatch(r"bytes=([0-9]*)-([0-9]*)", header)
    if match is None or not any(match.groups()):
        raise ReaderError("Invalid video byte range.", 416)
    first, last = match.groups()
    if not first:
        length = int(last)
        if length == 0:
            raise ReaderError("Empty suffix byte range.", 416)
        return max(0, size - length), size - 1
    start, end = int(first), int(last) if last else size - 1
    if start >= size or start > end:
        raise ReaderError("Video byte range is not satisfiable.", 416)
    return start, min(end, size - 1)


class ReaderApp:
    def __init__(self, state_dir: Path):
        self.state_dir = Path(state_dir).resolve()
        self.state_dir.mkdir(parents=True, exist_ok=True)
        validate_store_paths(self.state_dir)
        self.lock = threading.RLock()
        self._persistence_unavailable = False
        self.token = secrets.token_urlsafe(32)
        self.session = secrets.token_hex(16)
        self.view = secrets.token_hex(16)
        # The current open action belongs to this server session, not saved intent
        # to dispatch again after a restart or a passive browser refresh.
        self.open_outcome = None
        self._receiver_process = None
        self._receiver_check_at = float("-inf")
        self._receiver_check_wall = 0
        self._receiver_failure = None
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
                self.data = load_state(self.state_path, max_creations=MAX_CREATIONS,
                                       max_jobs=MAX_JOBS, max_agents=MAX_AGENTS)
            validate_store_paths(self.state_dir, self.data)
            current = self.data["creations"].get(self.data["current"])
            self.current_kind = current["kind"] if current is not None else None
            (self.state_dir / "artifacts").mkdir(exist_ok=True)
            (self.state_dir / "jobs").mkdir(exist_ok=True)
            (self.state_dir / "previews").mkdir(exist_ok=True)
            # Only an already accepted, pinned and fully materialized delivery
            # can finish here. No old generation lease or queued action resumes.
            jobs = dict(self.data["jobs"])
            for identifier, job in jobs.items():
                if job["status"] != "completed" and "prepared_delivery" in job:
                    try:
                        self.verified_delivery(job, require_pin=True)
                    except ReaderError:
                        pass  # Missing/divergent files remain recovery evidence.
                    else:
                        jobs[identifier] = self.completed_delivery_job(job)
                        continue
                if job["status"] in ("queued", "claimed"):
                    jobs[identifier] = dict(job, status="failed", error="Reader restarted before this job completed.", updated_at=time.time())
            candidate = dict(self.data, jobs=jobs, agents={
                identifier: dict(agent, last_seen=0) for identifier, agent in self.data["agents"].items()})
            self.save(candidate)
            self.data = candidate
        except Exception:
            self.close()
            raise

    def close(self):
        if not self._file_lock.closed:
            self._file_lock.close()

    def save(self, candidate=None):
        self.require_persistence()
        atomic_write(self.state_path, json.dumps(self.data if candidate is None else candidate,
                     ensure_ascii=False, sort_keys=True).encode("utf-8"))

    def require_persistence(self):
        if self._persistence_unavailable:
            raise ReaderError("Reader persistence is unresolved. Further changes are stopped; reopen only a trustworthy store.", 503)

    def delivery_state(self):
        """Confirm the durable anchor before writing or acknowledging delivery."""
        self.require_persistence()
        try:
            persisted = load_state(self.state_path, max_creations=MAX_CREATIONS,
                                   max_jobs=MAX_JOBS, max_agents=MAX_AGENTS)
            if persisted != self.data:
                raise ValueError("Disk and live state differ")
        except (OSError, ValueError) as exc:
            self._persistence_unavailable = True
            raise ReaderError("Reader persistence could not be established; further changes are stopped.", 503) from exc

    def persist_delivery(self, candidate, job):
        """Publish only a confirmed state replacement, including lost write acknowledgements."""
        self.require_persistence()
        validate_state(candidate, max_creations=MAX_CREATIONS, max_jobs=MAX_JOBS, max_agents=MAX_AGENTS)
        previous = self.data

        def read_state():
            return load_state(self.state_path, max_creations=MAX_CREATIONS,
                              max_jobs=MAX_JOBS, max_agents=MAX_AGENTS)

        self.delivery_state()
        try:
            self.save(candidate)
        except OSError as exc:
            try:
                persisted = read_state()
            except (OSError, ValueError) as read_error:
                self._persistence_unavailable = True
                raise ReaderError("Delivery persistence is unresolved; further changes are stopped.", 503) from read_error
            if persisted != candidate:
                if persisted != previous:
                    self._persistence_unavailable = True
                raise ReaderError("Delivery persistence was not confirmed. Retain the exact result for delivery recovery.", 503) from exc
        if job["status"] == "completed":
            try:
                self.verified_delivery(job, require_pin=True)
            except ReaderError:
                self._persistence_unavailable = True
                raise
        self.data = candidate

    def expire(self, now=None):
        self.require_persistence()
        now = time.time() if now is None else now
        jobs = dict(self.data["jobs"])
        changed = False
        for job in self.data["jobs"].values():
            if job["status"] == "queued" and _queue_deadline(job) <= now:
                jobs[job["id"]] = dict(job, status="failed", error="Agent did not claim this realization before the queue deadline expired.", updated_at=now)
                changed = True
            elif job["status"] == "claimed" and min(job.get("lease_until", 0), job.get("hard_deadline", job.get("lease_until", 0))) <= now:
                jobs[job["id"]] = dict(job, status="failed", error="Agent claim expired before completion.", updated_at=now)
                changed = True
        if changed:
            candidate = dict(self.data, jobs=jobs)
            self.save(candidate)
            self.data = candidate

    def open_artifact(self, raw: bytes, filename: str, kind: str | None = None):
        self.require_persistence()
        records = decode(raw)
        forms = available_forms(records)
        if kind is not None and (not isinstance(kind, str) or kind not in forms):
            raise ReaderError("Requested form is not declared by this Glyph.")
        default_kind = next(iter(forms))
        # Recognized profiles must validate before any saved state or queue
        # mutation. An unsupported future state is never generic description.
        required_profile(records, default_kind if kind is None else kind)
        if not filename or len(filename) > 255 or any(c in filename for c in "/\\\x00\r\n") or filename in (".", ".."):
            raise ReaderError("Upload filename must be a simple filename.")
        identifier = hashlib.sha256(raw).hexdigest()
        if identifier not in self.data["creations"] and len(self.data["creations"]) >= MAX_CREATIONS:
            raise ReaderError("Reader artifact capacity reached.", 409)
        title = next(r.args[0] for r in records if r.op == "TITLE")
        atomic_write(self.state_dir / "artifacts" / (identifier + ".glf"), raw)
        creation = {"id": identifier, "title": title, "kind": default_kind,
                    "forms": list(forms), "filename": filename}
        candidate = dict(self.data, creations={**self.data["creations"], identifier: creation}, current=identifier)
        next_view = secrets.token_hex(16)
        # Publish the new view only after its state replacement succeeds. A failed
        # save may retain an unindexed artifact for later recovery; this is not a
        # transaction protocol for job/result/receipt writes.
        self.save(candidate)
        self.data = candidate
        self.current_kind = default_kind if kind is None else kind
        self.view = next_view
        self.open_outcome = None

    def open_and_realize(self, raw: bytes, filename: str, kind: str | None = None):
        """Handle an explicit open action, without treating cached media as output.

        Startup and passive loading use open_artifact instead. The launcher or
        browser deliberately POSTs /api/open when the user opens a creation.
        Repeated opens share an unfinished request; completed work is never
        relabeled as a new realization merely because the file was opened.
        """
        self.open_artifact(raw, filename, kind)
        self.expire()
        current = self.data["current"]
        kind = self.current_kind

        def outcome(status, message, job=None):
            self.open_outcome = {"open_id": self.view, "creation_id": current,
                                 "kind": kind,
                                 "status": status, "message": message,
                                 "job_id": job["id"] if job is not None else None}

        if kind not in DELIVERY_KINDS:
            outcome("unsupported", "No fresh realization was made: no delivery adapter supports this creation kind.")
            return
        pending = next((job for job in self.data["jobs"].values()
                        if job["creation_id"] == current and job["kind"] == kind
                        and job["status"] in ("queued", "claimed")), None)
        if pending is not None:
            if not self.job_compatible(pending, self.data["agents"][pending["agent_id"]]):
                outcome("blocked", "The earlier request needs matching receiver support; no new realization was requested.", pending)
                return
            # This same-artifact request now serves the latest open as well.
            # Its original ID and status remain visible; no extra job is invented.
            pending["view"] = self.view
            self.save()
            outcome("coalesced", "This opening is using the existing unfinished realization request.", pending)
            return
        eligible = [agent for agent in self.state()["agents"]
                    if agent["online"] and agent["compatible"]]
        if not eligible:
            outcome("no_capable_agent",
                    f"No fresh realization was made: connect an active agent that supports {kind}.")
            return
        try:
            job = self.realize(self.view_context())
        except ReaderError as exc:
            outcome("blocked", "No fresh realization was requested: " + str(exc))
        else:
            outcome("requested", "A fresh realization is queued for the selected agent.", job)

    def select_form(self, body):
        """Deliberately open another declared form of the unchanged current artifact."""
        self.require_persistence()
        self.fields(body, ("kind", *VIEW_FIELDS))
        self.check_view(body)
        if not isinstance(body["kind"], str):
            raise ReaderError("Requested form must be a declared kind string.")
        current = self.data["current"]
        if current is None:
            raise ReaderError("Open a Glyph creation first.", 409)
        raw = self.artifact(current)
        self.open_and_realize(raw, self.data["creations"][current]["filename"], body["kind"])

    def set_preview(self, preview: Path):
        self.require_persistence()
        raw = read_bounded(preview, MAX_RESULT_BYTES)
        validate_png(raw)
        current = self.data["current"]
        if self.current_kind != "image":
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
                "cached": job.get("session") != self.session or job.get("view") != self.view, "created_at": job["updated_at"],
                "receipt_sha256": job.get("receipt_sha256")}

    def job_view(self, job):
        return {key: job.get(key) for key in ("id", "creation_id", "agent_id", "kind", "status", "error", "created_at", "updated_at")} | {"result": self.result_view(job)}

    def local_receiver_status(self):
        """Read bounded local evidence, never return its private fields to a client."""
        path = self.state_dir / "codex-worker.json"
        try:
            if path.is_symlink() or path.resolve() != path:
                return {}
            value = json.loads(read_status_bytes(path, 8192))
            return value if type(value) is dict else {}
        except (OSError, ValueError, UnicodeError, RecursionError):
            return {}

    def receiver_evidence(self):
        raw = self.local_receiver_status()
        updated = raw.get("updated_at")
        try:
            timed = type(updated) in (int, float) and math.isfinite(updated) and 0 <= updated <= time.time()
        except OverflowError:
            timed = False
        fresh = timed and 0 <= time.time() - updated < RECEIVER_STATUS_SECONDS
        current = raw.get("reader_session") == session_fingerprint(self.token)
        valid = raw.get("agent_id") == LOCAL_RECEIVER_ID and type(raw.get("version")) is int and raw["version"] == 1
        projected = project_readiness(raw.get("readiness")) if current and timed and valid else None
        # A terminal status from days ago must not pin an unrelated recycled PID.
        live = bool(fresh and valid and local_process_alive(raw.get("pid")))
        ready = (projected is not None and projected["code"] == "ready" and fresh and live
                 and raw.get("registered") is True and raw.get("status") in ("ready", "busy"))
        return raw, projected, fresh, live, ready

    def receiver_state(self, agents, evidence=None):
        raw, projected, fresh, live, ready = evidence or self.receiver_evidence()
        process_exit = self._receiver_process.poll() if self._receiver_process is not None else None
        owned_live = self._receiver_process is not None and process_exit is None
        pending = any(job["agent_id"] == LOCAL_RECEIVER_ID and job["status"] in ("queued", "claimed")
                      for job in self.data["jobs"].values())
        available = any(agent["online"] and agent["compatible"] for agent in agents)
        mismatched = not available and any(agent["online"] and self.current_kind in agent["capabilities"] for agent in agents)
        registered_local = any(agent["id"] == LOCAL_RECEIVER_ID and agent["online"] for agent in agents)
        video = projected["video"] if projected is not None else "not_checked"
        code = projected["code"] if projected is not None else "unknown"
        if code == "ready" and not (ready and registered_local):
            code = "offline"
        if code == "checking_sign_in" and not (fresh and live):
            code = "check_timed_out" if live else "offline"
        # A recently spawned worker may not have written its first status yet.
        # Its old failure must not obscure the new check, but a current result
        # takes precedence as soon as it is published.
        new_status = projected is not None and raw["updated_at"] >= self._receiver_check_wall
        if owned_live and not new_status:
            code = ("checking_sign_in" if time.monotonic() - self._receiver_check_at < RECEIVER_CHECK_SECONDS
                    else "check_timed_out")
        elif self._receiver_failure is not None and not new_status:
            code = self._receiver_failure
        elif self._receiver_process is not None and process_exit is not None and not new_status:
            code = "startup_failed"
        if owned_live and code == "checking_sign_in" and time.monotonic() - self._receiver_check_at >= RECEIVER_CHECK_SECONDS:
            code = "check_timed_out"
        # Retained delivery is not an invitation to restart generation. Keep
        # even a prior-session delivery record visible until explicit recovery.
        retained_delivery = (raw.get("status") == "delivery-unconfirmed" and type(raw.get("job_id")) is str
                             and re.fullmatch(r"[a-f0-9]{32}", raw["job_id"]) is not None)
        if retained_delivery:
            code = "delivery_unconfirmed"
        elif pending and not available:
            code = "work_pending"
        elif mismatched and code in ("unknown", "offline", "ready"):
            code = "profile_mismatch"
        checking = code == "checking_sign_in"
        can_check = (self.data["current"] is not None and self.current_kind in DELIVERY_KINDS
                     and not available and not pending and not live and not owned_live
                     and not retained_delivery and time.monotonic() - self._receiver_check_at >= RECEIVER_RECHECK_SECONDS)
        return {"code": code, "can_check": bool(can_check), "checking": checking,
                "agent_available": available, "video_code": video}

    def check_receiver(self, body):
        """Deliberate readiness only: no open, realization, retry or queued work."""
        with self.lock:
            self.require_persistence()
            self.fields(body, VIEW_FIELDS)
            self.check_view(body)
            current = self.state()
            if not current["receiver"]["can_check"]:
                return
            self._receiver_check_at = time.monotonic()
            self._receiver_check_wall = time.time()
            self._receiver_failure = None
            root = Path(__file__).resolve().parents[1]
            python = Path(sys.executable)
            if os.name == "nt":
                python = python.with_name("pythonw.exe")
            command = [str(python), "-I", "-B", str(root / "scripts" / "start_worker.py"),
                       "--state-dir", str(self.state_dir)]
            try:
                if not python.is_file() or not (root / "scripts" / "start_worker.py").is_file():
                    raise OSError("Local receiver files are unavailable")
                log_path = self.state_dir / "codex-worker.log"
                if log_path.is_symlink() or log_path.resolve() != log_path:
                    raise OSError("Worker log is redirected")
                with log_path.open("ab") as log:
                    self._receiver_process = subprocess.Popen(command, cwd=root, stdout=log, stderr=log,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, ValueError):
                self._receiver_process = None
                self._receiver_failure = "startup_failed"

    def state(self):
        self.expire()
        current = self.data["current"]
        jobs = sorted((j for j in self.data["jobs"].values()
                       if j["creation_id"] == current and j["kind"] == self.current_kind),
                      key=lambda j: j["created_at"], reverse=True)
        result = next((self.result_view(j) for j in jobs if j["status"] == "completed"), None)
        if result is not None and jobs and result["job_id"] != jobs[0]["id"]:
            result["cached"] = True
        if result is None and self.current_kind == "image" and current in self.data["previews"]:
            preview = self.data["previews"][current]
            result = {"url": "/media/" + preview["id"], "kind": "image", "label": "Existing realization",
                      "existing": True, "cached": True, "created_at": preview["created_at"]}
        profile = None
        if current is not None:
            try:
                profile = required_profile(decode(self.artifact(current)), self.current_kind)
            except (GlyphError, ReaderError, OSError, ValueError):
                pass  # Damaged/unsupported saved content never becomes eligible.
        agents = [{"id": a["id"], "name": a["name"], "capabilities": a["capabilities"],
                   "profiles": effective_profiles(a),
                   "compatible": supports_profile(a, self.current_kind, profile),
                   "compatibility_reason": compatibility_reason(a, self.current_kind, profile),
                   "online": time.time() - a["last_seen"] < AGENT_TTL} for a in self.data["agents"].values()]
        receiver_evidence = self.receiver_evidence()
        for agent in agents:
            if agent["id"] == LOCAL_RECEIVER_ID:
                agent["online"] = agent["online"] and receiver_evidence[4]
        open_outcome = dict(self.open_outcome) if self.open_outcome is not None else None
        if open_outcome is not None:
            job = self.data["jobs"].get(open_outcome["job_id"])
            open_outcome["job_status"] = job["status"] if job is not None else None
        stored = self.data["creations"].get(current)
        creation = None if stored is None else dict(stored, kind=self.current_kind,
            default_kind=stored["kind"], forms=list(stored.get("forms", [stored["kind"]])), required_profile=profile)
        return {"token": self.token, "view_id": self.view, "supported_kinds": sorted(DELIVERY_KINDS), "creation": creation, "agents": agents,
                "preferred_agent": self.data["preferred_agent"], "latest_job": self.job_view(jobs[0]) if jobs else None,
                "result": result, "history": [self.job_view(j) for j in jobs[:50]], "open_outcome": open_outcome,
                "branch_context": self.branch_context(), "receiver": self.receiver_state(agents, receiver_evidence)}

    def branch_context(self):
        """Expose supported capture controls without extending persisted state."""
        if self.current_kind != "conversation" or self.data["current"] is None:
            return None
        try:
            state = work_state.editable_state(self.artifact(self.data["current"]))
        except (GlyphError, ReaderError, OSError, UnicodeError):
            return None
        return {"work_kind": state["work_kind"], "next_operation": state["next_operation"]}

    def branch(self, body):
        """Export one verified completion as new state, without dispatch or writes."""
        self.fields(body, (*VIEW_FIELDS, "job_id", "expected_receipt_sha256", "next_operation", "artifact_mode"))
        self.check_view(body)
        if self.current_kind != "conversation" or self.data["current"] is None:
            raise ReaderError("Save a continuation requires a supported writing or agent-work Glyph.", 409)
        identifier = body["job_id"]
        if not isinstance(identifier, str) or re.fullmatch(r"[a-f0-9]{32}", identifier) is None:
            raise ReaderError("Choose an exact completed realization to save.")
        job = self.data["jobs"].get(identifier)
        if (job is None or job["status"] != "completed" or job["creation_id"] != self.data["current"]
                or job["kind"] != self.current_kind):
            raise ReaderError("The selected completion does not belong to this open creation and form.", 409)
        expected = body["expected_receipt_sha256"]
        if not isinstance(expected, str) or re.fullmatch(r"[a-f0-9]{64}", expected) is None:
            raise ReaderError("The selected completion needs its exact delivery receipt identity.")
        pinned = job.get("receipt_sha256")
        if not pinned:
            raise ReaderError("This earlier completion has no pinned receipt; use a newly verified completion to save a continuation.", 409)
        if not secrets.compare_digest(expected, pinned):
            raise ReaderError("The selected completion changed. Refresh its result before saving.", 409)
        operation = body["next_operation"]
        if (not isinstance(operation, str) or not operation.strip()
                or len(operation.encode("utf-8")) > MAX_BRANCH_OPERATION_BYTES):
            raise ReaderError("State a next operation using 1–4096 UTF-8 bytes.")
        mode = body["artifact_mode"]
        if mode not in ("append", "replace"):
            raise ReaderError("Choose append or replace for the captured artifact.")
        parent = self.artifact(job["creation_id"])
        proposed = work_state.editable_state(parent)
        result, mime = self.media(identifier)
        if mime != "text/plain; charset=utf-8":
            raise ReaderError("This completion is not supported text.", 409)
        contribution = result.decode("utf-8", errors="strict")
        if not contribution.strip():
            raise ReaderError("An empty completion cannot become a useful saved state.", 409)
        text = contribution if mode == "replace" else (
            proposed["artifact"]["text"] + "\n\n---\n\n"
            "New contribution (not automatically accepted as decisions):\n\n" + contribution)
        if len(text.encode("utf-8")) > MAX_FIELD_BYTES:
            raise ReaderError("The combined artifact exceeds this work-state profile's 65536-byte limit; it was not truncated.", 413)
        result_hash = hashlib.sha256(result).hexdigest()
        proposed["artifact"]["text"] = text
        proposed["next_operation"] = operation
        proposed["provenance"] = {
            "origin": "recorded",
            "source": (f"Reader completion {identifier}; agent {job['agent_id']}; result SHA256 {result_hash}; "
                       f"receipt SHA256 {pinned}. This identifies retained delivery evidence, not independent fidelity or truth certification."),
            "boundary": (f"Saved a completed continuation using {mode} from parent SHA256 {job['creation_id']}. "
                         "Parent decisions, relationships and open issues remain unchanged. The next operation was supplied at save time. "
                         "New prose is not automatic acceptance of new decisions."),
        }
        child = work_state.encode_state(work_state.branch_state(parent, proposed, operation=f"save-completed-continuation/{mode}"))
        return child, {"Content-Disposition": 'attachment; filename="continued.glf"',
                       "X-Glyph-Parent": job["creation_id"], "X-Glyph-Result": result_hash,
                       "X-Glyph-Receipt": pinned, "X-Glyph-Creation": hashlib.sha256(child).hexdigest()}

    @staticmethod
    def fields(body, required, optional=()):
        if not isinstance(body, dict) or not set(required).issubset(body) or set(body) - set(required) - set(optional):
            raise ReaderError("Invalid request fields.")

    def view_context(self):
        """Bind an intentional action to the exact opening and selected form."""
        return {"expected_creation_id": self.data["current"],
                "expected_kind": self.current_kind, "expected_view": self.view}

    def check_view(self, body):
        if any(not isinstance(body.get(field), str) for field in VIEW_FIELDS):
            raise ReaderError("An explicit creation, form and view are required.")
        if any(body[field] != value for field, value in self.view_context().items()):
            raise ReaderError("The open creation or form changed. Refresh the reader before trying again.", 409)

    def realize(self, body):
        self.fields(body, VIEW_FIELDS, ("agent_id",))
        self.check_view(body)
        self.expire()
        current = self.data["current"]
        if current is None:
            raise ReaderError("Open a Glyph creation first.", 409)
        kind = self.current_kind
        if kind not in DELIVERY_KINDS:
            raise ReaderError("No delivery adapter supports this creation kind.", 409)
        agents = self.state()["agents"]
        eligible = [a for a in agents if a["online"] and a["compatible"]]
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
        if any(j["creation_id"] == current and j["kind"] == kind and j["status"] in ("queued", "claimed") for j in jobs.values()):
            raise ReaderError("This form already has an unfinished realization.", 409)
        raw = self.artifact(current)
        records = decode(raw)
        profile = required_profile(records, kind)
        if not supports_profile(self.data["agents"][selected], kind, profile):
            raise ReaderError("The selected receiver no longer supports this creation's profile.", 409)
        request = realization_request(records, kind=kind)
        identifier = secrets.token_hex(16)
        directory = self.state_dir / "jobs" / identifier
        directory.mkdir()
        atomic_write(directory / "artifact.glf", raw)
        atomic_write(directory / "request.txt", request.encode("utf-8"))
        now = time.time()
        job = {"id": identifier, "creation_id": current, "agent_id": selected, "kind": kind,
               "required_profile": profile,
               "status": "queued", "error": None, "created_at": now, "updated_at": now,
               "queue_deadline": now + QUEUE_IDLE_SECONDS, "session": self.session, "view": self.view}
        candidate = dict(self.data, jobs={**jobs, identifier: job})
        # A failed state write must not leave work claimable after the caller
        # received an error. Unindexed request files remain recovery evidence.
        self.save(candidate)
        self.data = candidate
        self.open_outcome = None
        return job

    def preference(self, body):
        self.require_persistence()
        self.fields(body, ("agent_id",))
        identifier = body["agent_id"]
        if identifier is not None and (not isinstance(identifier, str) or identifier not in self.data["agents"]):
            raise ReaderError("Unknown agent.")
        self.data["preferred_agent"] = identifier
        self.save()

    def register(self, body):
        self.require_persistence()
        self.fields(body, ("id", "name", "capabilities"), ("profiles",))
        identifier, name, capabilities = body["id"], body["name"], body["capabilities"]
        if not isinstance(identifier, str) or not IDENTIFIER.fullmatch(identifier):
            raise ReaderError("Invalid agent ID.")
        if not isinstance(name, str) or not name.strip() or len(name) > 120:
            raise ReaderError("Agent name must contain 1-120 characters.")
        if not isinstance(capabilities, list) or not capabilities or len(capabilities) > len(KINDS) or any(not isinstance(c, str) or c not in KINDS for c in capabilities):
            raise ReaderError("Unsupported agent capabilities.")
        if identifier not in self.data["agents"] and len(self.data["agents"]) >= MAX_AGENTS:
            raise ReaderError("Agent capacity reached.", 409)
        capabilities = sorted(set(capabilities))
        previous = self.data["agents"].get(identifier)
        try:
            if "profiles" in body:
                profiles = normalize_profiles(capabilities, body["profiles"])
            elif previous is not None and "profiles" in previous:
                # Heartbeats from older callers can narrow the advertised kinds
                # but cannot silently widen an existing explicit profile scope.
                profiles = normalize_profiles(capabilities, {
                    kind: previous["profiles"].get(kind, []) for kind in capabilities})
            else:
                profiles = effective_profiles({"capabilities": capabilities})
        except ValueError as exc:
            raise ReaderError("Invalid receiver profile declaration.") from exc
        agent = {"id": identifier, "name": name, "capabilities": capabilities,
                 "profiles": profiles, "last_seen": time.time()}
        candidate = dict(self.data, agents={**self.data["agents"], identifier: agent})
        self.save(candidate)
        self.data = candidate
        return {"registered": identifier, "heartbeat_ttl": AGENT_TTL}

    def job_profile(self, job):
        """Re-derive a queued operation from its own pinned original bytes."""
        path = self.state_dir / "jobs" / job["id"] / "artifact.glf"
        if path.is_symlink() or path.resolve() != path:
            raise ReaderError("Queued creation evidence is unavailable.", 409)
        raw = read_bounded(path, MAX_FILE_BYTES)
        if hashlib.sha256(raw).hexdigest() != job["creation_id"]:
            raise ReaderError("Queued creation failed integrity verification.", 409)
        profile = required_profile(decode(raw), job["kind"])
        if "required_profile" in job and job["required_profile"] != profile:
            raise ReaderError("Queued creation profile no longer matches its saved operation.", 409)
        return profile

    def job_compatible(self, job, agent):
        try:
            return supports_profile(agent, job["kind"], self.job_profile(job))
        except (GlyphError, ReaderError, OSError, ValueError):
            return False

    def agent_next(self, body):
        self.fields(body, ("id",))
        identifier = body["id"]
        if not isinstance(identifier, str) or identifier not in self.data["agents"]:
            raise ReaderError("Register this agent first.", 409)
        now = time.time()
        self.expire(now)
        agent = dict(self.data["agents"][identifier], last_seen=now)
        jobs = self.data["jobs"]
        job = next((j for j in self.data["jobs"].values() if j["agent_id"] == identifier
                    and j["status"] == "queued" and self.job_compatible(j, agent)), None)
        response = None
        if job is not None:
            profile = self.job_profile(job)
            lifetime = VIDEO_JOB_SECONDS if job["kind"] == "video" else LEASE_SECONDS
            job = dict(job, status="claimed", required_profile=profile, updated_at=now, claimed_at=now,
                       lease_until=now + LEASE_SECONDS, hard_deadline=now + lifetime,
                       lease_token=secrets.token_hex(24))
            jobs = _queue_progress({**jobs, job["id"]: job}, agent, now, self.job_compatible)
            directory = self.state_dir / "jobs" / job["id"]
            response = {"id": job["id"], "creation_id": job["creation_id"], "kind": job["kind"], "request_path": str(directory / "request.txt"),
                        "required_profile": profile,
                        "artifact_path": str(directory / "artifact.glf"), "lease_token": job["lease_token"],
                        "lease_until": job["lease_until"], "hard_deadline": job["hard_deadline"]}
        candidate = dict(self.data, jobs=jobs, agents={**self.data["agents"], identifier: agent})
        self.save(candidate)
        self.data = candidate
        return {"job": response}

    def offline(self, body):
        """Stop new dispatch to an agent without inventing a job outcome."""
        self.require_persistence()
        self.fields(body, ("id",))
        identifier = body["id"]
        if not isinstance(identifier, str) or identifier not in self.data["agents"]:
            raise ReaderError("Unknown registered agent.", 409)
        self.data["agents"][identifier]["last_seen"] = 0
        self.save()
        return {"offline": identifier}

    def claimed(self, body, *, now=None):
        self.expire(now)
        identifier, agent_id = body.get("job_id"), body.get("id")
        if not isinstance(identifier, str) or not isinstance(agent_id, str):
            raise ReaderError("Invalid job or agent identifier.")
        job = self.data["jobs"].get(identifier)
        if job is None or job["agent_id"] != agent_id or job["status"] != "claimed":
            raise ReaderError("This agent has no active claim on that job.", 409)
        token = body.get("lease_token")
        if not isinstance(token, str) or not token.isascii() or not secrets.compare_digest(token, job["lease_token"]):
            raise ReaderError("Invalid job claim token.", 403)
        if "prepared_delivery" in job:
            raise ReaderError("This result was already accepted. Recover its exact delivery instead of changing the claim.", 409)
        return job

    def renew(self, body):
        """Extend an active owner's claim only within its original hard deadline."""
        self.fields(body, ("id", "job_id", "lease_token"))
        now = time.time()
        job = self.claimed(body, now=now)
        deadline = job.get("hard_deadline", job["lease_until"])
        job = dict(job, lease_until=min(now + LEASE_SECONDS, deadline), updated_at=now)
        jobs = _queue_progress({**self.data["jobs"], job["id"]: job},
                               self.data["agents"][job["agent_id"]], now, self.job_compatible)
        candidate = dict(self.data, jobs=jobs)
        self.save(candidate)
        self.data = candidate
        return {"job_id": job["id"], "lease_until": job["lease_until"], "hard_deadline": deadline}

    def complete(self, body):
        self.delivery_state()
        self.fields(body, ("id", "job_id", "result_base64", "lease_token"))
        identifier, agent_id, token = body["job_id"], body["id"], body["lease_token"]
        if not isinstance(identifier, str) or not isinstance(agent_id, str):
            raise ReaderError("Invalid job or agent identifier.")
        job = self.data["jobs"].get(identifier)
        if job is None or job["agent_id"] != agent_id:
            raise ReaderError("This agent has no delivery on that job.", 409)
        if (not isinstance(token, str) or not token or not token.isascii()
                or not secrets.compare_digest(token, job.get("lease_token", ""))):
            raise ReaderError("Invalid job claim token.", 403)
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
        elif job["kind"] == "video":
            validate_mp4(raw)
            suffix, mime = ".mp4", "video/mp4"
        elif job["kind"] in ("text", "conversation"):
            validate_text(raw)
            suffix, mime = ".txt", "text/plain; charset=utf-8"
        else:
            raise ReaderError("No delivery adapter supports this result.", 409)

        # An acknowledgement of committed bytes is independent of lease expiry.
        # Do not call expire(), save(), or update a heartbeat on this read path.
        if job["status"] == "completed":
            retained, _, receipt = self.verified_delivery(job, require_pin=True)
            if retained != raw:
                raise ReaderError("This job already has different completed result bytes.", 409)
            return {"job": self.job_view(job), "receipt": receipt}

        directory = self.state_dir / "jobs" / job["id"]
        if "prepared_delivery" not in job:
            # Preparation is the last point at which an active generation claim
            # is required. It accepts exactly these bytes, not future work.
            now = time.time()
            job = self.claimed(body, now=now)
            if any((directory / name).exists() or (directory / name).is_symlink()
                   for name in ("result" + suffix, "receipt.json")):
                raise ReaderError("Unpinned delivery files already exist; their evidence was preserved.", 409)
            prepared = {"version": 1, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
                        "completed_at": now, "claim_token_sha256": hashlib.sha256(token.encode("ascii")).hexdigest()}
            prepared["receipt_sha256"] = hashlib.sha256(receipt_bytes(delivery_receipt(job, prepared))).hexdigest()
            job = dict(job, prepared_delivery=prepared)
            self.persist_delivery(dict(self.data, jobs={**self.data["jobs"], identifier: job}), job)
        prepared = validate_prepared_delivery(job)
        if prepared["bytes"] != len(raw) or prepared["sha256"] != hashlib.sha256(raw).hexdigest():
            raise ReaderError("The supplied bytes differ from this job's accepted delivery.", 409)
        receipt = delivery_receipt(job, prepared)
        serialized_receipt = receipt_bytes(receipt)

        # Preflight BOTH existing files before filling either missing file.
        # A valid-looking sibling must never cause divergent evidence to be erased.
        missing = []
        for path, expected in ((directory / ("result" + suffix), raw),
                               (directory / "receipt.json", serialized_receipt)):
            try:
                present = read_bounded(path, len(expected))
            except FileNotFoundError:
                if path.is_symlink():
                    raise ReaderError("Delivery path is redirected; evidence was preserved.", 409)
                missing.append((path, expected))
            except (OSError, ReaderError) as exc:
                raise ReaderError("Existing delivery evidence could not be verified; it was preserved.", 409) from exc
            else:
                if present != expected or path.is_symlink():
                    raise ReaderError("Existing delivery evidence differs; it was preserved.", 409)
        try:
            for path, expected in missing:
                atomic_write(path, expected)
        except OSError as exc:
            raise ReaderError("Accepted result delivery is incomplete. Retain these exact bytes for delivery recovery.", 503) from exc
        self.verified_delivery(job, require_pin=True)
        job = self.completed_delivery_job(job)
        # Recovered historical delivery is not a new agent heartbeat/authority.
        candidate = dict(self.data, jobs={**self.data["jobs"], identifier: job})
        self.persist_delivery(candidate, job)
        return {"job": self.job_view(job), "receipt": receipt}

    def fail(self, body):
        self.require_persistence()
        self.fields(body, ("id", "job_id", "error", "lease_token"))
        job = self.claimed(body)
        if not isinstance(body["error"], str) or not body["error"].strip() or len(body["error"]) > 2000:
            raise ReaderError("A bounded error explanation is required.")
        job = dict(job, status="failed", error=body["error"], updated_at=time.time())
        candidate = dict(self.data, jobs={**self.data["jobs"], job["id"]: job})
        self.save(candidate)
        self.data = candidate
        return {"job": self.job_view(job)}

    @staticmethod
    def completed_delivery_job(job):
        prepared = validate_prepared_delivery(job)
        suffix, mime = RESULT_FORMATS[job["kind"]]
        return dict(job, status="completed", updated_at=prepared["completed_at"],
                    result_suffix=suffix, result_mime=mime,
                    receipt_sha256=prepared["receipt_sha256"], error=None)

    def verified_delivery(self, job, *, require_pin=False):
        """One G003 verifier for media, exact acknowledgements and recovery."""
        try:
            suffix, mime = RESULT_FORMATS[job["kind"]]
            prepared = validate_prepared_delivery(job) if "prepared_delivery" in job else None
            if job["status"] == "completed":
                if (job["result_suffix"], job["result_mime"]) != (suffix, mime):
                    raise ValueError("Unexpected result format")
                pinned, completed_at = job.get("receipt_sha256"), job["updated_at"]
            elif prepared is not None:
                pinned, completed_at = prepared["receipt_sha256"], prepared["completed_at"]
            else:
                raise ValueError("No accepted delivery")
            if require_pin and not pinned:
                raise ValueError("Historical delivery has no pinned receipt")
            directory = self.state_dir / "jobs" / job["id"]
            receipt_raw = read_bounded(directory / "receipt.json", 8192)
            if pinned is not None and pinned != hashlib.sha256(receipt_raw).hexdigest():
                raise ValueError("Changed delivery receipt")

            def pairs(items):
                value = {}
                for key, item in items:
                    if key in value:
                        raise ValueError("Duplicate delivery receipt field")
                    value[key] = item
                return value

            receipt = json.loads(receipt_raw, object_pairs_hook=pairs)
            if type(receipt) is not dict or set(receipt) != {"job_id", "agent_id", "creation_id", "kind", "sha256", "bytes", "completed_at"}:
                raise ValueError("Invalid delivery receipt")
            expected = {"job_id": job["id"], "agent_id": job["agent_id"], "creation_id": job["creation_id"],
                        "kind": job["kind"], "completed_at": completed_at}
            if any(receipt[key] != value for key, value in expected.items()):
                raise ValueError("Mismatched delivery receipt")
            if (type(receipt["completed_at"]) not in (int, float)
                    or not math.isfinite(receipt["completed_at"]) or receipt["completed_at"] < 0
                    or type(receipt["bytes"]) is not int or not 0 < receipt["bytes"] <= MAX_RESULT_BYTES
                    or not isinstance(receipt["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", receipt["sha256"])):
                raise ValueError("Invalid delivery size, time or digest")
            if prepared is not None and receipt != delivery_receipt(job, prepared):
                raise ValueError("Receipt differs from accepted delivery")
            data = read_bounded(directory / ("result" + suffix), MAX_RESULT_BYTES)
            if len(data) != receipt["bytes"] or hashlib.sha256(data).hexdigest() != receipt["sha256"]:
                raise ValueError("Changed realization bytes")
            return data, mime, receipt
        except (OSError, ValueError, KeyError, TypeError, RecursionError, OverflowError) as exc:
            raise ReaderError("Stored realization failed integrity verification; its delivery evidence was preserved.", 409) from exc

    def media(self, identifier):
        job = self.data["jobs"].get(identifier)
        if job and job["status"] == "completed":
            if job["id"] != identifier:
                raise ReaderError("Stored realization has a different job identity.", 409)
            data, mime, _ = self.verified_delivery(job)
            return data, mime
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

    def agent_handoff(self, identifier, kind):
        """Derive a non-generating handoff from an explicit creation and form.

        Never use the currently selected creation as a fallback. Old links keep
        referring to the same bytes when another file or form is opened.
        """
        return realization_request(decode(self.artifact(identifier)), kind=kind).encode("utf-8")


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
            elif path.startswith("/request/"):
                match = re.fullmatch(r"/request/([a-f0-9]{64})/(image|text|video|conversation)\.txt", path)
                if match is None:
                    raise ReaderError("Choose a stored Glyph and its declared form for an agent handoff.", 404)
                identifier, kind = match.groups()
                with self.server.app.lock:
                    raw = self.server.app.agent_handoff(identifier, kind)
                self.send_bytes(200, raw, "text/plain; charset=utf-8", {
                    "Content-Disposition": 'attachment; filename="glyph-handoff.txt"',
                    "X-Glyph-Creation": identifier, "X-Glyph-Form": kind,
                })
            elif path.startswith("/media/"):
                identifier = path[len("/media/"):]
                if not re.fullmatch(r"(?:[a-f0-9]{32}|preview-[a-f0-9]{64})", identifier):
                    raise ReaderError("Unknown result.", 404)
                with self.server.app.lock:
                    data, content_type = self.server.app.media(identifier)
                if content_type == "video/mp4":
                    headers = {"Accept-Ranges": "bytes"}
                    # No validators are advertised. An If-Range condition cannot
                    # be established, so return the complete representation.
                    requested = None if self.headers.get("If-Range") is not None else self.headers.get("Range")
                    try:
                        span = video_range(requested, len(data))
                    except ReaderError:
                        headers["Content-Range"] = f"bytes */{len(data)}"
                        self.send_bytes(416, b"", content_type, headers)
                        return
                    if span is not None:
                        start, end = span
                        headers["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
                        self.send_bytes(206, data[start:end + 1], content_type, headers)
                        return
                    self.send_bytes(200, data, content_type, headers)
                else:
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
            raw = self.body(MAX_FILE_BYTES if path == "/api/open" else MAX_JSON_BYTES if path == "/api/agent/complete"
                            else 32768 if path == "/api/branch" else 8192)
            binary_response = None
            with app.lock:
                if path == "/api/open":
                    app.open_and_realize(raw, unquote(self.headers.get("X-Filename", "creation.glf"), errors="strict"),
                                         self.headers.get("X-Glyph-Form"))
                    response, status = app.state(), 200
                else:
                    body = json.loads(raw.decode("utf-8"))
                    if path == "/api/realize":
                        app.realize(body)
                        response, status = app.state(), 202
                    elif path == "/api/form":
                        app.select_form(body)
                        response, status = app.state(), 200
                    elif path == "/api/preference":
                        app.preference(body)
                        response, status = app.state(), 200
                    elif path == "/api/branch":
                        binary_response = app.branch(body)
                    elif path == "/api/receiver/check":
                        app.check_receiver(body)
                        response, status = app.state(), 202
                    else:
                        actions = {"/api/agent/register": app.register, "/api/agent/next": app.agent_next,
                                   "/api/agent/offline": app.offline,
                                   "/api/agent/renew": app.renew,
                                   "/api/agent/complete": app.complete, "/api/agent/fail": app.fail}
                        if path not in actions:
                            raise ReaderError("Not found.", 404)
                        response, status = actions[path](body), 200
            if binary_response is not None:
                child, headers = binary_response
                self.send_bytes(200, child, "application/octet-stream", headers)
            else:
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
    except StateValidationError as exc:
        print(json.dumps({"error": exc.diagnostic()}, ensure_ascii=False), file=sys.stderr)
        return 2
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

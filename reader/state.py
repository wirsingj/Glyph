"""Validate persisted reader metadata without repairing or dispatching work.

Version 1 includes original records without an opening view and later optional
forms, queue/claim timing and receipt-digest fields. Missing artifact/result files are handled
by their bounded read paths; this module validates metadata and path containment.
"""

import hashlib
import json
import math
from pathlib import Path
import re

from .capabilities import PROFILES_BY_KIND, normalize_profiles


MAX_STATE_BYTES = 16 * 1024 * 1024
KINDS = {"image", "text", "video", "conversation"}
FORMATS = {"image": (".png", "image/png"), "video": (".mp4", "video/mp4"),
           "text": (".txt", "text/plain; charset=utf-8"),
           "conversation": (".txt", "text/plain; charset=utf-8")}
AGENT_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z")


class StateValidationError(ValueError):
    """A stable, nonsecret recovery diagnostic; original state is untouched."""

    status = 409

    def __init__(self, field, reason, code="invalid_persisted_state"):
        self.field, self.code = field, code
        super().__init__(f"Saved reader state cannot be opened: {field}: {reason}.")

    def diagnostic(self):
        return {"code": self.code, "field": self.field, "message": str(self),
                "state_preserved": True, "dispatch_started": False,
                "recovery": "Keep the original store. Restore a validated backup or inspect a copy before an explicit repair; no automatic repair was attempted."}


def _require(condition, field, reason):
    if not condition:
        raise StateValidationError(field, reason)


def _fields(value, required, field, optional=()):
    _require(type(value) is dict, field, "expected an object")
    _require(set(required) <= set(value) <= set(required) | set(optional), field,
             "missing or unsupported fields")


def _hex(value, size):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{" + str(size) + r"}", value) is not None


def _text(value, limit, *, nonblank=True):
    if type(value) is not str or len(value) > limit or (nonblank and not value.strip()):
        return False
    try:
        value.encode("utf-8")
    except UnicodeError:
        return False
    return True


def _time(value, field):
    try:
        valid = type(value) in (int, float) and math.isfinite(value) and value >= 0
    except OverflowError:
        valid = False
    _require(valid, field, "expected a finite nonnegative timestamp")


def _reference(value, collection, field, *, nullable=False):
    _require((nullable and value is None) or (type(value) is str and value in collection),
             field, "unknown or invalid reference")


def _kinds(value, field):
    _require(type(value) is list and 1 <= len(value) <= len(KINDS)
             and all(type(kind) is str and kind in KINDS for kind in value),
             field, "expected supported kinds")
    _require(len(set(value)) == len(value), field, "duplicate kinds")


def delivery_receipt(job, prepared):
    """The immutable receipt accepted by a prepared delivery, not a new event."""
    return {"job_id": job["id"], "agent_id": job["agent_id"],
            "creation_id": job["creation_id"], "kind": job["kind"],
            "sha256": prepared["sha256"], "bytes": prepared["bytes"],
            "completed_at": prepared["completed_at"]}


def receipt_bytes(receipt):
    # Preserve the existing delivery encoding: its exact bytes are pinned.
    return json.dumps(receipt, sort_keys=True).encode("utf-8")


def validate_prepared_delivery(job):
    field = "jobs.entry.prepared_delivery"
    prepared = job["prepared_delivery"]
    _fields(prepared, ("version", "sha256", "bytes", "completed_at",
                       "receipt_sha256", "claim_token_sha256"), field)
    _require(type(prepared["version"]) is int and prepared["version"] == 1,
             field, "unsupported preparation version")
    _require(job["status"] in {"claimed", "failed", "completed"}
             and {"lease_token", "lease_until", "claimed_at"} <= set(job),
             field, "preparation requires an original claim")
    for name in ("sha256", "receipt_sha256", "claim_token_sha256"):
        _require(_hex(prepared[name], 64), field + "." + name, "invalid digest")
    maximum = (2 if job["kind"] in {"text", "conversation"} else 32) * 1024 * 1024
    _require(type(prepared["bytes"]) is int and 0 < prepared["bytes"] <= maximum,
             field + ".bytes", "invalid result size")
    _time(prepared["completed_at"], field + ".completed_at")
    _require(job["claimed_at"] <= prepared["completed_at"]
             < min(job["lease_until"], job.get("hard_deadline", job["lease_until"])),
             field, "delivery was not accepted within its original claim")
    _require(prepared["claim_token_sha256"] == hashlib.sha256(job["lease_token"].encode("ascii")).hexdigest(),
             field, "preparation belongs to a different claim")
    _require(prepared["receipt_sha256"] == hashlib.sha256(receipt_bytes(delivery_receipt(job, prepared))).hexdigest(),
             field, "receipt identity does not match preparation")
    if job["status"] == "completed":
        _require(job.get("receipt_sha256") == prepared["receipt_sha256"]
                 and job["updated_at"] == prepared["completed_at"],
                 field, "completed metadata differs from preparation")
    return prepared


def validate_state(value, *, max_creations=100, max_jobs=200, max_agents=32):
    """Return validated metadata unchanged; do not normalize unknown data."""
    _require(type(value) is dict, "state", "expected an object")
    if type(value.get("version")) is not int or value["version"] != 1:
        raise StateValidationError("version", "unsupported or missing schema version", "unsupported_state_version")
    _fields(value, ("version", "current", "preferred_agent", "creations", "agents", "jobs", "previews"), "state")
    for field, maximum in (("creations", max_creations), ("agents", max_agents),
                           ("jobs", max_jobs), ("previews", max_creations)):
        _require(type(value[field]) is dict and len(value[field]) <= maximum, field,
                 "expected a bounded record collection")
    creations, agents, jobs = value["creations"], value["agents"], value["jobs"]
    for key, creation in creations.items():
        field = "creations.entry"
        _require(_hex(key, 64), field, "invalid creation ID")
        _fields(creation, ("id", "title", "kind", "filename"), field, ("forms",))
        _require(creation["id"] == key, field + ".id", "ID does not match its key")
        _require(_text(creation["title"], 65536) and len(creation["title"].encode("utf-8")) <= 65536,
                 field + ".title", "invalid bounded UTF-8 title")
        _require(type(creation["kind"]) is str and creation["kind"] in KINDS, field + ".kind", "unsupported kind")
        forms = creation.get("forms", [creation["kind"]])
        _kinds(forms, field + ".forms")
        _require(forms[0] == creation["kind"], field + ".forms", "default kind must be first")
        filename = creation["filename"]
        _require(_text(filename, 255, nonblank=False) and bool(filename) and filename not in (".", "..")
                 and not any(char in filename for char in "/\\\x00\r\n"), field + ".filename", "expected a simple filename")
    _reference(value["current"], creations, "current", nullable=True)
    for key, agent in agents.items():
        field = "agents.entry"
        _require(type(key) is str and AGENT_ID.fullmatch(key) is not None, field, "invalid agent ID")
        _fields(agent, ("id", "name", "capabilities", "last_seen"), field, ("profiles",))
        _require(agent["id"] == key, field + ".id", "ID does not match its key")
        _require(_text(agent["name"], 120), field + ".name", "invalid bounded name")
        _kinds(agent["capabilities"], field + ".capabilities")
        if "profiles" in agent:
            try:
                normalize_profiles(agent["capabilities"], agent["profiles"])
            except ValueError:
                _require(False, field + ".profiles", "invalid bounded profile declaration")
        _time(agent["last_seen"], field + ".last_seen")
    _reference(value["preferred_agent"], agents, "preferred_agent", nullable=True)
    for key, job in jobs.items():
        field = "jobs.entry"
        _require(_hex(key, 32), field, "invalid job ID")
        _fields(job, ("id", "creation_id", "agent_id", "kind", "status", "error",
                      "created_at", "updated_at", "session"), field,
                ("view", "lease_token", "lease_until", "claimed_at", "hard_deadline",
                 "result_suffix", "result_mime", "receipt_sha256", "queue_deadline", "prepared_delivery", "required_profile"))
        _require(job["id"] == key, field + ".id", "ID does not match its key")
        _reference(job["creation_id"], creations, field + ".creation_id")
        _reference(job["agent_id"], agents, field + ".agent_id")
        creation = creations[job["creation_id"]]
        _require(type(job["kind"]) is str and job["kind"] in creation.get("forms", [creation["kind"]]),
                 field + ".kind", "kind is not declared by the creation")
        if "required_profile" in job:
            _require(type(job["required_profile"]) is str and job["required_profile"] in PROFILES_BY_KIND[job["kind"]],
                     field + ".required_profile", "unsupported required profile")
        _require(type(job["status"]) is str and job["status"] in {"queued", "claimed", "completed", "failed"},
                 field + ".status", "unknown job status")
        for name in ("created_at", "updated_at"):
            _time(job[name], field + "." + name)
        if "queue_deadline" in job:
            _time(job["queue_deadline"], field + ".queue_deadline")
            _require(job["queue_deadline"] >= job["created_at"], field,
                     "queue deadline precedes creation")
        # Historical completions without a view remain cached under result_view;
        # never synthesize an opening identity or relabel them as fresh output.
        for name in ("session",) + (("view",) if "view" in job else ()):
            _require(_hex(job[name], 32), field + "." + name, "invalid opening identity")
        _require(_text(job["error"], 2000) if job["status"] == "failed" else job["error"] is None,
                 field + ".error", "error does not match job status")
        claim_fields = {"lease_token", "lease_until", "claimed_at", "hard_deadline"} & set(job)
        if claim_fields or job["status"] in ("claimed", "completed"):
            _require(job["status"] != "queued" and {"lease_token", "lease_until"} <= set(job),
                     field, "incomplete or unexpected claim")
            token = job["lease_token"]
            # Early version-1 stores used a 24-byte URL-safe token; current
            # claims use 24-byte hex. Both are bounded opaque claim identities.
            _require(_hex(token, 48) or (type(token) is str and re.fullmatch(r"[A-Za-z0-9_-]{32}", token) is not None),
                     field + ".lease_token", "invalid claim identity")
            for name in claim_fields - {"lease_token"}:
                _time(job[name], field + "." + name)
            if "claimed_at" in job:
                _require(job["claimed_at"] <= job["lease_until"], field, "claim starts after its lease ends")
            if "hard_deadline" in job:
                _require(job["lease_until"] <= job["hard_deadline"], field, "lease exceeds its hard deadline")
        result_fields = {"result_suffix", "result_mime", "receipt_sha256"} & set(job)
        if job["status"] == "completed":
            _require({"result_suffix", "result_mime"} <= set(job), field, "missing completed result metadata")
            _require((job["result_suffix"], job["result_mime"]) == FORMATS[job["kind"]],
                     field, "unexpected result suffix or media type")
            if "receipt_sha256" in job:
                _require(_hex(job["receipt_sha256"], 64), field + ".receipt_sha256", "invalid receipt digest")
        else:
            _require(not result_fields, field, "unfinished job has result metadata")
        if "prepared_delivery" in job:
            validate_prepared_delivery(job)
    for key, preview in value["previews"].items():
        field = "previews.entry"
        _reference(key, creations, field)
        _fields(preview, ("id", "kind", "created_at"), field)
        _require(preview["id"] == "preview-" + key and preview["kind"] == "image", field, "invalid preview identity or kind")
        creation = creations[key]
        _require("image" in creation.get("forms", [creation["kind"]]), field, "creation has no image form")
        _time(preview["created_at"], field + ".created_at")
    return value


def load_state(path, **limits):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise StateValidationError("state", "duplicate JSON field")
            result[key] = value
        return result

    def constant(_):
        raise StateValidationError("state", "nonfinite JSON value")

    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_STATE_BYTES + 1)
        _require(len(raw) <= MAX_STATE_BYTES, "state", "file exceeds the supported size limit")
        value = json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)
        return validate_state(value, **limits)
    except StateValidationError:
        raise
    except (ValueError, RecursionError) as exc:
        raise StateValidationError("state", "malformed JSON or unsupported text") from exc
    except OSError as exc:
        raise StateValidationError("state", "file could not be read", "unavailable_persisted_state") from exc


def validate_store_paths(root: Path, state=None):
    """Reject redirected managed paths before the reader writes to this store.

    This is a startup containment check, not protection from a concurrent hostile
    process replacing same-user files after validation.
    """
    paths = [(root / name, False) for name in ("state.json", "connection.json", "reader.lock")]
    paths += [(root / name, True) for name in ("artifacts", "jobs", "previews")]
    if state is not None:
        paths += [(root / "artifacts" / (key + ".glf"), False) for key in state["creations"]]
        for key, job in state["jobs"].items():
            directory = root / "jobs" / key
            paths.append((directory, True))
            paths += [(directory / name, False) for name in ("artifact.glf", "request.txt", "receipt.json", "result" + FORMATS[job["kind"]][0])]
        paths += [(root / "previews" / (preview["id"] + ".png"), False) for preview in state["previews"].values()]
    for path, directory in paths:
        try:
            safe = not path.is_symlink() and path.resolve() == path
            if path.exists():
                safe = safe and (path.is_dir() if directory else path.is_file())
        except (OSError, RuntimeError):
            safe = False
        if not safe:
            raise StateValidationError("storage", "a managed path is redirected or has the wrong file type", "unsafe_state_path")

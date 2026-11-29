"""Freeze experimental claims and evidence hashes; never execute an experiment.

This is harness infrastructure, not a GLF wire format or a fidelity certificate.
Plans contain opaque asset IDs and roles, not paths. A separate local bindings
JSON object maps those IDs to actual files (relative to that JSON's directory).
Manifests copy the bounded declarations and file hashes, never file contents or
bindings. Declarations themselves may be private: freezing does not publish or
sanitize them. Keep the returned manifest SHA-256 independently for verification.

CLI: python -m scripts.experiment_manifest freeze --plan PLAN --bindings LOCAL --output NEW
     python -m scripts.experiment_manifest verify --manifest NEW --bindings LOCAL --sha256 HASH

Required plan keys: schema_version (1), experiment_id, origin_mode,
capture_boundary, operation, allowed_variation (list), trial_count, assets
([{id, role}]), conditions ([{id, kind, description, trials, input_assets}]).
Roles: source, capture, request, adapter, rubric, dependency. At least the first
five must be present. Kinds: glyph, informed_baseline, wrong_state, diagnostic.
Each condition names an adapter and request; glyph/wrong_state also name capture.
Origin: recorded_state, native_authorship, observational_reconstruction.

Paths must identify regular, non-symlink files within the documented bounds.
Hashes bind bytes and declared roles, not capture-format validity, truth,
sufficiency, rights, runtime availability or authorship. No guarantee against concurrent hostile filesystem writers is made;
verify again before use. G014 recipient isolation/review packs are separate work.
"""

import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import tempfile


MAX_JSON_BYTES = 1024 * 1024
MAX_ASSET_BYTES = 128 * 1024 * 1024
MAX_TOTAL_BYTES = 512 * 1024 * 1024
MAX_ASSETS = 128
MAX_CONDITIONS = 64
MAX_TRIALS = 1000
ROLES = {"source", "capture", "request", "adapter", "rubric", "dependency"}
ORIGINS = {"recorded_state", "native_authorship", "observational_reconstruction"}
KINDS = {"glyph", "informed_baseline", "wrong_state", "diagnostic"}
_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z")
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_FIELDS = {"schema_version", "experiment_id", "origin_mode", "capture_boundary",
           "operation", "allowed_variation", "trial_count", "assets", "conditions"}


class ExperimentError(ValueError):
    """Invalid, changed, unsupported or unavailable experiment evidence."""


def _keys(value, expected, label):
    if type(value) is not dict or set(value) != expected:
        raise ExperimentError(f"{label}: missing or unknown fields")


def _text(value, label, maximum=4096):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ExperimentError(f"{label}: expected nonempty text")
    try:
        if len(value) > maximum or len(value.encode("utf-8")) > maximum:
            raise ExperimentError(f"{label}: text exceeds limit")
    except UnicodeError:
        raise ExperimentError(f"{label}: invalid Unicode") from None


def _identifier(value, label):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ExperimentError(f"{label}: invalid identifier")


def _integer(value, label, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ExperimentError(f"{label}: integer outside supported bounds")


def _list(value, label, minimum, maximum):
    if type(value) is not list or not minimum <= len(value) <= maximum:
        raise ExperimentError(f"{label}: list outside supported bounds")


def _digest(value, label):
    if not isinstance(value, str) or not _HASH.fullmatch(value):
        raise ExperimentError(f"{label}: expected lowercase SHA-256")


def _validate(document, frozen=False):
    _keys(document, _FIELDS | ({"kind"} if frozen else set()), "document")
    _integer(document["schema_version"], "schema_version", 1, 1)
    if frozen and document["kind"] != "glyph-experiment-manifest":
        raise ExperimentError("unsupported manifest kind")
    _identifier(document["experiment_id"], "experiment_id")
    if not isinstance(document["origin_mode"], str) or document["origin_mode"] not in ORIGINS:
        raise ExperimentError("unsupported origin_mode")
    for field in ("capture_boundary", "operation"):
        _text(document[field], field)
    _list(document["allowed_variation"], "allowed_variation", 0, 64)
    for allowance in document["allowed_variation"]:
        _text(allowance, "allowed_variation")
    _integer(document["trial_count"], "trial_count", 1, MAX_TRIALS)
    _list(document["assets"], "assets", 5, MAX_ASSETS)
    roles, total_bytes = {}, 0
    for asset in document["assets"]:
        _keys(asset, {"id", "role"} | ({"bytes", "sha256"} if frozen else set()), "asset")
        _identifier(asset["id"], "asset.id")
        if asset["id"] in roles:
            raise ExperimentError("duplicate asset identifier")
        if not isinstance(asset["role"], str) or asset["role"] not in ROLES:
            raise ExperimentError("unknown asset role")
        roles[asset["id"]] = asset["role"]
        if frozen:
            _integer(asset["bytes"], "asset.bytes", 1, MAX_ASSET_BYTES)
            _digest(asset["sha256"], "asset.sha256")
            total_bytes += asset["bytes"]
    if not ROLES.difference({"dependency"}).issubset(roles.values()):
        raise ExperimentError("source, capture, request, adapter and rubric assets are required")
    if total_bytes > MAX_TOTAL_BYTES:
        raise ExperimentError("combined assets exceed byte limit")
    _list(document["conditions"], "conditions", 1, MAX_CONDITIONS)
    conditions, trial_count = set(), 0
    for condition in document["conditions"]:
        _keys(condition, {"id", "kind", "description", "trials", "input_assets"}, "condition")
        _identifier(condition["id"], "condition.id")
        if condition["id"] in conditions:
            raise ExperimentError("duplicate condition identifier")
        conditions.add(condition["id"])
        if not isinstance(condition["kind"], str) or condition["kind"] not in KINDS:
            raise ExperimentError("unknown condition kind")
        _text(condition["description"], "condition.description")
        _integer(condition["trials"], "condition.trials", 1, MAX_TRIALS)
        trial_count += condition["trials"]
        _list(condition["input_assets"], "condition.input_assets", 2, MAX_ASSETS)
        inputs = condition["input_assets"]
        for identity in inputs:
            _identifier(identity, "condition.input_assets")
            if identity not in roles:
                raise ExperimentError("condition references unknown asset")
        if len(set(inputs)) != len(inputs):
            raise ExperimentError("condition repeats an input asset")
        input_roles = {roles[identity] for identity in inputs}
        required = {"adapter", "request"}
        if condition["kind"] in {"glyph", "wrong_state"}:
            required.add("capture")
        if not required.issubset(input_roles):
            raise ExperimentError("condition lacks required request, adapter or capture")
    if trial_count != document["trial_count"]:
        raise ExperimentError("trial_count does not equal condition trials")
    return roles


def _fingerprint(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _file_bytes(path, maximum, label, collect=False):
    """Hash one bounded file and detect replacement/change during the read."""
    try:
        path = Path(path)
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode):
            raise ExperimentError(f"{label}: regular non-symlink file required")
        if not 1 <= before.st_size <= maximum:
            raise ExperimentError(f"{label}: file size outside supported bounds")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        flags |= getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as source:
            opened = os.fstat(source.fileno())
            if not stat.S_ISREG(opened.st_mode) or _fingerprint(opened) != _fingerprint(before):
                raise ExperimentError(f"{label}: file changed before reading")
            digest, size, chunks = hashlib.sha256(), 0, []
            while True:
                chunk = source.read(min(1024 * 1024, maximum - size + 1))
                if not chunk:
                    break
                size += len(chunk)
                if size > maximum:
                    raise ExperimentError(f"{label}: file exceeds byte limit")
                digest.update(chunk)
                if collect:
                    chunks.append(chunk)
            if (size != before.st_size or _fingerprint(os.fstat(source.fileno())) != _fingerprint(before)
                    or _fingerprint(path.lstat()) != _fingerprint(before)):
                raise ExperimentError(f"{label}: file changed while reading")
        return digest.hexdigest(), size, b"".join(chunks), _fingerprint(before)
    except (OSError, TypeError, ValueError) as exc:
        if isinstance(exc, ExperimentError):
            raise
        raise ExperimentError(f"{label}: file unavailable") from None


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ExperimentError("duplicate JSON field")
        result[key] = value
    return result


def _parse(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs,
                          parse_constant=_nonfinite)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ExperimentError("invalid bounded UTF-8 JSON") from None


def _nonfinite(_):
    raise ExperimentError("nonfinite JSON")


def read_json(path):
    """Read strict bounded local plan/bindings JSON without echoing its path."""
    return _parse(_file_bytes(path, MAX_JSON_BYTES, "JSON input", collect=True)[2])


def _bindings(bindings, roles):
    if type(bindings) is not dict or set(bindings) != set(roles):
        raise ExperimentError("bindings must match the asset identifiers exactly")
    for value in bindings.values():
        if not isinstance(value, (str, Path)) or not str(value):
            raise ExperimentError("bindings must contain local file paths")


def _assets(document, bindings):
    roles = _validate(document, frozen="kind" in document)
    _bindings(bindings, roles)
    result, fingerprints, total = [], {}, 0
    for identity, role in roles.items():
        remaining = min(MAX_ASSET_BYTES, MAX_TOTAL_BYTES - total)
        digest, size, _, fingerprint = _file_bytes(bindings[identity], remaining, identity)
        total += size
        if total > MAX_TOTAL_BYTES:
            raise ExperimentError("combined assets exceed byte limit")
        result.append({"id": identity, "role": role, "bytes": size, "sha256": digest})
        fingerprints[identity] = fingerprint
    # Detect an earlier input changing while later inputs were hashed.
    for identity, fingerprint in fingerprints.items():
        try:
            if _fingerprint(Path(bindings[identity]).lstat()) != fingerprint:
                raise ExperimentError(f"{identity}: file changed during verification")
        except OSError:
            raise ExperimentError(f"{identity}: file unavailable") from None
    return result


def _canonical(document):
    raw = (json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False) + "\n").encode("utf-8")
    if len(raw) > MAX_JSON_BYTES:
        raise ExperimentError("manifest exceeds byte limit")
    return raw


def freeze(plan, bindings, output):
    """Exclusively publish a manifest; return its externally retainable receipt.

    All validation precedes publication. A temporary file is fsynced and linked
    to the new destination without replacement; unsupported atomic linking fails
    closed. Neither plan nor binding dictionaries are mutated.
    """
    _validate(plan)
    assets = _assets(plan, bindings)
    manifest = {**plan, "kind": "glyph-experiment-manifest", "assets": assets}
    _validate(manifest, frozen=True)
    raw = _canonical(manifest)
    temporary = None
    try:
        output = Path(output)
        with tempfile.NamedTemporaryFile(prefix=".glyph-manifest-", dir=output.parent, delete=False) as sink:
            temporary = Path(sink.name)
            sink.write(raw)
            sink.flush()
            os.fsync(sink.fileno())
        os.link(temporary, output)  # Atomic exclusive publication, including on Windows NTFS.
    except (OSError, TypeError, ValueError):
        raise ExperimentError("manifest publication failed; destination must be new and support atomic linking") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return {"manifest_sha256": hashlib.sha256(raw).hexdigest(),
            "asset_count": len(assets), "trial_count": plan["trial_count"]}


def verify(manifest_path, bindings, expected_sha256):
    """Verify the external frozen identity and every bound input; no execution."""
    _digest(expected_sha256, "expected manifest hash")
    digest, _, raw, _ = _file_bytes(manifest_path, MAX_JSON_BYTES, "manifest", collect=True)
    if not hmac.compare_digest(digest, expected_sha256):
        raise ExperimentError("manifest hash changed")
    manifest = _parse(raw)
    _validate(manifest, frozen=True)
    if raw != _canonical(manifest):
        raise ExperimentError("manifest is not canonical")
    actual = _assets(manifest, bindings)
    if actual != manifest["assets"]:
        raise ExperimentError("asset bytes or hash changed")
    return {"manifest_sha256": digest, "asset_count": len(actual),
            "trial_count": manifest["trial_count"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("freeze", help="freeze a plan and actual local input hashes")
    prepare.add_argument("--plan", type=Path, required=True)
    prepare.add_argument("--output", type=Path, required=True)
    check = sub.add_parser("verify", help="verify frozen identity and current inputs")
    check.add_argument("--manifest", type=Path, required=True)
    check.add_argument("--sha256", required=True)
    for command in (prepare, check):
        command.add_argument("--bindings", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        bindings = read_json(args.bindings)
        if type(bindings) is not dict or not all(isinstance(value, str) and value for value in bindings.values()):
            raise ExperimentError("bindings must be a JSON object of local file paths")
        bindings = {key: args.bindings.parent / value for key, value in bindings.items()}
        result = (freeze(read_json(args.plan), bindings, args.output) if args.command == "freeze"
                  else verify(args.manifest, bindings, args.sha256))
    except ExperimentError as exc:
        parser.exit(1, f"experiment: {exc}\n")
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

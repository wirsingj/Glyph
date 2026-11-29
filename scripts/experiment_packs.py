"""Prepare recipient inputs, retain trial evidence, and build blinded review packs.

No generation or artifact-declared code is executed. Recipient directories are
file inventories, not OS sandboxes. Copy only each recipient directory to its
receiver; the coordinator index and reviewer references are private. Byte/hash
and explicit-reference checks do not establish semantic secrecy or fidelity.

Use ``python -m scripts.experiment_packs --help`` for the bounded CLI. Keep the
returned pack/receipt hashes separately. Existing outputs are never replaced;
an interrupted new directory is retained and is invalid without its final index.
"""

import argparse
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat

from scripts import experiment_manifest as manifest


ExperimentError = manifest.ExperimentError
MAX_PACK_FILES = 4096
MAX_PACK_BYTES = manifest.MAX_TOTAL_BYTES
STATUSES = {"success", "failure", "unsupported"}
ALL_STATUSES = STATUSES | {"not_attempted"}
_TRIAL = re.compile(r"t_[0-9a-f]{32}\Z")
_INPUT = re.compile(r"input-[0-9]{3}\.[a-z0-9]{1,5}\Z")
_EXTENSIONS = {".glf", ".txt", ".json", ".png", ".jpg", ".jpeg", ".webp",
               ".mp4", ".wav", ".mp3", ".py", ".pyz", ".bin", ".md"}


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _raw(path, maximum=manifest.MAX_ASSET_BYTES, label="input"):
    return manifest._file_bytes(path, maximum, label, collect=True)[2]


def _json(path):
    return manifest.read_json(path)


def _write(path, raw):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as sink:
        sink.write(raw)
        sink.flush()
        os.fsync(sink.fileno())


def _write_json(path, value):
    raw = manifest._canonical(value)
    _write(path, raw)
    return _hash(raw)


def _new_directory(path):
    path = Path(path)
    path.mkdir()  # Exclusive, including an existing empty directory or symlink.
    return path


def _outside_pack(pack, output):
    if Path(output).resolve().is_relative_to(Path(pack).resolve()):
        raise ExperimentError("new evidence must be outside the immutable recipient pack")


def _outcome_fields(status, reason, elapsed_seconds):
    if not isinstance(status, str) or status not in STATUSES:
        raise ExperimentError("unsupported outcome status")
    if not isinstance(reason, str) or "\0" in reason:
        raise ExperimentError("outcome reason is invalid or exceeds its bound")
    try:
        if len(reason.encode("utf-8")) > 4096:
            raise ExperimentError("outcome reason exceeds its bound")
    except UnicodeError:
        raise ExperimentError("outcome reason contains invalid Unicode") from None
    if elapsed_seconds is not None and (type(elapsed_seconds) not in (int, float)
            or not 0 <= elapsed_seconds <= 7 * 24 * 60 * 60):
        raise ExperimentError("elapsed_seconds is outside supported bounds")


def _extension(path):
    suffix = Path(path).suffix.lower()
    return suffix if suffix in _EXTENSIONS else ".bin"


def _inventory(root):
    root = Path(root)
    if not stat.S_ISDIR(root.lstat().st_mode):
        raise ExperimentError("pack root must be a regular non-symlink directory")
    pending, files, directories = [root], set(), set()
    while pending:
        directory = pending.pop()
        with os.scandir(directory) as entries:
            for entry in entries:
                name = Path(entry.path).relative_to(root).as_posix()
                mode = entry.stat(follow_symlinks=False).st_mode
                if stat.S_ISDIR(mode):
                    directories.add(name)
                    pending.append(Path(entry.path))
                elif stat.S_ISREG(mode):
                    files.add(name)
                else:
                    raise ExperimentError("pack contains a symlink or nonregular entry")
                if len(files) + len(directories) > MAX_PACK_FILES:
                    raise ExperimentError("pack inventory exceeds its bound")
    return files, directories


def _exact_inventory(root, expected_files):
    directories = set()
    for name in expected_files:
        for parent in Path(name).parents:
            if str(parent) != ".":
                directories.add(parent.as_posix())
    actual_files, actual_directories = _inventory(root)
    if actual_files != set(expected_files) or actual_directories != directories:
        raise ExperimentError("pack inventory contains missing or unknown inputs")


def _file_matches(path, descriptor):
    digest, size, _, _ = manifest._file_bytes(path, manifest.MAX_ASSET_BYTES, "pack evidence")
    if digest != descriptor["sha256"] or size != descriptor["bytes"]:
        raise ExperimentError("pack evidence bytes or hash changed")


def _condition_policy(document):
    assets = {asset["id"]: asset for asset in document["assets"]}
    withheld = {asset["sha256"] for asset in assets.values() if asset["role"] in {"source", "rubric"}}
    glyph_captures = [{assets[name]["sha256"] for name in condition["input_assets"]
                       if assets[name]["role"] == "capture"}
                      for condition in document["conditions"] if condition["kind"] == "glyph"]
    for condition in document["conditions"]:
        for name in condition["input_assets"]:
            asset = assets[name]
            if asset["role"] in {"source", "rubric"} or asset["sha256"] in withheld:
                raise ExperimentError("recipient inputs contain a source/rubric asset or byte-identical alias")
        if condition["kind"] == "wrong_state":
            captures = {assets[name]["sha256"] for name in condition["input_assets"]
                        if assets[name]["role"] == "capture"}
            if captures in glyph_captures:
                raise ExperimentError("wrong-state capture is identical to a Glyph condition")
    return assets


def _verified_manifest(path, bindings, expected):
    manifest.verify(path, bindings, expected)
    raw = _raw(path, manifest.MAX_JSON_BYTES, "manifest")
    if _hash(raw) != expected:
        raise ExperimentError("manifest changed during preparation")
    document = manifest._parse(raw)
    _condition_policy(document)
    return document, raw


def _check_leakage(document, bindings, contents):
    private = [asset for asset in document["assets"] if asset["role"] in {"source", "rubric"}]
    references = set()
    for asset in private:
        path = Path(bindings[asset["id"]])
        # Original names/paths are explicit reference leakage; no semantic
        # similarity or arbitrary fragments of rubric prose are compared.
        for value in (str(path), str(path.absolute()), path.name):
            if len(value) >= 4:
                references.update((value.encode("utf-8"), value.replace("\\", "/").encode("utf-8"),
                                   value.replace("\\", "\\\\").encode("utf-8")))
    inputs = {name for condition in document["conditions"] for name in condition["input_assets"]}
    for name in inputs:
        raw = contents[name]
        if any(reference in raw for reference in references):
            raise ExperimentError("recipient input contains an explicit source/rubric file reference")
        for asset in private:
            hidden = contents[asset["id"]]
            # Whole-file copies/embeddings only. Short coincidental phrases are
            # not a secrecy test; exact complete aliases were rejected by hash.
            if len(hidden) >= 64 and (hidden in raw or base64.b64encode(hidden) in raw):
                raise ExperimentError("recipient input embeds complete source/rubric bytes")


def _recipient_info(trial):
    return {"schema_version": 1, "kind": "glyph-recipient-inputs", "trial_id": trial["id"],
            "inputs": [{key: item[key] for key in ("file", "role", "bytes", "sha256")}
                       for item in trial["inputs"]]}


def prepare(manifest_path, bindings, expected_sha256, output):
    document, frozen_raw = _verified_manifest(manifest_path, bindings, expected_sha256)
    contents = {asset["id"]: _raw(bindings[asset["id"]]) for asset in document["assets"]}
    for asset in document["assets"]:
        if len(contents[asset["id"]]) != asset["bytes"] or _hash(contents[asset["id"]]) != asset["sha256"]:
            raise ExperimentError("input changed during packaging")
    _check_leakage(document, bindings, contents)
    assets = {asset["id"]: asset for asset in document["assets"]}
    trials, total = [], len(frozen_raw)
    for condition in document["conditions"]:
        for ordinal in range(1, condition["trials"] + 1):
            inputs = []
            for number, name in enumerate(condition["input_assets"]):
                asset = assets[name]
                inputs.append({**asset, "file": f"input-{number:03d}{_extension(bindings[name])}"})
                total += asset["bytes"]
            trials.append({"id": "t_" + secrets.token_hex(16), "condition": condition["id"],
                           "ordinal": ordinal, "inputs": inputs})
    if total > MAX_PACK_BYTES or sum(len(trial["inputs"]) + 2 for trial in trials) + 3 > MAX_PACK_FILES:
        raise ExperimentError("expanded recipient pack exceeds its bound")
    index = {"schema_version": 1, "kind": "glyph-recipient-pack", "manifest_sha256": expected_sha256,
             "trials": trials}
    manifest._canonical(index)  # Bound before creating output.
    output = _new_directory(output)
    _write(output / "manifest.json", frozen_raw)
    for trial in trials:
        directory = output / "recipients" / trial["id"]
        for item in trial["inputs"]:
            _write(directory / item["file"], contents[item["id"]])
        _write_json(directory / "inputs.json", _recipient_info(trial))
    pack_hash = _write_json(output / "index.json", index)
    return {"pack_sha256": pack_hash, "manifest_sha256": expected_sha256,
            "trial_ids": [trial["id"] for trial in trials]}


def verify_pack(directory, expected_sha256):
    manifest._digest(expected_sha256, "pack hash")
    directory = Path(directory)
    _inventory(directory)  # Reject symlink parents before reading any pack file.
    raw = _raw(directory / "index.json", manifest.MAX_JSON_BYTES, "pack index")
    if not hmac.compare_digest(_hash(raw), expected_sha256):
        raise ExperimentError("recipient pack index hash changed")
    index = manifest._parse(raw)
    manifest._keys(index, {"schema_version", "kind", "manifest_sha256", "trials"}, "pack index")
    manifest._integer(index["schema_version"], "schema_version", 1, 1)
    if index["kind"] != "glyph-recipient-pack":
        raise ExperimentError("unsupported recipient pack")
    frozen_raw = _raw(directory / "manifest.json", manifest.MAX_JSON_BYTES, "pack manifest")
    if _hash(frozen_raw) != index["manifest_sha256"]:
        raise ExperimentError("pack manifest hash changed")
    document = manifest._parse(frozen_raw)
    manifest._validate(document, frozen=True)
    assets = _condition_policy(document)
    conditions = {condition["id"]: condition for condition in document["conditions"]}
    expected_pairs = {(condition["id"], ordinal) for condition in document["conditions"]
                      for ordinal in range(1, condition["trials"] + 1)}
    manifest._list(index["trials"], "trials", 1, manifest.MAX_TRIALS)
    seen_ids, pairs, files, total = set(), set(), {"index.json", "manifest.json"}, 0
    for trial in index["trials"]:
        manifest._keys(trial, {"id", "condition", "ordinal", "inputs"}, "trial")
        if not isinstance(trial["id"], str) or not _TRIAL.fullmatch(trial["id"]) or trial["id"] in seen_ids:
            raise ExperimentError("invalid or duplicate trial identifier")
        seen_ids.add(trial["id"])
        manifest._identifier(trial["condition"], "condition")
        manifest._integer(trial["ordinal"], "ordinal", 1, manifest.MAX_TRIALS)
        pair = (trial["condition"], trial["ordinal"])
        if pair not in expected_pairs or pair in pairs:
            raise ExperimentError("unexpected or duplicate declared trial")
        pairs.add(pair)
        condition = conditions[trial["condition"]]
        manifest._list(trial["inputs"], "trial inputs", 2, manifest.MAX_ASSETS)
        if [item.get("id") if type(item) is dict else None for item in trial["inputs"]] != condition["input_assets"]:
            raise ExperimentError("recipient input inventory differs from frozen condition")
        prefix = "recipients/" + trial["id"] + "/"
        for item in trial["inputs"]:
            manifest._keys(item, {"id", "role", "bytes", "sha256", "file"}, "recipient input")
            if not isinstance(item["file"], str) or not _INPUT.fullmatch(item["file"]):
                raise ExperimentError("invalid recipient filename")
            if {key: item[key] for key in ("id", "role", "bytes", "sha256")} != assets[item["id"]]:
                raise ExperimentError("recipient input differs from frozen asset")
            name = prefix + item["file"]
            if name in files:
                raise ExperimentError("duplicate recipient filename")
            files.add(name)
            total += item["bytes"]
            if total > MAX_PACK_BYTES:
                raise ExperimentError("recipient pack exceeds byte limit")
            _file_matches(directory / name, item)
        receipt = prefix + "inputs.json"
        files.add(receipt)
        if _raw(directory / receipt, manifest.MAX_JSON_BYTES) != manifest._canonical(_recipient_info(trial)):
            raise ExperimentError("recipient supplied-input inventory changed")
    if pairs != expected_pairs:
        raise ExperimentError("recipient pack omits declared trials")
    _exact_inventory(directory, files)
    return document, index


def record(pack, pack_sha256, trial_id, status, supplied_inputs, output, *, result=None,
           evidence=(), reason="", elapsed_seconds=None):
    _outside_pack(pack, output)
    _outcome_fields(status, reason, elapsed_seconds)
    document, index = verify_pack(pack, pack_sha256)
    trial = next((item for item in index["trials"] if item["id"] == trial_id), None)
    if trial is None:
        raise ExperimentError("unknown trial or unsupported outcome status")
    expected = {item["file"]: item for item in trial["inputs"]}
    if type(supplied_inputs) is not dict or set(supplied_inputs) != set(expected):
        raise ExperimentError("actual supplied input inventory must match the frozen recipient exactly")
    for name, path in supplied_inputs.items():
        _file_matches(path, expected[name])
    if status == "success" and result is None:
        raise ExperimentError("a successful trial requires an actual result file")
    if not isinstance(evidence, (list, tuple)) or len(evidence) > 32:
        raise ExperimentError("too many trial evidence files")
    copied, total = [], 0
    for kind, paths in (("result", [] if result is None else [result]), ("evidence", evidence)):
        for number, path in enumerate(paths):
            raw = _raw(path)
            total += len(raw)
            if total > MAX_PACK_BYTES:
                raise ExperimentError("trial evidence exceeds byte limit")
            name = f"{kind}-{number:03d}{_extension(path)}"
            copied.append(({"kind": kind, "file": name, "bytes": len(raw), "sha256": _hash(raw)}, raw))
    receipt = {"schema_version": 1, "kind": "glyph-trial-receipt", "pack_sha256": pack_sha256,
               "manifest_sha256": index["manifest_sha256"], "trial_id": trial_id, "status": status,
               "supplied_inputs": _recipient_info(trial)["inputs"], "reason": reason,
               "elapsed_seconds": elapsed_seconds, "files": [item for item, _ in copied]}
    output = _new_directory(output)
    for item, raw in copied:
        _write(output / item["file"], raw)
    receipt_hash = _write_json(output / "receipt.json", receipt)
    return {"trial_id": trial_id, "receipt_sha256": receipt_hash, "status": status}


def _records(pack, pack_sha256, bindings):
    document, index = verify_pack(pack, pack_sha256)
    if type(bindings) is not dict or set(bindings) - {trial["id"] for trial in index["trials"]}:
        raise ExperimentError("record bindings contain unknown trials")
    rows = []
    for trial in index["trials"]:
        binding = bindings.get(trial["id"])
        if binding is None:
            rows.append((trial, None, None, None))
            continue
        manifest._keys(binding, {"directory", "sha256"}, "record binding")
        manifest._digest(binding["sha256"], "receipt hash")
        directory = Path(binding["directory"])
        _inventory(directory)
        raw = _raw(directory / "receipt.json", manifest.MAX_JSON_BYTES, "trial receipt")
        if _hash(raw) != binding["sha256"]:
            raise ExperimentError("trial receipt hash changed")
        receipt = manifest._parse(raw)
        manifest._keys(receipt, {"schema_version", "kind", "pack_sha256", "manifest_sha256", "trial_id",
                                 "status", "supplied_inputs", "reason", "elapsed_seconds", "files"}, "receipt")
        _outcome_fields(receipt["status"], receipt["reason"], receipt["elapsed_seconds"])
        manifest._integer(receipt["schema_version"], "schema_version", 1, 1)
        if (receipt["kind"] != "glyph-trial-receipt"
                or receipt["pack_sha256"] != pack_sha256 or receipt["manifest_sha256"] != index["manifest_sha256"]
                or receipt["trial_id"] != trial["id"] or receipt["status"] not in STATUSES
                or receipt["supplied_inputs"] != _recipient_info(trial)["inputs"]):
            raise ExperimentError("trial receipt does not bind the frozen recipient")
        manifest._list(receipt["files"], "evidence files", 0, 33)
        expected, results, total = {"receipt.json"}, [], 0
        for item in receipt["files"]:
            manifest._keys(item, {"kind", "file", "bytes", "sha256"}, "evidence file")
            if item["kind"] not in {"result", "evidence"} or not isinstance(item["file"], str) or not re.fullmatch(
                    r"(?:result|evidence)-[0-9]{3}\.[a-z0-9]{1,5}", item["file"]):
                raise ExperimentError("invalid evidence filename or kind")
            if not item["file"].startswith(item["kind"] + "-"):
                raise ExperimentError("evidence filename disagrees with its kind")
            manifest._integer(item["bytes"], "evidence bytes", 1, manifest.MAX_ASSET_BYTES)
            manifest._digest(item["sha256"], "evidence hash")
            if item["file"] in expected:
                raise ExperimentError("duplicate evidence filename")
            expected.add(item["file"])
            total += item["bytes"]
            if total > MAX_PACK_BYTES:
                raise ExperimentError("trial evidence exceeds byte limit")
            _file_matches(directory / item["file"], item)
            if item["kind"] == "result":
                results.append(item)
        if len(results) > 1 or (receipt["status"] == "success" and len(results) != 1):
            raise ExperimentError("trial receipt has missing or ambiguous result")
        _exact_inventory(directory, expected)
        rows.append((trial, receipt, directory, binding["sha256"]))
    return document, index, rows


def review(pack, pack_sha256, bindings, record_bindings, output):
    _outside_pack(pack, output)
    document, index, rows = _records(pack, pack_sha256, record_bindings)
    _verified_manifest(Path(pack) / "manifest.json", bindings, index["manifest_sha256"])
    conditions = {item["id"]: item for item in document["conditions"]}
    references, payloads, total = [], [], 0
    for asset in document["assets"]:
        if asset["role"] in {"source", "rubric"}:
            name = f"reference-{len(references):03d}{_extension(bindings[asset['id']])}"
            raw = _raw(bindings[asset["id"]])
            if len(raw) != asset["bytes"] or _hash(raw) != asset["sha256"]:
                raise ExperimentError("review reference changed")
            references.append({"role": asset["role"], "file": name, "bytes": len(raw), "sha256": _hash(raw)})
            payloads.append(("reviewers/" + name, raw))
            total += len(raw)
    secrets.SystemRandom().shuffle(rows)
    items, mapping = [], {}
    for trial, receipt, directory, receipt_hash in rows:
        identity = "r_" + secrets.token_hex(16)
        status = receipt["status"] if receipt else "not_attempted"
        result = next((item for item in receipt["files"] if item["kind"] == "result"), None) if receipt else None
        reviewed_result = None
        if result is not None:
            raw = _raw(directory / result["file"])
            if len(raw) != result["bytes"] or _hash(raw) != result["sha256"]:
                raise ExperimentError("review candidate changed")
            name = identity + _extension(result["file"])
            reviewed_result = {"file": name, "bytes": len(raw), "sha256": _hash(raw)}
            payloads.append(("reviewers/" + name, raw))
            total += len(raw)
        items.append({"id": identity, "status": status, "result": reviewed_result})
        mapping[identity] = {"trial_id": trial["id"], "condition": trial["condition"],
                             "condition_kind": conditions[trial["condition"]]["kind"],
                             "ordinal": trial["ordinal"], "receipt_sha256": receipt_hash}
    if total > MAX_PACK_BYTES:
        raise ExperimentError("review pack exceeds byte limit")
    public_view = {"schema_version": 1, "kind": "glyph-blind-review", "references": references, "items": items,
                   "instruction": "Assess each candidate against the complete original and rubric. "
                                  "Failures, unsupported and unattempted trials remain in the denominator."}
    private = {"schema_version": 1, "pack_sha256": pack_sha256,
               "manifest_sha256": index["manifest_sha256"], "mapping": mapping}
    manifest._canonical(public_view)
    manifest._canonical(private)
    output = _new_directory(output)
    for name, raw in payloads:
        _write(output / name, raw)
    mapping_hash = _write_json(output / "private-map.json", private)
    review_hash = _write_json(output / "reviewers/review.json", public_view)
    _write_json(output / "index.json", {"schema_version": 1, "kind": "glyph-review-pack",
                "review_sha256": review_hash, "private_map_sha256": mapping_hash,
                "trial_count": len(items)})
    return {"review_sha256": review_hash, "private_map_sha256": mapping_hash, "trial_count": len(items)}


def export_public(pack, pack_sha256, record_bindings, output):
    _outside_pack(pack, output)
    document, index, rows = _records(pack, pack_sha256, record_bindings)
    conditions = {item["id"]: item["kind"] for item in document["conditions"]}
    counts, trials = {status: 0 for status in sorted(ALL_STATUSES)}, []
    for trial, receipt, _, receipt_hash in rows:
        status = receipt["status"] if receipt else "not_attempted"
        counts[status] += 1
        result = next((item for item in receipt["files"] if item["kind"] == "result"), None) if receipt else None
        trials.append({"condition_kind": conditions[trial["condition"]], "ordinal": trial["ordinal"],
                       "status": status, "receipt_sha256": receipt_hash,
                       "result_sha256": result["sha256"] if result else None,
                       "result_bytes": result["bytes"] if result else None,
                       "elapsed_seconds": receipt["elapsed_seconds"] if receipt else None})
    summary = {"schema_version": 1, "kind": "glyph-experiment-public-summary",
               "manifest_sha256": index["manifest_sha256"], "pack_sha256": pack_sha256,
               "trial_count": len(rows), "counts": counts, "trials": trials,
               "scope": "Delivery outcomes only; no fidelity or semantic advantage is certified. "
                        "Source, rubric, input, output and free-text bodies are excluded."}
    return {"export_sha256": _write_json(output, summary), "trial_count": len(rows)}


def _local_bindings(path):
    value = _json(path)
    if type(value) is not dict or not all(isinstance(item, str) and item for item in value.values()):
        raise ExperimentError("local bindings must map identifiers to file paths")
    return {key: Path(path).parent / item for key, item in value.items()}


def _record_bindings(path):
    value = _json(path)
    if type(value) is not dict:
        raise ExperimentError("record bindings must be an object")
    result = {}
    for identity, binding in value.items():
        manifest._keys(binding, {"directory", "sha256"}, "record binding")
        if not isinstance(binding["directory"], str) or not binding["directory"]:
            raise ExperimentError("record directory must be a local path")
        result[identity] = {**binding, "directory": Path(path).parent / binding["directory"]}
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prepare_parser = sub.add_parser("prepare")
    prepare_parser.add_argument("--manifest", type=Path, required=True)
    prepare_parser.add_argument("--sha256", required=True)
    prepare_parser.add_argument("--bindings", type=Path, required=True)
    record_parser = sub.add_parser("record")
    record_parser.add_argument("--trial", required=True)
    record_parser.add_argument("--status", choices=sorted(STATUSES), required=True)
    record_parser.add_argument("--supplied-inputs", type=Path, required=True)
    record_parser.add_argument("--result", type=Path)
    record_parser.add_argument("--evidence", type=Path, action="append", default=[])
    record_parser.add_argument("--reason", default="")
    record_parser.add_argument("--elapsed-seconds", type=float)
    review_parser = sub.add_parser("review")
    review_parser.add_argument("--bindings", type=Path, required=True)
    export_parser = sub.add_parser("export")
    for child in (review_parser, export_parser):
        child.add_argument("--records", type=Path, required=True)
    for child in (record_parser, review_parser, export_parser):
        child.add_argument("--pack", type=Path, required=True)
        child.add_argument("--pack-sha256", required=True)
    for child in (prepare_parser, record_parser, review_parser, export_parser):
        child.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            result = prepare(args.manifest, _local_bindings(args.bindings), args.sha256, args.output)
        elif args.command == "record":
            result = record(args.pack, args.pack_sha256, args.trial, args.status,
                            _local_bindings(args.supplied_inputs), args.output, result=args.result,
                            evidence=args.evidence, reason=args.reason, elapsed_seconds=args.elapsed_seconds)
        elif args.command == "review":
            result = review(args.pack, args.pack_sha256, _local_bindings(args.bindings),
                            _record_bindings(args.records), args.output)
        else:
            result = export_public(args.pack, args.pack_sha256, _record_bindings(args.records), args.output)
    except (ExperimentError, OSError, TypeError, ValueError):
        # Underlying exceptions can contain local paths; keep the CLI bounded.
        parser.exit(1, "experiment packs: invalid, changed, unavailable or existing evidence; no overwrite performed\n")
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

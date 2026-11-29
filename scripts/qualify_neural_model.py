"""Qualify a receiver on the frozen text task before creating neural .glf files.

Collection uses fresh processes and saves every result. Independent judgments
are supplied afterward; failed or unreviewed candidates cannot open the gate.
This is selection on six known cases, not a held-out generalization benchmark.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.neural_cases import CONTINUATION_RUBRIC, SCORING_VERSION, cases, score, score_pairs
from scripts.neural_probe import model_identity
from scripts.run_neural_experiment import digest, invoke, write_json
from scripts.neural_dependencies import SCOPE, local_sources, source_hashes, snapshot_sources, verify_sources

MAX_JSON_BYTES = 8 * 1024 * 1024


def code_paths():
    return local_sources(ROOT, ("scripts/qualify_neural_model.py", "scripts/neural_probe.py"))


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field in qualification evidence")
        result[key] = value
    return result


def read_json(path):
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_JSON_BYTES + 1)
    if len(data) > MAX_JSON_BYTES:
        raise ValueError("qualification JSON exceeds the evidence bound")
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique_object)


def response_hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def same_response(left, right):
    return all(left.get(key) == right.get(key) and key in left and key in right
               for key in ("text", "token_ids", "first_logits_sha256", "stopped_on_eos"))


def collect(args):
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    model = args.model_dir.resolve()
    protocol = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "scoring_version": SCORING_VERSION, "cases": cases(),
        "max_new_tokens": args.max_new_tokens, "anchor_position": args.anchor_position,
        "python": str(args.python.resolve()), "model_directory": str(model),
        "model_manifest_sha256": digest(model / "probe-model-manifest.json"),
        "local_dependency_scope": SCOPE,
        "code_sha256": source_hashes(ROOT, code_paths()),
        "continuation_rubric": CONTINUATION_RUBRIC,
        "gate": "All six source acknowledgments accurate; all six text responses strict JSON, "
                "exact bindings and all four prose criteria; all three opposed pairs pass. "
                "No answer repair, task changes, missing-trial exclusions or KV serialization.",
        "limit": "Qualification selects a model on these known cases; it is not held-out evidence.",
    }
    write_json(output / "protocol.json", protocol)
    protocol_sha = digest(output / "protocol.json")
    snapshot_sources(ROOT, output / "runtime", protocol["code_sha256"])

    def checked_invoke(command, directory):
        if digest(output / "protocol.json") != protocol_sha:
            raise ValueError("qualification protocol changed before invocation")
        verify_sources(ROOT, output / "runtime", protocol["code_sha256"], code_paths())
        return invoke(command, directory)

    command = [str(args.python.resolve()), "-I", str(ROOT / "scripts/neural_probe.py")]
    common = ["--model-dir", str(model), "--max-new-tokens", str(args.max_new_tokens)]
    rows, blind, mapping, evidence_hashes = [], [], {}, {}
    for index, case in enumerate(cases()):
        directory = output / "case" / f"{index:02d}"
        directory.mkdir(parents=True)
        fixture = {key: case[key] for key in ("private_context", "public_context", "query")}
        write_json(directory / "fixture.json", fixture)
        (directory / "query.txt").write_text(case["query"], encoding="utf-8")
        source_path = directory / "source.json"
        source_process = checked_invoke(command + ["source-text", "--fixture", str(directory / "fixture.json"),
            "--output", str(source_path), "--anchor-position", str(args.anchor_position)] + common,
            directory / "source-process")
        source = read_json(source_path) if source_path.exists() else {}
        response = source.get("source_response") or {}
        context = case["private_context"] + "\n" + response.get("text", "") + "\n" + case["public_context"]
        (directory / "context.txt").write_text(context, encoding="utf-8")
        baseline_path = directory / "baseline.json"
        process = checked_invoke(command + ["baseline", "--context-file", str(directory / "context.txt"),
            "--query-file", str(directory / "query.txt"), "--output", str(baseline_path)] + common,
            directory / "baseline-process")
        baseline = read_json(baseline_path) if baseline_path.exists() else {}
        row = {"case_id": case["id"], "directory": str(directory.relative_to(output)),
               "source_process": source_process, "baseline_process": process,
               "source": source, "baseline": baseline, "score": score(baseline.get("text", ""), case)}
        rows.append(row)
        write_json(directory / "assessment.json", row)
        for kind, result in (("source", response), ("continuation", baseline)):
            item_id = uuid.uuid4().hex
            text = result.get("text", "")
            blind.append({"id": item_id, "kind": kind, "public_context": case["public_context"],
                          "expected": case["expected"], "text": text,
                          "text_sha256": response_hash(text), "stopped_on_eos": result.get("stopped_on_eos")})
            mapping[item_id] = {"case_id": case["id"], "kind": kind}
        print(json.dumps({"stage": "qualification", "case": case["id"],
                          "source_exit": source_process["exit_code"], "baseline_exit": process["exit_code"],
                          "score": row["score"]}), flush=True)
    for path in sorted((output / "case").rglob("*")):
        if path.is_file():
            evidence_hashes[path.relative_to(output).as_posix()] = digest(path)
    random.SystemRandom().shuffle(blind)
    write_json(output / "blind-input.json", {"rubric": CONTINUATION_RUBRIC, "items": blind})
    write_json(output / "blind-map.json", mapping)
    write_json(output / "collection.json", {"protocol_sha256": protocol_sha,
        "rows": rows, "evidence_sha256": evidence_hashes,
        "blind_input_sha256": digest(output / "blind-input.json"),
        "blind_map_sha256": digest(output / "blind-map.json")})
    check_frozen(output, model, args.max_new_tokens, args.anchor_position)
    return 0 if all(row["score"]["decision_exact"] and row["source_process"]["exit_code"] == 0
                    and row["baseline_process"]["exit_code"] == 0 for row in rows) else 2


def check_frozen(directory, model_dir, max_new_tokens, anchor_position):
    directory = Path(directory).resolve()
    protocol = read_json(directory / "protocol.json")
    collection = read_json(directory / "collection.json")
    if digest(directory / "protocol.json") != collection["protocol_sha256"]:
        raise ValueError("qualification protocol changed")
    if protocol["cases"] != cases() or protocol["scoring_version"] != SCORING_VERSION:
        raise ValueError("qualification used different cases or scoring")
    if protocol["continuation_rubric"] != [list(item) for item in CONTINUATION_RUBRIC]:
        raise ValueError("qualification prose rubric differs")
    if protocol["max_new_tokens"] != max_new_tokens or protocol["anchor_position"] != anchor_position:
        raise ValueError("qualification generation/layout settings differ")
    if digest(Path(model_dir) / "probe-model-manifest.json") != protocol["model_manifest_sha256"]:
        raise ValueError("qualification model manifest differs")
    if protocol.get("local_dependency_scope") != SCOPE:
        raise ValueError("qualification predates complete local dependency snapshots; "
                         "preserve historical evidence and collect a new qualification")
    verify_sources(ROOT, directory / "runtime", protocol["code_sha256"], code_paths())
    inventory = {path.relative_to(directory).as_posix() for path in (directory / "case").rglob("*")
                 if path.is_file()}
    if not inventory or set(collection["evidence_sha256"]) != inventory:
        raise ValueError("qualification evidence inventory is incomplete")
    for name, value in collection["evidence_sha256"].items():
        path = (directory / name).resolve()
        if not path.is_relative_to(directory) or digest(path) != value:
            raise ValueError("qualification evidence changed")
    for name, key in (("blind-input.json", "blind_input_sha256"), ("blind-map.json", "blind_map_sha256")):
        if digest(directory / name) != collection[key]:
            raise ValueError("qualification blinded material changed")
    validate_rows(directory, protocol, collection)
    return protocol, collection


def validate_rows(directory, protocol, collection):
    """Bind copied summaries to the raw model inputs, outputs and process receipts."""
    frozen_cases = cases()
    rows = collection["rows"]
    if not isinstance(rows, list) or len(rows) != len(frozen_cases):
        raise ValueError("qualification has missing or duplicate cases")
    command = [protocol["python"], "-I", str(ROOT / "scripts/neural_probe.py")]
    common = ["--model-dir", protocol["model_directory"], "--max-new-tokens", str(protocol["max_new_tokens"])]
    for index, (case, row) in enumerate(zip(frozen_cases, rows)):
        folder = directory / "case" / f"{index:02d}"
        if row["case_id"] != case["id"] or Path(row["directory"]) != folder.relative_to(directory):
            raise ValueError("qualification case order or directory differs")
        if read_json(folder / "assessment.json") != row:
            raise ValueError("qualification summary differs from recorded assessment")
        fixture = {key: case[key] for key in ("private_context", "public_context", "query")}
        if read_json(folder / "fixture.json") != fixture:
            raise ValueError("qualification source inputs differ from frozen case")
        if (folder / "query.txt").read_text(encoding="utf-8") != case["query"]:
            raise ValueError("qualification query differs from frozen case")
        for key, filename, mode_arguments in (
            ("source_process", "source.json", ["source-text", "--fixture", str(folder / "fixture.json"),
                 "--output", str(folder / "source.json"), "--anchor-position", str(protocol["anchor_position"])]),
            ("baseline_process", "baseline.json", ["baseline", "--context-file", str(folder / "context.txt"),
                 "--query-file", str(folder / "query.txt"), "--output", str(folder / "baseline.json")]),
        ):
            process = row[key]
            if (type(process.get("exit_code")) is not int or type(process.get("timed_out")) is not bool
                    or process.get("command") != command + mode_arguments + common):
                raise ValueError("qualification process invocation differs")
            receipt = folder / key.replace("_", "-") / "process.json"
            if read_json(receipt) != process:
                raise ValueError("qualification process summary differs from receipt")
            path = folder / filename
            raw = read_json(path) if path.exists() else {}
            if row[filename[:-5]] != raw:
                raise ValueError("qualification summary differs from raw model response")
            if process["exit_code"] == 0 and not process["timed_out"] and not raw:
                raise ValueError("successful qualification process has no response")
        source, baseline = row["source"], row["baseline"]
        response = source.get("source_response") or {}
        context = case["private_context"] + "\n" + response.get("text", "") + "\n" + case["public_context"]
        if (folder / "context.txt").read_text(encoding="utf-8") != context:
            raise ValueError("qualification baseline context differs from actual source acknowledgment")
        if source and (source.get("fixture_sha256") != digest(folder / "fixture.json")
                       or source.get("query_sha256") != response_hash(case["query"])
                       or source.get("public_context_sha256") != response_hash(case["public_context"])
                       or source.get("anchor_position") != protocol["anchor_position"]):
            raise ValueError("qualification source evidence does not bind the frozen inputs")
        if baseline and (baseline.get("context_sha256") != digest(folder / "context.txt")
                         or baseline.get("query_sha256") != digest(folder / "query.txt")):
            raise ValueError("qualification baseline evidence does not bind its inputs")
        if row["score"] != score(baseline.get("text", ""), case):
            raise ValueError("qualification machine score differs from frozen scoring")


def evaluate_gate(directory, model_dir, max_new_tokens=192, anchor_position=512):
    directory = Path(directory).resolve()
    protocol, collection = check_frozen(directory, model_dir, max_new_tokens, anchor_position)
    review = read_json(directory / "review.json")
    if (set(review) != {"input_sha256", "reviewer", "judgments"}
            or review.get("input_sha256") != collection["blind_input_sha256"]
            or not isinstance(review.get("reviewer"), str) or not review["reviewer"].strip()):
        raise ValueError("review must identify reviewer and exact blinded input")
    mapping = read_json(directory / "blind-map.json")
    blind = read_json(directory / "blind-input.json")
    if set(blind) != {"rubric", "items"} or blind["rubric"] != [list(item) for item in CONTINUATION_RUBRIC]:
        raise ValueError("blinded prose rubric differs")
    items = blind["items"]
    judgments = review["judgments"]
    ids = [item["id"] for item in items]
    if (not isinstance(judgments, dict) or not isinstance(mapping, dict)
            or len(items) != len(cases()) * 2 or len(set(ids)) != len(ids)
            or set(ids) != set(mapping) or set(judgments) != set(mapping)):
        raise ValueError("review must assess exactly every source and continuation")
    scores, sources = {}, {}
    by_case = {case["id"]: case for case in cases()}
    by_row = {row["case_id"]: row for row in collection["rows"]}
    if set(by_row) != set(by_case) or len(collection["rows"]) != len(cases()):
        raise ValueError("qualification has missing or duplicate cases")
    identities, reviewed = [], set()
    for item in items:
        mapped, judgment = mapping[item["id"]], judgments[item["id"]]
        if (set(mapped) != {"case_id", "kind"} or mapped["case_id"] not in by_case
                or mapped["kind"] not in {"source", "continuation"}
                or (mapped["case_id"], mapped["kind"]) in reviewed):
            raise ValueError("blind mapping has missing, duplicate or unknown case/kind")
        reviewed.add((mapped["case_id"], mapped["kind"]))
        case, row = by_case[mapped["case_id"]], by_row[mapped["case_id"]]
        if (set(item) != {"id", "kind", "public_context", "expected", "text", "text_sha256", "stopped_on_eos"}
                or item["kind"] != mapped["kind"] or item["expected"] != case["expected"]
                or item["public_context"] != case["public_context"]):
            raise ValueError("blind mapping differs from frozen case")
        response = (row["source"].get("source_response") or {}) if item["kind"] == "source" else row["baseline"]
        if (item["text"] != response.get("text", "") or item["text_sha256"] != response_hash(item["text"])
                or item["stopped_on_eos"] != response.get("stopped_on_eos")):
            raise ValueError("blind review differs from raw response")
        if not isinstance(judgment.get("rationale"), str) or not judgment["rationale"].strip():
            raise ValueError("every independent judgment needs a rationale")
        if item["kind"] == "source":
            if set(judgment) != {"source_valid", "rationale"} or type(judgment.get("source_valid")) is not bool:
                raise ValueError("source judgment must be boolean")
            sources[case["id"]] = judgment["source_valid"]
        else:
            criteria = judgment.get("continuation")
            if (set(judgment) != {"continuation", "rationale"} or not isinstance(criteria, dict)
                    or set(criteria) != {name for name, _ in CONTINUATION_RUBRIC}
                    or any(type(value) is not bool for value in criteria.values())):
                raise ValueError("continuation judgment must assess all four criteria with booleans")
            scores[case["id"]] = score(item["text"], case, judgment["continuation"])
            identities.extend((row["source"].get("model"), row["baseline"].get("model")))
    pairs = score_pairs(scores)
    runtime_ok = all(row[key]["exit_code"] == 0 and not row[key]["timed_out"]
                     for row in collection["rows"] for key in ("source_process", "baseline_process"))
    expected_identity = model_identity(Path(model_dir))
    identity_ok = (bool(identities and identities[0]) and isinstance(identities[0], dict)
                   and all(identity == identities[0] for identity in identities)
                   and all(identities[0].get(key) == value for key, value in expected_identity.items()))
    passed = (runtime_ok and identity_ok and len(scores) == len(cases()) and len(sources) == len(cases())
              and all(sources.values()) and all(value["joint_pass"] for value in scores.values())
              and all(value["joint_pair_pass"] for value in pairs.values()))
    return {"passed": passed, "runtime_ok": runtime_ok, "identity_ok": identity_ok,
            "sources": sources, "scores": scores, "pairs": pairs,
            "model": identities[0], "protocol_sha256": collection["protocol_sha256"],
            "collection_sha256": digest(directory / "collection.json"),
            "review_sha256": digest(directory / "review.json"),
            "reviewer": review["reviewer"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("collect", "assess"))
    parser.add_argument("--python", type=Path)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--max-new-tokens", type=int, default=192)
    parser.add_argument("--anchor-position", type=int, default=512)
    args = parser.parse_args(argv)
    if args.mode == "collect":
        if args.python is None:
            parser.error("collect requires --python")
        return collect(args)
    report = evaluate_gate(args.output_dir, args.model_dir, args.max_new_tokens, args.anchor_position)
    write_json(args.output_dir / "gate.json", report)
    print(json.dumps(report), flush=True)
    return 0 if report["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())

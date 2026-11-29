"""Run frozen neural-state probes in separate local source/receiver processes.

Large artifacts and complete traces belong in an ignored run directory. Scoring
expectations stay in this coordinator; receiving models get only their assigned
data channel. Nothing in this runner starts a persistent service or opens a UI.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from glyph.neural_state import read_neural
from scripts.neural_cases import CONTINUATION_RUBRIC, SCORING_VERSION, cases, score, score_pairs


CONDITIONS = ("full", "suffix", "unenriched", "absent", "swapped", "mismatched", "text")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    with Path(path).open("x", encoding="utf-8", newline="\n") as target:
        json.dump(value, target, ensure_ascii=False, indent=2)
        target.write("\n")


def invoke(command, directory, timeout=600):
    """No shell, inherited project chat, interactive windows, or persistent process."""
    directory.mkdir(parents=True, exist_ok=False)
    started = time.time()
    environment = dict(os.environ)
    environment.update({"PYTHONIOENCODING": "utf-8", "HF_HUB_OFFLINE": "1",
                        "TRANSFORMERS_OFFLINE": "1", "TOKENIZERS_PARALLELISM": "false"})
    with (directory / "stdout.log").open("wb") as stdout, (directory / "stderr.log").open("wb") as stderr:
        child = subprocess.Popen(command, cwd=directory, stdout=stdout, stderr=stderr,
                                 stdin=subprocess.DEVNULL, env=environment,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        timed_out = False
        try:
            child.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            child.kill()
            child.wait()
    receipt = {"pid": child.pid, "exit_code": child.returncode, "timed_out": timed_out,
               "elapsed_seconds": round(time.time() - started, 3), "command": command}
    write_json(directory / "process.json", receipt)
    return receipt


def summary_for(results):
    result = {}
    for condition in CONDITIONS:
        matching = [row for row in results if row["condition"] == condition]
        scores = {row["case_id"]: row["score"] for row in matching}
        pairs = score_pairs(scores)
        result[condition] = {
            "completed": len(matching), "planned": len(cases()),
            "runtime_success": sum(row["process"]["exit_code"] == 0 for row in matching),
            "format_valid": sum(row["score"]["format_valid"] for row in matching),
            "bindings_correct": sum(row["score"]["binding_correct"] for row in matching),
            "bindings_planned": len(cases()) * 3,
            "decisions_exact": sum(row["score"]["decision_exact"] for row in matching),
            "pairs_exact": sum(row["decision_pair_pass"] for row in pairs.values()),
            "pairs": pairs,
        }
        if condition == "swapped":
            result[condition]["supplied_state_exact"] = sum(
                row["supplied_state_score"]["decision_exact"] for row in matching)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, required=True, help="Isolated neural runtime Python")
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True, help="New directory; never overwritten")
    parser.add_argument("--max-new-tokens", type=int, default=192)
    parser.add_argument("--anchor-position", type=int, default=512)
    args = parser.parse_args(argv)
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    model_dir = args.model_dir.resolve()
    command = [str(args.python.resolve()), "-I", str(ROOT / "scripts/neural_probe.py")]
    frozen_cases = cases()
    by_id = {case["id"]: case for case in frozen_cases}
    code_paths = ["glyph/neural_state.py", "scripts/neural_probe.py", "scripts/neural_cases.py",
                  "scripts/run_neural_experiment.py", "docs/NEURAL_STATE_EXPERIMENT.md"]
    protocol = {"created_utc": datetime.now(timezone.utc).isoformat(),
                "scoring_version": SCORING_VERSION, "conditions": CONDITIONS,
                "model_directory": str(model_dir), "max_new_tokens": args.max_new_tokens,
                "anchor_position": args.anchor_position,
                "code_sha256": {name: digest(ROOT / name) for name in code_paths},
                "continuation_rubric": CONTINUATION_RUBRIC, "cases": frozen_cases,
                "limits": "Same-model persistence and suffix enrichment; no cross-model projector. "
                          "Prose rubric awaits independent assessment."}
    write_json(output / "protocol.json", protocol)
    protocol_sha = digest(output / "protocol.json")
    common = ["--model-dir", str(model_dir), "--max-new-tokens", str(args.max_new_tokens)]
    captures = {}
    for index, case in enumerate(frozen_cases):
        directory = output / "source" / f"{index:02d}"
        directory.mkdir(parents=True)
        fixture = {key: case[key] for key in ("private_context", "public_context", "query")}
        write_json(directory / "fixture.json", fixture)
        receipt = invoke(command + ["capture", "--fixture", str(directory / "fixture.json"),
            "--output-dir", str(directory / "capture"), "--source-response",
            "--anchor-position", str(args.anchor_position)] + common, directory / "process")
        print(json.dumps({"stage": "capture", "case": case["id"], **receipt}), flush=True)
        if receipt["exit_code"] != 0:
            write_json(output / "capture-failure.json", {"case_id": case["id"], "process": receipt})
            return 2
        captures[case["id"]] = {"directory": directory / "capture", "process": receipt}

    # Before scoring, enforce byte-identical public inputs and non-answer metadata.
    invariant_checks = []
    for pair_id in dict.fromkeys(case["pair_id"] for case in frozen_cases):
        pair = [case for case in frozen_cases if case["pair_id"] == pair_id]
        assert pair[0]["public_context"] == pair[1]["public_context"]
        assert pair[0]["query"] == pair[1]["query"]
        for kind in ("full", "suffix", "unenriched"):
            paths = [captures[case["id"]]["directory"] / (kind + ".glf") for case in pair]
            packed = [read_neural(path) for path in paths]
            same_metadata = packed[0][0] == packed[1][0]
            if not same_metadata:
                raise ValueError(f"Paired {kind} metadata differs; inspect before interpreting semantic transfer")
            invariant_checks.append({"pair": pair_id, "kind": kind, "same_metadata": same_metadata,
                "payload_equal": packed[0][1] == packed[1][1],
                "artifact_sha256": [digest(path) for path in paths],
                "bytes": [path.stat().st_size for path in paths]})
    write_json(output / "invariants.json", invariant_checks)

    results = []
    for condition in CONDITIONS:
        for index, case in enumerate(frozen_cases):
            trial = output / "receiver" / f"{len(results):03d}"
            trial.mkdir(parents=True)
            (trial / "query.txt").write_text(case["query"], encoding="utf-8")
            source_case = case
            if condition == "swapped":
                source_case = next(item for item in frozen_cases
                                   if item["pair_id"] == case["pair_id"] and item["id"] != case["id"])
            source_directory = captures[source_case["id"]]["directory"]
            result_path = trial / "result.json"
            if condition == "text":
                evidence = json.loads((source_directory / "source-evidence.json").read_text(encoding="utf-8"))
                response = (evidence.get("source_response") or {}).get("text", "")
                baseline = case["private_context"] + "\n" + response + "\n" + case["public_context"]
                (trial / "context.txt").write_text(baseline, encoding="utf-8")
                invocation = command + ["baseline", "--context-file", str(trial / "context.txt")]
                artifact_hash = None
            else:
                kind = condition if condition in ("full", "unenriched") else "suffix"
                source_artifact = source_directory / (kind + ".glf")
                shutil.copyfile(source_artifact, trial / "payload.glf")
                artifact_hash = digest(trial / "payload.glf")
                invocation = command + ["receive", "--artifact", str(trial / "payload.glf")]
                if condition == "absent":
                    invocation += ["--control", "absent"]
                elif condition == "mismatched":
                    invocation += ["--control", "reverse-values"]
            invocation += ["--query-file", str(trial / "query.txt"), "--output", str(result_path)] + common
            receipt = invoke(invocation, trial / "process")
            received = json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else {}
            text = received.get("text", "")
            row = {"condition": condition, "case_id": case["id"], "supplied_case_id": source_case["id"],
                   "receiver_directory": str(trial.relative_to(output)), "artifact_sha256": artifact_hash,
                   "process": receipt, "result": received, "score": score(text, case)}
            if condition == "swapped":
                row["supplied_state_score"] = score(text, source_case)
            if condition in ("full", "suffix", "unenriched"):
                live = json.loads((source_directory / "live.json").read_text(encoding="utf-8"))
                reference = live.get("results", {}).get(condition, {})
                row["live_text_equal"] = reference.get("text") == text
                row["live_tokens_equal"] = (isinstance(reference.get("token_ids"), list)
                                           and reference["token_ids"] == received.get("token_ids"))
            results.append(row)
            write_json(trial / "assessment.json", row)
            print(json.dumps({"stage": "receive", "condition": condition, "case": case["id"],
                              "exit_code": receipt["exit_code"], "score": row["score"],
                              "live_equal": row.get("live_tokens_equal")}), flush=True)
    report = {"protocol_sha256": protocol_sha, "invariants": invariant_checks,
              "summary": summary_for(results), "results": results,
              "captures": {key: {"directory": str(value["directory"].relative_to(output)),
                                  "process": value["process"]} for key, value in captures.items()}}
    assert digest(output / "protocol.json") == protocol_sha
    assert all(digest(ROOT / name) == value for name, value in protocol["code_sha256"].items())
    write_json(output / "report.json", report)
    print(json.dumps({"stage": "complete", "report": str(output / "report.json"),
                      "summary": report["summary"]}), flush=True)
    return 0 if all(row["process"]["exit_code"] == 0 for row in results) else 2


if __name__ == "__main__":
    raise SystemExit(main())

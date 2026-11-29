"""Bounded, model-pinned KV capture/replay experiment; no universal-state claim.

Requires the isolated optional runtime described by the experiment. Artifacts use
the experimental GLF envelope and safetensors, never pickle. The receiver never
reads a fixture, expected answer, private transcript, or source-side evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"

from glyph.neural_state import read_neural, write_neural
from scripts.prepare_neural_model import validate_model_directory

PROFILE = "glyph-neural-probe-1"
MAX_INPUT = 16000
SYSTEM = "You are a careful assistant. Preserve the user's review decisions exactly."
TOKEN_LIMIT = 1000


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_text(path: Path) -> str:
    with path.open("rb") as stream:
        data = stream.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        raise ValueError("input exceeds the experiment's bound")
    result = data.decode("utf-8-sig")
    if not result or "\0" in result:
        raise ValueError("input must be nonempty UTF-8 without NUL")
    return result


def save_json(path: Path, value: dict) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def model_identity(directory: Path) -> dict[str, str]:
    manifest = validate_model_directory(directory)
    files = manifest["files"]
    canonical = json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    token_files = {key: files[key] for key in files if "token" in key or key in {"vocab.json", "merges.txt"}}
    return {"model_id": manifest["model_id"], "model_revision": manifest["revision"],
            "model_files_sha256": sha(canonical),
            "tokenizer_sha256": sha(json.dumps(token_files, sort_keys=True).encode())}


class Runtime:
    def __init__(self, directory: Path):
        import torch
        import transformers
        from transformers import AutoModelForCausalLM, AutoTokenizer

        if transformers.__version__ != "4.51.3" or torch.__version__.split("+")[0] != "2.7.1":
            raise ValueError("this probe requires pinned torch2.7.1 / transformers4.51.3")
        if not torch.cuda.is_available():
            raise ValueError("this bounded probe requires the authorized CUDA runtime")
        self.identity = model_identity(directory)
        torch.manual_seed(0)
        torch.set_num_threads(4)
        torch.use_deterministic_algorithms(True)
        torch.backends.cuda.matmul.allow_tf32 = False
        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(directory, local_files_only=True, trust_remote_code=False)
        self.model = AutoModelForCausalLM.from_pretrained(
            directory, torch_dtype=torch.bfloat16, attn_implementation="eager",
            local_files_only=True, trust_remote_code=False, use_safetensors=True).to("cuda").eval()
        self.base_metadata = {"profile": "glyph-kv-v1", "experiment": PROFILE,
                              **self.identity, "torch_version": torch.__version__,
                              "transformers_version": transformers.__version__,
                              "dtype": "bfloat16", "attention": "eager",
                              "tensor_format": "safetensors", "layout": "batch,kv_head,token,head_dim"}

    def ids(self, text: str) -> list[int]:
        return self.tokenizer.encode(text, add_special_tokens=False)

    def forward(self, ids: list[int], cache=None, position: int | None = None):
        torch = self.torch
        if not ids or len(ids) > TOKEN_LIMIT:
            raise ValueError("invalid forward token count")
        length = cache.get_seq_length() if cache is not None else 0
        if length + len(ids) > TOKEN_LIMIT:
            raise ValueError("cache exceeds experiment token bound")
        absolute = length if position is None else position
        with torch.inference_mode():
            return self.model(
                input_ids=torch.tensor([ids], device="cuda"), past_key_values=cache,
                cache_position=torch.arange(length, length + len(ids), device="cuda"),
                position_ids=torch.arange(absolute, absolute + len(ids), device="cuda").unsqueeze(0),
                attention_mask=torch.ones((1, length + len(ids)), dtype=torch.long, device="cuda"),
                use_cache=True, logits_to_keep=1)

    def cache(self, tensors: dict, control: str = "none"):
        from transformers import DynamicCache
        result = DynamicCache()
        for layer in range(self.model.config.num_hidden_layers):
            key = tensors[f"layer.{layer:02}.key"]
            value = tensors[f"layer.{layer:02}.value"]
            if control == "reverse-cache":
                key, value = key.flip(-2), value.flip(-2)
            elif control == "reverse-values":
                value = value.flip(-2)
            result.update(key.to("cuda"), value.to("cuda"), layer)
        return result

    def tensors(self, cache, start: int = 0) -> dict:
        result = {}
        for layer in range(self.model.config.num_hidden_layers):
            key, value = cache[layer]
            result[f"layer.{layer:02}.key"] = key[:, :, start:, :].detach().cpu().contiguous()
            result[f"layer.{layer:02}.value"] = value[:, :, start:, :].detach().cpu().contiguous()
        return result

    def generate(self, ids: list[int], cache, position: int, limit: int):
        output = self.forward(ids, cache, position)
        position += len(ids)
        first = output.logits[0, -1].float().cpu().numpy().tobytes()
        generated = []
        eos = self.model.generation_config.eos_token_id
        stop = set(eos if isinstance(eos, list) else [eos])
        for _ in range(limit):
            token = int(output.logits[0, -1].argmax())
            generated.append(token)
            # Include every generated token, including EOS, in the actual cache.
            output = self.forward([token], output.past_key_values, position)
            position += 1
            if token in stop:
                break
        return {"text": self.tokenizer.decode(generated, skip_special_tokens=True),
                "token_ids": generated, "first_logits_sha256": sha(first),
                "stopped_on_eos": bool(generated and generated[-1] in stop)}, output.past_key_values

    def query_ids(self, query: str) -> list[int]:
        return self.ids("\n" + query + "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n")

    def validate(self, metadata: dict, tensors: dict) -> None:
        expected = set(self.base_metadata) | {"visible_context", "public_suffix_sha256", "cache_kind",
                    "cache_tokens", "position_start", "next_position", "capture_mode"}
        if set(metadata) != expected:
            raise ValueError("unexpected or missing neural metadata")
        for key, value in self.base_metadata.items():
            if metadata[key] != value:
                raise ValueError("incompatible neural runtime: " + key)
        if metadata["cache_kind"] not in {"full", "suffix", "unenriched"}:
            raise ValueError("unsupported cache kind")
        if metadata["capture_mode"] not in {"prefill", "generated"}:
            raise ValueError("unsupported capture mode")
        if sha(metadata["visible_context"].encode()) != metadata["public_suffix_sha256"]:
            raise ValueError("public context digest mismatch")
        numbers = {}
        for key in ("cache_tokens", "position_start", "next_position"):
            if not re.fullmatch(r"0|[1-9][0-9]{0,3}", metadata[key]):
                raise ValueError("invalid position metadata")
            numbers[key] = int(metadata[key])
        count = numbers["cache_tokens"]
        if not 1 <= count < TOKEN_LIMIT or numbers["position_start"] + count != numbers["next_position"]:
            raise ValueError("inconsistent position metadata")
        if numbers["next_position"] >= TOKEN_LIMIT:
            raise ValueError("absolute position exceeds probe bounds")
        cfg = self.model.config
        names = {f"layer.{layer:02}.{part}" for layer in range(cfg.num_hidden_layers) for part in ("key", "value")}
        if set(tensors) != names:
            raise ValueError("unexpected tensor names")
        shape = (1, cfg.num_key_value_heads, count, cfg.head_dim)
        for tensor in tensors.values():
            if tuple(tensor.shape) != shape or tensor.dtype != self.torch.bfloat16:
                raise ValueError("invalid tensor shape/dtype")
            if not self.torch.isfinite(tensor).all():
                raise ValueError("non-finite cache tensor")


def public_anchor(context: str) -> str:
    return "<|im_start|>user\n" + context + "\n"


def load_fixture(path: Path) -> dict:
    fixture = json.loads(read_text(path))
    if set(fixture) != {"private_context", "public_context", "query"} or any(
            not isinstance(value, str) or not value or "\0" in value for value in fixture.values()):
        raise ValueError("fixture must contain only private_context, public_context, query")
    return fixture


def source_state(runtime: Runtime, fixture: dict, generate_response: bool, limit: int):
    """Shared source-generation path for qualification and later actual capture."""
    prefix = runtime.tokenizer.apply_chat_template(
        [{"role": "system", "content": SYSTEM}, {"role": "user", "content": fixture["private_context"]}],
        tokenize=False, add_generation_prompt=generate_response, enable_thinking=False)
    source_ids = runtime.ids(prefix)
    source_response = None
    if generate_response:
        source_response, cache = runtime.generate(source_ids, None, 0, limit)
        # End a truncated response explicitly; its actual text remains in evidence.
        if not source_response["stopped_on_eos"]:
            cache = runtime.forward(runtime.ids("<|im_end|>\n"), cache).past_key_values
    else:
        cache = runtime.forward(source_ids).past_key_values
    return cache, {"source_prompt": prefix, "source_response": source_response,
                   "source_input_tokens": len(source_ids),
                   "before_padding_tokens": cache.get_seq_length()}


def source_text(args):
    if args.output.exists():
        raise FileExistsError(args.output)
    fixture = load_fixture(args.fixture)
    runtime = Runtime(args.model_dir)
    cache, evidence = source_state(runtime, fixture, True, args.max_new_tokens)
    if cache.get_seq_length() >= args.anchor_position:
        raise ValueError("private prefix exceeds fixed anchor position")
    evidence.update(status="source-text", pid=os.getpid(), process_id=os.getpid(),
                    model=runtime.base_metadata, model_revision=runtime.identity["model_revision"],
                    fixture_sha256=file_sha(args.fixture), query_sha256=sha(fixture["query"].encode()),
                    public_context_sha256=sha(fixture["public_context"].encode()),
                    anchor_position=args.anchor_position,
                    planned_padding_tokens=args.anchor_position - cache.get_seq_length(),
                    capture_claim="actual generated acknowledgment only; no tensors or GLF saved")
    save_json(args.output, evidence)
    return evidence


def capture(args):
    from safetensors.torch import save
    fixture = load_fixture(args.fixture)
    args.output_dir.mkdir(parents=True, exist_ok=False)
    runtime = Runtime(args.model_dir)
    cache, source = source_state(runtime, fixture, args.source_response, args.max_new_tokens)
    before_padding = cache.get_seq_length()
    if not before_padding < args.anchor_position:
        raise ValueError("private prefix exceeds fixed anchor position")
    newline = runtime.ids("\n")
    if len(newline) != 1:
        raise ValueError("padding token assumption failed")
    cache = runtime.forward(newline * (args.anchor_position - before_padding), cache).past_key_values
    anchor_ids = runtime.ids(public_anchor(fixture["public_context"]))
    full = runtime.forward(anchor_ids, cache).past_key_values
    blank = runtime.forward(anchor_ids, position=args.anchor_position).past_key_values
    groups = {"full": runtime.tensors(full), "suffix": runtime.tensors(full, args.anchor_position),
              "unenriched": runtime.tensors(blank)}
    live = {}
    artifact_info = {}
    for kind, tensors in groups.items():
        start = 0 if kind == "full" else args.anchor_position
        metadata = {**runtime.base_metadata, "visible_context": fixture["public_context"],
                    "public_suffix_sha256": sha(fixture["public_context"].encode()), "cache_kind": kind,
                    "cache_tokens": str(len(anchor_ids) + (args.anchor_position if kind == "full" else 0)),
                    "position_start": str(start), "next_position": str(args.anchor_position + len(anchor_ids)),
                    "capture_mode": "generated" if args.source_response else "prefill"}
        runtime.validate(metadata, tensors)
        payload = save(tensors)
        path = args.output_dir / (kind + ".glf")
        write_neural(path, metadata, payload)
        artifact_info[kind] = {"sha256": file_sha(path), "bytes": path.stat().st_size,
                               "tensor_sha256": sha(payload), "metadata": metadata}
    save_json(args.output_dir / "source-evidence.json", {
        "pid": os.getpid(), "process_id": os.getpid(), "model": runtime.base_metadata, "fixture": fixture,
        **source, "fixture_sha256": file_sha(args.fixture),
        "padding_tokens": args.anchor_position - before_padding, "anchor_tokens": len(anchor_ids),
        "anchor_position": args.anchor_position, "artifacts": artifact_info,
        "capture_claim": "actual generated response and cache" if args.source_response else "authored transcript prefill only"})
    for kind, tensors in groups.items():
        response, _ = runtime.generate(runtime.query_ids(fixture["query"]), runtime.cache(tensors),
                                       args.anchor_position + len(anchor_ids), args.max_new_tokens)
        response.update(pid=os.getpid(), model_revision=runtime.identity["model_revision"])
        live[kind] = response
    save_json(args.output_dir / "live.json", {"pid": os.getpid(), "process_id": os.getpid(), "results": live})
    return {"status": "captured", "pid": os.getpid(), "process_id": os.getpid(), "output_dir": str(args.output_dir),
            "artifact_sha256": {kind: item["sha256"] for kind, item in artifact_info.items()}}


def receive(args):
    from safetensors.torch import load
    if args.output.exists():
        raise FileExistsError(args.output)
    metadata, payload = read_neural(args.artifact)
    query = read_text(args.query_file)
    runtime = Runtime(args.model_dir)
    tensors = load(payload)
    runtime.validate(metadata, tensors)
    if args.control == "absent":
        # Same public anchor and absolute positions, without any transferred tensor.
        anchor_ids = runtime.ids(public_anchor(metadata["visible_context"]))
        start = int(metadata["next_position"]) - len(anchor_ids)
        cache = runtime.forward(anchor_ids, position=start).past_key_values
    else:
        cache = runtime.cache(tensors, control=args.control)
    result, _ = runtime.generate(runtime.query_ids(query), cache, int(metadata["next_position"]), args.max_new_tokens)
    evidence = {"status": "received", "pid": os.getpid(), "process_id": os.getpid(), "artifact_sha256": file_sha(args.artifact),
                "tensor_sha256": sha(payload), "query_sha256": sha(query.encode()),
                "model_revision": runtime.identity["model_revision"],
                "model": runtime.base_metadata, "cache_kind": metadata["cache_kind"],
                "control": args.control, "metadata": metadata, **result}
    save_json(args.output, evidence)
    return evidence


def baseline(args):
    if args.output.exists():
        raise FileExistsError(args.output)
    context, query = read_text(args.context_file), read_text(args.query_file)
    runtime = Runtime(args.model_dir)
    text = runtime.tokenizer.apply_chat_template(
        [{"role": "system", "content": SYSTEM},
         {"role": "user", "content": context + "\n" + query}],
        tokenize=False, add_generation_prompt=True, enable_thinking=False)
    ids = runtime.ids(text)
    result, _ = runtime.generate(ids, None, 0, args.max_new_tokens)
    evidence = {"status": "baseline", "pid": os.getpid(), "process_id": os.getpid(),
                "model_revision": runtime.identity["model_revision"], "model": runtime.base_metadata,
                "context_sha256": sha(context.encode()), "query_sha256": sha(query.encode()),
                "input_tokens": len(ids), **result}
    save_json(args.output, evidence)
    return evidence


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    cap = sub.add_parser("capture")
    cap.add_argument("--fixture", type=Path, required=True)
    cap.add_argument("--output-dir", type=Path, required=True)
    cap.add_argument("--source-response", action="store_true")
    cap.add_argument("--anchor-position", type=int, default=512)
    source = sub.add_parser("source-text", help="Generate source acknowledgment without saving a neural artifact")
    source.add_argument("--fixture", type=Path, required=True)
    source.add_argument("--output", type=Path, required=True)
    source.add_argument("--anchor-position", type=int, default=512)
    rec = sub.add_parser("receive")
    rec.add_argument("--artifact", type=Path, required=True)
    rec.add_argument("--query-file", type=Path, required=True)
    rec.add_argument("--output", type=Path, required=True)
    rec.add_argument("--control", choices=("none", "absent", "reverse-cache", "reverse-values"), default="none")
    base = sub.add_parser("baseline")
    base.add_argument("--context-file", type=Path, required=True)
    base.add_argument("--query-file", type=Path, required=True)
    base.add_argument("--output", type=Path, required=True)
    for command in (cap, rec, base, source):
        command.add_argument("--model-dir", type=Path, required=True)
        command.add_argument("--max-new-tokens", type=int, default=96)
    args = parser.parse_args()
    if not 1 <= args.max_new_tokens <= 256 or (args.command in {"capture", "source-text"} and not 128 <= args.anchor_position <= 640):
        parser.error("generation/anchor limit outside bounded probe")
    started = time.time()
    try:
        result = {"capture": capture, "receive": receive, "baseline": baseline,
                  "source-text": source_text}[args.command](args)
        result["elapsed_seconds"] = round(time.time() - started, 3)
        # ASCII JSON is safe even under Windows -I, which ignores PYTHONIOENCODING.
        # Result files above retain ordinary UTF-8 text without changing content.
        print(json.dumps(result, ensure_ascii=True))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc), "type": type(exc).__name__}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

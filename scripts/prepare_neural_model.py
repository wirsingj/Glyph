"""Download or verify the exact public model used by the optional KV probe.

Uses fixed official URLs and pinned file hashes. Does not install packages, load a
model, execute downloaded code, read authentication, or replace existing files.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

MODEL_ID = "Qwen/Qwen3-0.6B"
REVISION = "c1899de289a04d12100db370d81485cdf75e47ca"
FILES = {
    "config.json": "660db3b73d788119c04535e48cf9be5f55bc3100841a718637ae695b442f27dd",
    "generation_config.json": "2325da0f15bb848e018c5ae071b7943332e9f871d6b60e2ed22ca97d4cb993d2",
    "merges.txt": "8831e4f1a044471340f7c0a83d7bd71306a5b867e95fd870f74d0c5308a904d5",
    "model.safetensors": "f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b",
    "tokenizer.json": "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4",
    "tokenizer_config.json": "d5d09f07b48c3086c508b30d1c9114bd1189145b74e982a265350c923acd8101",
    "vocab.json": "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910",
}

# The 8B LFS SHA-256 values are published in the official repository tree at
# this revision. Small-file SHA-256 values were derived after checking the
# published Git blob IDs. No mutable branch name is used for downloads.
MODELS = {
    "qwen3-0.6b": {"model_id": MODEL_ID, "revision": REVISION, "files": FILES},
    "qwen3-8b": {
        "model_id": "Qwen/Qwen3-8B",
        "revision": "b968826d9c46dd6066d109eabc6255188de91218",
        "files": {
            **{name: value for name, value in FILES.items() if name != "model.safetensors"},
            "config.json": "f7c4eadfbbf522470667b797a3c89be2524832d2d599797248dc304fff447c30",
            "model.safetensors.index.json": "f9fdbcb91c23971c13ec5d5f2573d2349e8f61f2f049371ec699281748fdb1bc",
            "model-00001-of-00005.safetensors": "31d6a825ae35f11fb85b195b4c42c146c051e446433125a215336abdf95cbf5f",
            "model-00002-of-00005.safetensors": "5991236cea6fe21f3d43cab0f0e84448734fbbe0789816202989f2ddc9d18282",
            "model-00003-of-00005.safetensors": "c5185c4794be2d8a9784d5753c9922db38df478ce11f9ed0b415b7304d896836",
            "model-00004-of-00005.safetensors": "b5ee7de71fbf17db3d5704e0c8f2bc7d005ca9e1d7ca2aeb19827b0cfcaa917a",
            "model-00005-of-00005.safetensors": "20c2d6366ab85c90786ccdd829cd2b9e7d30ef3b2ebbb998280e7e4014b542ff",
        },
    },
}
MANIFEST_NAME = "probe-model-manifest.json"
MAX_INDEX_BYTES = 1024 * 1024
_LOADER_SUFFIXES = {".json", ".safetensors", ".bin", ".pt", ".pth", ".model",
                    ".jinja", ".tiktoken", ".h5", ".msgpack"}


def model_spec(model: str) -> dict:
    if model in MODELS:
        return MODELS[model]
    for spec in MODELS.values():
        if model == spec["model_id"]:
            return spec
    raise ValueError("unsupported pinned model")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def read_json(path: Path, maximum: int = 65536):
    with path.open("rb") as stream:
        data = stream.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError("model metadata exceeds size bound")
    return json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object)


def _reject_unpinned_loader_files(directory: Path, files: dict) -> None:
    for path in directory.iterdir():
        if path.is_file() and path.name not in files and path.name != MANIFEST_NAME:
            if path.suffix.lower() in _LOADER_SUFFIXES or path.name in {"merges.txt", "vocab.txt"}:
                raise ValueError("unhashed loader input: " + path.name)


def validate_model_directory(directory: Path) -> dict:
    """Validate pinned loader inputs and shard topology without importing torch."""
    manifest = read_json(directory / MANIFEST_NAME)
    if not isinstance(manifest, dict) or set(manifest) != {"model_id", "revision", "files"}:
        raise ValueError("invalid model manifest")
    if not isinstance(manifest["model_id"], str):
        raise ValueError("invalid model identity")
    spec = model_spec(manifest["model_id"])
    if manifest != spec:
        raise ValueError("model manifest differs from the pinned registry")
    files = manifest["files"]
    if not isinstance(files, dict) or not 1 <= len(files) <= 20:
        raise ValueError("invalid model file map")
    required = {"config.json", "generation_config.json", "tokenizer.json", "tokenizer_config.json",
                "merges.txt", "vocab.json"}
    if not required <= files.keys():
        raise ValueError("incomplete model loader file map")
    _reject_unpinned_loader_files(directory, files)
    for name, expected in files.items():
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name) or not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise ValueError("invalid pinned file entry")
        if digest(directory / name) != expected:
            raise ValueError("model file changed: " + name)
    weights = {name for name in files if name.endswith(".safetensors")}
    if not weights:
        raise ValueError("missing safetensors weights")
    if "model.safetensors.index.json" in files:
        index = read_json(directory / "model.safetensors.index.json", MAX_INDEX_BYTES)
        if not isinstance(index, dict) or set(index) != {"metadata", "weight_map"}:
            raise ValueError("invalid shard index")
        mapping = index["weight_map"]
        if not isinstance(mapping, dict) or not 1 <= len(mapping) <= 10000:
            raise ValueError("invalid shard weight map")
        for key, name in mapping.items():
            if not isinstance(key, str) or not 1 <= len(key) <= 512 or not isinstance(name, str) or name not in weights:
                raise ValueError("shard index references an unhashed or unsafe shard")
        if set(mapping.values()) != weights or "model.safetensors" in weights:
            raise ValueError("shard index and pinned shards disagree")
        size = index["metadata"].get("total_size") if isinstance(index["metadata"], dict) else None
        if type(size) is not int or size <= 0:
            raise ValueError("invalid shard total size")
    elif weights != {"model.safetensors"}:
        raise ValueError("sharded weights require a pinned index")
    return manifest


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for data in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            result.update(data)
    return result.hexdigest()


def prepare(directory: Path, verify_only: bool = False, model: str = "qwen3-0.6b") -> dict:
    spec = model_spec(model)
    files = spec["files"]
    if not verify_only:
        directory.mkdir(parents=True, exist_ok=True)
    if (directory / MANIFEST_NAME).exists() and read_json(directory / MANIFEST_NAME) != spec:
        raise ValueError("existing model manifest differs; preserved without replacement")
    _reject_unpinned_loader_files(directory, files)
    downloader = shutil.which("curl.exe" if os.name == "nt" else "curl")
    for name, expected in files.items():
        target = directory / name
        if not target.exists():
            if verify_only:
                raise ValueError("missing model file: " + name)
            if not downloader:
                raise ValueError("curl is required for this optional download")
            with tempfile.NamedTemporaryFile(prefix=".glyph-model-", dir=directory, delete=False) as stream:
                temporary = Path(stream.name)
            try:
                url = f"https://huggingface.co/{spec['model_id']}/resolve/{spec['revision']}/{name}"
                # A bounded alternative URL handles observed HF edge resets;
                # both address the same fixed official file, never a mirror.
                for suffix in ("?download=true", ""):
                    try:
                        subprocess.run([
                            downloader, "--fail", "-L", "--retry", "2", "--retry-all-errors",
                            "--retry-delay", "2", "--max-time", "240", "--max-filesize", "5000000000",
                            url + suffix, "--output", str(temporary)], check=True, timeout=750)
                        break
                    except subprocess.SubprocessError:
                        if not suffix:
                            raise
                if digest(temporary) != expected:
                    raise ValueError("download digest mismatch: " + name)
                # Exclusive same-volume publication avoids duplicating a 4GB shard.
                # Existing destinations are never replaced, including races.
                os.link(temporary, target)
            finally:
                temporary.unlink(missing_ok=True)
        if digest(target) != expected:
            raise ValueError("existing model file differs; preserved without replacement: " + name)
    manifest = spec
    manifest_path = directory / MANIFEST_NAME
    if manifest_path.exists():
        if read_json(manifest_path) != manifest:
            raise ValueError("existing model manifest differs; preserved without replacement")
    elif not verify_only:
        with manifest_path.open("x", encoding="utf-8") as stream:
            json.dump(manifest, stream, indent=2)
            stream.write("\n")
    else:
        raise ValueError("model manifest missing")
    validate_model_directory(directory)
    return {"status": "verified", "model_id": spec["model_id"], "revision": spec["revision"],
            "files": len(files), "directory": str(directory.resolve())}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--model", choices=tuple(MODELS), default="qwen3-0.6b")
    args = parser.parse_args()
    try:
        print(json.dumps(prepare(args.output_dir, args.verify_only, args.model)))
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())

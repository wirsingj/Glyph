"""Download or verify the exact public model used by the optional KV probe.

Uses fixed official URLs and pinned file hashes. Does not install packages, load a
model, execute downloaded code, read authentication, or replace existing files.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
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


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for data in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            result.update(data)
    return result.hexdigest()


def prepare(directory: Path, verify_only: bool = False) -> dict:
    if not verify_only:
        directory.mkdir(parents=True, exist_ok=True)
    downloader = shutil.which("curl.exe" if os.name == "nt" else "curl")
    for name, expected in FILES.items():
        target = directory / name
        if not target.exists():
            if verify_only:
                raise ValueError("missing model file: " + name)
            if not downloader:
                raise ValueError("curl is required for this optional download")
            with tempfile.NamedTemporaryFile(prefix=".glyph-model-", dir=directory, delete=False) as stream:
                temporary = Path(stream.name)
            try:
                subprocess.run([
                    downloader, "--fail", "-L", "--retry", "2", "--retry-all-errors",
                    "--retry-delay", "2", "--max-time", "240", "--max-filesize", "2000000000",
                    f"https://huggingface.co/{MODEL_ID}/resolve/{REVISION}/{name}?download=true",
                    "--output", str(temporary)], check=True, timeout=750)
                if digest(temporary) != expected:
                    raise ValueError("download digest mismatch: " + name)
                # Exclusive destination creation also handles concurrent preparers.
                with target.open("xb") as output, temporary.open("rb") as source:
                    shutil.copyfileobj(source, output, length=8 * 1024 * 1024)
            finally:
                temporary.unlink(missing_ok=True)
        if digest(target) != expected:
            raise ValueError("existing model file differs; preserved without replacement: " + name)
    manifest = {"model_id": MODEL_ID, "revision": REVISION, "files": FILES}
    manifest_path = directory / "probe-model-manifest.json"
    if manifest_path.exists():
        with manifest_path.open("r", encoding="utf-8") as stream:
            if json.load(stream) != manifest:
                raise ValueError("existing model manifest differs; preserved without replacement")
    elif not verify_only:
        with manifest_path.open("x", encoding="utf-8") as stream:
            json.dump(manifest, stream, indent=2)
            stream.write("\n")
    else:
        raise ValueError("model manifest missing")
    return {"status": "verified", "model_id": MODEL_ID, "revision": REVISION,
            "files": len(FILES), "directory": str(directory.resolve())}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(prepare(args.output_dir, args.verify_only)))
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())

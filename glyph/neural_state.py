"""Experimental model-pinned neural-state GLF envelope (version 128).

This is separate from the v1/v2 description-record codec. The payload contains
bounded UTF-8 compatibility metadata and opaque data-only tensor bytes. The
neural runtime must validate the tensor format, shapes and model compatibility.
Neither the digest nor successful parsing establishes origin or semantic fidelity.
"""

from pathlib import Path
import hashlib
import hmac
import re
import struct

from .codec import HEADER, MAGIC


VERSION = 128
PROFILE = "glyph-kv-v1"
MAX_METADATA_FIELDS = 64
MAX_METADATA_BYTES = 65536
MAX_VALUE_BYTES = 32768
MAX_TENSOR_BYTES = 128 * 1024 * 1024
MAX_PAYLOAD_BYTES = 4 + MAX_METADATA_BYTES + 4 + MAX_TENSOR_BYTES
MAX_FILE_BYTES = HEADER.size + MAX_PAYLOAD_BYTES
_U16 = struct.Struct(">H")
_U32 = struct.Struct(">I")
_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,63}\Z")


class NeuralStateError(ValueError):
    """Invalid, corrupt, unsupported or oversized neural-state envelope."""


def _metadata_bytes(metadata: dict[str, str]) -> bytes:
    if not isinstance(metadata, dict) or not 1 <= len(metadata) <= MAX_METADATA_FIELDS:
        raise NeuralStateError("metadata must contain 1-64 string fields")
    if metadata.get("profile") != PROFILE:
        raise NeuralStateError("unsupported neural-state profile")
    if any(not isinstance(key, str) or not _KEY.fullmatch(key) for key in metadata):
        raise NeuralStateError("invalid metadata key")
    result = bytearray(_U16.pack(len(metadata)))
    for key in sorted(metadata):
        value = metadata[key]
        if not isinstance(value, str) or not value or len(value) > MAX_VALUE_BYTES:
            raise NeuralStateError("metadata values must be bounded nonempty strings")
        try:
            raw = value.encode("utf-8", errors="strict")
        except UnicodeError as exc:
            raise NeuralStateError("invalid UTF-8 metadata") from exc
        if len(raw) > MAX_VALUE_BYTES:
            raise NeuralStateError("metadata value exceeds byte limit")
        key_raw = key.encode("ascii")
        result.extend(bytes((len(key_raw),)) + key_raw + _U32.pack(len(raw)) + raw)
        if len(result) > MAX_METADATA_BYTES:
            raise NeuralStateError("metadata exceeds byte limit")
    return bytes(result)


def encode_neural(metadata: dict[str, str], payload: bytes) -> bytes:
    """Pack compatibility metadata and a data-only tensor blob deterministically."""
    if not isinstance(payload, bytes) or not 1 <= len(payload) <= MAX_TENSOR_BYTES:
        raise NeuralStateError("tensor payload is outside supported bounds")
    meta = _metadata_bytes(metadata)
    body = _U32.pack(len(meta)) + meta + _U32.pack(len(payload)) + payload
    return HEADER.pack(MAGIC, VERSION, len(body), hashlib.sha256(body).digest()) + body


def decode_neural(data: bytes) -> tuple[dict[str, str], bytes]:
    """Validate the complete envelope, returning metadata and opaque tensor bytes."""
    if not isinstance(data, bytes) or not HEADER.size <= len(data) <= MAX_FILE_BYTES:
        raise NeuralStateError("artifact size is outside supported bounds")
    magic, version, length, digest = HEADER.unpack_from(data)
    if magic != MAGIC or version != VERSION:
        raise NeuralStateError("unsupported neural-state GLF header")
    if length > MAX_PAYLOAD_BYTES or len(data) != HEADER.size + length:
        raise NeuralStateError("payload length mismatch or trailing bytes")
    body = memoryview(data)[HEADER.size:]
    if not hmac.compare_digest(digest, hashlib.sha256(body).digest()):
        raise NeuralStateError("payload integrity check failed (not an authenticity check)")
    position = 0

    def take(size: int) -> memoryview:
        nonlocal position
        if size < 0 or size > len(body) - position:
            raise NeuralStateError("truncated neural-state payload")
        result = body[position:position + size]
        position += size
        return result

    meta_length = _U32.unpack(take(4))[0]
    if meta_length < 2 or meta_length > MAX_METADATA_BYTES:
        raise NeuralStateError("metadata length is outside supported bounds")
    meta_end = position + meta_length
    if meta_end > len(body):
        raise NeuralStateError("truncated metadata")
    count = _U16.unpack(take(2))[0]
    if not 1 <= count <= MAX_METADATA_FIELDS:
        raise NeuralStateError("metadata field count is outside supported bounds")
    metadata = {}
    for _ in range(count):
        if position >= meta_end:
            raise NeuralStateError("truncated metadata field")
        key_length = take(1)[0]
        if not 1 <= key_length <= 64 or position + key_length + 4 > meta_end:
            raise NeuralStateError("invalid metadata key length")
        try:
            key = bytes(take(key_length)).decode("ascii")
        except UnicodeError as exc:
            raise NeuralStateError("invalid metadata key encoding") from exc
        value_length = _U32.unpack(take(4))[0]
        if not 1 <= value_length <= MAX_VALUE_BYTES or position + value_length > meta_end:
            raise NeuralStateError("invalid metadata value length")
        try:
            value = bytes(take(value_length)).decode("utf-8", errors="strict")
        except UnicodeError as exc:
            raise NeuralStateError("invalid UTF-8 metadata") from exc
        if key in metadata:
            raise NeuralStateError("duplicate metadata key")
        metadata[key] = value
    if position != meta_end:
        raise NeuralStateError("unconsumed metadata bytes")
    _metadata_bytes(metadata)
    tensor_length = _U32.unpack(take(4))[0]
    if not 1 <= tensor_length <= MAX_TENSOR_BYTES:
        raise NeuralStateError("tensor length is outside supported bounds")
    tensors = bytes(take(tensor_length))
    if position != len(body):
        raise NeuralStateError("unconsumed trailing tensor bytes")
    return metadata, tensors


def read_neural(path: str | Path) -> tuple[dict[str, str], bytes]:
    """Read with a fixed upper bound even for an unexpectedly large file."""
    with Path(path).open("rb") as source:
        return decode_neural(source.read(MAX_FILE_BYTES + 1))


def write_neural(path: str | Path, metadata: dict[str, str], payload: bytes) -> None:
    """Validate before opening; never overwrite an existing artifact."""
    data = encode_neural(metadata, payload)
    with Path(path).open("xb") as target:
        target.write(data)


def inspection_text(metadata: dict[str, str], tensor_bytes: int) -> str:
    """Inspection does not load a model or execute anything from the file."""
    lines = ["GLF experimental neural state (version 128)",
             "Model-pinned data; requires a compatible neural receiver.",
             "Integrity checked; origin and semantic fidelity are not certified.",
             f"Tensor payload: {tensor_bytes} bytes"]
    lines.extend(f"{key}: {value!r}" for key, value in sorted(metadata.items()))
    return "\n".join(lines) + "\n"

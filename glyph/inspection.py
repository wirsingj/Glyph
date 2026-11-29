"""Bounded inspection of the two existing experimental GLF container families.

Header recognition is not file validation. Full inspection checks the envelope
and integrity, never model readiness, tensor semantics, authenticity or fidelity.
File metadata remains data and cannot select paths, executables or operations.
"""

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import stat

from . import codec, neural_state
from .interpreter import available_forms, inspection_text


@dataclass(frozen=True)
class HeaderInfo:
    kind: str
    version: int
    payload_bytes: int
    file_bytes: int
    max_file_bytes: int


def probe_header(raw: bytes) -> HeaderInfo:
    """Recognize exactly one bounded header; this does NOT validate its body."""
    if not isinstance(raw, bytes) or len(raw) != codec.HEADER.size:
        raise codec.GlyphError("truncated or invalid GLF header")
    magic, version, length, _ = codec.HEADER.unpack(raw)
    if magic != codec.MAGIC:
        raise codec.GlyphError("invalid GLF magic")
    if version in (codec.VERSION, codec.MULTIFORM_VERSION):
        kind, maximum = "description", codec.MAX_FILE_BYTES
    elif version == neural_state.VERSION:
        kind, maximum = "neural", neural_state.MAX_FILE_BYTES
    else:
        raise codec.GlyphError(f"unsupported GLF version: {version}")
    if not 1 <= length <= maximum - codec.HEADER.size:
        raise codec.GlyphError(f"{kind} payload size is outside supported bounds")
    return HeaderInfo(kind, version, length, codec.HEADER.size + length, maximum)


@dataclass(frozen=True)
class FileInspection:
    header: HeaderInfo
    sha256: str
    records: tuple[codec.Record, ...] | None = None
    metadata: dict[str, str] | None = None
    tensor_bytes: int | None = None

    def text(self) -> str:
        """Preserve the existing human-readable inspection for each family."""
        if self.header.kind == "description":
            return inspection_text(self.records)
        return neural_state.inspection_text(self.metadata, self.tensor_bytes)

    def as_dict(self) -> dict:
        """Versioned diagnostic output; not a new GLF wire specification."""
        result = {
            "schema_version": 1,
            "kind": self.header.kind,
            "wire_version": self.header.version,
            "file_bytes": self.header.file_bytes,
            "sha256": self.sha256,
            "integrity": "verified",
            "authenticity": "unverified",
            "semantic_fidelity": "unverified",
        }
        if self.header.kind == "description":
            forms = list(available_forms(self.records))
            result.update(profile="description-records", forms=forms,
                          default_form=forms[0], record_count=len(self.records),
                          title=next(record.args[0] for record in self.records
                                     if record.op == "TITLE"))
        else:
            result.update(profile=neural_state.PROFILE, forms=[], default_form=None,
                          metadata=dict(self.metadata), tensor_bytes=self.tensor_bytes,
                          tensor_validation="not_performed", runtime_readiness="unverified")
        return result


def inspect_file(path: str | Path) -> FileInspection:
    """Validate a regular file with a profile-specific bounded read.

    Read at most the declared payload plus one trailing-byte sentinel. Reject an
    oversized declaration before reading the payload. Use the same open file for
    header and body, and leave its original bytes unchanged.
    """
    path = Path(path)
    # Reject directories/devices/FIFOs before opening, then check the actual
    # opened handle too in case the target changed between these operations.
    if not stat.S_ISREG(path.stat().st_mode):
        raise codec.GlyphError("Glyph inspection requires a regular file")
    with path.open("rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise codec.GlyphError("Glyph inspection requires a regular file")
        raw_header = source.read(codec.HEADER.size)
        header = probe_header(raw_header)
        body = source.read(header.payload_bytes + 1)
    if len(body) != header.payload_bytes:
        raise codec.GlyphError("payload length mismatch or trailing bytes")
    raw = raw_header + body
    digest = hashlib.sha256(raw).hexdigest()
    if header.kind == "description":
        return FileInspection(header, digest, records=codec.decode(raw))
    metadata, tensors = neural_state.decode_neural(raw)
    return FileInspection(header, digest, metadata=metadata, tensor_bytes=len(tensors))

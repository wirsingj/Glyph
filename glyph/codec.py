"""Bounded experimental GLF records; SHA-256 detects corruption, not authorship.

Header (big endian): 4-byte magic, uint8 version, uint32 payload length,
32-byte SHA-256 of payload. Payload: uint32 record count, then uint8 opcode,
uint8 arity and uint32 byte-length-prefixed UTF-8 fields per record.
This is an explicit scene-description experiment, not neural-state extraction.
Version 1 has one realization form. Version 2 permits multiple distinct forms;
the first declared form is the default. All other record meanings are unchanged.
"""

from dataclasses import dataclass
import hashlib
import hmac
import re
import struct
from typing import Iterable


MAGIC = b"GLF\x00"
VERSION = 1
MULTIFORM_VERSION = 2
HEADER = struct.Struct(">4sBI32s")
MAX_PAYLOAD_BYTES = 1024 * 1024
MAX_RECORDS = 4096
MAX_FIELD_BYTES = 65536
MAX_FILE_BYTES = HEADER.size + MAX_PAYLOAD_BYTES
_U32 = struct.Struct(">I")
_IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z")
_SPECS = {
    "TITLE": (1, 1),
    "ENTITY": (2, 3),
    "ATTRIBUTE": (3, 3),
    "RELATION": (4, 3),
    "REQUIRE": (5, 2),
    "ALLOW": (6, 2),
    "REALIZE": (7, 2),
}
_BY_OPCODE = {code: (name, arity) for name, (code, arity) in _SPECS.items()}


class GlyphError(ValueError):
    """An invalid or unsupported GLF artifact or record sequence."""


@dataclass(frozen=True)
class Record:
    op: str
    args: tuple[str, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.op, str):
            raise GlyphError("record operation must be a string")
        if not isinstance(self.args, tuple) or not all(
            isinstance(arg, str) for arg in self.args
        ):
            raise GlyphError("record arguments must be a tuple of strings")


def _field_bytes(value: str) -> bytes:
    if not value.strip():
        raise GlyphError("empty or whitespace-only fields are not supported")
    # Every Unicode character takes at least one UTF-8 byte; bound allocation first.
    if len(value) > MAX_FIELD_BYTES:
        raise GlyphError("field exceeds size limit")
    try:
        encoded = value.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise GlyphError("field is not valid UTF-8 text") from exc
    if len(encoded) > MAX_FIELD_BYTES:
        raise GlyphError("field exceeds UTF-8 size limit")
    return encoded


def _validate_records(records: Iterable[Record]) -> tuple[Record, ...]:
    checked = []
    size = _U32.size
    entities = set()
    attributes = set()
    titles = 0
    realizations = set()
    try:
        iterator = iter(records)
    except TypeError as exc:
        raise GlyphError("records must be iterable") from exc
    for record in iterator:
        if len(checked) >= MAX_RECORDS:
            raise GlyphError("record count exceeds limit")
        if not isinstance(record, Record):
            raise GlyphError("each item must be a Record")
        if record.op not in _SPECS:
            raise GlyphError("unsupported operation")
        _, arity = _SPECS[record.op]
        if len(record.args) != arity:
            raise GlyphError("wrong number of operation arguments")
        size += 2
        for arg in record.args:
            size += _U32.size + len(_field_bytes(arg))
        if size > MAX_PAYLOAD_BYTES:
            raise GlyphError("payload exceeds size limit")
        if record.op == "TITLE":
            titles += 1
        elif record.op == "REALIZE":
            if record.args[0] not in {"image", "text", "video", "conversation"}:
                raise GlyphError("unsupported realization kind")
            if record.args[0] in realizations:
                raise GlyphError("duplicate realization kind")
            realizations.add(record.args[0])
        elif record.op == "ENTITY":
            entity_id = record.args[0]
            if not _IDENTIFIER.fullmatch(entity_id) or entity_id == "scene":
                raise GlyphError("entity ID must be 1-64 ASCII identifier characters; scene is reserved")
            if entity_id in entities:
                raise GlyphError("duplicate entity ID")
            entities.add(entity_id)
        elif record.op == "ATTRIBUTE":
            key = record.args[:2]
            if key in attributes:
                raise GlyphError("duplicate attribute key for entity")
            attributes.add(key)
        checked.append(record)
    if titles != 1 or not realizations:
        raise GlyphError("exactly one TITLE and at least one REALIZE are required")
    if not entities:
        raise GlyphError("at least one ENTITY is required")
    for record in checked:
        if record.op == "ATTRIBUTE":
            references = (record.args[0],)
        elif record.op == "RELATION":
            references = (record.args[0], record.args[2])
        elif record.op in ("REQUIRE", "ALLOW"):
            references = () if record.args[0] == "scene" else (record.args[0],)
        else:
            references = ()
        if any(ref not in entities for ref in references):
            raise GlyphError("dangling entity reference")
    return tuple(checked)


def encode(records: Iterable[Record]) -> bytes:
    """Encode validated records deterministically, retaining their supplied order."""
    checked = _validate_records(records)
    payload = bytearray(_U32.pack(len(checked)))
    for record in checked:
        opcode, arity = _SPECS[record.op]
        payload.extend((opcode, arity))
        for arg in record.args:
            field = _field_bytes(arg)
            payload.extend(_U32.pack(len(field)))
            payload.extend(field)
    body = bytes(payload)
    version = MULTIFORM_VERSION if sum(record.op == "REALIZE" for record in checked) > 1 else VERSION
    return HEADER.pack(MAGIC, version, len(body), hashlib.sha256(body).digest()) + body


def decode(data: bytes) -> tuple[Record, ...]:
    """Decode a complete bounded artifact; reject corrupt, trailing or unknown data."""
    if not isinstance(data, bytes):
        raise GlyphError("artifact must be bytes")
    if len(data) < HEADER.size or len(data) > MAX_FILE_BYTES:
        raise GlyphError("artifact size is outside supported bounds")
    magic, version, length, digest = HEADER.unpack_from(data)
    if magic != MAGIC:
        raise GlyphError("invalid GLF magic")
    if version not in (VERSION, MULTIFORM_VERSION):
        raise GlyphError("unsupported GLF version")
    if length > MAX_PAYLOAD_BYTES or len(data) != HEADER.size + length:
        raise GlyphError("payload length mismatch or trailing bytes")
    body = data[HEADER.size:]
    if not hmac.compare_digest(digest, hashlib.sha256(body).digest()):
        raise GlyphError("payload integrity check failed (not an authenticity check)")
    position = 0

    def take(size: int) -> bytes:
        nonlocal position
        if size > len(body) - position:
            raise GlyphError("truncated record or field")
        result = body[position:position + size]
        position += size
        return result

    count = _U32.unpack(take(_U32.size))[0]
    if count > MAX_RECORDS:
        raise GlyphError("record count exceeds limit")
    records = []
    for _ in range(count):
        opcode, arity = take(2)
        if opcode not in _BY_OPCODE:
            raise GlyphError("unsupported opcode")
        name, expected_arity = _BY_OPCODE[opcode]
        if arity != expected_arity:
            raise GlyphError("wrong opcode arity")
        args = []
        for _ in range(arity):
            field_length = _U32.unpack(take(_U32.size))[0]
            if field_length > MAX_FIELD_BYTES:
                raise GlyphError("field exceeds size limit")
            try:
                args.append(take(field_length).decode("utf-8", errors="strict"))
            except UnicodeDecodeError as exc:
                raise GlyphError("field is not valid UTF-8 text") from exc
        records.append(Record(name, tuple(args)))
    if position != len(body):
        raise GlyphError("unconsumed trailing payload bytes")
    checked = _validate_records(records)
    if version == VERSION and sum(record.op == "REALIZE" for record in checked) != 1:
        raise GlyphError("GLF v1 requires exactly one realization form")
    return checked

"""Failure-oriented checks for the first GLF interpreter, not image-fidelity tests."""

import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

from glyph import GlyphError, Record, decode, encode, realization_request


REPO = Path(__file__).resolve().parents[1]


def scene():
    """A fixture unrelated to the surfing-cat experiment."""
    return (
        Record("TITLE", ("Lantern above a folded boat",)),
        Record("ENTITY", ("boat", "paper boat", "A folded white paper boat")),
        Record("ENTITY", ("lamp", "lantern", "A small hanging lantern")),
        Record("ATTRIBUTE", ("lamp", "glass", "amber glass")),
        Record("RELATION", ("lamp", "hangs above", "boat")),
        Record("REQUIRE", ("scene", "Keep the boat below the lantern")),
        Record("ALLOW", ("scene", "Small changes in water ripples")),
        Record("REALIZE", ("image", "natural photograph, no lettering")),
    )


def wire(records, *, version=1, declared_length=None):
    """Construct adversarial inputs directly from the documented wire contract.

    Recompute integrity so malformed structures reach parsing/semantic checks
    instead of being rejected only for an unrelated checksum failure.
    """
    payload = struct.pack(">I", len(records))
    for opcode, fields in records:
        payload += struct.pack(">BB", opcode, len(fields))
        for field in fields:
            field = field.encode("utf-8") if isinstance(field, str) else field
            payload += struct.pack(">I", len(field)) + field
    length = len(payload) if declared_length is None else declared_length
    return struct.pack(">4sBI32s", b"GLF\0", version, length,
                       hashlib.sha256(payload).digest()) + payload


def minimal_wire_records():
    return [(1, ("A quiet room",)),
            (2, ("chair", "chair", "An empty wooden chair")),
            (7, ("image", "photograph"))]


class CodecTests(unittest.TestCase):
    def test_semantic_round_trip_and_unicode(self):
        original = scene() + (Record("ATTRIBUTE", ("boat", "name", "雪 — été")),)
        self.assertEqual(decode(encode(original)), original)

    def test_import_independently_constructed_binary(self):
        decoded = decode(wire(minimal_wire_records()))
        self.assertEqual(decoded[1], Record("ENTITY", (
            "chair", "chair", "An empty wooden chair")))
        self.assertIn("wooden chair", realization_request(decoded))

    def test_every_truncated_prefix_is_rejected(self):
        artifact = encode(scene())
        for size in range(len(artifact)):
            with self.subTest(size=size), self.assertRaises(GlyphError):
                decode(artifact[:size])

    def test_trailing_bytes_are_not_silently_ignored(self):
        with self.assertRaises(GlyphError):
            decode(encode(scene()) + b"second hidden program")

    def test_corruption_is_detected(self):
        artifact = bytearray(encode(scene()))
        artifact[-1] ^= 1
        with self.assertRaises(GlyphError):
            decode(bytes(artifact))

    def test_magic_version_and_declared_length_are_validated(self):
        valid = wire(minimal_wire_records())
        bad_magic = b"PNG\0" + valid[4:]
        for artifact in (bad_magic, wire(minimal_wire_records(), version=2),
                         wire(minimal_wire_records(), declared_length=0),
                         wire(minimal_wire_records(), declared_length=2**32 - 1)):
            with self.subTest(header=artifact[:9]), self.assertRaises(GlyphError):
                decode(artifact)

    def test_unknown_opcode_and_wrong_arity_fail_with_valid_integrity(self):
        for record in ((255, ("unknown instruction",)),
                       (1, ("title", "unexpected extra argument"))):
            with self.subTest(record=record), self.assertRaises(GlyphError):
                decode(wire([record] + minimal_wire_records()[1:]))

    def test_invalid_utf8_fails_with_valid_integrity(self):
        records = minimal_wire_records()
        records[0] = (1, (b"invalid \xff title",))
        with self.assertRaises(GlyphError):
            decode(wire(records))

    def test_dangling_references_are_rejected_on_import(self):
        for opcode, fields in ((3, ("missing", "color", "blue")),
                               (4, ("chair", "beside", "missing")),
                               (4, ("missing", "beside", "chair")),
                               (5, ("missing", "remain visible")),
                               (6, ("missing", "may change"))):
            with self.subTest(opcode=opcode, fields=fields), self.assertRaises(GlyphError):
                decode(wire(minimal_wire_records() + [(opcode, fields)]))

    def test_duplicate_identity_and_attributes_are_ambiguous(self):
        duplicate = (2, ("chair", "desk", "A different object with the same id"))
        duplicates = [(3, ("chair", "color", "blue")),
                      (3, ("chair", "color", "red"))]
        for extra in ([duplicate], duplicates):
            with self.subTest(extra=extra), self.assertRaises(GlyphError):
                decode(wire(minimal_wire_records() + extra))

    def test_required_roles_and_supported_capability(self):
        valid = minimal_wire_records()
        bad_cases = [valid[1:], valid[:1] + valid[2:], valid[:-1],
                     valid + [(1, ("second title",))],
                     valid + [(7, ("image", "second realization"))],
                     valid[:-1] + [(7, ("shell", "run arbitrary commands"))]]
        for records in bad_cases:
            with self.subTest(records=records), self.assertRaises(GlyphError):
                decode(wire(records))

    def test_reserved_or_invalid_entity_identifiers(self):
        for identity in ("scene", "two words", "../outside", "x" * 65):
            records = minimal_wire_records()
            records[1] = (2, (identity, "chair", "An empty chair"))
            with self.subTest(identity=identity), self.assertRaises(GlyphError):
                decode(wire(records))

    def test_field_limit_counts_utf8_bytes(self):
        records = minimal_wire_records()
        records[0] = (1, ("é" * 32769,))
        with self.assertRaises(GlyphError):
            decode(wire(records))

    def test_record_count_limit(self):
        records = minimal_wire_records() + [(5, ("scene", "small rule"))] * 4094
        with self.assertRaises(GlyphError):
            decode(wire(records))

    def test_export_validates_instead_of_writing_unsupported_program(self):
        with self.assertRaises(GlyphError):
            encode(scene() + (Record("EXECUTE", ("a command",)),))


class InterpreterTests(unittest.TestCase):
    def test_request_is_derived_from_imported_entities_and_relationships(self):
        request = realization_request(decode(encode(scene())))
        for distinction in ("folded white paper boat", "amber glass", "hangs above",
                            "Keep the boat below", "water ripples"):
            self.assertIn(distinction, request)
        changed = tuple(Record("ATTRIBUTE", ("lamp", "glass", "cobalt glass"))
                        if item.op == "ATTRIBUTE" else item for item in scene())
        changed_request = realization_request(decode(encode(changed)))
        self.assertNotEqual(request, changed_request)
        self.assertIn("cobalt glass", changed_request)
        self.assertNotIn("amber glass", changed_request)

    def test_direct_interpreter_call_cannot_bypass_validation(self):
        with self.assertRaises(GlyphError):
            realization_request(scene() + (Record("RELATION", (
                "lamp", "touches", "absent")),))


class CommandLineTests(unittest.TestCase):
    def invoke(self, *args):
        return subprocess.run([sys.executable, "-m", "glyph", *map(str, args)],
                              cwd=REPO, capture_output=True, text=True,
                              encoding="utf-8", timeout=10)

    def test_run_imports_file_and_writes_the_request(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory) / "independent.glf"
            output = Path(directory) / "request.txt"
            artifact.write_bytes(encode(scene()))
            result = self.invoke("run", artifact, "--output", output)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(output.read_text(encoding="utf-8").rstrip(),
                             realization_request(scene()).rstrip())

    def test_run_does_not_overwrite_existing_output_or_its_input(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory) / "scene.glf"
            output = Path(directory) / "existing.txt"
            original = encode(scene())
            artifact.write_bytes(original)
            output.write_bytes(b"retain existing work")
            result = self.invoke("run", artifact, "--output", output)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(output.read_bytes(), b"retain existing work")
            result = self.invoke("run", artifact, "--output", artifact)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(artifact.read_bytes(), original)

    def test_invalid_artifact_produces_no_output(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory) / "bad.glf"
            output = Path(directory) / "request.txt"
            artifact.write_bytes(b"not a glyph")
            result = self.invoke("run", artifact, "--output", output)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(output.exists())
            self.assertNotIn("Traceback", result.stderr)

    def test_inspection_reports_the_imported_state(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory) / "scene.glf"
            artifact.write_bytes(encode(scene()))
            result = self.invoke("inspect", artifact)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("amber glass", result.stdout)
            self.assertIn("hangs above", result.stdout)

    def test_missing_file_is_a_clean_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.invoke("inspect", Path(directory) / "missing.glf")
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()

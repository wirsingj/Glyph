"""Independent form-selection fixtures and pre-change single-form byte hashes."""

import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

from glyph import GlyphError, Record, available_forms, decode, encode, realization_request


ROOT = Path(__file__).resolve().parents[1]
STYLE = "Preserve the captured relationships"
BASE = (
    Record("TITLE", ("Lantern above a folded boat",)),
    Record("ENTITY", ("boat", "paper boat", "A white folded paper boat")),
    Record("ENTITY", ("lamp", "lantern", "A small amber lantern")),
    Record("RELATION", ("lamp", "hangs above", "boat")),
    Record("REQUIRE", ("scene", "Keep the lantern above the boat")),
    Record("ALLOW", ("scene", "Small ripples may vary")),
)
FORMS = (
    Record("REALIZE", ("text", "A concise lyrical story")),
    Record("REALIZE", ("image", "A natural photograph")),
    Record("REALIZE", ("video", "A quiet continuous shot")),
    Record("REALIZE", ("conversation", "Continue without settling unresolved questions")),
)
# Recorded from the old single-form encoder/interpreter before this change.
V1_HASHES = {
    "image": ("cc3e09979f69c1c4b7dd9e1837837a227e4dd4e8646af61d817b087d2c46241e", "161210c5edbc5d20b36c03556ba293fe58a100af9e3210aa39fbeae207d8273d"),
    "text": ("00191eb45d1dc064a7647c94ad41efd577e095a885ee02238cc16518cdceca00", "bbe8a96b1eb4e50c33d6a86667f97884899359d381aac8b287cb1f58417b8e4c"),
    "video": ("3e5d21c3a1847a2ceef500ebf49c3d1e2c40959d6e73deea7cf51a4b6f942438", "ff571405ce16aaeade6874651a9ebe82b228a8de62fa74349d45077f416e99ed"),
    "conversation": ("faaea63caf0e4f2ae14850286643a61dba19dfdfd15c267b3846591e2d7829f0", "43240c35e701c26308a2d1fc817d9c7e84d4396632d02b0fc241b43c357831ba"),
}


def independent_wire(records, version):
    """Pack the published layout directly, without invoking the encoder."""
    codes = {"TITLE": 1, "ENTITY": 2, "ATTRIBUTE": 3, "RELATION": 4,
             "REQUIRE": 5, "ALLOW": 6, "REALIZE": 7}
    body = bytearray(struct.pack(">I", len(records)))
    for record in records:
        body.extend(struct.pack(">BB", codes[record.op], len(record.args)))
        for field in record.args:
            raw = field.encode("utf-8")
            body.extend(struct.pack(">I", len(raw)))
            body.extend(raw)
    return struct.pack(">4sBI32s", b"GLF\x00", version, len(body), hashlib.sha256(body).digest()) + bytes(body)


class FormTests(unittest.TestCase):
    def test_single_form_v1_bytes_and_requests_match_prechange_hashes(self):
        for kind, (artifact_hash, request_hash) in V1_HASHES.items():
            with self.subTest(kind=kind):
                records = BASE + (Record("REALIZE", (kind, STYLE)),)
                raw = encode(records)
                self.assertEqual(raw[4], 1)
                self.assertEqual(raw, independent_wire(records, 1))
                self.assertEqual(hashlib.sha256(raw).hexdigest(), artifact_hash)
                self.assertEqual(encode(decode(raw)), raw)
                request = realization_request(decode(raw)).encode("utf-8")
                self.assertEqual(hashlib.sha256(request).hexdigest(), request_hash)
                self.assertEqual(request, realization_request(records, kind=kind).encode("utf-8"))

    def test_independent_v2_records_preserve_order_styles_and_shared_state(self):
        records = BASE[:1] + FORMS[:2] + BASE[1:] + FORMS[2:]
        raw = independent_wire(records, 2)
        imported = decode(raw)
        self.assertEqual(imported, records)
        self.assertEqual(encode(imported), raw)
        self.assertEqual(list(available_forms(imported).items()), [record.args for record in FORMS])
        self.assertEqual(realization_request(imported), realization_request(imported, kind="text"))
        for form in FORMS:
            with self.subTest(kind=form.args[0]):
                selected = realization_request(imported, kind=form.args[0])
                self.assertEqual(selected, realization_request(BASE + (form,)))
                self.assertIn("hangs above", selected)
                self.assertIn("Small ripples may vary", selected)
        self.assertEqual(encode(imported), raw)

    def test_form_mapping_is_independent_and_accepts_single_use_iterators(self):
        records = BASE + FORMS
        forms = available_forms(iter(records))
        forms["text"] = "Caller changed this copy"
        self.assertEqual(available_forms(records)["text"], FORMS[0].args[1])
        self.assertIn(FORMS[0].args[1], realization_request(iter(records)))

    def test_v1_cannot_be_used_to_smuggle_multiple_forms(self):
        with self.assertRaisesRegex(GlyphError, "v1"):
            decode(independent_wire(BASE + FORMS[:2], 1))
        raw = encode(BASE + FORMS[:2])
        forged = raw[:4] + b"\x01" + raw[5:]
        with self.assertRaisesRegex(GlyphError, "v1"):
            decode(forged)

    def test_duplicate_forms_and_unsupported_forms_are_rejected(self):
        for records in (BASE + FORMS[:1] + (Record("REALIZE", ("text", "Different style")),),
                        BASE + (Record("REALIZE", ("shell", "Run commands")),)):
            with self.subTest(records=records):
                with self.assertRaises(GlyphError):
                    encode(records)
                with self.assertRaises(GlyphError):
                    decode(independent_wire(records, 2))
                with self.assertRaises(GlyphError):
                    available_forms(records)

    def test_undeclared_or_invalid_selection_does_not_fall_back(self):
        records = BASE + FORMS[:1]
        for kind in ("image", "shell", "TEXT", "", [], 1):
            with self.subTest(kind=kind), self.assertRaises(GlyphError):
                realization_request(records, kind=kind)

    def test_version_two_accepts_single_form_but_encoder_uses_version_one(self):
        records = BASE + FORMS[:1]
        self.assertEqual(decode(independent_wire(records, 2)), records)
        self.assertEqual(encode(records)[4], 1)
        with self.assertRaisesRegex(GlyphError, "version"):
            decode(independent_wire(records, 3))

    def test_cli_selects_form_without_rewriting_creation_or_overwriting_output(self):
        with tempfile.TemporaryDirectory(prefix="glyph-forms-") as temporary:
            root = Path(temporary)
            artifact, request = root / "creation.glf", root / "request.txt"
            original = encode(BASE + FORMS)
            artifact.write_bytes(original)
            command = [sys.executable, "-m", "glyph", "run", str(artifact), "--as", "video", "--output", str(request)]
            first = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=10)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(request.read_bytes(), realization_request(BASE + FORMS, kind="video").encode("utf-8"))
            expected = request.read_bytes()
            second = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=10)
            self.assertNotEqual(second.returncode, 0)
            self.assertEqual(request.read_bytes(), expected)
            self.assertEqual(artifact.read_bytes(), original)

    def test_cli_undeclared_form_fails_without_output(self):
        with tempfile.TemporaryDirectory(prefix="glyph-forms-") as temporary:
            root = Path(temporary)
            artifact, request = root / "creation.glf", root / "request.txt"
            artifact.write_bytes(encode(BASE + FORMS[:1]))
            result = subprocess.run([sys.executable, "-m", "glyph", "run", str(artifact),
                "--as", "image", "--output", str(request)], cwd=ROOT, capture_output=True, timeout=10)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(request.exists())


if __name__ == "__main__":
    unittest.main()

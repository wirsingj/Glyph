"""Profile recognition, bounded file validation and read-only route diagnosis."""

import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from glyph import GlyphError, Record, encode, realization_request
from glyph import codec, neural_state
from glyph.inspection import inspect_file, probe_header
from glyph.interpreter import inspection_text
from scripts.doctor import diagnose


ROOT = Path(__file__).resolve().parents[1]
HEADER = struct.Struct(">4sBI32s")
RECORDS = (
    Record("TITLE", ("A quiet station",)),
    Record("ENTITY", ("station", "place", "A station whose clock reads 6:17")),
    Record("REALIZE", ("text", "A short, unresolved story")),
)


def neural_fixture(*, extra_metadata=(), tensors=b"opaque-not-validated-tensors"):
    entries = [("profile", "glyph-kv-v1"), ("model_id", "fixture-model"), *extra_metadata]
    metadata = struct.pack(">H", len(entries))
    for key, value in entries:
        key, value = key.encode("ascii"), value.encode("utf-8")
        metadata += bytes((len(key),)) + key + struct.pack(">I", len(value)) + value
    body = struct.pack(">I", len(metadata)) + metadata + struct.pack(">I", len(tensors)) + tensors
    return HEADER.pack(b"GLF\0", 128, len(body), hashlib.sha256(body).digest()) + body


class InspectionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-inspection-")
        self.base = Path(self.temporary.name)
        self.path = self.base / "creation.glf"

    def tearDown(self):
        self.temporary.cleanup()

    def inspect(self, raw):
        self.path.write_bytes(raw)
        return inspect_file(self.path)

    def test_header_recognizes_existing_versions_without_claiming_full_validation(self):
        for version, kind in ((1, "description"), (2, "description"), (128, "neural")):
            with self.subTest(version=version):
                raw = HEADER.pack(b"GLF\0", version, 20, bytes(32))
                header = probe_header(raw)
                self.assertEqual((header.kind, header.version, header.payload_bytes,
                                  header.file_bytes), (kind, version, 20, 61))
                # A recognized header with a missing body is still invalid.
                with self.assertRaises(GlyphError):
                    self.inspect(raw)

    def test_header_rejects_unknown_magic_version_truncation_and_declared_size(self):
        valid = HEADER.pack(b"GLF\0", 1, 20, bytes(32))
        invalid = [valid[:size] for size in range(HEADER.size)] + [valid + b"x", bytearray(valid)]
        invalid += [HEADER.pack(b"PNG\0", 1, 20, bytes(32)),
                    HEADER.pack(b"GLF\0", 129, 20, bytes(32)),
                    HEADER.pack(b"GLF\0", 1, 0, bytes(32)),
                    HEADER.pack(b"GLF\0", 1, codec.MAX_PAYLOAD_BYTES + 1, bytes(32)),
                    HEADER.pack(b"GLF\0", 128, neural_state.MAX_PAYLOAD_BYTES + 1, bytes(32))]
        for raw in invalid:
            with self.subTest(raw=repr(raw[:9])), self.assertRaises(GlyphError):
                probe_header(raw)

    def test_description_descriptor_and_legacy_text_preserve_form_order_and_bytes(self):
        for records in (RECORDS, RECORDS + (Record("REALIZE", ("image", "A painted scene")),)):
            raw = encode(records)
            inspected = self.inspect(raw)
            info = inspected.as_dict()
            self.assertEqual(inspected.records, records)
            self.assertEqual(inspected.text(), inspection_text(records))
            self.assertEqual(info["forms"], [record.args[0] for record in records if record.op == "REALIZE"])
            self.assertEqual(info["default_form"], "text")
            self.assertEqual(info["wire_version"], 1 if len(info["forms"]) == 1 else 2)
            self.assertEqual(info["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(info["file_bytes"], len(raw))
            self.assertEqual(info["integrity"], "verified")
            self.assertEqual(info["authenticity"], "unverified")
            self.assertEqual(info["semantic_fidelity"], "unverified")
            self.assertEqual(self.path.read_bytes(), raw)

    def test_accepted_single_form_v2_reports_original_version_and_hash(self):
        raw = bytearray(encode(RECORDS))
        raw[4] = 2
        raw = bytes(raw)
        inspected = self.inspect(raw)
        self.assertEqual(inspected.header.version, 2)
        self.assertEqual(inspected.sha256, hashlib.sha256(raw).hexdigest())
        self.assertEqual(self.path.read_bytes(), raw)

    def test_neural_descriptor_validates_envelope_not_tensors_or_runtime(self):
        raw = neural_fixture(extra_metadata=(("note", "雪"),))
        inspected = self.inspect(raw)
        expected_metadata, payload = neural_state.decode_neural(raw)
        self.assertIsNone(inspected.records)
        self.assertEqual(inspected.metadata, expected_metadata)
        self.assertEqual(inspected.text(), neural_state.inspection_text(expected_metadata, len(payload)))
        info = inspected.as_dict()
        self.assertEqual(info["schema_version"], 1)
        self.assertEqual(info["profile"], "glyph-kv-v1")
        self.assertEqual(info["forms"], [])
        self.assertIsNone(info["default_form"])
        self.assertEqual(info["tensor_bytes"], len(payload))
        self.assertEqual(info["tensor_validation"], "not_performed")
        self.assertEqual(info["runtime_readiness"], "unverified")
        self.assertNotIn(payload.decode(), json.dumps(info))

    def test_both_profiles_reject_truncation_trailing_bytes_and_corruption(self):
        for raw in (encode(RECORDS), neural_fixture()):
            for size in range(len(raw)):
                with self.subTest(version=raw[4], truncated=size), self.assertRaises(ValueError):
                    self.inspect(raw[:size])
            for bad in (raw + b"x", raw[:-1] + bytes((raw[-1] ^ 1,))):
                with self.subTest(version=raw[4]), self.assertRaises(ValueError):
                    self.inspect(bad)

    def test_envelope_valid_neural_metadata_still_requires_valid_schema(self):
        for extra in ((("profile", "glyph-kv-v1"),), (("1invalid", "value"),)):
            with self.subTest(extra=extra), self.assertRaises(neural_state.NeuralStateError):
                self.inspect(neural_fixture(extra_metadata=extra))

    def track_reads(self, raw):
        self.path.write_bytes(raw)
        stream = self.path.open("rb")
        lengths = []

        class Tracked:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                stream.close()

            def fileno(self):
                return stream.fileno()

            def read(self, length):
                lengths.append(length)
                return stream.read(length)

        return Tracked(), lengths

    def test_oversized_header_is_rejected_before_any_body_read(self):
        raw = HEADER.pack(b"GLF\0", 128, 2**32 - 1, bytes(32)) + bytes(100)
        stream, lengths = self.track_reads(raw)
        with patch.object(Path, "open", return_value=stream), self.assertRaises(GlyphError):
            inspect_file(self.path)
        self.assertEqual(lengths, [HEADER.size])

    def test_payload_read_is_declared_length_plus_one_not_file_size(self):
        raw = encode(RECORDS)
        stream, lengths = self.track_reads(raw + bytes(10000))
        with patch.object(Path, "open", return_value=stream), self.assertRaisesRegex(GlyphError, "trailing"):
            inspect_file(self.path)
        self.assertEqual(lengths, [HEADER.size, len(raw) - HEADER.size + 1])

    def test_nonregular_handle_is_rejected_before_reading(self):
        stream, lengths = self.track_reads(encode(RECORDS))
        with patch.object(Path, "open", return_value=stream), \
                patch("glyph.inspection.os.fstat", return_value=os.stat_result((0,) * 10)), \
                self.assertRaisesRegex(GlyphError, "regular file"):
            inspect_file(self.path)
        self.assertEqual(lengths, [])

    def test_nonregular_path_is_rejected_before_opening(self):
        for mode in (stat.S_IFIFO, stat.S_IFCHR, stat.S_IFDIR):
            attributes = os.stat_result((mode,) + (0,) * 9)
            with self.subTest(mode=mode), patch.object(Path, "stat", return_value=attributes), \
                    patch.object(Path, "open", side_effect=AssertionError("must reject before open")) as opened, \
                    self.assertRaisesRegex(GlyphError, "regular file"):
                inspect_file(self.path)
            opened.assert_not_called()

    def test_existing_directory_is_rejected_before_opening(self):
        with patch.object(Path, "open", side_effect=AssertionError("must reject before open")) as opened, \
                self.assertRaisesRegex(GlyphError, "regular file"):
            inspect_file(self.base)
        opened.assert_not_called()

    def test_doctor_distinguishes_desktop_container_from_neural_runtime(self):
        for raw, expected in ((encode(RECORDS), "supported_container"),
                              (neural_fixture(), "unsupported")):
            self.path.write_bytes(raw)
            with patch("scripts.doctor.shutil.which", side_effect=AssertionError("unexpected PATH probe")), \
                    patch("subprocess.run", side_effect=AssertionError("unexpected execution")):
                report = diagnose(self.path)
            self.assertEqual(report["route"]["desktop_reader"], expected)
            self.assertEqual(report["route"]["runtime_readiness"], "unverified")
            for kind in ("authentication", "model", "gpu"):
                self.assertEqual(report["runtime"][kind], "unverified")
            self.assertEqual(self.path.read_bytes(), raw)

    def test_optional_path_presence_does_not_execute_or_claim_readiness(self):
        self.path.write_bytes(encode(RECORDS))
        with patch("scripts.doctor.shutil.which", side_effect=["C:/fixture/codex.exe", None]) as lookup, \
                patch("subprocess.run", side_effect=AssertionError("must not execute")):
            report = diagnose(self.path, check_executables=True)
        self.assertEqual([call.args[0] for call in lookup.call_args_list], ["codex", "blender"])
        self.assertEqual(report["runtime"]["executables"]["found"], {"codex": True, "blender": False})
        self.assertEqual(report["route"]["runtime_readiness"], "unverified")

    def test_metadata_paths_are_displayed_as_data_never_opened_or_executed(self):
        missing = self.base / "never-created" / "model.exe"
        self.path.write_bytes(neural_fixture(extra_metadata=(("model_path", str(missing)),
                                                             ("command", "run untrusted data"))))
        with patch("subprocess.run", side_effect=AssertionError("must not execute")):
            report = diagnose(self.path)
        self.assertEqual(report["file"]["metadata"]["model_path"], str(missing))
        self.assertEqual(sorted(path.name for path in self.base.iterdir()), [self.path.name])

    def test_doctor_cli_isolated_json_is_ascii_and_creates_no_files(self):
        self.path.write_bytes(neural_fixture(extra_metadata=(("note", "雪"),)))
        original = self.path.read_bytes()
        environment = dict(os.environ, LOCALAPPDATA=str(self.base / "must-not-create"),
                           PYTHONIOENCODING="ascii")
        result = subprocess.run([sys.executable, "-I", ROOT / "scripts" / "doctor.py",
                                 self.path, "--json", "--check-executables"], cwd=self.base,
                                env=environment, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout.decode("ascii"))
        self.assertEqual(report["file"]["metadata"]["note"], "雪")
        self.assertEqual(report["route"]["receiver"], "experimental-neural-receiver")
        self.assertEqual(sorted(path.name for path in self.base.iterdir()), [self.path.name])
        self.assertEqual(self.path.read_bytes(), original)

    def test_doctor_invalid_file_returns_json_error_without_creating_outputs(self):
        self.path.write_bytes(b"not a Glyph")
        result = subprocess.run([sys.executable, "-I", ROOT / "scripts" / "doctor.py",
                                 self.path, "--json"], cwd=self.base,
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 2)
        self.assertIn("error", json.loads(result.stdout))
        self.assertEqual(sorted(path.name for path in self.base.iterdir()), [self.path.name])

    def test_legacy_cli_request_and_text_inspection_remain_unchanged(self):
        self.path.write_bytes(encode(RECORDS))
        output = self.base / "request.txt"
        for arguments, expected in ((["inspect", self.path], inspection_text(RECORDS)),
                                    (["run", self.path, "--output", output], None)):
            result = subprocess.run([sys.executable, "-m", "glyph", *map(str, arguments)],
                                    cwd=ROOT, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            if expected is not None:
                self.assertEqual(result.stdout.decode().replace("\r\n", "\n"), expected)
        self.assertEqual(output.read_text(encoding="utf-8"), realization_request(RECORDS))


if __name__ == "__main__":
    unittest.main()

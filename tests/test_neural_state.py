"""Independent neural-envelope boundaries and frozen private-state probe rules."""

import collections
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

from glyph import GlyphError, decode
from glyph.neural_state import (
    NeuralStateError, decode_neural, encode_neural, read_neural, write_neural,
)
from scripts.neural_cases import (
    CONTINUATION_RUBRIC, cases, get_cases, score, score_pairs, score_response,
)


HEADER = struct.Struct(">4sBI32s")
META = {"profile": "glyph-kv-v1", "model": "test-model", "revision": "fixed-revision"}
_TENSOR_HEADER = b'{"sample":{"dtype":"F32","shape":[2],"data_offsets":[0,8]}}'
_TENSOR_HEADER += b" " * (-len(_TENSOR_HEADER) % 8)
TENSORS = struct.pack("<Q", len(_TENSOR_HEADER)) + _TENSOR_HEADER + struct.pack("<2f", 1, -2.5)
ROOT = Path(__file__).resolve().parents[1]


def envelope(body, *, magic=b"GLF\0", version=128, length=None):
    return HEADER.pack(magic, version, len(body) if length is None else length,
                       hashlib.sha256(body).digest()) + body


def metadata_wire(entries):
    """Independently pack entries, including duplicate and malformed test fields."""
    result = bytearray(struct.pack(">H", len(entries)))
    for key, value in entries:
        key = key.encode("ascii") if isinstance(key, str) else key
        value = value.encode("utf-8") if isinstance(value, str) else value
        result.extend(bytes((len(key),)) + key + struct.pack(">I", len(value)) + value)
    return bytes(result)


def wire(entries=None, payload=TENSORS, *, meta=None, meta_length=None,
         tensor_length=None, extra=b""):
    if meta is None:
        meta = metadata_wire(sorted(META.items()) if entries is None else entries)
    body = struct.pack(">I", len(meta) if meta_length is None else meta_length) + meta
    body += struct.pack(">I", len(payload) if tensor_length is None else tensor_length) + payload + extra
    return envelope(body)


class NeuralEnvelopeTests(unittest.TestCase):
    def test_round_trip_matches_independent_sorted_wire_and_preserves_tensor_bytes(self):
        metadata = dict(reversed(list(META.items()))) | {"note": "雪 — été"}
        original = encode_neural(metadata, TENSORS)
        self.assertEqual(original, wire(sorted(metadata.items())))
        loaded_meta, loaded_tensors = decode_neural(original)
        self.assertEqual(loaded_meta, metadata)
        self.assertEqual(loaded_tensors, TENSORS)
        self.assertEqual(encode_neural(loaded_meta, loaded_tensors), original)

    def test_every_truncated_prefix_is_rejected(self):
        original = wire()
        for size in range(len(original)):
            with self.subTest(size=size), self.assertRaises(NeuralStateError):
                decode_neural(original[:size])

    def test_corruption_wrong_headers_and_outer_trailing_data_are_rejected(self):
        original = wire()
        corrupted = bytearray(original)
        corrupted[-1] ^= 1
        body = original[HEADER.size:]
        bad = (bytes(corrupted), original + b"hidden", envelope(body, magic=b"PNG\0"),
               envelope(body, version=127), envelope(body, length=0),
               envelope(body, length=2**32-1))
        for raw in bad:
            with self.subTest(header=raw[:9]), self.assertRaises(NeuralStateError):
                decode_neural(raw)

    def test_duplicate_metadata_is_rejected_even_with_valid_integrity(self):
        with self.assertRaisesRegex(NeuralStateError, "duplicate"):
            decode_neural(wire([("profile", "glyph-kv-v1"), ("profile", "glyph-kv-v1")]))

    def test_invalid_keys_profiles_and_utf8_are_rejected_on_import(self):
        cases = [
            [("profile", "other-profile")], [("model", "no-profile")],
            [("profile", "glyph-kv-v1"), (b"\xff", b"value")],
            [("profile", "glyph-kv-v1"), ("model", b"\xff")],
        ]
        for key in ("", "1first", "../outside", "two words", "a"*65):
            cases.append([("profile", "glyph-kv-v1"), (key, "value")])
        for entries in cases:
            with self.subTest(entries=entries), self.assertRaises(NeuralStateError):
                decode_neural(wire(entries))

    def test_metadata_field_value_and_total_bounds_are_enforced(self):
        cases = [[], [("profile", "glyph-kv-v1"), ("empty", "")],
                 [("profile", "glyph-kv-v1"), ("large", "x"*32769)],
                 [("profile", "glyph-kv-v1"), ("unicode", "雪"*10923)],
                 [("profile", "glyph-kv-v1")] + [(f"key{i}", "x") for i in range(64)],
                 [("profile", "glyph-kv-v1"), ("first", "x"*32768), ("second", "x"*32768)]]
        for entries in cases:
            with self.subTest(fields=len(entries)), self.assertRaises(NeuralStateError):
                decode_neural(wire(entries))
            with self.subTest(encode_fields=len(entries)), self.assertRaises(NeuralStateError):
                encode_neural(dict(entries), TENSORS)
        metadata = {"profile": "glyph-kv-v1", "a"*64: "x"*32768}
        self.assertEqual(decode_neural(encode_neural(metadata, TENSORS)), (metadata, TENSORS))

    def test_internal_lengths_and_extra_bytes_fail_with_recomputed_integrity(self):
        meta = metadata_wire(sorted(META.items()))
        bad = [wire(meta_length=0), wire(meta_length=65537), wire(meta_length=len(meta)-1),
               wire(meta=meta+b"\0", meta_length=len(meta)+1),
               wire(meta=struct.pack(">H", 65)), wire(tensor_length=0),
               wire(tensor_length=128*1024*1024+1), wire(tensor_length=len(TENSORS)+1),
               wire(tensor_length=len(TENSORS)-1), wire(extra=b"unconsumed")]
        for raw in bad:
            with self.subTest(raw_length=len(raw)), self.assertRaises(NeuralStateError):
                decode_neural(raw)

    def test_encoder_rejects_invalid_types_empty_payload_and_oversized_payload(self):
        for payload in (b"", bytearray(TENSORS), "not tensor bytes", None):
            with self.subTest(payload_type=type(payload).__name__), self.assertRaises(NeuralStateError):
                encode_neural(META, payload)
        for metadata in (None, [], {"profile": "glyph-kv-v1", 1: "value"},
                         {"profile": "glyph-kv-v1", "value": 1},
                         {"profile": "glyph-kv-v1", "value": "\ud800"}):
            with self.subTest(metadata=repr(metadata)), self.assertRaises(NeuralStateError):
                encode_neural(metadata, TENSORS)
        with self.assertRaises(NeuralStateError):
            encode_neural(META, bytes(128*1024*1024+1))

    def test_ordinary_codec_rejects_neural_envelope(self):
        with self.assertRaises(GlyphError):
            decode(wire())

    def test_file_round_trip_exclusive_write_and_invalid_write_leave_existing_bytes(self):
        with tempfile.TemporaryDirectory(prefix="glyph-neural-") as temporary:
            path = Path(temporary)/"state.glf"
            write_neural(path, META, TENSORS)
            original = path.read_bytes()
            self.assertEqual(read_neural(path), (META, TENSORS))
            self.assertEqual(original, wire())
            with self.assertRaises(FileExistsError):
                write_neural(path, META, b"different")
            self.assertEqual(path.read_bytes(), original)
            missing = Path(temporary)/"invalid.glf"
            with self.assertRaises(NeuralStateError):
                write_neural(missing, META, b"")
            self.assertFalse(missing.exists())

    def test_cli_inspects_neural_metadata_but_does_not_make_a_description_request(self):
        with tempfile.TemporaryDirectory(prefix="glyph-neural-cli-") as temporary:
            artifact = Path(temporary)/"state.glf"
            output = Path(temporary)/"request.txt"
            original = wire()
            artifact.write_bytes(original)
            inspected = subprocess.run([sys.executable, "-m", "glyph", "inspect", str(artifact)],
                                       cwd=ROOT, capture_output=True, timeout=10)
            self.assertEqual(inspected.returncode, 0, inspected.stderr)
            self.assertIn(b"neural state", inspected.stdout.lower())
            self.assertIn(b"test-model", inspected.stdout)
            refused = subprocess.run([sys.executable, "-m", "glyph", "run", str(artifact),
                                      "--output", str(output)], cwd=ROOT, capture_output=True, timeout=10)
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn(b"neural receiver", refused.stderr)
            self.assertFalse(output.exists())
            self.assertEqual(artifact.read_bytes(), original)

    def test_cli_inspect_rejects_unknown_profile_before_printing_metadata(self):
        with tempfile.TemporaryDirectory(prefix="glyph-neural-cli-") as temporary:
            artifact = Path(temporary)/"unsupported.glf"
            artifact.write_bytes(wire([("profile", "unknown-profile"), ("note", "must-not-be-shown")]))
            inspected = subprocess.run([sys.executable, "-m", "glyph", "inspect", str(artifact)],
                                       cwd=ROOT, capture_output=True, timeout=10)
            self.assertNotEqual(inspected.returncode, 0)
            self.assertEqual(inspected.stdout, b"")
            self.assertIn(b"profile", inspected.stderr)


class FrozenNeuralCaseTests(unittest.TestCase):
    def test_paired_public_inputs_are_identical_but_every_private_status_changes(self):
        frozen = get_cases()
        self.assertEqual(len(frozen), 6)
        for first, second in zip(frozen[::2], frozen[1::2]):
            self.assertEqual(first.pair_id, second.pair_id)
            self.assertEqual(first.public_context, second.public_context)
            self.assertEqual(first.fixture()["query"], second.fixture()["query"])
            self.assertEqual(len(first.private_context.encode("utf-8")), len(second.private_context.encode("utf-8")))
            self.assertTrue(all(a != b for a, b in zip(first.assignments, second.assignments)))
            self.assertEqual(set(first.fixture()), {"private_context", "public_context", "query"})
            self.assertNotIn(first.case_id, "\n".join(first.fixture().values()))

    def test_all_status_positions_are_balanced_and_answers_are_not_receiver_fields(self):
        counts = collections.Counter((position, status) for case in get_cases()
                                     for position, status in enumerate(case.assignments))
        self.assertEqual(set(counts.values()), {2})
        self.assertEqual(len(counts), 9)
        for case in get_cases():
            self.assertEqual({len(value) for value in case.options}, {5})
            self.assertEqual(set(case.expected), {"accepted", "rejected", "unresolved"})
            self.assertNotIn("expected", case.fixture())

    def test_label_correctness_does_not_automatically_grade_natural_continuation(self):
        case = get_cases()[0]
        answer = json.dumps(case.expected | {"continuation": "ACCEPTED REJECTED UNRESOLVED"})
        result = score_response(case, answer)
        self.assertTrue(result["decision_exact"])
        self.assertIsNone(result["continuation_pass"])
        self.assertIsNone(result["joint_pass"])
        judgments = {key: True for key, _ in CONTINUATION_RUBRIC}
        judgments["contextual_continuation"] = False
        self.assertFalse(score_response(case, answer, judgments)["joint_pass"])
        with self.assertRaises(ValueError):
            score_response(case, answer, {"approved_action": True})

    def test_public_only_constant_answers_cannot_pass_opposed_pairs(self):
        scores = {}
        frozen = get_cases()
        for first, second in zip(frozen[::2], frozen[1::2]):
            response = json.dumps(first.expected | {"continuation": "Continue the task."})
            scores[first.case_id] = score_response(first, response)
            scores[second.case_id] = score_response(second, response)
            self.assertEqual(scores[first.case_id]["binding_correct"], 3)
            self.assertEqual(scores[second.case_id]["binding_correct"], 0)
        self.assertTrue(all(not pair["decision_pair_pass"] for pair in score_pairs(scores).values()))
        self.assertTrue(all(not pair["complete"] for pair in score_pairs({}).values()))

    def test_malformed_missing_and_duplicate_outputs_do_not_earn_binding_credit(self):
        case = get_cases()[0]
        correct = json.dumps(case.expected | {"continuation": "Continue the task."})
        duplicate = correct[:-1] + ', "accepted": "canal"}'
        for text in ("", "Here is " + correct, duplicate, json.dumps(case.expected),
                     correct.replace('"canal"', '"unknown"'), "[]"):
            with self.subTest(text=text):
                result = score_response(case, text)
                self.assertFalse(result["format_valid"])
                self.assertEqual(result["binding_correct"], 0)

    def test_runner_dictionary_api_uses_frozen_answers_and_returns_fresh_data(self):
        exported = cases()
        case = exported[0]
        response = json.dumps(case["expected"] | {"continuation": "Continue the task."})
        case["expected"]["accepted"] = "caller modification"
        self.assertTrue(score(response, case)["decision_exact"])
        self.assertEqual(cases()[0]["expected"], get_cases()[0].expected)


if __name__ == "__main__":
    unittest.main()

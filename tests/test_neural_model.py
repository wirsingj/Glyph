"""Model identity boundaries using tiny trusted fixtures, without model execution.

The production registry is replaced only inside each test. The fixtures exercise
manifest/hash/index validation; their shard bytes are not usable model weights.
"""

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from scripts import neural_probe, prepare_neural_model


SHARDS = ("model-00001-of-00002.safetensors", "model-00002-of-00002.safetensors")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    return json.dumps(value, sort_keys=True).encode("utf-8")


class NeuralModelTests(unittest.TestCase):
    @contextmanager
    def fixture(self, sharded=True):
        with tempfile.TemporaryDirectory(prefix="glyph-model-identity-") as temporary:
            root = Path(temporary)
            files = {"config.json": b'{"model_type":"qwen3"}',
                     "generation_config.json": b'{"eos_token_id":2}',
                     "tokenizer.json": b'{"version":"1.0"}',
                     "tokenizer_config.json": b'{"tokenizer_class":"PreTrainedTokenizerFast"}',
                     "vocab.json": b'{"token":1}', "merges.txt": b"#version: 0.2\n"}
            if sharded:
                files.update({SHARDS[0]: b"synthetic first shard", SHARDS[1]: b"synthetic second shard"})
                files["model.safetensors.index.json"] = json_bytes({
                    "metadata": {"total_size": 8},
                    "weight_map": {"first.weight": SHARDS[0], "second.weight": SHARDS[1]}})
            else:
                files["model.safetensors"] = b"synthetic monolithic weights"
            model = "qwen3-8b" if sharded else "qwen3-0.6b"
            specification = {"model_id": "Qwen/Qwen3-8B" if sharded else "Qwen/Qwen3-0.6B",
                             "revision": "a"*40,
                             "files": {name:digest(data) for name,data in files.items()}}
            for name,data in files.items():
                (root/name).write_bytes(data)
            (root/"probe-model-manifest.json").write_bytes(json_bytes(specification))
            with patch.dict(prepare_neural_model.MODELS, {model:specification}, clear=True):
                yield root, model, specification

    @staticmethod
    def trusted_index(root, specification, value):
        """Reach structural validation with a digest-valid malformed index."""
        data = value if isinstance(value, bytes) else json_bytes(value)
        (root/"model.safetensors.index.json").write_bytes(data)
        specification["files"]["model.safetensors.index.json"] = digest(data)
        (root/"probe-model-manifest.json").write_bytes(json_bytes(specification))

    def test_valid_monolithic_and_sharded_models_keep_identity_hash_contract(self):
        for sharded in (False, True):
            with self.subTest(sharded=sharded), self.fixture(sharded) as (root, _, specification):
                identity = neural_probe.model_identity(root)
                self.assertEqual(identity["model_id"], specification["model_id"])
                self.assertEqual(identity["model_revision"], specification["revision"])
                canonical = json.dumps(specification["files"], sort_keys=True, separators=(",", ":")).encode()
                self.assertEqual(identity["model_files_sha256"], digest(canonical))
                token_files = {key:value for key,value in specification["files"].items()
                               if "token" in key or key in {"vocab.json", "merges.txt"}}
                self.assertEqual(identity["tokenizer_sha256"], digest(json.dumps(token_files, sort_keys=True).encode()))

    def test_unrecognized_model_revision_or_file_map_is_not_self_authorizing(self):
        for field, replacement in (("model_id", "Other/Unapproved"), ("revision", "b"*40), ("files", {})):
            with self.subTest(field=field), self.fixture() as (root, _, specification):
                manifest = dict(specification)
                manifest[field] = replacement
                (root/"probe-model-manifest.json").write_bytes(json_bytes(manifest))
                with self.assertRaises(ValueError):
                    neural_probe.model_identity(root)

    def test_missing_or_changed_shards_fail_before_model_loading(self):
        for mode in ("missing", "changed"):
            with self.subTest(mode=mode), self.fixture() as (root, _, _):
                if mode == "missing":
                    (root/SHARDS[1]).unlink()
                else:
                    (root/SHARDS[1]).write_bytes(b"different bytes")
                with self.assertRaises((OSError, ValueError)):
                    neural_probe.model_identity(root)

    def test_generation_and_tokenizer_files_are_part_of_the_pinned_computation(self):
        for name in ("generation_config.json", "tokenizer_config.json", "merges.txt"):
            with self.subTest(name=name), self.fixture() as (root, _, _):
                (root/name).write_bytes(b"changed loader configuration")
                with self.assertRaises(ValueError):
                    neural_probe.model_identity(root)

    def test_unpinned_loader_inputs_are_rejected(self):
        for name in ("special_tokens_map.json", "added_tokens.json", "pytorch_model.bin",
                     "adapter_model.safetensors", "chat_template.jinja"):
            with self.subTest(name=name), self.fixture() as (root, _, _):
                (root/name).write_bytes(b"unrecorded loader input")
                with self.assertRaises(ValueError):
                    neural_probe.model_identity(root)

    def test_harmless_documentation_and_download_cache_do_not_change_identity(self):
        with self.fixture() as (root, _, _):
            original = neural_probe.model_identity(root)
            (root/"README.md").write_text("Fixture documentation", encoding="utf-8")
            (root/"LICENSE").write_text("Fixture license", encoding="utf-8")
            (root/".cache").mkdir()
            (root/".cache"/"download.json").write_bytes(b"{}")
            self.assertEqual(neural_probe.model_identity(root), original)

    def test_shard_index_cannot_reference_paths_or_unhashed_files(self):
        for name in ("../outside.safetensors", "nested/model.safetensors",
                     "C:\\outside.safetensors", "unlisted.safetensors", "pytorch_model.bin"):
            with self.subTest(name=name), self.fixture() as (root, _, specification):
                self.trusted_index(root, specification, {
                    "metadata": {"total_size": 8},
                    "weight_map": {"first.weight": SHARDS[0], "second.weight": name}})
                with self.assertRaises(ValueError):
                    neural_probe.model_identity(root)

    def test_index_requires_every_pinned_shard_and_a_nonempty_weight_map(self):
        for mapping in ({}, {"first.weight": SHARDS[0]}):
            with self.subTest(mapping=mapping), self.fixture() as (root, _, specification):
                self.trusted_index(root, specification, {"metadata": {"total_size": 8}, "weight_map": mapping})
                with self.assertRaises(ValueError):
                    neural_probe.model_identity(root)

    def test_duplicate_index_keys_and_nonstring_mappings_are_rejected(self):
        duplicate = ('{"metadata":{"total_size":8},"weight_map":'
                     '{"first.weight":"' + SHARDS[0] + '","second.weight":"' + SHARDS[1] + '",'
                     '"same.weight":"' + SHARDS[0] + '","same.weight":"' + SHARDS[1] + '"}}').encode()
        invalid = (duplicate,
                   {"metadata": {"total_size": 8}, "weight_map": {"first.weight": SHARDS[0], "second.weight": []}},
                   {"metadata": {"total_size": 8}, "weight_map": []})
        for index in invalid:
            with self.subTest(index=index), self.fixture() as (root, _, specification):
                self.trusted_index(root, specification, index)
                with self.assertRaises(ValueError):
                    neural_probe.model_identity(root)

    def test_verify_only_does_not_download_or_modify_files(self):
        with self.fixture() as (root, model, _):
            before = {path.name:path.read_bytes() for path in root.iterdir() if path.is_file()}
            with patch.object(prepare_neural_model.subprocess, "run", side_effect=AssertionError("unexpected download")):
                result = prepare_neural_model.prepare(root, verify_only=True, model=model)
            self.assertEqual(result["status"], "verified")
            self.assertEqual({path.name:path.read_bytes() for path in root.iterdir() if path.is_file()}, before)

    def test_verify_failure_preserves_existing_bytes_and_does_not_fetch(self):
        with self.fixture() as (root, model, _):
            changed = root/SHARDS[0]
            changed.write_bytes(b"keep these existing bytes")
            with patch.object(prepare_neural_model.subprocess, "run", side_effect=AssertionError("unexpected download")):
                with self.assertRaises(ValueError):
                    prepare_neural_model.prepare(root, verify_only=True, model=model)
            self.assertEqual(changed.read_bytes(), b"keep these existing bytes")

    def test_source_generation_keeps_private_prompt_template_and_token_inputs(self):
        runtime = Mock()
        runtime.tokenizer.apply_chat_template.return_value = "rendered private source prompt"
        runtime.ids.return_value = [10, 20, 30]
        cache = Mock()
        cache.get_seq_length.return_value = 12
        response = {"text": "actual acknowledgment", "stopped_on_eos": True}
        runtime.generate.return_value = (response, cache)
        fixture = {"private_context": "retained decisions", "public_context": "later public brief",
                   "query": "later continuation query"}
        returned, evidence = neural_probe.source_state(runtime, fixture, True, 192)
        runtime.tokenizer.apply_chat_template.assert_called_once_with([
            {"role": "system", "content": neural_probe.SYSTEM},
            {"role": "user", "content": fixture["private_context"]}],
            tokenize=False, add_generation_prompt=True, enable_thinking=False)
        runtime.ids.assert_called_once_with("rendered private source prompt")
        runtime.generate.assert_called_once_with([10, 20, 30], None, 0, 192)
        runtime.forward.assert_not_called()
        self.assertIs(returned, cache)
        self.assertIs(evidence["source_response"], response)

    def test_qualification_and_capture_enter_the_same_source_generator(self):
        class ReachedSharedSource(Exception):
            pass
        with tempfile.TemporaryDirectory(prefix="glyph-source-path-") as temporary:
            root = Path(temporary)
            fixture = {"private_context": "retained decisions", "public_context": "public brief", "query": "query"}
            fixture_path = root / "fixture.json"
            fixture_path.write_text(json.dumps(fixture), encoding="utf-8")
            arguments = SimpleNamespace(fixture=fixture_path, model_dir=root / "model",
                output=root / "source.json", output_dir=root / "capture", source_response=True,
                max_new_tokens=192, anchor_position=512)
            runtime = object()
            fake_package = ModuleType("safetensors")
            fake_torch = ModuleType("safetensors.torch")
            fake_torch.save = Mock(side_effect=AssertionError("tensor serialization reached"))
            with patch.dict("sys.modules", {"safetensors": fake_package, "safetensors.torch": fake_torch}), \
                    patch.object(neural_probe, "Runtime", return_value=runtime), \
                    patch.object(neural_probe, "source_state", side_effect=ReachedSharedSource) as shared:
                for entry in (neural_probe.source_text, neural_probe.capture):
                    with self.assertRaises(ReachedSharedSource):
                        entry(arguments)
                self.assertEqual(shared.call_count, 2)
                for call in shared.call_args_list:
                    self.assertEqual(call.args, (runtime, fixture, True, 192))
            self.assertFalse(list(root.rglob("*.glf")))


if __name__ == "__main__":
    unittest.main()

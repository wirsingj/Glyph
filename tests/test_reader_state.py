"""Persisted metadata validation and recovery without running a service/model."""

import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

from reader.server import ReaderApp, create_server, main
from reader.state import MAX_STATE_BYTES, StateValidationError, load_state, validate_state


CREATION, JOB = "a" * 64, "b" * 32


def saved_state():
    return {"version": 1, "current": CREATION, "preferred_agent": "writer",
        "creations": {CREATION: {"id": CREATION, "title": "A saved creation", "kind": "image",
                                  "forms": ["image", "text"], "filename": "creation.glf"}},
        "agents": {"writer": {"id": "writer", "name": "Writer", "capabilities": ["image", "text"], "last_seen": 100}},
        "jobs": {JOB: {"id": JOB, "creation_id": CREATION, "agent_id": "writer", "kind": "image",
                       "status": "completed", "error": None, "created_at": 100, "updated_at": 120,
                       "session": "c" * 32, "view": "d" * 32, "lease_token": "e" * 48,
                       "claimed_at": 110, "lease_until": 410, "hard_deadline": 410,
                       "result_suffix": ".png", "result_mime": "image/png", "receipt_sha256": "f" * 64}},
        "previews": {CREATION: {"id": "preview-" + CREATION, "kind": "image", "created_at": 90}}}


def legacy_state():
    value = saved_state()
    del value["creations"][CREATION]["forms"]
    for key in ("view", "claimed_at", "hard_deadline", "receipt_sha256"):
        del value["jobs"][JOB][key]
    value["jobs"][JOB]["lease_token"] = "Q" * 30 + "_-"
    return value


class PersistedStateTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-state-test-")
        self.root = Path(self.temporary.name).resolve()

    def tearDown(self):
        self.temporary.cleanup()

    def test_current_and_original_version_one_records_validate_without_normalization(self):
        for value in (saved_state(), legacy_state()):
            original = copy.deepcopy(value)
            self.assertIs(validate_state(value), value)
            self.assertEqual(value, original)
        for status in ("queued", "claimed", "failed"):
            value = saved_state()
            job = value["jobs"][JOB]
            job["status"] = status
            for key in ("result_suffix", "result_mime", "receipt_sha256"):
                del job[key]
            if status in ("queued", "failed"):
                for key in ("claimed_at", "lease_until", "hard_deadline", "lease_token"):
                    del job[key]
            if status == "failed":
                job["error"] = "Reader stopped before this claim began."
            validate_state(value)

    def test_nested_schema_rejects_invalid_types_references_statuses_and_paths(self):
        changes = [
            (("version",), True), (("version",), 2), (("current",), []), (("current",), "0" * 64),
            (("preferred_agent",), "unknown"), (("creations", CREATION), []),
            (("creations", CREATION, "id"), "../../outside"),
            (("creations", CREATION, "title"), 12), (("creations", CREATION, "title"), "\ud800"),
            (("creations", CREATION, "kind"), []), (("creations", CREATION, "filename"), "../outside.glf"),
            (("creations", CREATION, "forms"), []), (("creations", CREATION, "forms"), ["text", "image"]),
            (("creations", CREATION, "forms"), ["image", "image"]),
            (("agents", "writer"), []), (("agents", "writer", "id"), "other"),
            (("agents", "writer", "name"), " "), (("agents", "writer", "capabilities"), [None]),
            (("agents", "writer", "last_seen"), True), (("agents", "writer", "last_seen"), -1),
            (("agents", "writer", "last_seen"), float("nan")),
            (("agents", "writer", "last_seen"), 10 ** 400),
            (("jobs", JOB), []), (("jobs", JOB, "id"), "../outside"),
            (("jobs", JOB, "creation_id"), "0" * 64), (("jobs", JOB, "agent_id"), "unknown"),
            (("jobs", JOB, "kind"), "video"), (("jobs", JOB, "status"), "running"),
            (("jobs", JOB, "error"), "failed despite completed status"),
            (("jobs", JOB, "created_at"), "yesterday"), (("jobs", JOB, "updated_at"), float("inf")),
            (("jobs", JOB, "view"), "../view"), (("jobs", JOB, "session"), None),
            (("jobs", JOB, "lease_token"), None), (("jobs", JOB, "lease_until"), -1),
            (("jobs", JOB, "claimed_at"), 1000), (("jobs", JOB, "hard_deadline"), 200),
            (("jobs", JOB, "result_suffix"), "/../../private"),
            (("jobs", JOB, "result_mime"), "text/html"), (("jobs", JOB, "receipt_sha256"), "invalid"),
            (("previews", CREATION), []), (("previews", CREATION, "id"), "../../private"),
            (("previews", CREATION, "kind"), "text"), (("previews", CREATION, "created_at"), None),
        ]
        for path, invalid in changes:
            with self.subTest(path=path, value=repr(invalid)[:60]):
                value = saved_state()
                cursor = value
                for key in path[:-1]:
                    cursor = cursor[key]
                cursor[path[-1]] = invalid
                with self.assertRaises(StateValidationError):
                    validate_state(value)

    def test_missing_unknown_fields_and_unsafe_collection_keys_are_rejected(self):
        for path in (("current",), ("preferred_agent",), ("jobs", JOB, "lease_token"),
                     ("jobs", JOB, "result_suffix"), ("agents", "writer", "last_seen")):
            value = saved_state()
            cursor = value
            for key in path[:-1]:
                cursor = cursor[key]
            del cursor[path[-1]]
            with self.assertRaises(StateValidationError):
                validate_state(value)
        for field, key in (("creations", CREATION), ("jobs", JOB), ("agents", "writer"), ("previews", CREATION)):
            value = saved_state()
            value[field]["../../outside"] = value[field].pop(key)
            with self.assertRaises(StateValidationError):
                validate_state(value)
        value = saved_state()
        value["unexpected"] = "unknown version field"
        with self.assertRaises(StateValidationError):
            validate_state(value)
        with self.assertRaises(StateValidationError):
            validate_state(saved_state(), max_jobs=0)

    def test_malformed_json_and_schema_preserve_original_store_and_connection(self):
        malformed = (b"{", b"[]", b"{}", b'{"version": 1, "version": 1}',
                     b'{"version": NaN}', b'{"version": 2}', b"\xff", b"[" * 2000)
        for index, raw in enumerate(malformed):
            with self.subTest(raw=raw[:60]):
                root = self.root / str(index)
                root.mkdir()
                (root / "state.json").write_bytes(raw)
                (root / "connection.json").write_bytes(b"prior connection evidence")
                with patch("reader.server.atomic_write") as write, patch.object(ReaderApp, "realize") as dispatch:
                    with self.assertRaises(StateValidationError) as caught:
                        create_server(None, root, port=0)
                    write.assert_not_called()
                    dispatch.assert_not_called()
                self.assertTrue(caught.exception.diagnostic()["state_preserved"])
                self.assertEqual((root / "state.json").read_bytes(), raw)
                self.assertEqual((root / "connection.json").read_bytes(), b"prior connection evidence")
                self.assertFalse((root / "jobs").exists())
                # An explicit restoration can reopen: the failed startup released
                # its store lock, and historical completion is never redispatched.
                (root / "state.json").write_text(json.dumps(legacy_state()), encoding="utf-8")
                with patch.object(ReaderApp, "realize") as dispatch:
                    app = ReaderApp(root)
                    try:
                        self.assertEqual(app.data["jobs"][JOB]["status"], "completed")
                        self.assertNotIn("view", app.data["jobs"][JOB])
                        self.assertTrue(app.state()["result"]["cached"])
                        self.assertEqual(app.data["agents"]["writer"]["last_seen"], 0)
                        self.assertIsNone(app.open_outcome)
                    finally:
                        app.close()
                    dispatch.assert_not_called()

    def test_failed_nested_schema_start_does_not_rewrite_valid_records(self):
        value = saved_state()
        value["agents"]["writer"] = []
        raw = json.dumps(value).encode()
        path = self.root / "state.json"
        path.write_bytes(raw)
        with patch("reader.server.atomic_write") as write:
            with self.assertRaises(StateValidationError):
                ReaderApp(self.root)
            write.assert_not_called()
        self.assertEqual(path.read_bytes(), raw)

    def test_size_limit_is_bounded_and_original_bytes_remain(self):
        path = self.root / "state.json"
        raw = b" " * (MAX_STATE_BYTES + 1)
        path.write_bytes(raw)
        with self.assertRaises(StateValidationError):
            load_state(path)
        self.assertEqual(path.stat().st_size, len(raw))

    def test_wrong_managed_path_type_is_rejected_before_writing(self):
        raw = json.dumps(saved_state()).encode()
        (self.root / "state.json").write_bytes(raw)
        (self.root / "artifacts").write_text("keep this unexpected file", encoding="utf-8")
        with self.assertRaises(StateValidationError) as caught:
            ReaderApp(self.root)
        self.assertEqual(caught.exception.code, "unsafe_state_path")
        self.assertEqual((self.root / "state.json").read_bytes(), raw)
        self.assertEqual((self.root / "artifacts").read_text(), "keep this unexpected file")

    def test_redirected_store_directory_does_not_write_outside_store(self):
        outside = self.root / "outside"
        outside.mkdir()
        store = self.root / "store"
        store.mkdir()
        try:
            (store / "artifacts").symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"Creating a directory symlink is unavailable: {exc}")
        try:
            with self.assertRaises(StateValidationError) as caught:
                ReaderApp(store)
            self.assertEqual(caught.exception.code, "unsafe_state_path")
            self.assertEqual(list(outside.iterdir()), [])
        finally:
            (store / "artifacts").unlink()

    def test_resolved_job_path_escape_is_rejected_before_mutation(self):
        path = self.root / "state.json"
        original = json.dumps(saved_state()).encode()
        path.write_bytes(original)
        original_resolve = Path.resolve
        redirected = self.root / "jobs" / JOB

        def resolve(candidate, *args, **kwargs):
            if candidate == redirected:
                return self.root.parent / "outside-audit-fixture"
            return original_resolve(candidate, *args, **kwargs)

        with patch.object(Path, "resolve", resolve), patch("reader.server.atomic_write") as write:
            with self.assertRaises(StateValidationError) as caught:
                ReaderApp(self.root)
            self.assertEqual(caught.exception.code, "unsafe_state_path")
            write.assert_not_called()
        self.assertEqual(path.read_bytes(), original)

    def test_cli_emits_structured_recovery_diagnostic_without_starting_service(self):
        raw = b'{"version": 99}'
        path = self.root / "state.json"
        path.write_bytes(raw)
        errors = io.StringIO()
        with redirect_stderr(errors):
            result = main([str(self.root / "unused.glf"), "--state-dir", str(self.root), "--port", "0"])
        self.assertEqual(result, 2)
        diagnostic = json.loads(errors.getvalue())["error"]
        self.assertEqual(diagnostic["code"], "unsupported_state_version")
        self.assertFalse(diagnostic["dispatch_started"])
        self.assertTrue(diagnostic["state_preserved"])
        self.assertEqual(path.read_bytes(), raw)


if __name__ == "__main__":
    unittest.main()

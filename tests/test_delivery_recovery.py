"""Fault-tested accepted-result delivery; no generation or external services."""

import base64
from copy import deepcopy
import hashlib
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from glyph import Record, encode
from reader import server as reader
from reader.state import StateValidationError, validate_state


RAW = "The retained ending stays intact. 雪\n".encode("utf-8")


def artifact():
    return encode((Record("TITLE", ("Delivery recovery",)),
                   Record("ENTITY", ("ending", "decision", "Retain the ending.")),
                   Record("REALIZE", ("text", "Continue faithfully."))))


class DeliveryRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-delivery-")
        self.root = Path(self.temporary.name).resolve()
        self.clock = patch("reader.server.time.time", return_value=10000)
        self.now = self.clock.start()
        self.apps = []
        self.app, self.job, self.body = self.new_store("main")

    def tearDown(self):
        for app in self.apps:
            app.close()
        self.clock.stop()
        self.temporary.cleanup()

    def new_store(self, name):
        app = reader.ReaderApp(self.root / name)
        self.apps.append(app)
        app.register({"id": "owner", "name": "Fixture", "capabilities": ["text"]})
        app.open_artifact(artifact(), "work.glf")
        app.realize({**app.view_context(), "agent_id": "owner"})
        job = app.agent_next({"id": "owner"})["job"]
        body = {"id": "owner", "job_id": job["id"], "lease_token": job["lease_token"],
                "result_base64": base64.b64encode(RAW).decode("ascii")}
        return app, job, body

    def directory(self, app=None, job=None):
        return (app or self.app).state_dir / "jobs" / (job or self.job)["id"]

    def disk(self, app=None):
        return json.loads((app or self.app).state_path.read_bytes())

    def evidence(self, directory=None):
        return {path.name: (path.read_bytes(), path.stat().st_mtime_ns)
                for path in (directory or self.directory()).iterdir() if path.is_file()}

    def fail_save(self, stage, *, app=None, body=None, after=False):
        app, body = app or self.app, body or self.body
        original = app.save
        attempts = []

        def save(candidate=None):
            job = (candidate or app.data)["jobs"][body["job_id"]]
            selected = "prepared_delivery" in job and ((job["status"] == "completed") == (stage == "final"))
            if selected and not attempts:
                attempts.append(True)
                if after:
                    original(candidate)
                raise PermissionError("Injected delivery state replacement error")
            return original(candidate)

        with patch.object(app, "save", side_effect=save):
            if after:
                response = app.complete(body)
            else:
                with self.assertRaises(reader.ReaderError) as caught:
                    app.complete(body)
                self.assertEqual(caught.exception.status, 503)
                response = None
        self.assertEqual(attempts, [True])
        self.assertEqual(app.data, self.disk(app))
        return response

    def fail_file(self, name, *, app=None, body=None):
        app, body = app or self.app, body or self.body
        original = reader.atomic_write
        attempts = []

        def write(path, data):
            if path.name == name:
                attempts.append(True)
                raise PermissionError("Injected delivery file replacement error")
            return original(path, data)

        with patch("reader.server.atomic_write", side_effect=write):
            with self.assertRaises(reader.ReaderError) as caught:
                app.complete(body)
        self.assertEqual(caught.exception.status, 503)
        self.assertEqual(attempts, [True])
        self.assertEqual(app.data, self.disk(app))

    def restart(self, app=None):
        app = app or self.app
        app.close()
        restarted = reader.ReaderApp(app.state_dir)
        self.apps.append(restarted)
        return restarted

    def test_preparation_precedes_files_and_completion_publication(self):
        events = []
        original = reader.atomic_write

        def write(path, data):
            if path == self.app.state_path:
                job = json.loads(data)["jobs"][self.job["id"]]
                events.append(("state", job["status"], "prepared_delivery" in job))
            else:
                events.append((path.name, self.app.data["jobs"][self.job["id"]]["status"]))
            return original(path, data)

        with patch("reader.server.atomic_write", side_effect=write):
            response = self.app.complete(self.body)
        self.assertEqual(events, [("state", "claimed", True), ("result.txt", "claimed"),
                                  ("receipt.json", "claimed"), ("state", "completed", True)])
        job = self.app.data["jobs"][self.job["id"]]
        self.assertEqual(response["job"]["status"], "completed")
        self.assertEqual(response["receipt"]["sha256"], hashlib.sha256(RAW).hexdigest())
        self.assertEqual(job["prepared_delivery"]["receipt_sha256"], job["receipt_sha256"])
        self.assertEqual(self.app.media(self.job["id"])[0], RAW)
        self.assertEqual(validate_state(self.disk()), self.app.data)

    def test_exact_completed_replay_is_write_free_even_after_expiry(self):
        first = self.app.complete(self.body)
        before, files = deepcopy(self.app.data), self.evidence()
        self.now.return_value = self.job["hard_deadline"] + 1000
        with patch.object(self.app, "save") as save, patch("reader.server.atomic_write") as write:
            replay = self.app.complete(self.body)
        self.assertEqual(replay, first)
        save.assert_not_called()
        write.assert_not_called()
        self.assertEqual(self.app.data, before)
        self.assertEqual(self.evidence(), files)

    def test_completed_replay_survives_restart_as_cached_same_receipt(self):
        first = self.app.complete(self.body)
        self.now.return_value += 1000
        restarted = self.restart()
        before = deepcopy(restarted.data)
        with patch.object(restarted, "save") as save:
            replay = restarted.complete(self.body)
        self.assertEqual(replay["receipt"], first["receipt"])
        self.assertTrue(replay["job"]["result"]["cached"])
        self.assertEqual(restarted.data, before)
        self.assertEqual(before["agents"]["owner"]["last_seen"], 0)
        save.assert_not_called()

    def test_completed_duplicate_identity_and_bytes_refuse_without_writes(self):
        self.app.complete(self.body)
        before, files = deepcopy(self.app.data), self.evidence()
        for changes in ({"id": "other"}, {"job_id": "0" * 32}, {"lease_token": ""},
                        {"lease_token": None}, {"lease_token": "wrong"}, {"lease_token": "雪"},
                        {"result_base64": base64.b64encode(b"Different result.").decode()}):
            with self.subTest(changes=changes), patch("reader.server.atomic_write") as write:
                with self.assertRaises(reader.ReaderError):
                    self.app.complete({**self.body, **changes})
                write.assert_not_called()
            self.assertEqual(self.app.data, before)
            self.assertEqual(self.evidence(), files)

    def test_failed_preparation_keeps_original_view_and_no_delivery_files(self):
        before, files = deepcopy(self.app.data), self.evidence()
        self.fail_save("prepare")
        self.assertEqual(self.app.data, before)
        self.assertEqual(self.evidence(), files)
        self.assertFalse(self.app._persistence_unavailable)
        self.app.complete(self.body)

    def test_failed_result_write_retains_pin_and_exact_retry_fills_missing_files(self):
        self.fail_file("result.txt")
        prepared = deepcopy(self.app.data["jobs"][self.job["id"]]["prepared_delivery"])
        self.assertFalse((self.directory() / "result.txt").exists())
        self.assertFalse((self.directory() / "receipt.json").exists())
        self.now.return_value += 5
        response = self.app.complete(self.body)
        self.assertEqual(response["receipt"]["completed_at"], prepared["completed_at"])
        self.assertEqual(self.app.data["jobs"][self.job["id"]]["prepared_delivery"], prepared)

    def test_failed_receipt_write_keeps_exact_result_without_rewriting_it(self):
        self.fail_file("receipt.json")
        result = self.directory() / "result.txt"
        before = (result.read_bytes(), result.stat().st_mtime_ns)
        self.now.return_value += 5
        self.app.complete(self.body)
        self.assertEqual((result.read_bytes(), result.stat().st_mtime_ns), before)

    def test_failed_final_save_does_not_publish_completion_and_retry_reuses_files(self):
        self.fail_save("final")
        self.assertEqual(self.app.data["jobs"][self.job["id"]]["status"], "claimed")
        with self.assertRaises(reader.ReaderError) as caught:
            self.app.media(self.job["id"])
        self.assertEqual(caught.exception.status, 404)
        before = self.evidence()
        self.app.complete(self.body)
        self.assertEqual(self.evidence(), before)

    def test_errors_after_prepare_or_final_replacement_reconcile_durable_candidate(self):
        for stage in ("prepare", "final"):
            with self.subTest(stage=stage):
                app, job, body = self.new_store(stage)
                response = self.fail_save(stage, app=app, body=body, after=True)
                self.assertEqual(response["job"]["status"], "completed")
                self.assertFalse(app._persistence_unavailable)
                self.assertEqual(app.media(job["id"])[0], RAW)

    def test_final_after_replace_error_requires_verified_delivery_before_acknowledging(self):
        original = self.app.save

        def save(candidate=None):
            original(candidate)
            if candidate["jobs"][self.job["id"]]["status"] == "completed":
                (self.directory() / "receipt.json").write_bytes(b"corrupted after state replacement")
                raise PermissionError("Lost replacement acknowledgement")

        with patch.object(self.app, "save", side_effect=save):
            with self.assertRaises(reader.ReaderError) as caught:
                self.app.complete(self.body)
        self.assertEqual(caught.exception.status, 409)
        self.assertTrue(self.app._persistence_unavailable)
        self.assertEqual(self.disk()["jobs"][self.job["id"]]["status"], "completed")

    def quarantine(self, unexpected):
        before = deepcopy(self.app.data)

        def save(candidate=None):
            self.app.state_path.write_bytes(unexpected)
            raise PermissionError("Unknown replacement outcome")

        with patch.object(self.app, "save", side_effect=save):
            with self.assertRaises(reader.ReaderError) as caught:
                self.app.complete(self.body)
        self.assertEqual(caught.exception.status, 503)
        self.assertTrue(self.app._persistence_unavailable)
        self.assertEqual(self.app.data, before)
        operations = [
            lambda: self.app.register({"id": "new", "name": "New", "capabilities": ["text"]}),
            lambda: self.app.offline({"id": "owner"}),
            lambda: self.app.preference({"agent_id": "owner"}),
            lambda: self.app.expire(999999), lambda: self.app.state(),
            lambda: self.app.agent_next({"id": "owner"}),
            lambda: self.app.realize({**self.app.view_context(), "agent_id": "owner"}),
            lambda: self.app.open_artifact(artifact(), "another.glf"),
            lambda: self.app.open_and_realize(artifact(), "another.glf"),
            lambda: self.app.select_form({**self.app.view_context(), "kind": "text"}),
            lambda: self.app.set_preview(self.root / "absent.png"),
            lambda: self.app.renew({key: self.body[key] for key in ("id", "job_id", "lease_token")}),
            lambda: self.app.fail({**{key: self.body[key] for key in ("id", "job_id", "lease_token")}, "error": "Do not fail"}),
            lambda: self.app.complete(self.body), lambda: self.app.save(),
        ]
        files = self.evidence()
        for operation in operations:
            with self.assertRaises(reader.ReaderError) as refused:
                operation()
            self.assertEqual(refused.exception.status, 503)
            self.assertEqual(self.app.data, before)
            self.assertEqual(self.app.state_path.read_bytes(), unexpected)
            self.assertEqual(self.evidence(), files)

    def test_unreadable_save_readback_quarantines_all_direct_mutations_and_state(self):
        self.quarantine(b"{ unreadable state")

    def test_unexpected_valid_save_readback_quarantines_all_direct_mutations_and_state(self):
        unexpected = deepcopy(self.app.data)
        unexpected["preferred_agent"] = "owner"
        self.quarantine(json.dumps(unexpected).encode())

    def test_valid_pinned_pair_finalizes_at_restart_without_redispatch(self):
        self.fail_save("final")
        prepared = deepcopy(self.app.data["jobs"][self.job["id"]]["prepared_delivery"])
        before = self.evidence()
        self.now.return_value += 1000
        with patch.object(reader.ReaderApp, "realize") as realize, patch.object(reader.ReaderApp, "agent_next") as claim:
            restarted = self.restart()
        realize.assert_not_called()
        claim.assert_not_called()
        job = restarted.data["jobs"][self.job["id"]]
        self.assertEqual(job["status"], "completed")
        self.assertEqual(job["updated_at"], prepared["completed_at"])
        self.assertTrue(restarted.state()["result"]["cached"])
        self.assertEqual(self.evidence(), before)
        self.assertIsNone(restarted.open_outcome)

    def test_incomplete_prepared_restart_fails_normally_then_exact_redelivery_can_finish(self):
        for missing in ("result.txt", "receipt.json"):
            with self.subTest(missing=missing):
                app, job, body = self.new_store("incomplete-" + missing)
                self.fail_file(missing, app=app, body=body)
                before = self.evidence(self.directory(app, job))
                restarted = self.restart(app)
                self.assertEqual(restarted.data["jobs"][job["id"]]["status"], "failed")
                self.assertEqual(self.evidence(self.directory(app, job)), before)
                response = restarted.complete(body)
                self.assertEqual(response["job"]["status"], "completed")
                self.assertTrue(response["job"]["result"]["cached"])
                self.assertEqual(restarted.data["agents"]["owner"]["last_seen"], 0)

    def test_prepared_delivery_survives_expiry_but_cannot_be_renewed_or_failed(self):
        self.fail_file("result.txt")
        identity = {key: self.body[key] for key in ("id", "job_id", "lease_token")}
        before = deepcopy(self.app.data)
        for action, request in ((self.app.renew, identity), (self.app.fail, {**identity, "error": "Transport uncertainty"})):
            with self.assertRaises(reader.ReaderError) as caught:
                action(request)
            self.assertEqual(caught.exception.status, 409)
            self.assertEqual(self.app.data, before)
        self.now.return_value = self.job["hard_deadline"] + 1
        self.app.expire()
        self.assertEqual(self.app.data["jobs"][self.job["id"]]["status"], "failed")
        self.assertEqual(self.app.complete(self.body)["job"]["status"], "completed")

    def test_divergent_prepared_bytes_or_existing_files_are_never_overwritten(self):
        for damaged in ("result.txt", "receipt.json"):
            with self.subTest(damaged=damaged):
                app, job, body = self.new_store("damaged-" + damaged)
                self.fail_save("final", app=app, body=body)
                directory = self.directory(app, job)
                before = self.evidence(directory)
                with self.assertRaises(reader.ReaderError):
                    app.complete({**body, "result_base64": base64.b64encode(b"Different").decode()})
                self.assertEqual(self.evidence(directory), before)
                (directory / damaged).write_bytes(b"")
                before = self.evidence(directory)
                with self.assertRaises(reader.ReaderError) as caught:
                    app.complete(body)
                self.assertEqual(caught.exception.status, 409)
                self.assertEqual(self.evidence(directory), before)
                restarted = self.restart(app)
                self.assertEqual(restarted.data["jobs"][job["id"]]["status"], "failed")
                self.assertEqual(self.evidence(directory), before)

    def test_preflight_does_not_fill_missing_sibling_when_other_file_is_divergent(self):
        self.fail_file("result.txt")
        (self.directory() / "receipt.json").write_bytes(b"Divergent receipt")
        before = self.evidence()
        with self.assertRaises(reader.ReaderError):
            self.app.complete(self.body)
        self.assertEqual(self.evidence(), before)
        self.assertFalse((self.directory() / "result.txt").exists())

    def test_unpinned_orphan_files_are_not_adopted_on_delivery_or_restart(self):
        (self.directory() / "result.txt").write_bytes(RAW)
        (self.directory() / "receipt.json").write_bytes(b"uncommitted receipt evidence")
        before = self.evidence()
        with self.assertRaises(reader.ReaderError):
            self.app.complete(self.body)
        self.assertNotIn("prepared_delivery", self.app.data["jobs"][self.job["id"]])
        restarted = self.restart()
        self.assertEqual(restarted.data["jobs"][self.job["id"]]["status"], "failed")
        self.assertEqual(self.evidence(), before)

    def test_restart_save_failure_preserves_connection_and_releases_store_lock(self):
        self.fail_save("final")
        connection = self.app.state_dir / "connection.json"
        connection.write_bytes(b"Previous connection evidence")
        before = self.app.state_path.read_bytes()
        self.app.close()
        with patch.object(reader.ReaderApp, "save", side_effect=PermissionError("Restart write failed")):
            with self.assertRaises(PermissionError):
                reader.create_server(None, self.app.state_dir, port=0)
        self.assertEqual(connection.read_bytes(), b"Previous connection evidence")
        self.assertEqual(self.app.state_path.read_bytes(), before)
        self.assertEqual(self.restart().data["jobs"][self.job["id"]]["status"], "completed")

    def test_completed_missing_or_changed_evidence_refuses_replay_without_repair(self):
        self.app.complete(self.body)
        original = self.evidence()
        for name in ("result.txt", "receipt.json"):
            path = self.directory() / name
            for damaged in (None, b"changed", b""):
                with self.subTest(name=name, damaged=damaged):
                    if damaged is None:
                        path.unlink()
                    else:
                        path.write_bytes(damaged)
                    before = self.evidence()
                    with self.assertRaises(reader.ReaderError) as caught:
                        self.app.complete(self.body)
                    self.assertEqual(caught.exception.status, 409)
                    self.assertEqual(self.evidence(), before)
                    path.write_bytes(original[name][0])

    def test_malformed_prepared_metadata_refuses_store_without_rewriting_it(self):
        self.fail_save("final")
        original = deepcopy(self.app.data)
        self.app.close()
        mutations = [("version", True), ("version", 2), ("sha256", "bad"), ("bytes", True),
                     ("bytes", 0), ("bytes", 2 * 1024 * 1024 + 1), ("completed_at", float("nan")),
                     ("completed_at", self.job["lease_until"]), ("completed_at", 1),
                     ("receipt_sha256", "0" * 64), ("claim_token_sha256", "0" * 64)]
        for field, value in mutations:
            with self.subTest(field=field, value=value):
                changed = deepcopy(original)
                changed["jobs"][self.job["id"]]["prepared_delivery"][field] = value
                raw = json.dumps(changed).encode()
                self.app.state_path.write_bytes(raw)
                with self.assertRaises(StateValidationError):
                    reader.ReaderApp(self.app.state_dir)
                self.assertEqual(self.app.state_path.read_bytes(), raw)

    def test_legacy_completed_media_remains_readable_but_unpinned_replay_is_refused(self):
        self.app.complete(self.body)
        job = self.app.data["jobs"][self.job["id"]]
        del job["prepared_delivery"]
        del job["receipt_sha256"]
        self.app.save()
        restarted = self.restart()
        self.assertEqual(restarted.media(self.job["id"])[0], RAW)
        with patch.object(restarted, "save") as save:
            with self.assertRaises(reader.ReaderError) as caught:
                restarted.complete(self.body)
        self.assertEqual(caught.exception.status, 409)
        save.assert_not_called()

    def test_legacy_pinned_completion_can_be_acknowledged_without_new_metadata(self):
        first = self.app.complete(self.body)
        del self.app.data["jobs"][self.job["id"]]["prepared_delivery"]
        self.app.save()
        before = deepcopy(self.app.data)
        with patch.object(self.app, "save") as save, patch("reader.server.atomic_write") as write:
            response = self.app.complete(self.body)
        self.assertEqual(response, first)
        self.assertEqual(self.app.data, before)
        save.assert_not_called()
        write.assert_not_called()

    def serve(self):
        server = reader.ReaderServer(("127.0.0.1", 0), reader.Handler)
        server.app = self.app
        self.app.url = f"http://127.0.0.1:{server.server_address[1]}"
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def http(self, server, path, body=None):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=3)
        try:
            connection.request("POST" if body is not None else "GET", path,
                               body=json.dumps(body).encode() if body is not None else None,
                               headers={"X-Glyph-Token": self.app.token, "Content-Type": "application/json"})
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_actual_dropped_http_acknowledgement_replays_one_committed_receipt(self):
        server = self.serve()
        original = reader.Handler.send_json
        dropped = []

        def send(handler, status, body):
            if status == 200 and body.get("job", {}).get("status") == "completed" and not dropped:
                dropped.append(deepcopy(body))
                handler.close_connection = True
                handler.connection.close()
                return
            return original(handler, status, body)

        with patch.object(reader.Handler, "send_json", new=send):
            with self.assertRaises((http.client.RemoteDisconnected, ConnectionResetError)):
                self.http(server, "/api/agent/complete", self.body)
            before = self.evidence()
            with patch.object(self.app, "save") as save, patch("reader.server.atomic_write") as write:
                status, response = self.http(server, "/api/agent/complete", self.body)
        self.assertEqual(status, 200)
        self.assertEqual(response, dropped[0])
        self.assertEqual(self.evidence(), before)
        save.assert_not_called()
        write.assert_not_called()

    def test_concurrent_exact_http_deliveries_commit_one_pair_and_receipt(self):
        server = self.serve()
        barrier = threading.Barrier(2)
        responses, errors, file_writes = [], [], []
        original = reader.atomic_write

        def write(path, data):
            if path.name in {"result.txt", "receipt.json"}:
                file_writes.append(path.name)
            return original(path, data)

        def deliver():
            try:
                barrier.wait(timeout=3)
                responses.append(self.http(server, "/api/agent/complete", self.body))
            except Exception as exc:
                errors.append(exc)

        with patch("reader.server.atomic_write", side_effect=write):
            threads = [threading.Thread(target=deliver) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=5)
                self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(len(responses), 2)
        self.assertEqual(responses[0][0], 200)
        self.assertEqual(responses[0], responses[1])
        self.assertEqual(file_writes, ["result.txt", "receipt.json"])

    def test_http_mutations_and_passive_state_refuse_after_quarantine(self):
        self.quarantine(b"{ unreadable state")
        server = self.serve()
        for path, body in (("/api/state", None), ("/api/agent/register", {"id": "owner", "name": "New", "capabilities": ["text"]}),
                           ("/api/agent/next", {"id": "owner"}), ("/api/agent/complete", self.body),
                           ("/api/preference", {"agent_id": "owner"})):
            status, response = self.http(server, path, body)
            self.assertEqual(status, 503, response)
            self.assertEqual(self.app.state_path.read_bytes(), b"{ unreadable state")


if __name__ == "__main__":
    unittest.main()

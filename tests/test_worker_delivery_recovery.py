"""Exact delivery retries and explicit resume without another model invocation."""

import base64
from contextlib import redirect_stdout
from copy import deepcopy
from http.client import IncompleteRead
import io
import json
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from glyph import Record, decode, encode, realization_request
from reader import codex_worker
from reader.codex_worker import Worker, WorkerError, DeliveryUnconfirmed, load_delivery
from reader.agent import invoke
from reader.server import Handler, create_server
from test_codex_worker import completion_ack


class WorkerDeliveryRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.serial = 0
        self.raw = "Exact retained text.\r\n雪  \n".encode("utf-8")

    def fixture(self):
        self.serial += 1
        state = self.base / str(self.serial)
        identifier = "a" * 32
        directory = state / "jobs" / identifier
        directory.mkdir(parents=True)
        raw = encode((Record("TITLE", ("A retained idea",)),
                      Record("ENTITY", ("idea", "concept", "The ending remains unresolved.")),
                      Record("REALIZE", ("text", "Continue faithfully."))))
        (directory / "artifact.glf").write_bytes(raw)
        (directory / "request.txt").write_bytes(realization_request(decode(raw)).encode("utf-8"))
        import hashlib
        deadline = time.time() + 300
        return state, {"id": identifier, "kind": "text", "creation_id": hashlib.sha256(raw).hexdigest(),
                       "artifact_path": str(directory / "artifact.glf"),
                       "request_path": str(directory / "request.txt"), "lease_token": "a" * 48,
                       "lease_until": deadline, "hard_deadline": deadline}

    def worker(self, state, call):
        runner = Mock(return_value=self.raw)
        return Worker(state, ["must-not-launch"], call=call, text_runner=runner,
                      heartbeat_seconds=3600, poll_seconds=0), runner

    def retained(self, state, job):
        return state / "jobs" / job["id"] / "codex"

    def abandon_delivery(self):
        state, job = self.fixture()
        worker, runner = self.worker(state, Mock(side_effect=OSError("lost acknowledgement")))
        with self.assertRaises(DeliveryUnconfirmed):
            worker.handle_job(job)
        self.assertEqual(runner.call_count, 1)
        return state, job

    def run_transport(self, state, job, complete):
        actions = []

        def call(folder, action, body):
            actions.append(action)
            if action == "next":
                return {"job": job}
            if action == "complete":
                return complete(body)
            return {}

        worker, runner = self.worker(state, call)
        return worker, runner, actions

    def assert_no_secret(self, state, job):
        token = job["lease_token"].encode()
        for name in (state / "codex-worker.json", self.retained(state, job) / "delivery.json"):
            self.assertNotIn(token, name.read_bytes())

    def test_lost_first_response_replays_identical_bytes_and_accepts_original_receipt(self):
        state, job = self.fixture()
        sends, original = [], []

        def call(folder, action, body):
            self.assertEqual(action, "complete")
            sends.append(deepcopy(body))
            record, raw = load_delivery(state, job["id"])
            self.assertEqual(raw, self.raw)
            self.assertEqual(record["lease_token"], job["lease_token"])
            if len(sends) == 1:
                original.append(completion_ack(job, body))
                raise OSError("response lost: " + job["lease_token"])
            return original[0]

        worker, runner = self.worker(state, call)
        acknowledgement = worker.handle_job(job)
        self.assertEqual(runner.call_count, 1)
        self.assertEqual(len(sends), 2)
        self.assertEqual(sends[0], sends[1])
        self.assertEqual(acknowledgement["receipt"], original[0]["receipt"])
        self.assertIsNone(worker.pending_delivery)
        self.assertEqual(json.loads((state / "codex-worker.json").read_bytes())["status"], "ready")
        self.assert_no_secret(state, job)

    def test_two_uncertain_attempts_keep_job_and_skip_cleanup_failure_then_resume_only_delivery(self):
        state, job = self.fixture()
        sends = []

        def uncertain(body):
            sends.append(deepcopy(body))
            raise IncompleteRead(b'{"job":')

        worker, runner, actions = self.run_transport(state, job, uncertain)
        self.assertEqual(worker.run(check_auth=False), 2)
        self.assertEqual(runner.call_count, 1)
        self.assertEqual(actions, ["register", "next", "complete", "complete", "offline"])
        self.assertEqual(sends[0], sends[1])
        status = json.loads((state / "codex-worker.json").read_bytes())
        self.assertEqual(status["status"], "delivery-unconfirmed")
        self.assertEqual(status["job_id"], job["id"])
        self.assertEqual((self.retained(state, job) / "delivery.bin").read_bytes(), self.raw)
        self.assert_no_secret(state, job)
        call = Mock(side_effect=lambda folder, action, body: completion_ack(job, body))
        fresh, unused_runner = self.worker(state, call)
        fresh.resume_delivery(job["id"])
        unused_runner.assert_not_called()
        self.assertEqual(call.call_count, 1)
        self.assertEqual(call.call_args.args[1], "complete")
        self.assertEqual(call.call_args.args[2], sends[0])

    def test_explicit_server_rejection_is_not_retried_but_503_is(self):
        for code in (403, 409, 503):
            with self.subTest(code=code):
                state, job = self.fixture()
                attempts = []

                def call(folder, action, body):
                    attempts.append(body)
                    if len(attempts) == 1:
                        raise HTTPError("http://127.0.0.1/complete", code, job["lease_token"], {},
                                        io.BytesIO(json.dumps({"error": job["lease_token"]}).encode()))
                    return completion_ack(job, body)

                worker, runner = self.worker(state, call)
                if code == 503:
                    worker.handle_job(job)
                    self.assertEqual(len(attempts), 2)
                else:
                    with self.assertRaises(DeliveryUnconfirmed):
                        worker.handle_job(job)
                    self.assertEqual(len(attempts), 1)
                    self.assertIsNotNone(worker.pending_delivery)
                self.assertEqual(runner.call_count, 1)
                self.assert_no_secret(state, job)

    def test_malformed_and_misbound_acknowledgements_never_count_as_success(self):
        changes = [((), []), (("job", "id"), "b" * 32), (("job", "creation_id"), "b" * 64),
                   (("job", "agent_id"), "other"), (("job", "kind"), "image"),
                   (("job", "status"), "claimed"), (("job", "updated_at"), True),
                   (("receipt", "job_id"), "b" * 32), (("receipt", "sha256"), "b" * 64),
                   (("receipt", "bytes"), True), (("receipt", "completed_at"), float("nan")),
                   (("receipt", "extra"), "unknown"), (("job", "result", "receipt_sha256"), "b" * 64),
                   (("job", "result", "job_id"), "b" * 32)]
        for path, value in changes:
            with self.subTest(field=path):
                state, job = self.fixture()
                attempts = []

                def call(folder, action, body):
                    attempts.append(body)
                    response = completion_ack(job, body)
                    if not path:
                        return value
                    target = response
                    for key in path[:-1]:
                        target = target[key]
                    target[path[-1]] = value
                    return response

                worker, runner = self.worker(state, call)
                with self.assertRaises(DeliveryUnconfirmed):
                    worker.handle_job(job)
                self.assertEqual(len(attempts), 2)
                self.assertEqual(attempts[0], attempts[1])
                self.assertEqual(runner.call_count, 1)
                self.assertFalse((self.retained(state, job) / "delivery-ack.json").exists())

    def test_changed_retained_bytes_identity_or_original_inputs_refuse_before_http(self):
        for damage in ("bytes", "missing-bytes", "job", "token", "hash", "unknown-field",
                       "artifact", "request", "oversized-record", "duplicate-record-field"):
            with self.subTest(damage=damage):
                state, job = self.abandon_delivery()
                directory = self.retained(state, job)
                path = directory / "delivery-state.json"
                record = json.loads(path.read_bytes())
                if damage == "bytes":
                    (directory / "delivery.bin").write_bytes(b"changed")
                elif damage == "missing-bytes":
                    (directory / "delivery.bin").unlink()
                elif damage in ("artifact", "request"):
                    Path(job[damage + "_path"]).write_bytes(b"changed")
                elif damage == "oversized-record":
                    path.write_bytes(b" " * (codex_worker.MAX_DELIVERY_RECORD_BYTES + 1))
                elif damage == "duplicate-record-field":
                    path.write_bytes(b'{"version":1,' + path.read_bytes()[1:])
                else:
                    key, value = {"job": ("job_id", "b" * 32), "token": ("lease_token", "bad token"),
                                  "hash": ("result_sha256", "b" * 64), "unknown-field": ("run", "model")}[damage]
                    record[key] = value
                    path.write_text(json.dumps(record), encoding="utf-8")
                call = Mock()
                worker, runner = self.worker(state, call)
                with self.assertRaises(WorkerError):
                    worker.resume_delivery(job["id"])
                call.assert_not_called()
                runner.assert_not_called()

    def test_acknowledgement_write_or_ready_status_failure_never_fails_committed_job(self):
        for failure in ("ack", "ready"):
            with self.subTest(failure=failure):
                state, job = self.fixture()
                receipts = []

                def complete(body):
                    receipts.append(completion_ack(job, body))
                    return receipts[-1]

                worker, runner, actions = self.run_transport(state, job, complete)
                real_write, real_update = codex_worker._private_new, worker.update_status

                def write(path, raw):
                    if failure == "ack" and path.name == "delivery-ack.json":
                        raise OSError("ack unavailable " + job["lease_token"])
                    return real_write(path, raw)

                def update(**changes):
                    if failure == "ready" and changes.get("status") == "ready" and worker.pending_delivery:
                        raise OSError("ready unavailable " + job["lease_token"])
                    return real_update(**changes)

                with patch.object(codex_worker, "_private_new", side_effect=write), \
                        patch.object(worker, "update_status", side_effect=update):
                    self.assertEqual(worker.run(check_auth=False), 2)
                self.assertEqual(runner.call_count, 1)
                self.assertEqual(actions.count("complete"), 1)
                self.assertNotIn("fail", actions)
                self.assert_no_secret(state, job)
                call = Mock(return_value=receipts[0])
                fresh, unused = self.worker(state, call)
                fresh.resume_delivery(job["id"])
                unused.assert_not_called()
                self.assertEqual(call.call_count, 1)

    def test_repeated_job_never_regenerates_retained_output(self):
        state, job = self.abandon_delivery()
        worker, runner = self.worker(state, Mock())
        with self.assertRaisesRegex(DeliveryUnconfirmed, "delivery-only resume"):
            worker.handle_job(job)
        runner.assert_not_called()

    def test_cli_resume_selects_only_retained_delivery_without_codex_discovery(self):
        state, job = self.abandon_delivery()
        call = Mock(side_effect=lambda folder, action, body: completion_ack(job, body))
        worker, runner = self.worker(state, call)
        output = io.StringIO()
        with patch.object(codex_worker, "Worker", return_value=worker) as construct, \
                patch.object(codex_worker.shutil, "which", side_effect=AssertionError("no CLI discovery")), \
                redirect_stdout(output):
            self.assertEqual(codex_worker.main(["--state-dir", str(state), "--resume-delivery", job["id"]]), 0)
        construct.assert_called_once_with(state, [])
        self.assertEqual(call.call_args.args[1], "complete")
        self.assertNotIn(job["lease_token"], output.getvalue())
        runner.assert_not_called()

    def test_persistent_status_failure_still_stops_heartbeat_and_preserves_uncertain_job(self):
        state, job = self.fixture()
        worker, runner, actions = self.run_transport(state, job, lambda body: completion_ack(job, body))
        original_update, original_heartbeat = worker.update_status, worker.heartbeat
        failed, owned_threads = [], []

        def update(**changes):
            if worker.pending_delivery and changes.get("status") == "ready":
                failed.append(True)
            if failed:
                raise PermissionError("persistent status replacement failure " + job["lease_token"])
            return original_update(**changes)

        def heartbeat():
            owned_threads.append(threading.current_thread())
            original_heartbeat()

        with patch.object(worker, "update_status", side_effect=update), \
                patch.object(worker, "heartbeat", side_effect=heartbeat):
            self.assertEqual(worker.run(check_auth=False), 2)
        self.assertTrue(failed)
        self.assertTrue(owned_threads)
        self.assertTrue(all(not thread.is_alive() for thread in owned_threads))
        self.assertTrue(worker.stop.is_set())
        self.assertEqual(actions, ["register", "next", "complete", "offline"])
        self.assertEqual(runner.call_count, 1)
        self.assertEqual(load_delivery(state, job["id"])[1], self.raw)
        self.assertEqual(worker.pending_delivery, job["id"])
        self.assert_no_secret(state, job)

    def test_actual_dropped_http_response_replays_committed_receipt_without_regeneration(self):
        state = self.base / "actual-http"
        server = create_server(None, state, port=0)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        thread.start()
        try:
            app = server.app
            invoke(state, "register", {"id": codex_worker.AGENT_ID, "name": "Test worker",
                                        "capabilities": ["text"]})
            # This in-process synthetic receiver really owns the live test PID
            # and is registered to this session; do not bypass readiness gating.
            readiness = Worker(state, ["unused-for-synthetic-test"])
            readiness.bind_reader_session()
            readiness.update_status(status="ready", registered=True,
                                    readiness={"code": "ready", "video": "not_checked"})
            raw = encode((Record("TITLE", ("HTTP recovery fixture",)),
                          Record("ENTITY", ("idea", "concept", "Keep the uncertain ending.")),
                          Record("REALIZE", ("text", "Continue faithfully."))))
            with app.lock:
                app.open_artifact(raw, "fixture.glf")
                app.realize(app.view_context())
            job = invoke(state, "next", {"id": codex_worker.AGENT_ID})["job"]
            real_send = Handler.send_json
            responses, committed, sends = [], [], []

            def send(handler, status, body):
                if handler.path == "/api/agent/complete" and status == 200:
                    responses.append(deepcopy(body))
                    if len(responses) == 1:
                        directory = state / "jobs" / job["id"]
                        committed.append((app.state_path.read_bytes(), (directory / "result.txt").read_bytes(),
                                          (directory / "receipt.json").read_bytes()))
                        handler.close_connection = True
                        handler.connection.shutdown(socket.SHUT_RDWR)
                        handler.connection.close()
                        return
                return real_send(handler, status, body)

            def call(folder, action, body):
                self.assertEqual(action, "complete")
                sends.append(deepcopy(body))
                return invoke(folder, action, body)

            worker, runner = self.worker(state, call)
            with patch.object(Handler, "send_json", send):
                acknowledgement = worker.handle_job(job)
            self.assertEqual(runner.call_count, 1)
            self.assertEqual(len(responses), 2)
            self.assertEqual(responses[0], responses[1])
            self.assertEqual(sends[0], sends[1])
            self.assertEqual(acknowledgement["receipt"], responses[0]["receipt"])
            directory = state / "jobs" / job["id"]
            self.assertEqual(committed[0], (app.state_path.read_bytes(), (directory / "result.txt").read_bytes(),
                                            (directory / "receipt.json").read_bytes()))
            self.assertEqual(app.media(job["id"])[0], self.raw)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()

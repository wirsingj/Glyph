"""Worker boundaries exercised without credentials or real image generation."""

import base64
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sys
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from glyph import Record, decode, encode, realization_request
from glyph.work_state import PROFILE as WORK_STATE_PROFILE, records_for_state, continuation_request
from reader.codex_worker import (Worker, WorkerError, WorkerLock, run_generation,
                                run_text_generation, run_video_generation, find_blender,
                                strict_json, video_output_schema, validate_generated_image, validate_text)
from reader.film_plan import FilmPlanError, plan_json_schema, validate_plan
from reader.server import MAX_TEXT_BYTES, ReaderApp


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII=")


def completion_ack(job, body):
    """Truthful synthetic receipt for transport-only worker fixtures."""
    raw = base64.b64decode(body["result_base64"])
    receipt = {"job_id": job["id"], "agent_id": body["id"], "creation_id": job["creation_id"],
               "kind": job["kind"], "sha256": hashlib.sha256(raw).hexdigest(),
               "bytes": len(raw), "completed_at": time.time()}
    digest = hashlib.sha256(json.dumps(receipt, sort_keys=True).encode("utf-8")).hexdigest()
    return {"job": {"id": job["id"], "agent_id": body["id"], "creation_id": job["creation_id"],
                    "kind": job["kind"], "status": "completed", "error": None,
                    "updated_at": receipt["completed_at"],
                    "result": {"job_id": job["id"], "kind": job["kind"], "receipt_sha256": digest}},
            "receipt": receipt}
THREAD = "12345678-1234-1234-1234-123456789abc"
JOB = "1234567890abcdef1234567890abcdef"


def neutral_plan():
    return {"schema": "glyph-stage-plan-1", "title": "Two figures", "subtitle": "A quiet stage",
        "duration_seconds": 2, "fps": 12, "resolution": {"width": 320, "height": 180},
        "actors": [{"id": ident, "name": ident.upper(), "kind": kind, "coat": "#886644",
                    "skin": "#BBAA99", "hair": "#443322", "ring_color": "#DDCC88",
                    "wear_ring": False, "start_x": x, "facing": facing}
                   for ident, kind, x, facing in (("a", "dwarf", -1, "right"), ("b", "elf", 1, "left"))],
        "setting": {"wall": False, "herbs": False, "lanterns": False,
                    "palette": {key: "#998877" for key in ("sky", "hills", "ground", "path", "wall", "foliage", "lantern")}},
        "camera": [{"time": 0, "x": 0, "look_height": 2, "scale": 10}], "events": []}


def synthetic_mp4():
    """Container fixture only, not a playable/decoded film claim."""
    def box(kind, body):
        return struct.pack(">I4s", len(body) + 8, kind) + body
    references = box(b"dref", b"\0" * 4 + struct.pack(">I", 1) + box(b"url ", b"\0\0\0\1"))
    sample = bytearray(78)
    struct.pack_into(">H", sample, 6, 1)
    struct.pack_into(">HH", sample, 24, 320, 180)
    sample.extend(box(b"avcC", b"\1\x64\0\x1f\xff\xe1\0"))
    descriptions = box(b"stsd", b"\0" * 4 + struct.pack(">I", 1) + box(b"avc1", sample))
    info = box(b"minf", box(b"dinf", references) + box(b"stbl", descriptions))
    handler = box(b"hdlr", b"\0" * 8 + b"vide" + b"\0" * 12)
    movie = box(b"moov", box(b"trak", box(b"mdia", handler + info)))
    return box(b"ftyp", b"isom" + b"\0" * 4 + b"isomavc1") + movie + box(b"mdat", b"fixture only")


class CodexWorkerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="glyph-worker-test-")
        self.base = Path(self.temporary.name)
        self.generated = self.base / "generated_images"
        self.generated.mkdir()

    def tearDown(self):
        self.temporary.cleanup()

    def fake_cli(self, mode="success"):
        script = self.base / ("fake_" + mode + ".py")
        script.write_text(
            "import base64,json,pathlib,sys,time\n"
            f"mode={mode!r}\nroot=pathlib.Path({str(self.generated)!r})\n"
            f"thread={THREAD!r}\npng=base64.b64decode({base64.b64encode(PNG).decode()!r})\n"
            "if sys.argv[1:]==['login','status']:\n print('Logged in using ChatGPT'); raise SystemExit(0)\n"
            "prompt=sys.stdin.read()\n"
            "if mode=='timeout': time.sleep(60)\n"
            "if mode=='large_stderr': sys.stderr.write('x'*(8*1024*1024+1))\n"
            "directory=root/thread; directory.mkdir()\n"
            "image=directory/'image.png'; image.write_bytes(png)\n"
            "if mode=='outside': image=root/'outside.png'; image.write_bytes(png)\n"
            "print(json.dumps({'type':'thread.started','thread_id':thread}))\n"
            "print(json.dumps({'type':'turn.failed' if mode=='failed_turn' else 'turn.completed'}))\n"
            "out={'status':'error' if mode=='reported_error' else 'success','image_path':str(image),"
            "'error':'image tool unavailable' if mode=='reported_error' else ''}\n"
            "target=pathlib.Path(sys.argv[sys.argv.index('--output-last-message')+1])\n"
            "target.write_text(json.dumps(out),encoding='utf-8')\n"
            "raise SystemExit(3 if mode=='nonzero' else 0)\n", encoding="utf-8")
        return [sys.executable, str(script)]

    def fake_text_cli(self, text="The lantern swayed above the paper boat.\n", mode="success"):
        script = self.base / ("fake_text_" + mode + ".py")
        outcome = {"status": "error" if mode == "error" else "success", "text": text,
                   "error": "Conflicting requirements" if mode == "error" else ""}
        if mode == "wrong_field":
            outcome["image_path"] = outcome.pop("text")
        script.write_text(
            "import json,pathlib,sys\n"
            f"mode={mode!r}\nthread={THREAD!r}\n"
            "if sys.argv[1:]==['login','status']:\n raise SystemExit(1 if mode=='auth_failure' else 0)\n"
            "prompt=sys.stdin.read()\n"
            "print(json.dumps({'type':'thread.started','thread_id':thread}))\n"
            "print(json.dumps({'type':'turn.completed'}))\n"
            "target=pathlib.Path(sys.argv[sys.argv.index('--output-last-message')+1])\n"
            f"target.write_text({json.dumps(outcome)!r},encoding='utf-8')\n", encoding="utf-8")
        return [sys.executable, str(script)]

    def fake_video_cli(self, plan=None):
        script = self.base / "fake_video_cli.py"
        outcome = {"status": "success", "plan": neutral_plan() if plan is None else plan, "error": ""}
        script.write_text(
            "import json,pathlib,sys\nprompt=sys.stdin.read()\n"
            f"print(json.dumps({{'type':'thread.started','thread_id':{THREAD!r}}}))\n"
            "print(json.dumps({'type':'turn.completed'}))\n"
            "target=pathlib.Path(sys.argv[sys.argv.index('--output-last-message')+1])\n"
            f"target.write_text({json.dumps(outcome)!r},encoding='utf-8')\n", encoding="utf-8")
        return [sys.executable, str(script)]

    def fake_blender(self, mode="success"):
        script = self.base / ("fake_blender_" + mode + ".py")
        script.write_text(
            "import base64,hashlib,json,pathlib,sys,time\n"
            f"mode={mode!r}\n"
            "assert sys.argv[sys.argv.index('--python-exit-code')+1]=='1'\n"
            "assert pathlib.Path(sys.argv[sys.argv.index('--python')+1]).name=='blender_film.py'\n"
            "if mode=='timeout': time.sleep(60)\n"
            "source=pathlib.Path(sys.argv[sys.argv.index('--plan')+1]); raw=source.read_bytes(); plan=json.loads(raw)\n"
            "out=pathlib.Path(sys.argv[sys.argv.index('--outdir')+1])\n"
            f"(out/'realization.mp4').write_bytes(base64.b64decode({base64.b64encode(synthetic_mp4()).decode()!r}))\n"
            "evidence={'plan_sha256':hashlib.sha256(raw).hexdigest(),'schema':plan['schema'],'blender':'5.1.2',"
            "'engine':'BLENDER_WORKBENCH','fps':plan['fps'],'frames':round(plan['duration_seconds']*plan['fps']),"
            "'resolution':plan['resolution'],'render_requested':True}\n"
            "if mode=='wrong_receipt': evidence['plan_sha256']='0'*64\n"
            "(out/'render-evidence.json').write_text(json.dumps(evidence),encoding='utf-8')\n", encoding="utf-8")
        return [sys.executable, str(script)]

    def test_video_planner_and_fixed_renderer_deliver_validated_data_without_model_code(self):
        work = self.base / "video-work"
        raw = run_video_generation(self.fake_video_cli(), work, "Only this creation is creative input.",
            self.generated, blender_command=self.fake_blender(), timeout=5)
        self.assertEqual(raw, synthetic_mp4())
        self.assertEqual(json.loads((work / "plan.json").read_bytes()), neutral_plan())
        evidence = json.loads((work / "generation.json").read_bytes())
        self.assertEqual(evidence["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(evidence["schema"], "glyph-stage-plan-1")
        self.assertIn("renderer_sha256", evidence)
        self.assertEqual((work / "render" / "realization.mp4").read_bytes(), raw)

    def test_invalid_plan_is_rejected_before_renderer_starts(self):
        plan = neutral_plan()
        plan["script"] = "print('never executed')"
        work = self.base / "video-work"
        with self.assertRaises(ValueError):
            run_video_generation(self.fake_video_cli(plan), work, "request", self.generated,
                blender_command=self.fake_blender(), timeout=5)
        self.assertFalse((work / "render").exists())

    def test_video_output_requires_matching_renderer_evidence(self):
        with self.assertRaisesRegex(WorkerError, "evidence"):
            run_video_generation(self.fake_video_cli(), self.base / "video-work", "request", self.generated,
                blender_command=self.fake_blender("wrong_receipt"), timeout=5)

    def test_video_facing_and_ring_anchor_survive_the_planner_boundary(self):
        plan = neutral_plan()
        for actor in plan["actors"]:
            actor["wear_ring"] = True
        plan["events"] = [
            {"type": "face", "start": 0, "end": .5, "actor": "a", "direction": "right"},
            {"type": "face", "start": 0, "end": .5, "actor": "b", "direction": "left"},
            {"type": "spark_between_rings", "start": .5, "end": .75,
             "actors": ["a", "b"], "size": .05, "color": "#FFDD88"},
            {"type": "hold", "start": 1, "end": 2, "actors": ["a", "b"], "hands": "inner"},
        ]
        work = self.base / "anchored-video"
        raw = run_video_generation(self.fake_video_cli(plan), work, "The captured relationship is creative input.",
            self.generated, blender_command=self.fake_blender(), timeout=5)
        self.assertEqual(raw, synthetic_mp4())
        self.assertEqual(json.loads((work / "plan.json").read_bytes()), plan)
        schema = json.loads((work / "output-schema.json").read_bytes())
        choices = schema["properties"]["plan"]["anyOf"][0]["properties"]["events"]["items"]["anyOf"]
        kinds = {choice["properties"]["type"]["enum"][0] for choice in choices}
        self.assertIn("face", kinds)
        self.assertIn("spark_between_rings", kinds)
        prompt = (work / "prompt.txt").read_text(encoding="utf-8")
        self.assertIn("actual posed ring", prompt)
        self.assertIn("merely stopping does not turn", prompt)

    def test_video_renderer_timeout_terminates_subprocess_without_retry(self):
        started = time.monotonic()
        with self.assertRaisesRegex(WorkerError, "time limit"):
            run_video_generation(self.fake_video_cli(), self.base / "video-work", "request", self.generated,
                blender_command=self.fake_blender("timeout"), timeout=.5)
        self.assertLess(time.monotonic() - started, 5)

    def test_video_planner_rejects_duplicate_json_and_nonfinite_values(self):
        for raw in ('{"plan":{},"plan":{}}', '{"value":NaN}'):
            with self.subTest(raw=raw), self.assertRaises(WorkerError):
                strict_json(raw)

    def test_api_schema_view_keeps_local_validator_strict(self):
        original = plan_json_schema()
        schema = video_output_schema()
        encoded = json.dumps(schema)
        for keyword in ('"oneOf"', '"const"', '"uniqueItems"', '"$schema"'):
            self.assertNotIn(keyword, encoded)
        self.assertIn('"anyOf"', encoded)
        self.assertEqual(plan_json_schema(), original)
        plan = neutral_plan()
        plan["events"] = [{"type": "hold", "start": 0, "end": 1, "actors": ["a", "a"], "hands": "inner"}]
        with self.assertRaises(FilmPlanError):
            validate_plan(plan)

    def test_video_runtime_requires_successful_fixed_capability_probe(self):
        executable = self.base / "blender.exe"
        executable.write_bytes(b"fake executable; only mocked probe runs")
        good = Mock(returncode=0, stdout=b'GLYPH_VIDEO_RUNTIME {"ready":true,"version":"5.1.2"}\n', stderr=b"")
        with patch("reader.codex_worker.subprocess.run", return_value=good) as call:
            self.assertEqual(find_blender(executable), [str(executable)])
            command = call.call_args.args[0]
            self.assertIn("--background", command)
            self.assertIn("--factory-startup", command)
            self.assertIn("--python-exit-code", command)
            self.assertIn("s.render.ffmpeg.codec='H264'", command[-1])
        for failed in (Mock(returncode=1, stdout=good.stdout, stderr=b"failed"),
                       Mock(returncode=0, stdout=b'GLYPH_VIDEO_RUNTIME {"ready":true,"version":"4.5.0"}\n', stderr=b"")):
            with patch("reader.codex_worker.subprocess.run", return_value=failed):
                self.assertIsNone(find_blender(executable))

    def test_text_subprocess_returns_utf8_without_an_image_or_model_path(self):
        text = "Le bateau avançait. 舟は進む。\nThe lantern stayed above it."
        request = "Realize this story while retaining the lantern above the paper boat."
        work = self.base / "text-work"
        raw = run_text_generation(self.fake_text_cli(text), work, request, self.generated, timeout=5)
        self.assertEqual(raw, text.encode("utf-8"))
        self.assertEqual((work / "result.txt").read_bytes(), raw)
        self.assertFalse((work / "result.png").exists())
        self.assertEqual(list(self.generated.iterdir()), [])
        prompt = (work / "prompt.txt").read_text(encoding="utf-8")
        self.assertIn("BEGIN EXACT DECODED GLYPH REQUEST\n" + request + "\nEND", prompt)
        invocation = json.loads((work / "invocation.json").read_bytes())
        self.assertEqual(invocation["kind"], "text")
        self.assertEqual(invocation["command"][invocation["command"].index("--sandbox") + 1], "read-only")
        evidence = json.loads((work / "generation.json").read_bytes())
        self.assertEqual(evidence["request_sha256"], hashlib.sha256(request.encode()).hexdigest())
        self.assertEqual(evidence["sha256"], hashlib.sha256(raw).hexdigest())

    def test_text_failure_or_wrong_contract_is_not_delivered(self):
        for mode in ("error", "wrong_field"):
            expected = "Conflicting requirements" if mode == "error" else "output contract"
            with self.subTest(mode=mode), self.assertRaisesRegex(WorkerError, expected):
                run_text_generation(self.fake_text_cli(mode=mode), self.base / mode,
                                    "request", self.generated, timeout=5)
            self.assertFalse((self.base / mode / "result.txt").exists())

    def test_text_limit_counts_utf8_bytes_and_rejects_invalid_text(self):
        for text in ("", " \n", "before\x00after", "\ud800", None, "é" * (MAX_TEXT_BYTES // 2 + 1)):
            with self.subTest(value=repr(text)[:40]), self.assertRaises(WorkerError):
                validate_text(text)
        self.assertEqual(len(validate_text("é" * (MAX_TEXT_BYTES // 2))), MAX_TEXT_BYTES)

    def test_real_subprocess_delivers_fresh_thread_scoped_png_and_keeps_evidence_limit(self):
        request = "The only creative input: a lantern above a paper boat."
        work = self.base / "work"
        result = run_generation(self.fake_cli(), work, request, self.generated, timeout=5)
        self.assertEqual(result, PNG)
        self.assertEqual((work / "result.png").read_bytes(), PNG)
        self.assertIn(request, (work / "prompt.txt").read_text(encoding="utf-8"))
        evidence = json.loads((work / "generation.json").read_bytes())
        self.assertFalse(evidence["explicit_image_tool_event"])
        self.assertEqual(evidence["thread_id"], THREAD)

    def test_trusted_exec_options_are_placed_after_exec_without_changing_default_runner(self):
        work = self.base / "options-work"
        options = ["--ignore-user-config", "--ignore-rules", "--strict-config"]
        result = run_generation(self.fake_cli(), work, "One fixture image", self.generated,
                                timeout=5, exec_options=options)
        self.assertEqual(result, PNG)
        command = json.loads((work / "invocation.json").read_bytes())["command"]
        self.assertEqual(command[command.index("exec") + 1:command.index("exec") + 4], options)

    def test_exit_zero_does_not_turn_reported_failure_into_success(self):
        with self.assertRaisesRegex(WorkerError, "image tool unavailable"):
            run_generation(self.fake_cli("reported_error"), self.base / "work", "request", self.generated, timeout=5)
        self.assertFalse((self.base / "work" / "result.png").exists())

    def test_failed_turn_and_nonzero_exit_are_rejected(self):
        for mode in ("failed_turn", "nonzero"):
            with self.subTest(mode=mode):
                root = self.generated / mode
                root.mkdir()
                self.generated = root
                with self.assertRaises(WorkerError):
                    run_generation(self.fake_cli(mode), self.base / mode, "request", self.generated, timeout=5)

    def test_returned_path_outside_exact_thread_is_rejected(self):
        with self.assertRaisesRegex(WorkerError, "exact CLI thread"):
            run_generation(self.fake_cli("outside"), self.base / "work", "request", self.generated, timeout=5)

    def test_fast_exit_cannot_bypass_stderr_size_limit(self):
        with self.assertRaisesRegex(WorkerError, "log limit"):
            run_generation(self.fake_cli("large_stderr"), self.base / "work", "request", self.generated, timeout=5)

    def test_timeout_terminates_actual_subprocess_without_retry(self):
        started = time.monotonic()
        with self.assertRaisesRegex(WorkerError, "time limit"):
            run_generation(self.fake_cli("timeout"), self.base / "work", "request", self.generated, timeout=0.2)
        self.assertLess(time.monotonic() - started, 5)
        self.assertFalse((self.base / "work" / "result.png").exists())

    def test_cached_image_corrupt_image_and_wrong_thread_are_rejected(self):
        directory = self.generated / THREAD
        directory.mkdir()
        image = directory / "image.png"
        image.write_bytes(PNG)
        now = time.time()
        os.utime(image, (now - 10, now - 10))
        with self.assertRaisesRegex(WorkerError, "not fresh"):
            validate_generated_image(str(image), self.generated, THREAD, now, now + 1)
        image.write_bytes(b"not a PNG")
        with self.assertRaises(ValueError):
            validate_generated_image(str(image), self.generated, THREAD, now - 1, now + 1)
        with self.assertRaises(WorkerError):
            validate_generated_image(str(image), self.generated, "../other", now - 1, now + 1)

    def test_duplicate_owner_cannot_change_status_and_lock_is_released(self):
        state = self.base / "state"
        state.mkdir()
        status = state / "codex-worker.json"
        status.write_bytes(b"original owner")
        with WorkerLock(state):
            with self.assertRaises(WorkerError):
                Worker(state, ["unused"]).run(check_auth=False)
            self.assertEqual(status.read_bytes(), b"original owner")
        with WorkerLock(state):
            pass

    def make_job(self, kind="image"):
        state = self.base / "state"
        directory = state / "jobs" / JOB
        directory.mkdir(parents=True)
        raw = encode((Record("TITLE", ("A lantern and boat",)),
            Record("ENTITY", ("lantern", "object", "An amber lantern")),
            Record("REALIZE", (kind, "glyph-stage-plan-1; A quiet stage" if kind == "video" else "Preserve the stated relationships"))))
        (directory / "artifact.glf").write_bytes(raw)
        (directory / "request.txt").write_text(realization_request(decode(raw)), encoding="utf-8", newline="\n")
        job = {"id": JOB, "kind": kind, "artifact_path": str(directory / "artifact.glf"),
               "creation_id": hashlib.sha256(raw).hexdigest(),
               "request_path": str(directory / "request.txt"), "lease_token": "a" * 48,
               "lease_until": time.time() + 300, "hard_deadline": time.time() + (1800 if kind == "video" else 300)}
        return state, job, raw

    def test_video_registration_requires_runtime_and_job_requires_explicit_profile(self):
        state, job, raw = self.make_job("video")
        call, runner = Mock(return_value={}), Mock()
        worker = Worker(state, ["unused"], call=call, video_runner=runner)
        worker.register()
        self.assertNotIn("video", call.call_args.args[2]["capabilities"])
        with self.assertRaisesRegex(WorkerError, "runtime is unavailable"):
            worker.handle_job(job)
        worker.blender_command = ["fake-trusted-runtime"]
        worker.register()
        self.assertIn("video", call.call_args.args[2]["capabilities"])
        records = tuple(Record("REALIZE", ("video", "A generic film")) if record.op == "REALIZE" else record for record in decode(raw))
        replacement = encode(records)
        Path(job["artifact_path"]).write_bytes(replacement)
        job["creation_id"] = hashlib.sha256(replacement).hexdigest()
        with self.assertRaisesRegex(WorkerError, "style prefix"):
            worker.handle_job(job)
        runner.assert_not_called()

    def test_video_lease_renews_during_work_and_completion_retains_identity(self):
        state, job, original = self.make_job("video")
        renewals, completions = [], []
        worker = None

        def call(state, action, body):
            if action == "next":
                return {"job": job}
            if action == "renew":
                renewals.append(body)
                return {"job_id": job["id"], "lease_until": time.time() + 300, "hard_deadline": job["hard_deadline"]}
            if action == "complete":
                completions.append(body)
                worker.stop.set()
                return completion_ack(job, body)
            return {}

        def runner(*args, **kwargs):
            self.assertGreater(kwargs["timeout"], 300)
            time.sleep(.09)
            return synthetic_mp4()

        worker = Worker(state, ["unused"], call=call, video_runner=runner,
                        blender_command=["fake-trusted-runtime"], heartbeat_seconds=.01)
        self.assertEqual(worker.run(check_auth=False), 0)
        self.assertTrue(renewals)
        self.assertEqual(renewals[0]["lease_token"], job["lease_token"])
        self.assertEqual(len(completions), 1)
        self.assertEqual(base64.b64decode(completions[0]["result_base64"]), synthetic_mp4())
        self.assertEqual(Path(job["artifact_path"]).read_bytes(), original)
        self.assertIsNone(worker.active_video_job)

    def test_video_renewal_failure_cancels_delivery(self):
        state, job, _ = self.make_job("video")
        calls = []

        def call(state, action, body):
            calls.append(action)
            if action == "next":
                return {"job": job}
            if action == "renew":
                raise OSError("lease renewal unavailable")
            return {}

        def runner(*args, stop_event, **kwargs):
            self.assertTrue(stop_event.wait(2))
            return synthetic_mp4()

        worker = Worker(state, ["unused"], call=call, video_runner=runner,
                        blender_command=["fake-trusted-runtime"], heartbeat_seconds=.01)
        self.assertEqual(worker.run(check_auth=False), 2)
        self.assertNotIn("complete", calls)
        self.assertEqual(calls[-2:], ["fail", "offline"])

    def test_text_delivery_binds_original_artifact_request_and_result_hashes(self):
        state, job, original = self.make_job("text")
        text = "An amber lantern swung over the water."
        call = Mock(side_effect=lambda state, action, body: completion_ack(job, body) if action == "complete" else {})
        image_runner = Mock()
        worker = Worker(state, self.fake_text_cli(text), generated_root=self.generated,
                        call=call, runner=image_runner)
        worker.handle_job(job)
        image_runner.assert_not_called()
        action, body = call.call_args.args[1:]
        self.assertEqual(action, "complete")
        self.assertEqual(base64.b64decode(body["result_base64"]), text.encode())
        self.assertEqual(body["lease_token"], job["lease_token"])
        self.assertEqual(Path(job["artifact_path"]).read_bytes(), original)
        provenance = json.loads((state / "jobs" / JOB / "codex" / "delivery.json").read_bytes())
        self.assertEqual(provenance["kind"], "text")
        self.assertEqual(provenance["creation_id"], hashlib.sha256(original).hexdigest())
        self.assertEqual(provenance["request_sha256"], hashlib.sha256(Path(job["request_path"]).read_bytes()).hexdigest())
        self.assertEqual(provenance["result_sha256"], hashlib.sha256(text.encode()).hexdigest())

    def test_failed_auth_never_registers_image_or_text_capability(self):
        call = Mock(return_value={})
        worker = Worker(self.base / "state", self.fake_text_cli(mode="auth_failure"), call=call)
        self.assertEqual(worker.run(), 2)
        self.assertNotIn("register", [item.args[1] for item in call.call_args_list])
        status = json.loads((worker.state_dir / "codex-worker.json").read_bytes())
        self.assertFalse(status["registered"])
        self.assertIn("not signed in", status["error"])

    def test_text_registration_is_bounded_and_unsupported_kinds_do_not_run(self):
        call = Mock(return_value={})
        image_runner, text_runner = Mock(), Mock()
        worker = Worker(self.base / "state", ["unused"], call=call,
                        runner=image_runner, text_runner=text_runner)
        worker.register()
        self.assertEqual(call.call_args.args[2]["capabilities"], ["image", "text", "conversation"])
        for kind in ("audio", "video"):
            with self.assertRaises(WorkerError):
                worker.handle_job({"id": JOB, "kind": kind})
        image_runner.assert_not_called()
        text_runner.assert_not_called()

    def writing_state(self):
        return {"profile": WORK_STATE_PROFILE, "title": "The unopened letter", "work_kind": "writing",
                "artifact": {"media_type": "text/plain", "text": "Mara put the letter beside the lamp."},
                "decisions": [{"id": "sealed", "status": "accepted", "decision": "Keep the letter sealed.",
                               "reason": "Its contents remain a later discovery."},
                              {"id": "reveal", "status": "rejected", "decision": "Reveal the sender now.",
                               "reason": "The current viewpoint cannot know the sender."}],
                "relationships": [{"subject": "sealed", "predicate": "governs", "object": "artifact"}],
                "open_issues": [{"id": "sender", "question": "Who sent the letter?",
                                 "context": "No answer is established."}],
                "next_operation": "Continue with one paragraph, leaving the sender unresolved.",
                "provenance": {"origin": "authored", "source": "Worker integration test",
                               "boundary": "Draft and accepted editorial state only."}}

    def make_writing_job(self):
        state, job, _ = self.make_job("conversation")
        raw = encode(records_for_state(self.writing_state()))
        Path(job["artifact_path"]).write_bytes(raw)
        Path(job["request_path"]).write_bytes(continuation_request(self.writing_state()).encode("utf-8"))
        job["creation_id"] = hashlib.sha256(raw).hexdigest()
        return state, job, raw

    def test_saved_writing_opens_claims_generates_and_delivers_through_real_reader_store(self):
        state = self.base / "reader-store"
        with closing(ReaderApp(state)) as app:
            expected_text = "Mara turned down the lamp. The seal remained unbroken."
            expected_request = continuation_request(self.writing_state())
            original = encode(records_for_state(self.writing_state()))
            image_runner = Mock()

            def call(directory, action, body):
                self.assertEqual(Path(directory), state.resolve())
                return {"register": app.register, "complete": app.complete}[action](body)

            worker = Worker(state, self.fake_text_cli(expected_text), generated_root=self.generated,
                            call=call, runner=image_runner)
            (state / "connection.json").write_text(json.dumps({"token": app.token}), encoding="utf-8")
            worker.register()
            worker.update_status(status="ready", registered=True,
                                 readiness={"code": "ready", "video": "not_checked"})
            previous = None
            for _ in range(2):
                app.open_and_realize(original, "writing.glf")
                self.assertEqual(app.open_outcome["status"], "requested")
                job = app.agent_next({"id": "codex-local"})["job"]
                self.assertEqual(job["kind"], "conversation")
                self.assertNotEqual(job["id"], previous)
                previous = job["id"]
                self.assertEqual(Path(job["request_path"]).read_bytes(), expected_request.encode("utf-8"))
                worker.handle_job(job)
                self.assertEqual(app.data["jobs"][job["id"]]["status"], "completed")
                self.assertEqual(app.media(job["id"]), (expected_text.encode(), "text/plain; charset=utf-8"))
                self.assertEqual(app.artifact(job["creation_id"]), original)
                delivery = json.loads((state / "jobs" / job["id"] / "codex" / "delivery.json").read_bytes())
                self.assertEqual(delivery["kind"], "conversation")
                self.assertEqual(delivery["request_sha256"], hashlib.sha256(expected_request.encode()).hexdigest())
            image_runner.assert_not_called()

    def test_generic_future_and_malformed_conversation_profiles_never_generate(self):
        state, job, generic = self.make_job("conversation")
        valid = records_for_state(self.writing_state())
        future = tuple(Record("ENTITY", ("work_state", "glyph.work-state/3", r.args[2]))
                       if r.op == "ENTITY" and r.args[0] == "work_state" else r for r in valid)
        malformed = tuple(r for r in valid if not (r.op == "ATTRIBUTE" and r.args[:2] == ("sealed", "reason")))
        call, image_runner, text_runner = Mock(), Mock(), Mock()
        worker = Worker(state, ["unused"], call=call, runner=image_runner, text_runner=text_runner)
        for raw in (generic, encode(future), encode(malformed)):
            Path(job["artifact_path"]).write_bytes(raw)
            job["creation_id"] = hashlib.sha256(raw).hexdigest()
            with self.assertRaisesRegex(WorkerError, "validated supported glyph.work-state"):
                worker.handle_job(job)
        call.assert_not_called()
        image_runner.assert_not_called()
        text_runner.assert_not_called()

    def test_parent_linked_child_reopens_and_delivers_through_the_conversation_worker(self):
        from glyph.work_state import branch_state, editable_state, encode_state

        parent = encode_state(self.writing_state())
        proposed = editable_state(parent)
        proposed["artifact"]["text"] = "Mara left the unopened letter beneath the lamp."
        proposed["next_operation"] = "Write the next paragraph without identifying the sender."
        child = encode_state(branch_state(parent, proposed, operation="continue-writing"))
        expected_request = realization_request(decode(child), kind="conversation")
        expected_text = "She waited for morning. The seal stayed closed."
        state = self.base / "child-reader-store"
        with closing(ReaderApp(state)) as app:
            def call(directory, action, body):
                self.assertEqual(Path(directory), state.resolve())
                return {"register": app.register, "complete": app.complete}[action](body)

            image_runner = Mock()
            worker = Worker(state, self.fake_text_cli(expected_text), generated_root=self.generated,
                            call=call, runner=image_runner)
            (state / "connection.json").write_text(json.dumps({"token": app.token}), encoding="utf-8")
            worker.register()
            worker.update_status(status="ready", registered=True,
                                 readiness={"code": "ready", "video": "not_checked"})
            app.open_and_realize(child, "continued.glf")
            job = app.agent_next({"id": "codex-local"})["job"]
            self.assertEqual(Path(job["request_path"]).read_bytes(), expected_request.encode("utf-8"))
            worker.handle_job(job)
            self.assertEqual(app.media(job["id"]), (expected_text.encode(), "text/plain; charset=utf-8"))
            self.assertEqual(app.artifact(job["creation_id"]), child)
            self.assertEqual(app.data["jobs"][job["id"]]["status"], "completed")
            image_runner.assert_not_called()

    def test_writing_continuation_retains_request_identity_and_lease_guards(self):
        state, job, _ = self.make_writing_job()
        runner, call = Mock(), Mock()
        worker = Worker(state, ["unused"], call=call, text_runner=runner)
        request_path = Path(job["request_path"])
        original = request_path.read_bytes()
        request_path.write_bytes(b"Substituted request")
        with self.assertRaisesRegex(WorkerError, "does not match"):
            worker.handle_job(job)
        request_path.write_bytes(original)
        job["lease_until"] = time.time() + 10
        with self.assertRaisesRegex(WorkerError, "lease time"):
            worker.handle_job(job)
        call.assert_not_called()
        runner.assert_not_called()

    def test_writing_request_changed_during_generation_is_not_delivered(self):
        state, job, _ = self.make_writing_job()
        call = Mock()

        def runner(*args, **kwargs):
            Path(job["request_path"]).write_bytes(b"Substituted request")
            return b"The letter stayed sealed."

        worker = Worker(state, ["unused"], call=call, text_runner=runner)
        with self.assertRaisesRegex(WorkerError, "request changed"):
            worker.handle_job(job)
        call.assert_not_called()

    def test_text_changed_during_generation_is_not_delivered(self):
        state, job, _ = self.make_job("text")
        call = Mock(return_value={})

        def runner(*args, **kwargs):
            Path(job["request_path"]).write_text("Substituted request", encoding="utf-8")
            return b"A result from the old request."

        worker = Worker(state, ["unused"], call=call, text_runner=runner)
        with self.assertRaisesRegex(WorkerError, "request changed"):
            worker.handle_job(job)
        call.assert_not_called()

    def test_worker_realizes_selected_nondefault_form_from_unchanged_creation(self):
        state, job, raw = self.make_job("image")
        records = decode(raw) + (Record("REALIZE", ("text", "A brief reflective story")),)
        original = encode(records)
        job.update(kind="text", creation_id=hashlib.sha256(original).hexdigest())
        Path(job["artifact_path"]).write_bytes(original)
        expected_request = realization_request(records, kind="text")
        Path(job["request_path"]).write_text(expected_request, encoding="utf-8", newline="\n")
        image_runner, text_runner = Mock(), Mock(return_value=b"A lantern watched the quiet water.")
        call = Mock(side_effect=lambda state, action, body: completion_ack(job, body) if action == "complete" else {})
        worker = Worker(state, ["unused"], call=call, runner=image_runner, text_runner=text_runner)
        worker.handle_job(job)
        image_runner.assert_not_called()
        self.assertEqual(text_runner.call_args.args[2], expected_request)
        self.assertIn("TEXT STYLE: 'A brief reflective story'", expected_request)
        self.assertEqual(Path(job["artifact_path"]).read_bytes(), original)
        self.assertEqual(call.call_args.args[1], "complete")

    def test_worker_rejects_undeclared_kind_even_when_it_can_generate_it(self):
        state, job, _ = self.make_job("image")
        job["kind"] = "text"
        image_runner, text_runner = Mock(), Mock()
        worker = Worker(state, ["unused"], runner=image_runner, text_runner=text_runner)
        with self.assertRaisesRegex(WorkerError, "not declared"):
            worker.handle_job(job)
        image_runner.assert_not_called()
        text_runner.assert_not_called()

    def test_startup_and_passive_poll_do_not_generate_and_shutdown_goes_offline(self):
        calls = []
        runner = Mock()
        worker = None

        def call(state, action, body):
            calls.append(action)
            if action == "next":
                worker.stop.set()
                return {"job": None}
            return {}

        worker = Worker(self.base / "state", ["unused"], call=call, runner=runner)
        self.assertEqual(worker.run(check_auth=False), 0)
        runner.assert_not_called()
        self.assertEqual(calls, ["register", "next", "offline"])
        status = json.loads((worker.state_dir / "codex-worker.json").read_bytes())
        self.assertEqual(status["status"], "offline")
        self.assertFalse(status["registered"])

    def test_heartbeats_continue_during_job_and_completion_preserves_glyph(self):
        state, job, original = self.make_job()
        calls, completions = [], []
        worker = None

        def call(state, action, body):
            calls.append(action)
            if action == "next":
                return {"job": job}
            if action == "complete":
                completions.append(body)
                worker.stop.set()
                return completion_ack(job, body)
            return {}

        def runner(*args, **kwargs):
            time.sleep(0.09)
            return PNG

        worker = Worker(state, ["unused"], call=call, runner=runner, heartbeat_seconds=0.01)
        self.assertEqual(worker.run(check_auth=False), 0)
        self.assertGreaterEqual(calls.count("register"), 2)
        self.assertEqual(calls.count("next"), 1)
        self.assertEqual(base64.b64decode(completions[0]["result_base64"]), PNG)
        self.assertEqual(completions[0]["lease_token"], job["lease_token"])
        self.assertEqual(Path(job["artifact_path"]).read_bytes(), original)

    def test_failed_generation_is_failed_once_then_worker_goes_offline(self):
        state, job, _ = self.make_job()
        calls = []

        def call(state, action, body):
            calls.append(action)
            return {"job": job} if action == "next" else {}

        runner = Mock(side_effect=WorkerError("No native image tool"))
        worker = Worker(state, ["unused"], call=call, runner=runner)
        self.assertEqual(worker.run(check_auth=False), 2)
        self.assertEqual(runner.call_count, 1)
        self.assertEqual(calls, ["register", "next", "fail", "offline"])
        status = json.loads((state / "codex-worker.json").read_bytes())
        self.assertEqual(status["status"], "error")
        self.assertIn("No native image tool", status["error"])
        self.assertFalse(status["registered"])

    def test_mismatched_request_and_exhausted_lease_never_start_generator(self):
        state, job, _ = self.make_job()
        runner = Mock()
        worker = Worker(state, ["unused"], runner=runner)
        request = Path(job["request_path"])
        original = request.read_bytes()
        request.write_text("Substituted request", encoding="utf-8")
        with self.assertRaisesRegex(WorkerError, "does not match"):
            worker.handle_job(job)
        request.write_bytes(original)
        job["lease_until"] = time.time() + 10
        with self.assertRaisesRegex(WorkerError, "lease time"):
            worker.handle_job(job)
        runner.assert_not_called()

    def test_valid_other_creation_substituted_before_generation_is_rejected(self):
        state, job, _ = self.make_job()
        replacement = encode((Record("TITLE", ("Different creation",)),
            Record("ENTITY", ("boat", "object", "A red paper boat")),
            Record("REALIZE", ("image", "Photographic"))))
        Path(job["artifact_path"]).write_bytes(replacement)
        Path(job["request_path"]).write_text(realization_request(decode(replacement)), encoding="utf-8", newline="\n")
        runner = Mock()
        with self.assertRaisesRegex(WorkerError, "creation identity"):
            Worker(state, ["unused"], runner=runner).handle_job(job)
        runner.assert_not_called()

    def test_lost_heartbeat_cancels_generation_without_delivering_a_late_result(self):
        state, job, _ = self.make_job()
        calls = []
        registrations = 0

        def call(state, action, body):
            nonlocal registrations
            calls.append(action)
            if action == "register":
                registrations += 1
                if registrations > 1:
                    raise OSError("reader disconnected")
            return {"job": job} if action == "next" else {}

        def runner(*args, stop_event, **kwargs):
            self.assertTrue(stop_event.wait(2))
            return PNG

        worker = Worker(state, ["unused"], call=call, runner=runner, heartbeat_seconds=0.01)
        self.assertEqual(worker.run(check_auth=False), 2)
        self.assertNotIn("complete", calls)
        self.assertEqual(calls[-2:], ["fail", "offline"])
        status = json.loads((state / "codex-worker.json").read_bytes())
        self.assertFalse(status["registered"])
        self.assertIn("reader disconnected", status["error"])


if __name__ == "__main__":
    unittest.main()

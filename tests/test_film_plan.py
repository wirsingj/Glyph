"""Contract and timeline checks for the bounded, data-driven film adapter."""
import json
import math
import tempfile
from pathlib import Path
import unittest

from reader.film_plan import (
    FilmPlanError, MAX_PLAN_BYTES, load_plan, loads_plan, plan_json_schema,
    sample_plan, validate_plan,
)


def empty_stage():
    """Neutral fixture: no scene-specific story, action or scenery is implied."""
    return {
        "schema": "glyph-stage-plan-1", "title": "Two figures", "subtitle": "A bounded stage",
        "duration_seconds": 6, "fps": 20, "resolution": {"width": 640, "height": 360},
        "actors": [
            {"id": ident, "name": name, "kind": kind, "coat": coat, "skin": "#D7A27B",
             "hair": "#523A33", "ring_color": "#DDB36A", "wear_ring": False,
             "start_x": x, "facing": facing}
            for ident,name,kind,coat,x,facing in (
                ("a","Pip","dwarf","#A6533E",-1,"right"),
                ("b","Rowan","elf","#567F78",1,"left"))],
        "setting": {"wall": False, "herbs": False, "lanterns": False, "palette": {
            "sky": "#403C52", "hills": "#575467", "ground": "#7C746B",
            "path": "#9C8A74", "wall": "#777080", "foliage": "#6F8876", "lantern": "#DDB478"}},
        "camera": [{"time": 0, "x": 0, "look_height": 1.8, "scale": 11}],
        "events": [],
    }


class FilmPlanTests(unittest.TestCase):
    def test_empty_events_do_not_supply_a_story_or_motion(self):
        plan = validate_plan(empty_stage())
        for second in (0, 1, 3, 5.9, 6):
            sampled = sample_plan(plan, second)
            self.assertEqual(sampled["events"], [])
            self.assertEqual(sampled["actors"]["a"], {"x": -1, "facing": "right", "walk": 0.0})
            self.assertEqual(sampled["actors"]["b"], {"x": 1, "facing": "left", "walk": 0.0})
            self.assertEqual(sampled["camera"], plan["camera"][0])

    def test_event_order_comes_from_data_not_ceremony_template(self):
        plan = empty_stage()
        plan["events"] = [
            {"type": "spark", "start": 0, "end": .5, "x": -3, "z": 3, "size": .1, "color": "#FFEEDD"},
            {"type": "caption", "start": 1, "end": 2, "actor": "b", "text": "Look above the wall."},
            {"type": "move", "start": 3, "end": 5, "actor": "a", "to_x": -3, "walk": True},
        ]
        plan = validate_plan(plan)
        self.assertEqual([e["type"] for e in sample_plan(plan, .25)["events"]], ["spark"])
        self.assertEqual([e["type"] for e in sample_plan(plan, 1.5)["events"]], ["caption"])
        self.assertEqual(sample_plan(plan, 2.5)["events"], [])
        halfway = sample_plan(plan, 4)["actors"]["a"]
        self.assertAlmostEqual(halfway["x"], -2)
        self.assertEqual(halfway["facing"], "left")
        self.assertGreater(halfway["walk"], 0)
        self.assertEqual(sample_plan(plan, 5.9)["actors"]["a"]["x"], -3)
        self.assertEqual(sample_plan(plan, 5.9)["actors"]["a"]["walk"], 0)

    def test_movements_continue_from_previous_endpoint(self):
        plan = empty_stage()
        plan["events"] = [
            {"type": "move", "start": 0, "end": 2, "actor": "a", "to_x": 1, "walk": False},
            {"type": "move", "start": 3, "end": 5, "actor": "a", "to_x": 3, "walk": True},
        ]
        plan = validate_plan(plan)
        self.assertEqual(sample_plan(plan, 4)["actors"]["a"]["x"], 2)
        self.assertEqual(sample_plan(plan, 1)["actors"]["a"]["walk"], 0)

    def test_optional_contacts_and_hold_have_only_explicit_intervals(self):
        plan = empty_stage()
        plan["events"] = [
            {"type": "hold", "start": .5, "end": 5.5, "actors": ["a", "b"], "hands": "inner"},
            {"type": "kiss", "start": 1, "end": 2, "actors": ["a", "b"]},
            {"type": "forehead", "start": 3, "end": 4, "actors": ["a", "b"]},
            {"type": "lean", "start": 4.5, "end": 5.5, "actor": "a", "dx": .2, "dz": -.1, "tilt": .1},
        ]
        plan = validate_plan(plan)
        self.assertEqual([e["type"] for e in sample_plan(plan, 1.5)["events"]], ["hold", "kiss"])
        self.assertEqual([e["type"] for e in sample_plan(plan, 3.5)["events"]], ["hold", "forehead"])
        self.assertEqual(sample_plan(plan, 5.75)["events"], [])

    def test_camera_motion_is_explicit(self):
        plan = empty_stage()
        plan["camera"].append({"time": 4, "x": 1, "look_height": 2.2, "scale": 9})
        camera = sample_plan(validate_plan(plan), 2)["camera"]
        self.assertAlmostEqual(camera["scale"], 10)
        self.assertAlmostEqual(camera["x"], .5)
        self.assertAlmostEqual(camera["look_height"], 2)

    def test_explicit_facing_overrides_only_its_interval(self):
        plan = empty_stage()
        plan["events"] = [
            {"type": "move", "start": 0, "end": 2, "actor": "a", "to_x": -3, "walk": True},
            {"type": "face", "start": .5, "end": 1.5, "actor": "a", "direction": "right"},
        ]
        plan = validate_plan(plan)
        self.assertEqual(sample_plan(plan, .25)["actors"]["a"]["facing"], "left")
        self.assertEqual(sample_plan(plan, 1)["actors"]["a"]["facing"], "right")
        self.assertEqual(sample_plan(plan, 1.5)["actors"]["a"]["facing"], "left")
        self.assertEqual(sample_plan(plan, 5)["actors"]["a"]["facing"], "left")

    def test_facing_conflicts_with_other_orientation_controls(self):
        for second in (
            {"type": "face", "start": 2, "end": 4, "actor": "a", "direction": "left"},
            {"type": "forehead", "start": 2, "end": 4, "actors": ["a", "b"]},
            {"type": "kiss", "start": 2, "end": 4, "actors": ["a", "b"]},
        ):
            plan = empty_stage()
            plan["events"] = [{"type": "face", "start": 1, "end": 3, "actor": "a", "direction": "right"}, second]
            with self.subTest(second=second["type"]), self.assertRaises(FilmPlanError):
                validate_plan(plan)

    def test_ring_anchor_requires_actual_rings_and_exclusive_spark_resource(self):
        plan = empty_stage()
        anchor = {"type": "spark_between_rings", "start": 1, "end": 1.5,
                  "actors": ["a", "b"], "size": .05, "color": "#FFF0BB"}
        plan["events"] = [anchor]
        with self.assertRaises(FilmPlanError):
            validate_plan(plan)
        for actor in plan["actors"]:
            actor["wear_ring"] = True
        validated = validate_plan(plan)
        self.assertEqual(sample_plan(validated, .9)["events"], [])
        self.assertEqual(sample_plan(validated, 1.2)["events"][0]["type"], "spark_between_rings")
        self.assertEqual(sample_plan(validated, 1.5)["events"], [])
        plan["events"].append({"type": "spark", "start": 1.25, "end": 1.75,
                              "x": 0, "z": 1, "size": .05, "color": "#FFF0BB"})
        with self.assertRaises(FilmPlanError):
            validate_plan(plan)

    def test_terminal_hold_keeps_connection_until_final_rendered_frame(self):
        plan = empty_stage()
        plan["events"] = [{"type": "hold", "start": 1, "end": 6, "actors": ["a", "b"], "hands": "both"}]
        last_frame_time = 6-1/plan["fps"]
        held = sample_plan(validate_plan(plan), last_frame_time)["events"][0]
        self.assertEqual(held["inner_amount"], 1)
        self.assertEqual(held["outer_amount"], 1)
        plan["events"][0]["end"] = 5
        releasing = sample_plan(validate_plan(plan), 4.95)["events"][0]
        self.assertLess(releasing["inner_amount"], .1)
        self.assertEqual(sample_plan(plan, 5)["events"], [])

    def test_inner_hold_is_established_at_declared_start_without_preroll(self):
        # The native opener scene requires contact from t=2, not reaching for
        # contact after t=2. Check aligned and between-frame onset boundaries.
        for start in (0, 2, 2.01):
            plan = empty_stage()
            plan["events"] = [{"type": "hold", "start": start, "end": 6,
                               "actors": ["a", "b"], "hands": "inner"}]
            plan = validate_plan(plan)
            with self.subTest(start=start):
                if start:
                    self.assertEqual(sample_plan(plan, start-.001)["events"], [])
                self.assertEqual(sample_plan(plan, start)["events"][0]["inner_amount"], 1)
                for frame in range(math.ceil(start*plan["fps"]), 6*plan["fps"]):
                    held = sample_plan(plan, frame/plan["fps"])["events"][0]
                    self.assertEqual(held["inner_amount"], 1)
                    self.assertEqual(held["outer_amount"], 0)
                self.assertEqual(sample_plan(plan, 6)["events"], [])

    def test_inner_onset_fix_preserves_outer_entrance_and_early_release(self):
        plan = empty_stage()
        plan["events"] = [{"type": "hold", "start": 1, "end": 5,
                           "actors": ["a", "b"], "hands": "both"}]
        plan = validate_plan(plan)
        onset = sample_plan(plan, 1)["events"][0]
        self.assertEqual(onset["inner_amount"], 1)
        self.assertEqual(onset["outer_amount"], 0)
        entering = sample_plan(plan, 1.15)["events"][0]
        self.assertEqual(entering["inner_amount"], 1)
        self.assertGreater(entering["outer_amount"], 0)
        self.assertLess(entering["outer_amount"], 1)
        released = sample_plan(plan, 4.95)["events"][0]
        self.assertLess(released["inner_amount"], .1)
        self.assertLess(released["outer_amount"], .1)
        self.assertEqual(sample_plan(plan, 5)["events"], [])

    def test_sparks_reject_intervals_with_no_positive_scale_rendered_frame(self):
        # Between frames, onset-only, and film-cut cases are different failures.
        for kind in ("spark", "spark_between_rings"):
            for start, end in ((1.01, 1.02), (1, 1.05), (0, .05),
                               (5.95, 6), (5.99, 6)):
                plan = empty_stage()
                for actor in plan["actors"]:
                    actor["wear_ring"] = True
                event = {"type": kind, "start": start, "end": end,
                         "size": .05, "color": "#FFF0BB"}
                event.update({"actors": ["a", "b"]} if kind == "spark_between_rings"
                             else {"x": 0, "z": 1})
                plan["events"] = [event]
                with self.subTest(kind=kind, start=start, end=end), self.assertRaisesRegex(
                        FilmPlanError, "rendered frame with positive scale"):
                    validate_plan(plan)

    def test_sparks_preserve_short_visible_intervals_at_the_selected_frame_rate(self):
        # The tiny intervals deliberately rule out a minimum-duration shortcut.
        cases = ((1, 1.25, 20, 21), (.049, .051, 20, 1),
                 (.075, .09, 12, 1), (.03, .04, 30, 1),
                 (5.949, 5.951, 20, 119))
        for kind in ("spark", "spark_between_rings"):
            for start, end, fps, frame in cases:
                plan = empty_stage()
                plan["fps"] = fps
                for actor in plan["actors"]:
                    actor["wear_ring"] = True
                event = {"type": kind, "start": start, "end": end,
                         "size": .05, "color": "#FFF0BB"}
                event.update({"actors": ["a", "b"]} if kind == "spark_between_rings"
                             else {"x": 0, "z": 1})
                plan["events"] = [event]
                with self.subTest(kind=kind, start=start, end=end, fps=fps):
                    validated = validate_plan(plan)
                    time = frame/fps
                    sampled = sample_plan(validated, time)["events"][0]
                    scale = sampled["size"] * math.sin(
                        math.pi * (time-sampled["start"])/(sampled["end"]-sampled["start"]))
                    self.assertGreater(scale, 0)
                    self.assertEqual(validated["events"], plan["events"])

    def test_adjacent_hold_modes_keep_common_hands_connected(self):
        plan = empty_stage()
        plan["events"] = [
            {"type": "hold", "start": 1, "end": 3, "actors": ["a", "b"], "hands": "both"},
            {"type": "hold", "start": 3, "end": 6, "actors": ["b", "a"], "hands": "inner"},
        ]
        plan = validate_plan(plan)
        for second in (2.9, 2.99, 3, 3.01, 5.95):
            with self.subTest(second=second):
                self.assertEqual(sample_plan(plan, second)["events"][0]["inner_amount"], 1)
        self.assertLess(sample_plan(plan, 2.99)["events"][0]["outer_amount"], .1)
        self.assertEqual(sample_plan(plan, 3)["events"][0]["outer_amount"], 0)
        plan["events"][0]["hands"] = "inner"
        plan["events"][1]["hands"] = "both"
        self.assertEqual(sample_plan(plan, 3)["events"][0]["inner_amount"], 1)
        self.assertEqual(sample_plan(plan, 3)["events"][0]["outer_amount"], 0)
        self.assertEqual(sample_plan(plan, 3.4)["events"][0]["outer_amount"], 1)

    def test_a_gap_between_holds_is_not_silently_joined(self):
        plan = empty_stage()
        plan["events"] = [
            {"type": "hold", "start": 1, "end": 2.5, "actors": ["a", "b"], "hands": "both"},
            {"type": "hold", "start": 3, "end": 6, "actors": ["a", "b"], "hands": "inner"},
        ]
        plan = validate_plan(plan)
        self.assertLess(sample_plan(plan, 2.45)["events"][0]["inner_amount"], .1)
        self.assertEqual(sample_plan(plan, 2.75)["events"], [])
        self.assertEqual(sample_plan(plan, 2.999)["events"], [])
        # The gap remains empty; renewed contact starts at its own boundary.
        self.assertEqual(sample_plan(plan, 3)["events"][0]["inner_amount"], 1)

    def test_unknown_fields_and_external_or_executable_payloads_rejected(self):
        bad = ["https://example.test/asset", "C:\\temp\\script.py", "../script.py", "/tmp/script.py",
               "data:text/plain,payload", "javascript:run()", "os.system('anything')",
               "`python script.py`", "<script>run()</script>", "__import__('os')", "$(run)"]
        for payload in bad:
            with self.subTest(payload=payload):
                plan = empty_stage()
                plan["title"] = payload
                with self.assertRaises(FilmPlanError):
                    validate_plan(plan)
        for target in ("root", "actor", "setting", "camera", "event"):
            plan = empty_stage()
            plan["events"] = [{"type": "caption", "start": 0, "end": 1, "actor": "a", "text": "Hello"}]
            node = {"root": plan, "actor": plan["actors"][0], "setting": plan["setting"],
                    "camera": plan["camera"][0], "event": plan["events"][0]}[target]
            node["script"] = "run()"
            with self.subTest(target=target), self.assertRaises(FilmPlanError):
                validate_plan(plan)

    def test_finite_bounds_boolean_and_h264_dimensions(self):
        for bad in (True, float("nan"), float("inf"), -math.inf, 10**1000, 0, 31, 2.001):
            plan = empty_stage()
            plan["duration_seconds"] = bad
            with self.subTest(value=str(bad)[:20]), self.assertRaises(FilmPlanError):
                validate_plan(plan)
        for field,bad in (("fps", 20.5), ("fps", False)):
            plan = empty_stage()
            plan[field] = bad
            with self.assertRaises(FilmPlanError):
                validate_plan(plan)
        plan = empty_stage()
        plan["resolution"]["width"] = 641
        with self.assertRaises(FilmPlanError):
            validate_plan(plan)

    def test_cast_references_and_pairs_rejected(self):
        plan = empty_stage()
        plan["actors"][1]["id"] = "a"
        with self.assertRaises(FilmPlanError):
            validate_plan(plan)
        for pair in (["a","a"], ["a","c"], ["a",{}]):
            plan = empty_stage()
            plan["events"] = [{"type": "kiss", "start": 1, "end": 2, "actors": pair}]
            with self.subTest(pair=pair), self.assertRaises(FilmPlanError):
                validate_plan(plan)

    def test_temporal_conflicts_rejected(self):
        cases = [
            [{"type": "caption", "start": 2, "end": 1, "actor": "a", "text": "Hello"}],
            [{"type": "caption", "start": 5, "end": 7, "actor": "a", "text": "Hello"}],
            [{"type": "kiss", "start": 1, "end": 3, "actors": ["a","b"]},
             {"type": "lean", "start": 2, "end": 4, "actor": "a", "dx": 0, "dz": 0, "tilt": 0}],
            [{"type": "move", "start": 1, "end": 3, "actor": "a", "to_x": 1, "walk": True},
             {"type": "move", "start": 2, "end": 4, "actor": "a", "to_x": 2, "walk": True}],
            [{"type": "spark", "start": 0, "end": 3, "x": 0, "z": 1, "size": .1, "color": "#FFFFFF"}],
        ]
        for events in cases:
            plan = empty_stage()
            plan["events"] = events
            with self.subTest(events=events), self.assertRaises(FilmPlanError):
                validate_plan(plan)

    def test_data_limits_and_duplicate_json_keys(self):
        with self.assertRaises(FilmPlanError):
            loads_plan(b" "*(MAX_PLAN_BYTES+1))
        with self.assertRaises(FilmPlanError):
            loads_plan('{"schema":"first","schema":"second"}')
        with self.assertRaises(FilmPlanError):
            loads_plan('{"duration_seconds":NaN}')
        plan = empty_stage()
        plan["title"] = "x"*101
        with self.assertRaises(FilmPlanError):
            validate_plan(plan)
        plan = empty_stage()
        plan["events"] = [{}]*65
        with self.assertRaises(FilmPlanError):
            validate_plan(plan)

    def test_export_and_validation_do_not_mutate_or_share_caller_data(self):
        original = empty_stage()
        validated = validate_plan(original)
        validated["actors"][0]["name"] = "Changed"
        self.assertEqual(original["actors"][0]["name"], "Pip")
        schema = plan_json_schema()
        schema["properties"].clear()
        self.assertIn("events", plan_json_schema()["properties"])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"plan.json"
            path.write_text(json.dumps(original), encoding="utf-8")
            self.assertEqual(load_plan(path), original)


if __name__ == "__main__":
    unittest.main()

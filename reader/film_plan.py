"""Strict data-only contract for the limited two-puppet stage adapter.

This is a rendering vocabulary, not a story template: no action is required.
It supports dwarf/elf puppets, silent captions, a small stage and explicit events.
The JSON schema is suitable for a CLI planner; validate_plan adds timeline rules.
"""
from __future__ import annotations

import copy
import json
import math
import re
from pathlib import Path

MAX_PLAN_BYTES = 65536
SCHEMA_ID = "glyph-stage-plan-1"


class FilmPlanError(ValueError):
    """A plan is outside the trusted renderer's finite data vocabulary."""


def _object(properties):
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}


def _number(low, high, integer=False):
    return {"type": "integer" if integer else "number", "minimum": low, "maximum": high}


def _text(length):
    return {"type": "string", "maxLength": length,
            "description": "Literal display text only; no URLs, paths, markup or executable payloads."}


_COLOR = {"type": "string", "pattern": r"^#[0-9A-Fa-f]{6}$"}
_ACTOR = {"type": "string", "enum": ["a", "b"]}
_PAIR = {"type": "array", "items": _ACTOR, "minItems": 2, "maxItems": 2,
         "uniqueItems": True}


def _event(kind, fields):
    return _object({"type": {"const": kind}, "start": _number(0, 30),
                    "end": _number(0, 30), **fields})


PLAN_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Bounded two-puppet stage plan",
    **_object({
        "schema": {"const": SCHEMA_ID},
        "title": _text(100), "subtitle": _text(100),
        "duration_seconds": _number(2, 30), "fps": _number(12, 30, True),
        "resolution": _object({"width": _number(320, 1280, True),
                               "height": _number(180, 720, True)}),
        "actors": {"type": "array", "minItems": 2, "maxItems": 2, "items": _object({
            "id": _ACTOR, "name": _text(40), "kind": {"enum": ["dwarf", "elf"]},
            "coat": _COLOR, "skin": _COLOR, "hair": _COLOR, "ring_color": _COLOR,
            "wear_ring": {"type": "boolean"}, "start_x": _number(-4.5, 4.5),
            "facing": {"enum": ["left", "right"]}})},
        "setting": _object({"wall": {"type": "boolean"}, "herbs": {"type": "boolean"},
            "lanterns": {"type": "boolean"}, "palette": _object({
                key: _COLOR for key in ("sky", "hills", "ground", "path", "wall", "foliage", "lantern")})}),
        "camera": {"type": "array", "minItems": 1, "maxItems": 8, "items": _object({
            "time": _number(0, 30), "x": _number(-2, 2), "look_height": _number(1, 3),
            "scale": _number(8, 15)})},
        "events": {"type": "array", "maxItems": 64, "items": {"oneOf": [
            _event("move", {"actor": _ACTOR, "to_x": _number(-4.5, 4.5), "walk": {"type": "boolean"}}),
            _event("face", {"actor": _ACTOR, "direction": {"enum": ["left", "right"]}}),
            _event("hold", {"actors": _PAIR, "hands": {"enum": ["inner", "both"]}}),
            _event("caption", {"actor": _ACTOR, "text": _text(160)}),
            _event("lean", {"actor": _ACTOR, "dx": _number(-.8, .8),
                            "dz": _number(-.8, .4), "tilt": _number(-.7, .7)}),
            _event("forehead", {"actors": _PAIR}),
            _event("kiss", {"actors": _PAIR}),
            _event("spark", {"x": _number(-4.5, 4.5), "z": _number(.2, 4),
                             "size": _number(.02, .15), "color": _COLOR}),
            _event("spark_between_rings", {"actors": _PAIR, "size": _number(.02, .15), "color": _COLOR}),
        ]}},
    }),
}


def plan_json_schema():
    """Return an independent schema object for a planner's structured output."""
    return copy.deepcopy(PLAN_SCHEMA)


def _check(value, schema, path="plan"):
    if "oneOf" in schema:
        choices = schema["oneOf"]
        if isinstance(value, dict):
            choices = [item for item in choices if item["properties"]["type"]["const"] == value.get("type")]
        if len(choices) != 1:
            raise FilmPlanError(f"{path}: unknown event type")
        return _check(value, choices[0], path)
    kind = schema.get("type")
    checks = {"object": lambda: type(value) is dict, "array": lambda: type(value) is list,
              "string": lambda: type(value) is str, "boolean": lambda: type(value) is bool,
              "integer": lambda: type(value) is int,
              "number": lambda: type(value) is int or (type(value) is float and math.isfinite(value))}
    if kind and not checks[kind]():
        raise FilmPlanError(f"{path}: expected {kind}")
    if "const" in schema and value != schema["const"]:
        raise FilmPlanError(f"{path}: unsupported value")
    if "enum" in schema and value not in schema["enum"]:
        raise FilmPlanError(f"{path}: unsupported value")
    if kind in ("integer", "number") and not schema["minimum"] <= value <= schema["maximum"]:
        raise FilmPlanError(f"{path}: number outside permitted bounds")
    if kind == "object":
        if set(value) != set(schema["properties"]):
            raise FilmPlanError(f"{path}: unknown or missing fields")
        for key, child in schema["properties"].items():
            _check(value[key], child, f"{path}.{key}")
    if kind == "array":
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", 64):
            raise FilmPlanError(f"{path}: item count outside permitted bounds")
        for index, item in enumerate(value):
            _check(item, schema["items"], f"{path}[{index}]")
        if schema.get("uniqueItems") and len(set(value)) != len(value):
            raise FilmPlanError(f"{path}: duplicate cast references")
    if kind == "string":
        if len(value) > schema.get("maxLength", 256):
            raise FilmPlanError(f"{path}: text too long")
        if "pattern" in schema and not re.fullmatch(schema["pattern"], value):
            raise FilmPlanError(f"{path}: invalid color")
        if "maxLength" in schema:
            _plain_text(value, path)


def _plain_text(value, path):
    # Text is never executed; reject external references/code-shaped payloads too.
    forbidden = (r"(?:[a-z][a-z0-9+.-]*://|\b(?:file|data|javascript|mailto):|www\.|[a-z]:[\\/]|\\\\|(?:^|\s)/[\w.]+/)",
                 r"(?:\.\.[\\/]|`|<[^>]*>|\$\(|__import__|\b(?:exec|eval)\s*\(|\bimport\s+\w|\b(?:os|subprocess)\s*\.)")
    if any(re.search(pattern, value, re.I) for pattern in forbidden):
        raise FilmPlanError(f"{path}: external reference or executable-shaped text is not supported")
    if any(ord(c) < 32 and c != "\n" for c in value) or value.count("\n") > 2:
        raise FilmPlanError(f"{path}: unsupported control character or excessive lines")


def validate_plan(value):
    """Validate strict fields, finite bounds and nonconflicting temporal resources.

    Return a deep copy. No default event, setting or story content is inserted.
    """
    _check(value, PLAN_SCHEMA)
    if {a["id"] for a in value["actors"]} != {"a", "b"}:
        raise FilmPlanError("actors must declare a and b exactly once")
    duration = value["duration_seconds"]
    frames = duration*value["fps"]
    if not math.isclose(frames, round(frames), rel_tol=0, abs_tol=1e-8):
        raise FilmPlanError("duration must span a whole number of frames")
    if any(n % 2 for n in value["resolution"].values()):
        raise FilmPlanError("video dimensions must be even for H.264")
    previous = -1
    for key in value["camera"]:
        if key["time"] <= previous or key["time"] > duration:
            raise FilmPlanError("camera keyframes must increase within the film")
        previous = key["time"]
    if value["camera"][0]["time"] != 0:
        raise FilmPlanError("camera must explicitly start at time zero")
    resources = {}
    actors = {actor["id"]:actor for actor in value["actors"]}
    previous = -1
    for event in value["events"]:
        start, end, kind = event["start"], event["end"], event["type"]
        if not 0 <= start < end <= duration or start < previous:
            raise FilmPlanError("events must be start-ordered and within the film")
        previous = start
        if kind in ("spark", "spark_between_rings"):
            if end-start > 2:
                raise FilmPlanError("a spark event is limited to two seconds")
            # The renderer samples frame/fps for frame 0 through count-1.
            # Scale is zero at onset, and the event excludes its ending.
            if not any(start < frame/value["fps"] < end for frame in range(round(frames))):
                raise FilmPlanError("a spark event needs a rendered frame with positive scale")
        if kind == "spark_between_rings" and not all(actors[ident]["wear_ring"] for ident in event["actors"]):
            raise FilmPlanError("a ring-anchored spark requires both actors to wear rings")
        keys = [kind]
        if kind == "move":
            keys = ["move:" + event["actor"]]
        elif kind == "face":
            keys = ["face:" + event["actor"]]
        elif kind == "lean":
            keys = ["head:" + event["actor"]]
        elif kind in ("forehead", "kiss"):
            keys = [resource + actor for actor in event["actors"] for resource in ("head:", "face:")]
        elif kind in ("spark", "spark_between_rings"):
            keys = ["spark"]
        for key in keys:
            if resources.get(key, -1) > start:
                raise FilmPlanError(f"overlapping {key} events are ambiguous")
            resources[key] = end
    try:
        size = len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8"))
    except (ValueError, TypeError, OverflowError) as exc:
        raise FilmPlanError("plan is not finite JSON data") from exc
    if size > MAX_PLAN_BYTES:
        raise FilmPlanError("plan exceeds byte limit")
    return copy.deepcopy(value)


def loads_plan(raw):
    """Read bounded UTF-8 JSON, rejecting duplicate keys and nonfinite constants."""
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    if not isinstance(raw, bytes) or len(raw) > MAX_PLAN_BYTES:
        raise FilmPlanError("plan exceeds byte limit or is not bytes/text")
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise FilmPlanError("duplicate JSON field")
            result[key] = value
        return result
    def constant(_):
        raise FilmPlanError("nonfinite JSON number")
    try:
        value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=pairs, parse_constant=constant)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise FilmPlanError("invalid UTF-8 JSON plan") from exc
    return validate_plan(value)


def load_plan(path):
    with Path(path).open("rb") as stream:
        return loads_plan(stream.read(MAX_PLAN_BYTES + 1))


def smooth(start, end, time):
    amount = min(1, max(0, (time-start)/(end-start)))
    return amount*amount*(3-2*amount)


def envelope(event, time):
    if not event["start"] <= time < event["end"]:
        return 0.0
    fade = min(.35, (event["end"]-event["start"])/3)
    return smooth(event["start"], event["start"]+fade, time) * (1-smooth(event["end"]-fade, event["end"], time))


def hold_amounts(plan, event, time):
    """Establish inner contact at the declared start, preserving joined holds.

    An earlier end or an actual gap still releases. Only declared hold intervals
    participate; no hold is inferred from a caption, contact or relationship.
    Adding/removing outer hands retains its existing transition envelope.
    """
    if not event["start"] <= time < event["end"]:
        return {"inner_amount": 0.0, "outer_amount": 0.0}
    related = [item for item in plan["events"] if item["type"] == "hold"
               and set(item["actors"]) == set(event["actors"])]
    previous = next((item for item in related if item["end"] == event["start"]), None)
    following = next((item for item in related if item["start"] == event["end"]), None)
    at_cut = event["end"] == plan["duration_seconds"]
    fade = min(.35, (event["end"]-event["start"])/3)
    entering = smooth(event["start"], event["start"]+fade, time)
    leaving = 1-smooth(event["end"]-fade, event["end"], time)
    # A hold begins in contact; its start is not an undeclared reaching phase.
    inner = 1 if following or at_cut else leaving
    outer = 0.0
    if event["hands"] == "both":
        outer = (1 if previous and previous["hands"] == "both" else entering) * (
            1 if at_cut or (following and following["hands"] == "both") else leaving)
    return {"inner_amount": inner, "outer_amount": outer}


def sample_plan(plan, time):
    """Sample validated data only; absence of an event yields no corresponding cue."""
    time = min(plan["duration_seconds"], max(0, time))
    poses = {a["id"]: {"x": a["start_x"], "facing": a["facing"], "walk": 0.0} for a in plan["actors"]}
    for event in plan["events"]:
        if event["type"] != "move" or time < event["start"]:
            continue
        pose = poses[event["actor"]]
        start_x = pose["x"]
        amount = smooth(event["start"], event["end"], time)
        pose["x"] = start_x + (event["to_x"]-start_x)*amount
        if event["to_x"] != start_x:
            pose["facing"] = "right" if event["to_x"] > start_x else "left"
            if event["walk"] and time < event["end"]:
                pose["walk"] = envelope(event, time)
    camera = dict(plan["camera"][0])
    for following in plan["camera"][1:]:
        if time >= following["time"]:
            camera = dict(following)
            continue
        amount = smooth(camera["time"], following["time"], time)
        camera = {key: camera[key]+(following[key]-camera[key])*amount for key in camera}
        break
    active = [dict(event, amount=envelope(event, time)) for event in plan["events"]
              if event["type"] != "move" and event["start"] <= time < event["end"]]
    for event in active:
        if event["type"] == "face":
            poses[event["actor"]]["facing"] = event["direction"]
        elif event["type"] == "hold":
            event.update(hold_amounts(plan, event, time))
    return {"time": time, "actors": poses, "camera": camera, "events": active}

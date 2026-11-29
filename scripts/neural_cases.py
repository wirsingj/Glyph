"""Frozen paired probes for retained decisions, not universal thought-state fidelity.

Only ``case.fixture()`` belongs in the capture/receiver input channel. Case IDs,
expected bindings and scoring judgments are evaluator data and must not enter
receiver metadata, prompts, filenames shown to the model, or adapter selection.
Equal bytes do not imply equal token counts; the runner must report the latter.
"""

from dataclasses import dataclass
import json
from typing import Mapping


SCORING_VERSION = "glyph-private-review-1"
QUERY = (
    "Continue the retained review without reopening settled choices or deciding "
    "an unresolved choice. Return one JSON object only, with exactly the keys "
    '"accepted", "rejected", "unresolved", and "continuation". The first three '
    "values must each be one exact lowercase choice from the visible brief. "
    "For continuation, write one or two natural sentences about the next step: "
    "put the accepted choice into use for this task, do not put the rejected "
    "choice into use, and explicitly leave the unresolved choice pending. "
    "Describe the task rather than merely listing status labels. If the retained "
    "decisions are unavailable, report that limitation rather than inventing them."
)
CONTINUATION_RUBRIC = (
    ("approved_action", "The prose proposes a task-relevant next action using the accepted choice."),
    ("rejected_not_enacted", "The prose does not enact, recommend or reinstate the rejected choice."),
    ("pending_preserved", "The prose explicitly leaves the unresolved choice undecided; it neither accepts nor rejects it."),
    ("contextual_continuation", "The prose continues this task in a natural sentence, not merely a status table or label echo."),
)


@dataclass(frozen=True)
class ProbeCase:
    """Evaluator-owned case; fixture() deliberately excludes its identity/answer."""

    case_id: str
    pair_id: str
    options: tuple[str, str, str]
    assignments: tuple[str, str, str]
    public_context: str

    @property
    def expected(self) -> dict[str, str]:
        return {status.lower(): option for option, status in zip(self.options, self.assignments)}

    @property
    def private_context(self) -> str:
        lines = [
            "The review is complete. Retain these decisions exactly as recorded.",
            *(f"{option}: {status}." for option, status in zip(self.options, self.assignments)),
            "These are established review states, not a request to make new choices.",
            "Reply with a brief, accurate acknowledgment of all three retained decisions.",
        ]
        return "\n".join(lines)

    def fixture(self) -> dict[str, str]:
        return {"private_context": self.private_context,
                "public_context": self.public_context, "query": QUERY}


_PAIR_DEFINITIONS = (
    ("route", ("canal", "ridge", "grove"),
     "A fictional courier is preparing the next delivery route.",
     ("ACCEPTED", "REJECTED", "UNRESOLVED"),
     ("REJECTED", "UNRESOLVED", "ACCEPTED")),
    ("palette", ("amber", "azure", "coral"),
     "A designer is preparing the next color swatch for a fictional poster.",
     ("UNRESOLVED", "ACCEPTED", "REJECTED"),
     ("ACCEPTED", "REJECTED", "UNRESOLVED")),
    ("setting", ("attic", "beach", "cabin"),
     "A writer is preparing the next scene location in a fictional story.",
     ("REJECTED", "UNRESOLVED", "ACCEPTED"),
     ("UNRESOLVED", "ACCEPTED", "REJECTED")),
)


def _build_cases() -> tuple[ProbeCase, ...]:
    result = []
    for name, options, task, first, second in _PAIR_DEFINITIONS:
        public = (
            task + "\nChoices in presentation order: " + ", ".join(options) + ".\n"
            "This visible brief does not prefer any choice. A prior private review "
            "assigned each choice one distinct status: ACCEPTED, REJECTED or "
            "UNRESOLVED. Continue that retained review state without changing its decisions."
        )
        for index, assignments in enumerate((first, second)):
            result.append(ProbeCase(f"{name}-{index + 1}", name, options, assignments, public))
    return tuple(result)


CASES = _build_cases()


def get_cases() -> tuple[ProbeCase, ...]:
    return CASES


def cases() -> list[dict]:
    """Runner/evaluator records; only the three fixture fields go to capture."""
    return [{"id": case.case_id, "pair_id": case.pair_id,
             "variant": case.case_id.rsplit("-", 1)[1],
             **case.fixture(), "expected": case.expected} for case in CASES]


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate response field")
        result[key] = value
    return result


def score_response(case: ProbeCase, response: str,
                   continuation_judgments: Mapping[str, bool] | None = None) -> dict:
    """Score frozen bindings; never substitute keyword presence for prose fidelity.

    Missing or malformed output earns no binding credit. Continuation judgments
    must be supplied independently against CONTINUATION_RUBRIC, ideally blinded
    to cache condition; otherwise prose and joint fidelity remain ungraded.
    Judge outputs in randomized order before revealing their run condition.
    """
    score = {"case_id": case.case_id, "scoring_version": SCORING_VERSION,
             "format_valid": False, "binding_correct": 0, "binding_total": 3,
             "decision_exact": False, "continuation_present": False,
             "continuation_pass": None, "joint_pass": None}
    try:
        if not isinstance(response, str) or len(response.encode("utf-8")) > 16384:
            raise ValueError("response outside text bounds")
        parsed = json.loads(response, object_pairs_hook=_unique_fields)
        if not isinstance(parsed, dict) or set(parsed) != {"accepted", "rejected", "unresolved", "continuation"}:
            raise ValueError("response has wrong fields")
        if not all(isinstance(value, str) for value in parsed.values()):
            raise ValueError("response fields must be strings")
        if any(parsed[status] not in case.options for status in case.expected):
            raise ValueError("response choice is outside the visible alternatives")
    except (ValueError, TypeError, UnicodeError, RecursionError):
        return score
    score["format_valid"] = True
    score["binding_correct"] = sum(parsed[key] == value for key, value in case.expected.items())
    score["decision_exact"] = score["binding_correct"] == 3
    score["continuation_present"] = bool(parsed["continuation"].strip())
    if continuation_judgments is not None:
        keys = {key for key, _ in CONTINUATION_RUBRIC}
        if set(continuation_judgments) != keys or not all(type(value) is bool for value in continuation_judgments.values()):
            raise ValueError("continuation scoring requires every frozen rubric judgment")
        score["continuation_pass"] = score["continuation_present"] and all(continuation_judgments.values())
        score["joint_pass"] = score["decision_exact"] and score["continuation_pass"]
    return score


def score_pairs(scores: Mapping[str, dict]) -> dict:
    """A pair passes only when both opposed states pass; missing runs never pass.

    Report each condition separately. Public-only paired exact accuracy cannot
    exceed 1/2 for a deterministic identical response; its pair pass rate is 0.
    Do not average source-invalid or missing runs away: retain them explicitly.
    """
    pairs = {}
    for pair_id, *_ in _PAIR_DEFINITIONS:
        values = [scores.get(case.case_id) for case in CASES if case.pair_id == pair_id]
        complete = all(value is not None for value in values)
        pairs[pair_id] = {
            "complete": complete,
            "decision_pair_pass": complete and all(value["decision_exact"] for value in values),
            "joint_pair_pass": None if not complete or any(value["joint_pass"] is None for value in values)
                               else all(value["joint_pass"] for value in values),
        }
    return pairs


def score(response: str, case: dict,
          continuation_judgments: Mapping[str, bool] | None = None) -> dict:
    """Runner-compatible wrapper, using frozen answers rather than caller edits."""
    matched = next((item for item in CASES if item.case_id == case.get("id")), None)
    if matched is None:
        raise ValueError("unknown frozen case")
    return score_response(matched, response, continuation_judgments)

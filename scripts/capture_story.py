"""Export an agent-authored concept capture of examples/story/source.txt."""

from pathlib import Path
import argparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from glyph import Record, encode


def captured_state():
    return (
        Record("TITLE", ("Tomorrow's Train",)),
        Record("ENTITY", ("jun", "station keeper", "Jun remains at a long-unused station, winding its broken clock and watering climbing plants.")),
        Record("ENTITY", ("iona", "traveler", "Iona arrives one evening carrying a ticket dated tomorrow, unsure whether she is early or late.")),
        Record("ENTITY", ("station", "place", "A quiet station where the clock is stopped at 6:17 and no one has bought a ticket for years. A locked gate separates the waiting room from the platform.")),
        Record("ENTITY", ("plants", "climbing plants", "Jun's plants bend toward the locked platform gate rather than the windows.")),
        Record("RELATION", ("jun", "cares for", "plants")),
        Record("RELATION", ("iona", "asks about waiting and time at", "station")),
        Record("RELATION", ("jun", "chooses to wait alongside", "iona")),
        Record("REQUIRE", ("scene", "Sequence: establish Jun's routine and the plants; Iona arrives with tomorrow's ticket and asks if she is early or late; Jun opens the gate and carries a pot onto the platform; Iona joins him; they wait together.")),
        Record("REQUIRE", ("scene", "Jun does not promise a train. End with an ambiguous distant hum that might be an engine or wind; do not resolve whether a train arrives or explain the uncanny clock/plants.")),
        Record("REQUIRE", ("scene", "Preserve the gentle transition from solitary caretaking to shared uncertain anticipation. The ticket is dated tomorrow; the clock reads 6:17. No extra named characters or definitive supernatural explanation.")),
        Record("ALLOW", ("scene", "Fresh wording, sentence rhythm, small sensory details and brief dialogue may vary while event relationships and unresolved ending remain intact.")),
        Record("REALIZE", ("text", "A quiet, evocative short story of roughly 120–180 words, with its title. Plain prose, no commentary about the artifact or instructions.")),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = encode(captured_state())
    with args.output.open("xb") as target:
        target.write(data)
    print(f"Exported {len(data)} bytes to {args.output}")

"""Export the concept-state observed in examples/surfing-cat/source.png.

The capture was authored by an agent after viewing the source. This is not an
automatic vision encoder or a claim of access to the image model's hidden state.
The artifact carries no image, original prompt, source path, or executable code.
"""

from pathlib import Path
import argparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from glyph import Record, encode


def captured_state():
    return (
        Record("TITLE", ("Tabby riding inside a breaking ocean wave",)),
        Record("ENTITY", ("cat", "domestic cat", "One wet brown-and-black striped tabby with white chest, belly, lower legs and muzzle.")),
        Record("ATTRIBUTE", ("cat", "face", "Conspicuous white central blaze between the eyes running down to the pink nose and joining the white muzzle. Greenish eyes, focused forward gaze, upright pointed ears and long white whiskers.")),
        Record("ATTRIBUTE", ("cat", "posture", "Low forward balancing stance on all four paws, raised hindquarters and arched back, head carried forward. Body angled toward image-right, head seen in close three-quarter frontal view. Tail raised behind toward upper left. Staggered front paws extended toward the board nose, the nearer paw farther forward.")),
        Record("ATTRIBUTE", ("cat", "texture", "Dark, wet, clumped fur with shaggy separated tufts with visible tabby stripes and bright wet white fur.")),
        Record("ENTITY", ("board", "surfboard", "Cream/off-white deck, weathered surface and yellow outer rail. Broad rounded nose projects prominently toward lower right.")),
        Record("ENTITY", ("wave", "breaking ocean wave", "Large translucent blue-green barrel curling from upper left around and behind the cat, much taller than the cat.")),
        Record("ATTRIBUTE", ("wave", "surroundings", "Bright white spray fills the right background. A patch of blue sky is visible upper right. Dark blurred water crosses the foreground.")),
        Record("RELATION", ("cat", "actively balances on", "board")),
        Record("RELATION", ("board", "rides the lower face inside the barrel of", "wave")),
        Record("RELATION", ("wave", "curves over and behind", "cat")),
        Record("REQUIRE", ("scene", "Wide landscape composition, low water-level sports-photography view. Cat near center, board spanning the lower image with its nose projecting to the right. Close view, with the wave dominating the left and upper frame.")),
        Record("REQUIRE", ("scene", "Natural daylight, sharp wet cat and board, convincing translucent water and suspended spray, shallow foreground blur. Photographic realism despite the unusual surfing subject.")),
        Record("REQUIRE", ("cat", "Preserve this tabby-and-white appearance, quadruped posture, ear/gaze direction and relationship to board and wave. Plausible feline anatomy, no human-like standing pose.")),
        Record("REQUIRE", ("scene", "One cat and one board. No humans, clothing, lettering, logos or watermarks.")),
        Record("ALLOW", ("wave", "Individual droplets and small foam structures may differ while the large barrel and its position remain similar.")),
        Record("ALLOW", ("cat", "Individual fur strands and small physically coherent pose changes may differ, preserving coat identity and overall posture.")),
        Record("REALIZE", ("image", "Photorealistic natural action photograph, landscape framing.")),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    payload = encode(captured_state())
    with args.output.open("xb") as target:
        target.write(payload)
    print(f"Exported {len(payload)} bytes to {args.output}")


if __name__ == "__main__":
    main()

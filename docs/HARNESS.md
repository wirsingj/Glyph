<!-- yaiml-revision: 0.21.5926d4c0e75d0e9f -->
# Glyph round-trip harness

The user authorized a working experiment: create a realistic surfing cat, export `.glf`, import it and run it, then inspect whether the essence survives. This is the first implementation, not a declaration that the broad Glyph design is solved. PNG, MP4, TXT and conversation continuation are valid starting situations; the current execution target is the cat image.

## What the experiment must do

1. Generate and retain a source image as independent assessment evidence.
2. Capture a concept-state from the observed work: entities, distinguishing attributes, relationships, realization conditions and allowed variation. Supported interpretation is allowed; do not invent historical access to a model's hidden state.
3. Export an actual binary `.glf` artifact, then import its bytes through a bounded interpreter.
4. Derive the realization request from that imported state. Generate the candidate without supplying the original image or its original generation prompt. Keep the source reference available to assess the result, not secretly available to its renderer.
5. Compare source and candidate against criteria fixed before the candidate is generated. Report essence, particularity and uncertainty separately. A plausible new surfing cat is not automatically the same work.

The first artifact must make concept-state operational, not merely replay an embedded PNG. A compact semantic representation is a starting experiment, not evidence that a structured description or new binary envelope is sufficient for the final vision. A compatible agent can mediate the image-generation tool; record that dependency explicitly rather than imply a self-contained offline image generator.

## Four situations, one discipline

| Situation | Preserve for the stated use | Convincing failure | Independent reference |
| --- | --- | --- | --- |
| PNG: surfing cat | Photographic appearance, particular cat, pose, board, wave and their spatial relationships | Another attractive cat surfing, with changed identity or composition | Original image and source-grounded criteria |
| MP4: captured event | Identity, meaningful event order, timing and audiovisual relationships where present | Similar frames in the wrong sequence or sound detached from an action | Original sequence, not keyframes alone |
| TXT: essay | Wording where promised, argument, qualifications and unresolved ambiguity | Fluent prose silently drops an exception or reverses an objection | Original text and qualification/argument challenges |
| Conversation: continue a moment | Goals, accepted corrections, rejected alternatives, open questions and relevant recorded results | Plausible continuation revives a rejected premise or treats a proposal as settled | Relevant source turns and results; several next moves may be valid |

File-derived recovery, capture during creation and native authorship can each support claims according to their evidence. Producer access is not an entry requirement. These cases do not restrict Glyph to media; a later agent-only case must challenge that boundary.

## Assessment fixed before the first candidate

For the cat, the essence is a photograph-like domestic cat actively balancing on a surfboard on a much larger breaking ocean wave. Particularity additionally concerns the observed coat, posture, board appearance, viewing angle and composition. Observe the generated source and freeze its concrete distinctions before generating the candidate. Spray and individual droplets may vary; changing the animal, surfing relationship or photographic character fails even the essence claim.

Use model-assisted visual review and retain the images for human inspection. Do not convert a single pair into a fidelity percentage, cross-provider result or general reliability claim. Test malformed artifacts and unauthorized operation handling separately from semantic fidelity. No numerical image metric alone settles whether the work's essence survived.

## Initial interpreter

The Python 3.10+ standard-library implementation exposes `Record`, `encode`, `decode` and `realization_request` from `glyph`. It accepts typed TITLE, ENTITY, ATTRIBUTE, RELATION, REQUIRE, ALLOW and REALIZE records. These preserve explicit descriptions and relationships; natural-language predicates are not an enforced geometric model.

The experimental binary layout is `GLF\0`, version 1, payload length and SHA-256 digest, followed by a bounded count of typed records with length-prefixed UTF-8 fields. Limits are 1 MiB of payload, 4,096 records and 65,536 bytes per field. Integrity is not authenticity. Unknown operations, malformed structure, invalid references and unsupported capabilities are rejected. No shell or executable code is accepted from an artifact.

`python -m glyph inspect FILE.glf` displays imported state. `python -m glyph run FILE.glf --output REQUEST.txt` prepares its image-generation request; the command does not itself render an image. It caps input reads and creates output exclusively, preserving existing files. A compatible agent supplies that exact request to its image tool. No API key is needed for the built-in tool used in this experiment.

## Current execution status

The [source image](../examples/surfing-cat/source.png), [exact original prompt](../examples/surfing-cat/source-prompt.txt) and [frozen criteria](../examples/surfing-cat/CRITERIA.md) are retained. A separate visual reviewer corrected face-blaze, posture and fur descriptions before candidate generation. The capture is agent-authored from the observed image, not an automatic vision encoder.

The 22 importer/interpreter tests and five portable-reader tests pass. They cover malformed input, request sensitivity, file preservation and execution without a repository or installed packages. They do not test image fidelity. The [cat result record](../examples/surfing-cat/RESULTS.md) owns actual sizes, hashes and findings: a fresh recipient with only the 2,520-byte `.glf` and [portable reader](../examples/reader/OPEN.md) generated the first candidate without our source image or conversation. Visual assessment is separate from these execution checks.

The user requests a clickable reader: opening a creation or clicking its realization should request another appropriate realization. The receiving environment should discover connected agents' capabilities and use a preferred capable agent or a selector. A receiver still needs reader software and a renderer; no agent or provider is assumed universally available. Image, story text and five-second animation should share that opening discipline; animation generation is not currently available in this tool environment.

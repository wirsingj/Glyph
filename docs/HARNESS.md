<!-- yaiml-revision: 0.42.dbb1d759ef12f240 -->
# Glyph round-trip harness

The user authorized a working experiment: create a realistic surfing cat, export `.glf`, import it and run it, then inspect whether the essence survives. This is the first implementation, not a declaration that the broad Glyph design is solved. PNG, MP4, TXT and conversation continuation are valid starting situations. Cat-image, story-text and reviewed-writing continuation cases have run; the created, saved and shared output remains `.glf`.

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

The experimental header is exactly 41 bytes; multibyte integers are big-endian:

| Offset | Bytes | Meaning |
| --- | --- | --- |
| 0 | 4 | Magic `GLF\0` |
| 4 | 1 | Wire version: 1 for one form, 2 for multiple forms |
| 5 | 4 | Payload byte length |
| 9 | 32 | SHA-256 digest of payload |

The payload begins with a uint32 record count. Each record has a uint8 opcode, uint8 arity, then uint32 byte-length-prefixed UTF-8 fields. Limits are 1 MiB payload, 4,096 records and 65,536 bytes per field. This is a typed binary description graph containing natural-language meaning, not extracted neural bytecode or a YAIML payload. Integrity is not authenticity. Unknown operations, malformed structure and invalid references are rejected. Artifact content cannot select arbitrary executable code.

Several distinct REALIZE records in v2 declare ways to use the same state; the first is the default. The reader keeps the original bytes when changing form or saving. Old single-form encoding remains byte-identical. Decoding and re-encoding every accepted file is not a byte-preservation guarantee: an accepted v2 file with only one form canonically encodes as v1.

`python -m glyph inspect FILE.glf` displays imported state. `python -m glyph run FILE.glf --as text --output REQUEST.txt` prepares a declared form's request; omit `--as` for the default. This command does not generate media. It caps reads and creates output exclusively. A compatible agent supplies that exact request to its capability. No separate API key was needed for the built-in image tool or signed-in Codex worker used here.

## Current execution status

The [source image](../examples/surfing-cat/source.png), [exact original prompt](../examples/surfing-cat/source-prompt.txt) and [frozen criteria](../examples/surfing-cat/CRITERIA.md) are retained. A separate visual reviewer corrected face-blaze, posture and fur descriptions before candidate generation. The capture is agent-authored from the observed image, not an automatic vision encoder.

Run `python scripts/verify_project.py` for offline runtime checks with Node required and portable archive freshness. The current suite runs 536 tests: 532 pass and four platform/account-specific checks skip (three native symlink-creation checks and one POSIX FIFO test). Coverage includes parsing, forms, desktop/portable routing, claim ownership, stale views, receipt integrity, persisted-state validation, non-generating inspection/handoff, native packaging, single-executable extraction/recovery, typed readiness/recheck, exact form/profile compatibility, concurrent status reads, staged startup, queue persistence failures, contact timing, frozen experiments, work-state preservation, receiver/configuration boundaries and neural qualification/source closure. Mock integrations do not certify installed capabilities. The [four-kind opening assessment](OPENER_VALIDATION.md) separately supplies relocated native execution, fresh outputs and headless UI inspection. Tests do not establish semantic fidelity. The [cat result record](../examples/surfing-cat/RESULTS.md) and later realistic comparisons retain their source-grounded findings; historical portable archives remain distinct.

The [local reader](READER.md) supports fresh openings, declared forms and connected agents. Earlier image and [story](../examples/story/RESULTS.md) jobs completed through its UI. The reader guide owns setup and UI verification limits. The [bounded stage adapter](VIDEO_ADAPTER.md) has actual rendered controls, including an empty timeline that inserts no story. The separate [neural-state experiment](NEURAL_STATE_EXPERIMENT.md) now passes qualified full-state continuation across all three opposed pairs; reduced states retain some decisions without completing the task. The [real-world case pack](REAL_WORLD_CASES.md) includes the [completed Fiona comparison](FIONA_COMPARISON.md) and planned varied tests. [Fiona's apartment animation brief](../examples/fiona/BRIEF.md) remains a separate deferred idea.

A later local VotT experiment used one 11,485-byte v2 file for a fresh 353-word story and a 22-second silent animation. Both jobs preserved its SHA-256 `8cabb5c22a4c014f7c51313d06f7a1fbfe0f317ba776c578d57fad3bd346f8a9` and selected requests. Prose retained nine broad criteria while shifting a finer gesture order and carrying some staged detail into text. The first film failed relational checks; a second trial from the same file/request corrected ring placement, facing and hand continuity after receiver changes. Source media stayed withheld from generation. Captures are agent-authored descriptions, and the finite renderer supplies geometry and gestures. Campaign artifacts, frozen criteria, failed candidate and detailed comparisons remain local under ignored `.glyph-demos/`; this is neither a public campaign release nor universal state-capture evidence.

The [work-state profile](WORK_STATE.md) adds generic save/open for explicitly supplied writing and agent-work state. The [reviewed-writing comparison](WRITING_COMPARISON.md) tests opposed decisions over the same draft. The [real-work comparison](AGENT_WORK_COMPARISON.md) adds actual checked implementation, parent-linked saving and fresh regression-test continuation.

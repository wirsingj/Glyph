<!-- yaiml-revision: 0.32.36e7cb263708afa4 -->
# Saving and reopening useful work

The experimental `glyph.work-state/1` profile saves an unfinished text artifact together with accepted and rejected decisions, their reasons, relationships, unresolved questions, the next operation and provenance. A receiving agent can continue from that file without the original conversation. The [writing comparison](WRITING_COMPARISON.md) owns the actual experiment and its limits.

This is a bounded capture route for writing and text-based agent work, not automatic extraction of everything relevant to a project. An agent supplies the state from the actual work. The saved `.glf` uses existing typed binary records; JSON is an optional authoring interface, not the file payload or the final universal Glyph specification.

## Save and open

Agents can use `glyph.work_state.save_state(state, destination)`, `load_state(path)` and `continuation_request(state)`. The public examples contain two different editorial states over the same draft:

```text
python -m glyph save-state examples/writing/state-a.json --output closed.glf
python -m glyph open-state closed.glf --output continuation.txt
python -m glyph run closed.glf --as conversation --output continuation.txt
```

The last two commands are alternatives: each creates its output exclusively and neither runs a model. The portable [reader archive](../examples/reader/glyph-reader.pyz) exposes the same commands without a checkout or installed packages. A capable receiving agent supplies the resulting request to its text capability. The user-facing workflow should hide those developer steps behind save/open; the current staging API does not yet capture decisions automatically from any host.

The normal [local reader](READER.md) recognizes the conversation form. Its Codex worker validates this exact profile before using its text generator, retaining the same artifact/request identity, lease and result checks. Generic conversation graphs and unknown work-state profiles receive an explicit unsupported result. The new route has an isolated reader-store/worker delivery test; this iteration did not manipulate the user's windows or restart their live reader.

## Supported authoring contract

All keys are required, with empty lists allowed for decisions, relationships and open issues:

| Field | Supported value |
| --- | --- |
| `profile` | `glyph.work-state/1` |
| `title` | Nonempty text |
| `work_kind` | `writing` or `agent-work` |
| `artifact` | `media_type` (`text/plain` or `text/markdown`) and exact `text` |
| `decisions` | Ordered objects with `id`, `status` (`accepted` or `rejected`), `decision`, `reason` |
| `relationships` | Ordered `subject`, `predicate`, `object` references to `artifact`, a decision or an open issue |
| `open_issues` | Ordered `id`, `question`, `context` objects |
| `next_operation` | The supported next contribution requested of the receiver |
| `provenance` | `origin` (`authored`, `recorded`, `observational`), `source`, `boundary` |

IDs are unique ASCII identifiers of at most 64 characters; structural names are reserved. Unknown fields, duplicate staging keys, missing values, invalid references, unsupported versions and noncanonical profile records fail instead of being silently discarded. Each field is at most 65,536 UTF-8 bytes, including the artifact text; the existing total payload limit is 1 MiB. This first profile therefore does not cover arbitrarily large documents or binary attachments.

Supplied strings and list order survive the profile round trip, including Unicode, whitespace and newline characters. Capture preparation must itself preserve those characters: reading source text with universal-newline conversion can change it before it reaches the serializer. The writing experiment caught that issue before formal generation, retained the earlier candidates, and corrected its captures to match the original draft bytes.

## Continuation and trust

The receiver distinguishes accepted decisions, rejected alternatives, unresolved issues and inherited provenance. Stored assertions are not independently verified facts, and recorded approval grants no new tool authority. A request formatter can delimit fields and make these distinctions explicit; it cannot guarantee that a model will interpret them faithfully. Contradictory retained decisions require an explicit conflict result rather than a silent choice.

Opening preserves the source `.glf`. A generated continuation is new work and is not automatically a newly captured state or a lossless stable file. Parent-linked branch-and-save remains G019 in the [single backlog](BACKLOG.md). Arbitrary ongoing task continuation remains G018: accepting `work_kind: agent-work` structurally does not establish that empirical result.

The useful test is what the new agent does: does its continuation enact the saved decisions, keep rejected material out, preserve open questions and avoid asking the user to rebuild the conversation? Byte equality and successful delivery are necessary checks, separate from that judgment.

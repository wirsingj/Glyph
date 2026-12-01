<!-- yaiml-revision: 0.38.4b41b02abf61fc6a -->
# Saving and reopening useful work

The experimental `glyph.work-state/1` profile saves an unfinished text artifact together with accepted and rejected decisions, their reasons, relationships, unresolved questions, the next operation and provenance. `glyph.work-state/2` adds an immediate-parent link and computed change attribution while retaining complete current content. A receiving agent can continue from either file without the original conversation. The [writing comparison](WRITING_COMPARISON.md) owns the first experiment; the [real-work comparison](AGENT_WORK_COMPARISON.md) tests checked engineering work and a fresh child continuation.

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
| `profile` | `glyph.work-state/1` for initial authoring; `/2` for a computed branch |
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

Opening preserves the source `.glf`. A generated continuation is new work and is not automatically a newly captured state or a lossless stable file. The branch operation below deliberately saves it; receiving behavior still needs independent assessment against the source.

The useful test is what the new agent does: does its continuation enact the saved decisions, keep rejected material out, preserve open questions and avoid asking the user to rebuild the conversation? Byte equality and successful delivery are necessary checks, separate from that judgment.

## Save the continuation

For a supported completed writing or agent-work result, the reader offers **Save this continuation**. Choose whether the result is a complete replacement artifact or a contribution appended to earlier context, supply what should happen next, and download a new `.glf`. Writing defaults to replacement; agent work defaults to appending so a patch or investigation does not discard its source. **Save Glyph** still downloads the unchanged original.

The reader binds export to the exact creation, selected result and pinned delivery receipt. Historical results can be selected explicitly. It verifies the stored bytes before export; stale views, changed receipts and older unpinned completions are rejected. Export starts no job and does not modify reader history or source files. Decisions, relationships and open issues remain unchanged; generated prose does not automatically become an accepted decision. Combining text beyond the 65,536-byte artifact bound is refused without truncation.

For explicit agent-authored changes, use `editable_state(parent_bytes)` to copy the current content, edit that strict v1 staging object, then call `branch_state(parent_bytes, proposed_state, operation=completed_operation)` and `encode_state(child)`. The completed operation describes the transition already made; `next_operation` describes future work. The CLI equivalents are:

```text
python -m glyph branch-state parent.glf --state next-state.json --operation "Accepted the reviewed continuation" --output child.glf
python -m glyph verify-parent child.glf parent.glf
```

Children contain their full current state and open independently. `lineage` adds the immediate parent's exact byte SHA256, completed operation and a canonical list of added, updated or removed fields with before/after value hashes. Change attribution covers ordered decisions/issues and complete relationships. The core computes this list rather than trusting supplied attribution; profile records carry it as typed attributes. Older v1 bytes and continuation requests remain unchanged.

Standalone validation checks the child's structure and current-value hashes. `verify_parent(child_bytes, parent_bytes)` additionally checks the exact parent bytes and recomputes the complete difference. Neither check proves authorship, truth or semantic fidelity. The parent is a hash reference, not a path or network fetch; retaining ancestors is still the caller's responsibility. There is no automatic merge, extraction of new decisions or general history browser.

## Future connection points

On 2026-11-30 the user proposed “sockets for parent/child files” as a future direction. The working interpretation is named connection points between Glyphs: a parent might expose a setting, character, unresolved task or other conceptual role, and a child could supply developed state for that role while retaining its own identity. These examples illustrate the proposal; they are not a selected schema.

Existing lineage records where a child came from. Proposed sockets would describe how related files can participate in a larger creation or continuing work. The meaning of a connection, what it shares, how updates propagate and how a receiver judges compatibility remain design questions. No socket representation, runtime connection, automatic propagation or transport is implemented or selected. The proposal informs the existing composition work in G056 rather than starting another implementation task.

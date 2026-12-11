---
name: yaiml-glyph
description: Capture the useful state of a selected creation, project, idea or work as a reopenable .glf through an available supported Glyph encoding route.
metadata:
  yaiml-revision: "0.43.4ee931fba3c3cd1e"
---

# Glyph the selected creation

Use for “glyph this,” “save this creation as a Glyph,” or “capture where we got to.” The subject may be a project, idea, image, story, conversation or another creation; select a route that supports the requested preservation and use. Follow the [shared guide](../../YAIML_GUIDE.md). Opening an existing file belongs to [yaiml-glyph-realize](../yaiml-glyph-realize/SKILL.md).

Choose a useful capture boundary from the request and available context. Read relevant memory and actual artifacts; exclude unrelated files, credentials and private transcripts outside scope. Retain distinguishing properties, relationships, decisions and uncertainty. Separate recorded facts, observations and prior evidence from inference, proposals and new checks. Preserve exact text/newlines where promised and identify synthesis, source identities and omissions. Resolve consequential ambiguity without requiring a repeated brief.

Check the available Glyph encoder/decoder, supported contract and intended receiver. This skill supplies no codec, renderer or provider by itself in an arbitrary YAIML project. Use available tooling; report a missing capability rather than renaming prose to `.glf` or promising an unimplemented capture.

Current routes are:

- [Description records](../../../docs/HARNESS.md): use `glyph.Record` and `encode` for declared image/text forms or the [bounded stage-video route](../../../docs/VIDEO_ADAPTER.md). Retain observed entities, attributes, relationships, constraints and allowed variation. Declare forms supported by the state and [receiver/profile contract](../../../docs/READER.md); report current receiver availability separately. An observational description does not retain original pixels, arbitrary video dynamics or hidden historical decisions. Do not silently substitute it for requested exact media capture; explain the mismatch and resolve the requested fidelity boundary.
- [Work state](../../../docs/WORK_STATE.md): use `glyph.work_state.save_state` for supported writing or text-based agent work. For a project milestone, retain a bounded brief, relevant artifacts, accepted/rejected decisions and reasons, open issues and next operation. This enables continuation without a new brief; it is not a repository backup. For a requested save of a continuation with an available parent, use its exact bytes with `editable_state` and `branch_state`. Preserve partial context and distinguish the completed transition from the next operation.

The contracts own fields, APIs and bounds. Additional subjects need a suitable supported route; do not force them into work-state/1. If material cannot fit or be represented faithfully for the requested use, report the specific limit; never truncate silently. The agent handles authoring and tooling so the user receives a `.glf` without constructing JSON or operating commands.

Save to a new destination, preserving existing files. Decode the actual saved bytes through the chosen contract (`load_state` for work state), compare retained fields and verbatim content with the intended capture, and derive the receiver request from that reopened state. Verify an available parent link for a child. Serialization and attribution checks do not establish semantic fidelity.

Return the file link and material capture limits. When asked to open, continue or try it, use the realization skill and a compatible reader/agent; assess the actual result against the captured obligations and retain failures. Ordinary saving need not launch a large experiment. Do not imply arbitrary chat upload support. Report what actually opened, stop at the requested scope, and maintain material learning through the shared guide.

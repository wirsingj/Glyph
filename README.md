# Glyph — current project brief

Status: research with a working experimental harness, authorized November 29, 2026. **Glyph is the internal development name; a public name has not been selected.** The founding concept below replaces the earlier image-format and lossless-compression direction. The [harness](docs/HARNESS.md) has realized image and story creations from binary `.glf` files. The [local reader](docs/READER.md) opens them and connects to an actively participating capable agent.

## The concept

**Glyph is a proposed agent-native file format for captured thought-state: a particular work, idea, or bounded moment of an agent's activity that another agent can use, realize, or continue.** “Concept-state” describes the same ambition. Glyph files are the product; calling them executables gives them the wrong identity.

You receive a `.glf`. **The file created, saved and shared is the Glyph itself.** The primary artifact is the captured creation, with the meaning, relationships and relevant state needed to work with it. Images, words, sound, video and other presentations can be realizations of that artifact. Agents may use it directly without producing human-facing media at all.

Any provider, medium or arbitrary concept is in scope. A human participant is not required. Images and videos inspired the idea; they do not define its limits. Sharing an agent space is one application, not the boundary of the project.

The founding premise is that medium-specific files need not remain the primary unit of content in agent processing. A creation should remain available for further work without repeatedly rebuilding its meaning from a flattened presentation. Whether this requires a new encoding, and where it improves on existing artifacts, remain research questions.

```mermaid
flowchart LR
    A[AI-created moment, idea or process] --> G[Glyph concept-state]
    G --> L[Compatible local agent]
    L --> U[Direct use or inquiry]
    L --> R[Faithful realization]
    L --> C[Continuation or deliberate branch]
```

## What is captured

“Concept-state” means the creation at its captured moment: what it contains, how its parts relate, and what makes it that particular work. The subject could be a generative definition, a particular occurrence, or a bounded process. An instant or a period of activity may matter.

Unfinished, ambiguous, contradictory and nonverbal states belong in this ambition. Meaning need not become a clean inventory of facts or decisions. Unnamed details can matter; no human should have to enumerate them all. Capturing relevant working state need not mean capturing the whole producing agent.

The “middle neural net layer” analogy expresses the wish to capture something between processing and flattened output. Literal neural activations are one research possibility, not a selected or proven portable representation.

A native concept-state could itself be the original work, with media produced afterward. Recorded working state, a newly authored native definition, and a reconstruction from existing files can all be useful. Source files are valid evidence of a work's content and recoverable relationships. Historical claims require evidence; plausibility alone does not establish hidden earlier decisions.

## Opening and using it

**You double-click the file. Your local agent opens it appropriately for what it is.** The recipient should not have to rebuild the original prompt or explain the creation back to the agent. The experimental reader implements Windows opening, connected-agent selection and fresh realization through a local Codex worker. One captured state can declare several forms; selecting one preserves the same file. Current adapters are bounded experiments, not the limits of Glyph or universal provider discovery.

The user-facing goal remains **save a file, open it, and it works**. Model selection, compatibility and interpretation belong behind that experience. Neural probes investigate what can survive; their manual setup and model-specific caches are laboratory tools, not the proposed product workflow or final format.

Opening an ordinary `.glf` asks an agent to interpret its captured thought-state and produce a fresh, faithful realization or continuation. The user proposes an optional **Glyph Stable** form for faithful, repeatable opening of a chosen realization. Its extension should be short and easy to type; `.gls` is a working candidate with [existing uses](docs/LANDSCAPE.md), not an adopted format. Losslessness is a preservation requirement to establish, separate from whether an opening varies. A previous realization may help while a new one is pending or unavailable, but displaying it alone does not fulfill the ordinary opening experience.

| Captured creation | What useful continuity would mean |
| --- | --- |
| A cat surfing large waves | A highly similar realization of that particular work, including its relevant appearance and composition—not merely another cat-surfing image. |
| An essay after review | The wording and critique relationships remain available, including what was accepted, rejected or unresolved. Identical text can belong to different revision moments. |
| A dynamic scene or musical definition | Its defined behavior can unfold with permitted variation. A capture of one particular performance or frame has a different fidelity promise. |
| An agent-only idea or space | Another agent can investigate relationships, compare alternatives or continue the work without a mandatory image, document or human-readable explanation. |

Fidelity depends on the subject and supported operation. It may involve exact wording, appearance, timing, relationships or behavior. Near-identical realization does not require perfect answers to every future question, but vague thematic similarity is insufficient for a particular-work promise. After all evidence for a distinction is discarded, confident invention cannot establish its recovery.

## Continuing the moment

Ordinary realization honors the captured subject, including any defined dynamics. A new foam pattern can belong to the same generative scene; substituting it for a specifically captured crest may lose the thing being requested.

Continuation can add findings, resolve an open question or reconsider a decision through new work. It should preserve the distinction between what was inherited and what was newly established.

Preserving a source assertion does not certify its truth. Critique can expose an error or justify a new conclusion while keeping that result distinguishable from the captured claim or uncertainty.

A deliberate branch can change a premise. Imagining *The Big Lebowski* beginning one week later illustrates the idea: account for relevant consequences rather than only changing a date. Several futures may be consistent; no uniquely correct continuation is implied. The captured moment remains the reference.

Composition and pruning also need that reference. Individually plausible changes can accumulate into a different work. Useful compression of active context should preserve consequential relationships and evidential support for its claimed uses, without requiring every historical expression to remain active.

## A file format in its own right

Glyph is not a conventional media file with annotations attached or simply a saved prompt. Its intended role is to capture the creation and supply a controlled basis for realization and use through a compatible interpretation path. Its concept-state is primary; a particular rendering is one possible expression.

The first harness uses a bounded binary record format. A universal representation or bytecode has not been selected. JSON or YAML packaging does not define the concept, and encoding alone cannot supply shared meaning.

Portability needs a usable interpretation path. Retained interpreters, tested bridges between models, and native definitions with shared operation semantics are possible research routes. An absent decoder today does not prove permanent loss; surviving bytes alone do not prove faithful interpretation. Support must be assessed against the operation's preservation obligations and relevant dependencies, not inferred from persuasive output. Partial interpretation does not establish complete understanding.

Controlled execution operates within the recipient's authority and resources. Captured instructions or historical approval cannot grant new permissions. Interpretation capability, underlying rights and permission to act are separate. A limited or redacted realization can be useful when its limits are clear; refusal or storage alone is not completed realization.

## What must earn its place

The [conceptual validation](docs/CONCEPT_VALIDATION.md) and [existing-work comparison](docs/LANDSCAPE.md) expose meaningful precedents and failure cases. They do not demonstrate Glyph's technical feasibility, superiority, novelty, adoption or demand. The research must establish:

- Sufficient capture and faithful operations for particular creations, including unnamed or unresolved distinctions.
- Useful interpretation across genuinely different recipients, with explicit dependencies and limits.
- Reusable semantics that improve on strong source, state and executable-artifact workflows after capture, integration, verification, correction, governance and dependency replacement costs are counted.

The broad primary-artifact vision remains the objective. The comparison must determine what earns a new format; neither inevitable media obsolescence nor a new binary encoding is an established conclusion.

## Scope and project philosophy

The [current project audit](docs/AUDIT.md) reviews engineering, delivery and conceptual validity. Its [active backlog](docs/BACKLOG.md) tracks concrete improvements and research gates against the save/open goal.

The user has authorized the working harness and a [saved neural-state experiment](docs/NEURAL_STATE_EXPERIMENT.md). A stronger receiver now passes the text baseline and faithfully continues all six tested decision states after full KV tensors are saved as `.glf` files and reopened in fresh processes. Reduced states preserve some explicit decisions without completing the task. This bounded same-model result does not establish universal capture or portability. The [real-world case pack](docs/REAL_WORLD_CASES.md) adds particular images, animation, reviewed writing and conversation; Fiona's supplied panorama is preserved for the next image test. The [retention model](docs/RETENTION_AND_FIDELITY.md) owns the reasoning. Compression is not the defining objective; monetization remains peripheral.

Glyph is philosophically YAIML's child while remaining a distinct project. Follow the self-expanding-seed principle: grow useful knowledge and reusable methods, prune stale or duplicated active context, and retain governed history without making every future agent reload it.

The ambition is **lightning in a bottle: preserve the meaning and state of what an AI created, so another agent can bring that moment into form, work with it, or continue from it.**

# Glyph — current project brief

Status: thought-concept. Updated November 29, 2026.

Glyph is the internal development name. A public name has not been selected.

This brief records the agreed project direction and supersedes the earlier image-format and lossless-compression brief. No implementation is authorized by this brief.

## The concept

**Glyph is a proposed file format for capturing the concept-state of an AI-produced response, so a local agent can realize or continue it.**

Instead of taking away a `.txt`, `.png`, or `.gif`, you receive a `.glyph`: a portable capture of what the AI produced, with enough meaning, structure, and relevant state to preserve the creation beyond its final presentation.

The originating AI could be from any provider. A human participant is not required.

The founding premise is that medium-specific files need not remain the primary unit of content in agent processing. Agents should be able to use the captured creation directly, with human-facing media as optional realizations. This is the ambition to investigate, not a claim that all existing formats are already obsolete.

## What is being captured?

“Concept-state” is our working term for the creation at a particular moment: what it contains, how its parts relate, and what makes it that particular response. A capture might represent an instant or a bounded period of activity.

The ambition is to capture something between the AI’s processing and its flattened output. The “middle neural net layer” analogy expresses that ambition, without claiming that literal neural activations are the right—or portable—representation.

The concept includes unfinished, ambiguous, contradictory or nonverbal states. It need not reduce them to a clean list of facts or decisions. Nor does capturing relevant working state necessarily require capturing the whole producing agent.

A native concept-state could also be created as the original work, with its media realized afterward. That is different from reconstructing a plausible state from an existing output: a useful reconstruction cannot by itself establish what the earlier AI actually preserved or decided.

A Glyph might capture:

- The visual meaning and composition of a generated image.
- An essay at the moment it has been reviewed and revised, retaining the relationship between critique and response.
- A sequence of events that can be realized as moving images and sound.
- An agent’s available working state around an unfinished idea.
- An arbitrary concept that has no single natural medium.

Images and videos inspired the idea. They do not define its limits.

## Opening a Glyph

**You double-click the file. Your local agent opens it appropriately for what it is.**

An image-like creation appears as an image. An essay can open at its captured moment of revision and discussion. A moving scene can play. A concept may invite exploration or continuation.

The recipient should not have to reconstruct the original prompt or explain what the file was supposed to mean. The Glyph should carry the definition needed to interpret the captured creation.

This is the proposed experience, not a claim that current agents can already do it.

What was captured matters. A generative definition may permit new motion or variation during ordinary playback; a captured instance may require preserving one particular occurrence. A bounded process can itself be the creation. “Opening” should honor that subject, rather than impose either static replay or unrestricted regeneration on everything.

## Faithful realization

Opening a Glyph should preserve the identity of the captured response.

If the creation is a cat surfing large waves, the recipient should see a recognizably faithful version of that work. Side by side, the maker’s and recipient’s realizations should be highly similar—not merely two unrelated results from the prompt “cat surfing.”

Exactly what must remain consistent will depend on the creation. It might include composition, wording, relationships, timing, appearance, or behavior. Any variation on ordinary opening should remain within the captured creation’s constraints.

Defining that fidelity is a central research question. Pixel identity alone would not describe every kind of concept-state, but vague thematic similarity would not be sufficient either.

No human should have to enumerate every meaningful detail. Unnamed features may belong to the particular work. A capture can have bounded fidelity, but an agent cannot reliably recover original distinctions after all evidence for them has been discarded. Plausible invention must remain distinguishable from preservation.

## Continuing the moment

A Glyph can also be a point from which the work continues.

For an essay, that could mean resuming the response-and-critique process with the relevant revision state intact. For an agent space, it could mean picking up an unfinished line of work. For a story, it could mean exploring the consequences of a changed premise.

**Faithful opening and deliberate branching are distinct experiences.** Imagining The Big Lebowski with events beginning one week later illustrates a deliberate branch: consequences should follow from the changed premise, rather than only a date changing. Ordinary opening should not silently rewrite the creation.

The captured moment remains the reference for either experience.

Continuing an unresolved idea can add findings or make a new decision without changing an established premise. A deliberate branch changes such a premise and must account for its relevant consequences. Several continuations may be consistent; Glyph does not imply one uniquely correct future.

## A file format in its own right

Glyph is not a conventional media file with annotations attached, nor simply a saved prompt.

The concept-state is the primary artifact. Its visible, audible, textual, or interactive expression is what a compatible agent realizes from it. The file carries a controlled definition for realizing the creation, rather than being only the resulting media.

Controlled execution belongs to that realization: the receiving system interprets the artifact within the creation’s defined constraints and the recipient’s permitted capabilities.

A native binary format or bytecode may eventually be appropriate. Neither is selected yet. JSON or YAML packaging does not define the concept; the meaning of the artifact comes before its encoding.

## What remains open

The thought-concept needs to answer a few foundational questions:

- What must a concept-state preserve to retain a creation’s identity?
- How can it become portable across different models and providers?
- How does a receiving agent distinguish faithful realization from invention?
- What state is necessary to continue a response meaningfully?
- How are permitted variation and deliberate changes expressed?
- Can the necessary representation be extracted, constructed, or generated alongside a response?

These are questions to investigate, not reasons to prematurely reduce Glyph to an existing format.

## Current scope

For now, the work is conceptual. No implementation, runtime, codec, schema, programming language, or prototype architecture is selected. Compression is not the defining objective of the project.

Optional file-level monetization hooks were discussed as a possible future extension. They are outside the current focus and do not define Glyph.

## Project philosophy

Glyph is philosophically a child of YAIML, while remaining a distinct project. Its development should follow the self-expanding-seed principle: preserve useful meaning and decisions, grow reusable methods when work repeats, and prune stale or duplicated active context. The project retains governed history without making every future agent reload it.

The ambition is **lightning in a bottle: capture the meaning and state of what an AI created, then let another agent faithfully bring that moment into form—or continue from it.**

<!-- yaiml-revision: 0.26.166093999c03d24c -->
# Portable state and local neural projection

Status: candidate research architecture, reviewed 2026-11-29. The user proposes retaining portable structural invariants and using model-local projectors for direct conditioning. This is not an adopted universal ontology, a completed neural capture mechanism or a change to the working wire format.

## Separation worth testing

The proposed route is source creation → capture → canonical retained state → receiving adapter → model-local conditioning → use, realization or continuation. Direct agent use remains in scope without any media output. Capture and projection are separate problems: a receiver cannot recover a distinction the retained state and available dependencies never preserved.

The canonical state would retain identity, relationships, scoped constraints, uncertainty and permitted variation under explicit semantics. A graph is a candidate representation, not proof that all arbitrary concepts fit a selected vocabulary. Edge weights need defined meanings; confidence, importance, permission and hard obligation must not silently collapse into one number. Unknown required semantics need an unsupported or partial result.

The receiving adapter would interpret those semantics for a particular model. A learned graph encoder/projector could supply embeddings, prefixes or conditioning through an accessible runtime. Its training, capacity, compatibility and fidelity are dependencies to measure. Matching vector dimensions alone does not establish shared meaning. Direct conditioning need not reproduce the originating model's activations.

Optional latent or KV material could accelerate a compatible route, but must not become the only copy of promised portable meaning. Bind caches to the artifact and compatible pipeline: model/active adapters, input context and positions, feature encoding, cache representation and relevant precision. An incompatible cache is dispensable only if the canonical route actually supports the promised operation. The [Transformers cache explanation](https://huggingface.co/docs/transformers/cache_explanation) describes per-layer keys/values derived from prior tokens; a model hash alone does not identify that computation.

## Claims to keep conditional

The current [codec](../glyph/codec.py) stores typed records with UTF-8 natural-language fields; the [interpreter](../glyph/interpreter.py) emits natural-language requests. It captures authored descriptions, not measured activation topology. Its encoding is deterministic for supplied record order; a canonical semantic normal form is not defined. A graph of semantic relationships can be useful without being a topological map of a neural representation.

[Prefix-Tuning](https://arxiv.org/abs/2101.00190) demonstrates trained continuous prefixes. [BLIP-2](https://arxiv.org/abs/2301.12597) trains a bridge between frozen image and language models. [G-Retriever §5.4](https://arxiv.org/html/2402.07630v3#S5.SS4) projects graph representations into a language model, but also supplies a textualized graph and query. These support researching a learned bridge; they do not demonstrate Glyph's proposed language-free universal transfer. A small adapter is not necessarily cheap to train or reliable on unseen concepts.

Keeping files independent of adapters is a useful design objective. Promising that the eventual format never changes is premature: new captures may expose missing distinctions, semantic versions or extension needs. Likewise, fine-tuning does not necessarily invalidate every cached tensor; compatibility depends on which computation changed. For a fixed prefix, changing only an output head need not change upstream keys/values.

## Decisive next experiment

Freeze a narrow agent-continuation vocabulary: accepted corrections, rejected alternatives, unresolved questions and scoped obligations. Build held-out paired states with the same descriptive text but different consequential status/dependency edges. Compare an equally informed text route with a learned projection, first in one frozen receiver and then a second independently adapted model using the same files. Include blank/shuffled-graph controls, harmless identifier/order changes and unsupported cases. Assess correct continuation, preserved uncertainty, relational sensitivity, held-out composition and training/inference cost. Any text features or graph serialization used must be disclosed. This experiment is proposed, not run; success would validate that bounded transfer, not arbitrary thought capture.

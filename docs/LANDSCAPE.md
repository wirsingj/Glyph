<!-- yaiml-revision: 0.9.8cf8de0691a2e40c -->
# Existing work and naming

Scope: primary-source reconnaissance during the conceptual review, November 28–29, 2026. Published capabilities were inspected; implementations and interoperability were not tested. This is neither an exhaustive prior-art search nor a legal clearance. Product support can change.

## Closest comparisons

| Work | What the primary source establishes | Consequence for Glyph |
| --- | --- | --- |
| [Letta Agent File](https://github.com/letta-ai/agent-file) | A proposed portable file for agent configuration, memory, messages and tools; other frameworks require mapping/adaptation. | Saving and sharing an agent's moment already has a direct precedent. A creation may be distinct from its producing agent, but that distinction alone proves no additional capability. |
| [Current Letta AgentFile documentation](https://docs.letta.com/v1-sdk/concepts/agent-file) | The explicit current notice says Code and Cloud no longer support `.af` import/export; current self-hosted source lacks the V1 routes, while archived source remains. | The older repository description must not be mistaken for current product support. Interpreter longevity is a real comparison question; retirement does not erase prior work or establish a business failure. |
| [Neumenon/GLYPH](https://github.com/Neumenon/glyph), [canonical profile](https://github.com/Neumenon/glyph/blob/main/SPEC-CANON.md) | Structured agent-state values, canonical identity, patches and multimodal references. | Stable byte/value identity is useful but does not alone establish faithful interpretation. Existing state formats could carry the proposed obligations. |
| [Gabrieli/Glyph](https://github.com/francescogabrieli/glyph) | Agent instructions compiled into `.glp` semantic manifests with provenance and inspection. Its scope explicitly excludes arbitrary Markdown preservation and identical agent behavior. | Controlled agent instructions and semantic artifacts are established adjacent work. Glyph must explain the subject being preserved, not claim novelty from the words “agent-native” or “semantic.” |
| [OpenUSD](https://openusd.org/release/intro.html) | Composition of structured scene descriptions, beyond a flattened final image. | Source-versus-realization and compositional artifacts predate this proposal. Compare against capable native representations, including exact assets when relevant. |
| [Wolfram CDF](https://reference.wolfram.com/language/ref/file/file.cdf.html.en), [current status](https://www.wolfram.com/cdf/adopting-cdf/index.html) | Computable documents can contain interactive text, graphics, sound and calculations. The current site labels CDF a legacy document type. | Dynamic, executable content is a precedent, not Glyph's novelty by itself. The source does not establish general AI concept-state capture. Legacy status does not establish why adoption changed. |
| [RO-Crate](https://www.researchobject.org/ro-crate/specification/1.3/introduction.html) and [C2PA](https://spec.c2pa.org/specifications/specifications/2.4/explainer/Explainer.html) | Research-object context and content provenance, respectively. | Packaging, provenance and interpretation are different obligations. Neither provenance nor a rich bundle by itself proves semantic fidelity; a bundle is nevertheless a serious baseline. |
| [A2A](https://a2a-protocol.org/latest/specification/) | Agent communication and task/artifact exchange. | Exchange is adjacent to durable meaning. A shared artifact could complement a protocol; a new extension is not automatically necessary. |
| [Interlat](https://arxiv.org/html/2511.09149v5) | Research on learned latent communication between models using trained adapters. | Neural communication is research, not merely metaphor. A trained channel is not evidence of arbitrary, durable, provider-independent captured creations. |
| [Generative semantic communication](https://arxiv.org/abs/2306.04321) | Research on generative reconstruction from semantic information. | Task-relevant reconstruction and preservation of a particular creation may require different information. Attractive output does not settle that distinction. |
| [Glif](https://glif.app/) | An agent-based creative workflow across generative media tools with retained project context. | “An agent opens/generates the appropriate media” alone is not a differentiator. Compare the preservation and continuation behavior. |

The strongest baseline is an equally informed existing artifact or state bundle plus competent interpreters. Give it the same source material, constraints, exact assets, permissions and evaluators. Count authoring, mapping, interpretation, verification, correction and preservation effort. A caption-only baseline would answer the wrong question.

**Current finding:** substantial parts of this vision already exist in separate forms. This inspection did not establish an existing system that meets the entire proposed general preservation obligation. It also did not establish that Glyph supplies that capability, needs a new encoding, or is first to propose it. A useful common semantic convention could still justify a format even when its ingredients are familiar.

## Working name

The founder clarified that **Glyph is an internal development name**. No rename is needed to conduct this research. Public naming remains deferred.

The two repositories above already use Glyph in adjacent agent work. [Glyph for Mac](https://glyphformac.com/) uses it for an AI-enabled notes application. [Glyph: Scaling Context Windows via Visual-Text Compression](https://arxiv.org/abs/2510.17800) uses it for research rendering text as visual model input. Glif is a nearby sounding creative-tool name. These observations establish naming congestion, not trademark ownership or infringement.

Before choosing a public name, a separate search should address the actual markets and uses. [USPTO guidance](https://www.uspto.gov/trademarks/search/comprehensive-clearance-search-similar-trademarks) distinguishes comprehensive clearance from a simple exact-name search. No trademark registry clearance, patentability analysis or freedom-to-operate opinion was performed here.

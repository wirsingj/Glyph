<!-- yaiml-revision: 0.3.86d4d1a6a77cdedc -->
# Glyph concept audit

November 28, 2026. Ten coordinated AI specialist perspectives, with primary-source research and adversarial cross-review. This is a conceptual assessment, not an implementation, market study, professional legal opinion, or proof of technical feasibility. The [approved brief](../README.md) remains the project authority; recommendations below are proposals.

## The intention under review

Glyph's founding premise is that medium-specific files may cease to be the right primary unit of content when agents perform the interpretation and processing. A creation should not have to become a picture, text document, or video before another agent can work with it. A `.glyph` would capture the particular AI-produced concept-state. Its appropriate presentation, realization, or continuation would follow from that state and the receiving agent's capabilities.

This includes creations with no natural presentation: an unfinished investigation, a relationship, a plan, a developed fictional premise, or an agent's relevant working state. No human participant is required. An image is a possible realization of a captured creation; it does not define the entire category. Creative handoff is one benefit, not the project's scope. Advertising remains peripheral.

The user's statement that traditional `.*` files are redundant in pure-agent processing is treated as the motivating hypothesis, not as an established fact about all current systems. The ambition is a new general abstraction for content, not a universal wrapper around old files.

## Overall judgment

**Glyph is a coherent and worthwhile research direction. Its strongest claim is that a particular creation can become an agent-usable primary artifact whose meaning and state survive changes of presentation, interpreter, and continuation.**

The audit does not establish that arbitrary concept-state can already be captured or transferred. It identifies the obligations that would make such an artifact substantive rather than a renamed container. The most important is preservation of the distinctions that make this the captured thing, including its unresolved distinctions.

Three different ambitions must be kept separate:

| Ambition | Assessment |
| --- | --- |
| Agents exchange and operate on a creation without mandatory human-facing media | Conceptually coherent; related systems demonstrate parts of this pattern. |
| Independently developed agents preserve the same captured state across materially different kinds of creation | A meaningful, unverified interoperability thesis. |
| Any AI can capture any concept completely, and any agent can realize or continue it faithfully | Not established; universal scope does not supply universal capability or complete information. |

The third is not a prerequisite for investigating the first two. Likewise, choosing a bounded validation case need not redefine Glyph as a niche format.

## Reasons for existing

Glyph could preserve work before it is flattened for perception. An agent might compare two proposals, inspect a causal relationship, or continue an inquiry without first generating prose and asking another agent to reconstruct the underlying state.

It could preserve a creation's particularity through change. A prompt can specify a class of possible works while omitting the choices that made one result distinctive. A rendering can preserve an appearance while omitting the distinctions needed for continuation. A rich native project can preserve both in its domain, making that the serious comparison rather than a caption or screenshot.

It could keep one creation coherent across multiple realizations. A scene, its sound, an explanation, and an interaction could refer to the same captured state. Whether those realizations count as faithful is creation-dependent; translating a poem into an image would not automatically preserve its exact wording or rhythm.

It could preserve incompleteness. A question with unresolved alternatives is a valid thing to capture. The recipient need not finish it merely to open it. This is particularly important in agent-only workflows, where a polished answer can conceal the loss of an unresolved decision.

These are value hypotheses. No customer interviews, transfer experiments, or performance benchmarks were conducted in this audit.

## The ten reviews

### 1 Philosopher of meaning and identity

The philosopher supports a medium-independent informational situation without postulating a mysterious substance called meaning. A particular question, its premises, established results, and unresolved alternatives can have identity even before anyone knows its eventual answer.

The main objection is circularity: saying Glyph stores identity does not tell us which differences matter. A stronger working requirement is to preserve the distinctions that establish what was captured. Reference identity—being the file from that moment—and content fidelity—preserving that moment's relevant distinctions—are different properties.

A difficult example is “schedule competing jobs fairly.” Equal waiting time, priority-weighted completion, and no selected fairness rule can yield the same sentence while representing different states. A latent bias toward one rule need not mean that the rule was adopted. The reviewer therefore distinguishes established commitments from influences on a future decision. This is logical analysis, not a claim about extracting a complete mental state.

### 2 Strong sympathetic advocate

The advocate's strongest case is that Glyph makes the created thing available to subsequent agents, rather than forcing repeated reconstruction of what it was. That could support agent-native worlds, evolving explanations, investigations, and creations that cross media without being defined by any one presentation.

The advocate rejects dismissing the idea merely because source files, prompts, and metadata already exist. Existing ingredients do not settle whether a shared artifact can preserve meaningful obligations across interpreters. But the advocate also rejects treating a new name as evidence of that capability.

The strongest criticism of this case is displaced effort: the producer may have to laboriously explain the work, and the receiver may need to reconstruct it anyway. If an equally informative existing package produces equal outcomes with less total effort, Glyph's proposed advantage needs revision. Advocacy here supplies the strongest honest case, not an exemption from disconfirmation.

### 3 Computer scientist

The computer scientist distinguishes a universal carrier from meaningful shared operations. Arbitrary information can be placed in a container; that alone says little about what a receiver can correctly do with it. Binary encoding and bytecode do not supply agreement about meaning.

The central logical constraint is distinguishability: if two creations requiring different results collapse to the same capture and available dependencies, a receiver cannot reliably recover which was intended. The capture must retain the relevant distinction somehow. This does not choose an encoding or rule out a latent representation.

Medium independence could make extensions secondary at the agent-facing boundary while specialized representations remain necessary internally. A substantive Glyph would preserve operational obligations across independent interpreters, including explicit inability when an operation is unsupported. [ONNX's operator and compatibility contract](https://onnx.ai/onnx/repo-docs/IR.html) is a narrower precedent for why shared serialization and supported execution are different.

### 4 AI researcher and engineer

The AI reviewer finds a genuine scientific connection to agent-native representations, but separates externally recorded working state, a deliberately constructed concept definition, and a captured neural state. Those routes make different claims. A later model-generated explanation cannot establish what the original computation contained.

[Interlat](https://arxiv.org/html/2511.09149v5) demonstrates learned communication using hidden states and adapters, including a trained receiver from another model family. Its principal evaluations concern ALFWorld and MATH; the authors identify access to internal states and richer environments as limitations. This supports investigation of learned latent transfer, not arbitrary creation capture or interpretation by an unadapted provider.

[Research on representational convergence](https://proceedings.mlr.press/v235/huh24a.html) gives another reason to investigate alignment, without proving interchangeable coordinates. [Anthropic's circuit research](https://www.anthropic.com/research/tracing-thoughts-language-model) exposes some conceptual structure while showing why verbal explanations and internal computation cannot simply be equated. The core validation target should be preservation of source-specific distinctions, not a pretty result, a similar embedding, or task success alone.

### 5 Creator and interaction designer

The interaction reviewer argues that ordinary opening should preserve the capture's degree of commitment. An agent can make a state available without completing it. Opening an essay must not silently accept a disputed critique; opening a medium-free concept must not invent a canonical soundtrack or diagram.

For the surfing cat, preserve the anxious glance, leftward board, and composition if those define the particular creation. Replacing anxiety with a triumphant grin is authorship even if the resulting image looks better. An accessible textual view can be useful without being passed off as an equivalent visual realization.

The reviewer separates opening, continuing, and branching. Continuing can derive a consequence, add evidence, or make a new decision within inherited commitments. Branching changes a premise or revisits a commitment. Neither should erase the captured reference. The recipient should not face a questionnaire for routine choices, but convenience cannot justify silently resolving consequential uncertainty.

### 6 Standards and preservation specialist

The standards reviewer supports an agent-native artifact while warning that preserving bytes, interpretation, and behavior are different achievements. A stored object may remain readable as bytes after the models, resources, or interpretive conventions needed to use it disappear.

Unknown concepts and deliberate ambiguity must not be silently normalized. A receiver may preserve an opaque element without understanding it; that is useful carriage, not proof of realization. Conversely, exact words, textures, timing, or composition may remain essential even when no conventional media file is primary.

Existing standards provide both encouragement and a strong baseline. [OpenUSD](https://openusd.org/release/intro.html) separates composed source from rendering, includes variants and relationships, and has an extensible domain-agnostic core. [RO-Crate](https://www.researchobject.org/ro-crate/specification/1.3/introduction.html) represents resources and contextual relationships for reuse. Glyph's proposed distinction must involve portable operation on the creation across unlike agents and concept classes, not merely retaining structure.

### 7 Agent security specialist

The security reviewer preserves controlled execution as central to Glyph. Its boundary is that captured instructions define the creation, while permission to affect the receiving environment comes from that environment. The originating agent's credentials, consent, spending authority, and filesystem access do not travel merely because its state does.

Opacity does not establish either safety or privacy. [Embedding-inversion research](https://aclanthology.org/2023.emnlp-main.765/) recovered source text under tested conditions. [Image Hijacks](https://proceedings.mlr.press/v235/bailey24a.html) demonstrated malicious behavioral influence through image inputs to a tested model. Neither result predicts a particular future Glyph implementation; both defeat the assumption that non-textual inputs are inherently inert or confidential.

A recipient unable to realize a creation within its available permissions or resources should acknowledge that limit. A plausible substitute should not be labeled faithful. Capture producer, interpreter, recipient environment, and fidelity evaluator have different responsibilities; no party's assertion proves all four kinds of correctness.

### 8 Marketer and category strategist

The strongest explanation is: “Glyph proposes a portable capture of an AI creation at a particular moment. Another agent can work directly with that creation, faithfully realize it when needed, or deliberately continue it.” The motivation is the move toward agent processing; that prediction should not be the only way the idea can be understood.

“Lightning in a bottle” conveys ambition after the literal explanation. “Concept-state” needs concrete examples to avoid suggesting a complete, portable mind. The extension makes possession tangible, but the category must still make sense if the name is removed.

The reviewer separates scientific novelty, a useful interoperability standard, and a distinct market category. A standard can organize known techniques and still be useful. Evidence for a category would involve the same primary artifact supporting materially different creations and operations with less loss or effort than strong existing practices. File volume, enthusiasm, and preference for a catchy name would not establish that.

### 9 Business and platform strategist

The business reviewer frames reusable decisions, relationships, and unfinished work as potential productive capital. Agents can be the consumers while people and organizations bear costs and choose adoption. The broadest value hypothesis is useful processing before premature realization, not simply a cheaper handoff.

Three propositions remain separate: the artifact improves outcomes; independent participants benefit from shared semantics; an organization can capture enough value to support a business. A useful standard need not itself be the paid product.

The relevant comparison includes capture, dependency storage, interpretation, verification, correction, compatibility maintenance, latency, and failure costs. If proving fidelity requires doing the original work again, much of the benefit disappears. Optional realization, migration, custody, or verification services are possible businesses, not validated demand. Mandatory proprietary interpretation or opening fees could conflict with the portability thesis. This is an incentive analysis, not an adoption forecast or approved business model.

An open common artifact with competing interpreters is a plausible commercial hypothesis: providers could sell efficiency, capability, reliability and assurance while preserving independent semantic access. Whether useful differentiation can coexist with verifiable interoperability remains unresolved. Standards value could come from shared conventions, lower integration effort and repeated reuse even where an underlying representation is technically equivalent to an existing structure.

### 10 Legal and IP reviewer

The legal lens uses a U.S. baseline. Capture identity does not establish ownership; permissions for variation do not establish a license. Copyright distinguishes ideas from expression and accommodates works perceived through machines. Faithful regeneration or branching can implicate protected expression, depending on the material and applicable exceptions. The Lebowski example is illustrative, not an infringement finding. [17 U.S.C. chapter 1](https://www.copyright.gov/title17/92chap1.html)

An agent-only artifact can be useful without a human author. That does not automatically create copyright in AI-generated contributions or remove rights in incorporated human expression. The Copyright Office's analysis requires sufficient human determination of expressive elements for protection of generative output; prompting alone is not enough. [Copyright Office conclusions](https://www.copyright.gov/newsnet/2025/1060.html)

Specification rights, code licenses, model terms, and rights in individual creations are separate questions. Sensitive source state may also travel beyond what the visible result disclosed. No patentability, freedom-to-operate, trademark clearance, or worldwide legal conclusion is established by this audit.

## Existing work and the distinction Glyph must earn

| Relevant work | What it contributes | What the comparison does not establish |
| --- | --- | --- |
| OpenUSD | Composable state, relationships, variants, domain extension, and realization through interpreters | Universal preservation of arbitrary AI-created concept-state. |
| RO-Crate | Contextual resources, relationships, provenance and reuse information | Faithful generative realization or continuation by arbitrary agents. |
| [A2A](https://a2a-protocol.org/latest/specification/) | Communication among agents, tasks, messages and artifacts | That the transported artifact has shared concept-preservation semantics. |
| [C2PA](https://spec.c2pa.org/specifications/specifications/2.4/explainer/Explainer.html) | Bound provenance assertions and tamper evidence | Truth, legal ownership, or equivalence of meaning between realizations. |
| [WebAssembly](https://webassembly.github.io/spec/core/intro/overview.html) | Portable computation under defined validation, execution and host rules | That bytecode itself supplies a universal account of meaning. |
| Interlat | Learned latent communication across the studied agents and tasks | Durable arbitrary concept artifacts, unrestricted provider support, or preservation of all particulars. |
| [Generative semantic communication](https://arxiv.org/abs/2306.04321) | Receiver-side synthesis from transmitted semantic information, retaining scene features in studied settings | Preservation of every arbitrary detail distinguishing one creation from another. |

This is a focused comparison, not an exhaustive novelty or patent search. Existing work makes parts of the vision more plausible while raising the standard for a distinctive contribution. Glyph must earn the stronger claim through observable preservation and useful operations, not by excluding existing techniques from its possible implementation.

## Consequential findings

1. **The central fidelity promise needs a non-circular criterion.** The brief's “Faithful realization” appropriately rejects thematic resemblance, but leaves the identity distinctions unspecified. Define expected distinctions before evaluating a result. Otherwise every failed detail can be reclassified as optional afterward. This is a conceptual gap, not evidence of a defective implementation.

2. **Universal scope can become vacuous unless operations carry shared meaning.** The “arbitrary concept” ambition remains valid as scope. An artifact that every receiver can merely store is not yet a shared unit of usable content. The decisive test is whether independently developed receivers preserve the same relevant distinctions under supported operations. This concerns the brief's “Opening a Glyph” and “A file format in its own right.”

3. **Actual capture, constructed definition, and inferred reconstruction must remain distinguishable.** The neural-layer analogy does not answer which source information is available. A definition produced alongside an AI response may legitimately establish a creation. A later interpretation can be useful, but cannot silently become evidence of original internal state. All three routes remain research possibilities, with different claims to prove.

4. **Continuation must not mean predicting the originating model's next choice.** An unfinished state can permit several valid futures. The criterion is preservation of inherited commitments and honest attribution of new ones. Selecting among unresolved alternatives can be continuation; changing an established premise is a branch. A date shift in a story needs an account of which dependencies move and which stay fixed.

5. **More preserved state is not automatically better.** Incidental computation, unrelated memory, and private information may not belong to the creation. Conversely, apparently decorative details may be essential to the particular work. The capture boundary must follow the claim being made, not a blanket instruction to keep everything or reduce everything to semantic gist.

6. **Technical usefulness, standard adoption, and commercial viability remain separate unknowns.** No market or interoperability evidence was produced. Full lifecycle cost and dependence on the originating provider could defeat practical value even if an individual demonstration succeeds. Advertising does not resolve these issues.

## What the cross-review changed

The initial advocate framed the opportunity mainly as continuity through handoff. The user's clarification broadened the review back to Glyph as the primary unit in agent processing. Handoff remains an application; it is not the definition.

The computer scientist and philosopher agreed that missing distinctions cannot be recovered reliably, but the philosopher rejected preserving every incidental difference in computation. The resolution is capture-relative relevance: preserve what is required by the particular creation and the claimed operations, including unresolved alternatives.

The AI and interaction reviewers refined continuation testing. Comparing a recipient with the originator's hypothetical next output would confuse faithful continuation with emulation. The evaluation should test constraints and state, permitting multiple valid futures.

The security and legal reviewers separated authority over a creation's stated content, operational permission in the receiving environment, and legal permission concerning underlying material. None implies the others. This preserves agent-only execution without treating the file as a grant of privileges.

The advocate and business reviewer retained a productive disagreement. A common abstraction may simplify composition and exchange even without superior individual encoding. The advocate also challenged using a single handoff as the value test: benefits could emerge across repeated reasoning, composition, realization and branching. The appropriate comparison is total benefit and burden across that lifecycle, including setup and failures. But a universal label whose meaningful operations all require bespoke bilateral integrations may add ceremony instead of value. Neither position is settled by this audit.

The AI cross-review kept two research routes open. Capturing intermediate neural state might preserve distinctions omitted from explicit descriptions. Constructing an agent-native concept definition alongside creation could establish the primary state directly, without claiming to extract original computation. Both require evidence of persistent creation-specific distinctions. A trained channel that improves a known task is a useful precursor, but durable content would have to remain meaningful under additional compatible receivers and operations.

## Proposed conceptual commitments

These are a candidate design basis, not a selected schema or an amendment silently imposed on the brief.

- **A particular state is primary.** The artifact refers to a creation at a moment, rather than merely a request to generate something in the same category.
- **A medium is optional; identity-bearing information is not.** Agent-only use may never produce media. Exact wording, appearance or timing can still define what must survive.
- **Established, unresolved and newly inferred content remain distinct.** Faithful access must not make the creation more decided than it was.
- **Realization and subsequent creation are accountable operations.** Opening exposes or enacts the captured definition. Continuation produces subsequent state; a branch changes a premise or commitment. Explicitly defined dynamic behavior can belong to opening, while the captured reference remains fixed.
- **Fidelity is bounded and inspectable through evidence.** A receiver states what it can support and does not convert an approximation into an unqualified preservation claim.
- **Interpretation does not confer external authority.** The receiving environment supplies permissions and resource limits. The capture can specify requirements, not grant them.
- **Representation remains open.** Binary or bytecode, latent state, explicit structures, and combinations remain possibilities. Human readability is not a condition of agent usability; opacity is not evidence of preserved meaning.

A proposed concise formulation is: **Glyph is a persistent, agent-native capture of a particular AI-produced subject and its state, preserving the distinctions needed to realize, use, or continue it without silently substituting a different creation.** This clarifies the research target without asserting that it has been achieved.

## Validation cases before implementation

These are reasoned counterexamples and proposed evaluations. The panel examined their implications; no machine transfer, user study or benchmark was run.

| Case | Distinction to preserve | What would fail |
| --- | --- | --- |
| Two nearly identical surfing cats | A particular ear marking, expression and spatial composition declared relevant before evaluation | Both captures lead to the same generic cat; semantic class survives but the creation does not. |
| Identical essay text with different critique states | Accepted corrections, rejected proposals and unresolved objections | Text matches, but the receiver resumes the wrong argument or repeats a settled mistake. |
| A city whose streets might function as a score | Known correspondences and unresolved relationships, with no privileged medium | Opening invents tempo, instrumentation or a conclusion and treats those choices as captured facts. |
| A story beginning one week later | Which events are fixed to dates and which depend on the changed beginning | A date is edited while intended causal consequences are ignored, or unrelated plot changes are invented. |
| An agent-only fairness problem | Whether a fairness criterion was selected, and the actual constraints | A latent preference or default is mistaken for an adopted rule. |
| An originating provider disappears | Which information and interpretive dependencies remain available | The artifact survives as bytes but its claimed usable state cannot be recovered without undisclosed origin services. |
| A limited or untrusted receiver environment | Content requirements distinguished from privileges and missing capabilities | Opening borrows credentials, silently spends resources, or presents a substitute as faithful. |

For an eventual paper-based comparison, use an equally informed strong baseline: native structured source, relevant context, constraints, assets and ordinary transport. Do not compare a carefully prepared Glyph concept to a bare prompt and call the difference a format advantage. Record preparation effort as well as recipient effort.

Freeze creation-specific criteria before observing outcomes. Include arbitrary particulars and held-out operations so a generic description cannot pass by sounding plausible. Distinguish preserved commitments, invented commitments, lost uncertainty, unsupported operations, and unnecessary clarifications. Evaluate multiple valid continuations against obligations, not a single preferred sentence.

Then separate the next claims: independent human interpretation can test conceptual clarity; adapted-agent trials could test a bounded semantic channel; independent implementations could test interoperability; customer evidence could test demand. None substitutes for the others. No numeric success threshold is selected here because no target corpus or agreed fidelity contract exists yet.

## What would change the assessment

Evidence supporting Glyph would show that materially different creations share useful operations on captured state, remain distinguishable across independent receivers, and benefit from a common artifact without hidden dependence on the originator. A case where agents use the creation directly without any media realization would test the founding premise particularly well.

Before each evaluation, identify the bounded claim and the result that would require withdrawing it. If the chosen materially different examples require bespoke producer–receiver semantic agreements, they do not demonstrate shared operations. If captures require reconstructing the originating environment, they do not demonstrate independence from that environment. If an equally informed baseline matches fidelity, lifecycle utility, integration effort and reuse at lower total burden, withdraw the claimed practical advantage for that evaluated scope. An attractive rendering cannot rescue a failed identity or continuation claim.

A failure in one domain need not disprove every use, but it must narrow the claim explicitly rather than moving the goalposts. A single successful transfer does not prove standardization value; a single equivalent baseline transfer does not disprove benefits across an extended lifecycle. This distinction keeps both positive and negative conclusions proportional to their evidence.

The next conceptual priority is therefore to establish what a receiver owes a captured creation and test those obligations across unlike examples. Choosing a byte layout first would not settle that question. The general agent-native ambition remains intact.

## Review scope and method

Ten separate specialist sub-agent reviews were completed: philosophy, sympathetic advocacy, computer science, AI engineering, creator/interaction design, standards/preservation, security, marketing, business, and legal/IP. At most three workers ran concurrently; the coordinator alone edits the repository. Peer findings and the user's clarification were routed into cross-review, including additional philosophy, computer-science, advocacy, AI, and legal passes. These are distinct AI review assignments with potentially correlated blind spots, not ten credentialed human consultations or independent empirical replications.

The review used the current brief, project boundaries, and source material linked beside claims. It did not implement Glyph, reproduce research results, conduct a patent search, solicit customers, or determine a final architecture. Research results are evidence about the systems studied, not measurements of Glyph. The approved brief remains unchanged; current project memory records the clarified intent and points here for findings.

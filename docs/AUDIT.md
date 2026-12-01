<!-- yaiml-revision: 0.36.a24a2c99abe53aab -->
# Glyph project audit

Audited 2026-11-29, starting at `ec0ee5f` on `glyph/concept-state-milestone`. The user requested engineering, project-management and concept review, a substantial to-do list, and execution. Three specialist subagents reviewed in parallel and exchanged challenges; the coordinating agent reviewed integration, core format boundaries, neural evidence and documentation. These are model-assisted perspectives, not independent human professional certification. The [backlog](BACKLOG.md) is the sole detailed owner of active work and completion status; this report owns the audit conclusions.

## Overall assessment

Glyph has a coherent research objective and several working experiments. It is not yet a general-purpose save/open product. The intended object is a captured creation or concept-state another agent can use, realize or continue. Neither typed descriptions nor pinned neural caches should silently become the definition of that ambition.

The most useful next evidence is a real creation saved once and reopened by a fresh recipient, preserving what made that particular creation worth sharing. Measure both fidelity and the effort required to capture, receive, correct and continue it. More codecs, model sizes or successful parser checks cannot substitute for that journey.

The strongest existing neural result is substantive but bounded: a text-qualified Qwen3-8B receiver completed all six full-state continuations over three opposed pairs, and all eighteen live/file comparisons matched tokens and first logits. The equally informed text baseline also passed six of six. This establishes functioning persistence and continuation in that pinned setting; it does not establish an advantage over text, held-out generalization, portable neural meaning or a learned bridge. The [experiment owner](NEURAL_STATE_EXPERIMENT.md) retains the failures and narrower suffix-retention finding.

## Software engineering review

Initial existing checks passed, but isolated temporary-store probes found failures outside their coverage. The table distinguishes executed failures from source-based risks. The implementation status is maintained in the linked backlog, so unresolved work is not mistaken for a completed fix.

| Finding and evidence | Consequence | Action |
| --- | --- | --- |
| **Reproduced:** completion accepted an omitted claim token. | Session access plus visible job/agent IDs could bypass claim ownership. This is within the existing shared-session boundary, not a demonstrated remote-site attack. | G001 requires the exact claim token on completion, failure and renewal. |
| **Reproduced:** a stale view of A could request realization of newly opened B. | The reader could generate the wrong creation from an apparently intentional click. | G002 binds actions to creation, form and view revision. |
| **Reproduced:** changed result bytes were served against the old receipt. | Displayed media could cease to be the recorded delivery. | G003 verifies identity, byte count, hash and receipt before serving. |
| **Reproduced:** malformed persisted state produced missing-key/wrong-type crashes; a failed save changed the in-memory current creation. | Ordinary corruption or disk failure can disrupt opening and leave contradictory state. | G005 schema validation; G006 transactional recovery. A rollback alone does not close multi-file crash recovery. |
| **Reproduced:** whitespace-only completion succeeded; terminal history exhausted capacity; queued text expired behind a healthy long video. | The product can report invisible success, stop accepting work permanently or discard valid queued work. | G007–G009; retain history rather than deleting evidence automatically. |
| **Source evidence:** worker restrictions on tools are expressed in prompts while runtime configuration is inherited. | A prompt does not enforce a capability boundary. No adversarial model run or sandbox escape was demonstrated. | G022 discovers and tests actual supported runtime restrictions. |
| **Source evidence:** generic video is advertised while only a bounded stage profile is implemented; startup probes can outlast the opener's readiness wait. | A valid but unsupported request can consume a claim or leave usable capabilities looking unavailable. | G011–G012 and G024–G025. |
| **Source evidence:** neural snapshot lists omitted transitively imported local modules. | Existing outcomes remain observations, but their copied code alone is incomplete reproduction input. | G070 covers new runs without rewriting old protocols or scores. |

The description codec already rejects malformed structure, unknown operations and invalid references with bounded payloads. Its checksum proves integrity, not origin or meaning. No confirmed new codec defect emerged from this review. The neural envelope similarly needs a compatible, independently validated tensor/model receiver; merely identifying version 128 is not sufficient execution validation.

Current hardening preserves the original `.glf` and keeps dispatch/delivery evidence separate from semantic assessment. Historical result receipts lacking a state-pinned receipt digest remain readable only when identity, time, size and content checks agree; this does not retroactively anchor them or isolate hostile same-user processes.

## Project management and delivery review

The implementation serves a prepared workstation. Windows association points at a checkout and requires Python; normal automatic generation depends on a signed-in Codex CLI, with Blender for the implemented animation route. The portable Python archive is an interpreter/request generator, not an application installer or bundled model. Conversation delivery is possible through the bridge, but an integrated realistic continuation adapter is not implemented. Neural replay still uses an explicit experimental receiver.

A common preflight now identifies supported container families and explains the route before starting work. This improves failures without pretending the runtime is installed or qualified. The remaining product work includes generic creator saving, profile negotiation, continuation saving, cancellation, recoverable storage and a recipient installation independent of a developer checkout. Missing CI, dependency locks, distribution licensing and release provenance belong in the queue, with release decisions triggered by a concrete distribution milestone rather than blocking local research.

Work should proceed in short evidence-producing slices:

1. Fix wrong-creation, claim and delivery integrity; validate persisted state and improve recovery.
2. Freeze reproducible realistic experiments and run the supplied Fiona comparison. Storage hardening must not become an endless prerequisite to a bounded isolated test.
3. Provide generic saving and useful reviewed-writing/conversation continuation. Measure recipient effort against strong alternatives.
4. Test another actual recipient and, when justified, a bounded learned-transfer route. Integrate only capabilities whose dependencies and limits are understood.

The [71-item backlog](BACKLOG.md) records acceptance, dependencies, priority and uncertainty. Its length is inventory, not a promise that every speculative experiment deserves execution. Completed work stays attributable; obsolete work should be retired with a reason. Private ignored evidence requires a separate verified backup/export process: Git exclusion alone is not preservation.

## Concept and validation review

The strongest argument for Glyph is that ordinary rendered files omit the relationships, decisions and permitted futures an agent might need. A durable creation that can resume usefully could spare recipients from reconstructing intent and context. A file can have workflow value even when its realization matches an equally informed textual input.

The strongest challenge is that current captures may encode an author's reconstruction of selected facts instead of retaining the unnamed particularity that made the original meaningful. A generated cat can satisfy every listed attribute while losing its expression, composition or character. The original work must remain available to assessment, including differences omitted from a rubric. The [retention model](RETENTION_AND_FIDELITY.md) already distinguishes capture coverage from receiver faithfulness; experiments must make that distinction observable.

Three origin claims need to remain distinct: native authored state, recorded source state, and observational reconstruction. Reconstructing the supplied PNG does not recover its generator's historical hidden state. Replaying a pinned cache is real persistence but does not make its tensors intelligible to a different architecture. A learned graph or cache projector is a candidate research route, not a verified universal encoder or a promise that a future format never changes.

The audit selected the Fiona panorama as the next real-source test: two `.glf` openings, two equally informed decoded-text baselines and two wrong-state controls through a fixed adapter, with source withheld from recipients and two shuffled independent reviews against the full original and frozen private criteria. It was planned at audit time; the subsequent [completed comparison](FIONA_COMPARISON.md) now owns its observations and limitations. The subsequent [writing comparison](WRITING_COMPARISON.md) now supplies separate reviewed-prose evidence. Unfinished agent work, temporal creations and direct agent-only use remain separate cases; image or prose success cannot stand in for them. The user's broader vision remains intact.

### Existing work and the novelty claim

Primary documentation was checked on 2026-11-29; these systems were not locally reproduced in this audit. They establish relevant alternatives, not automatic equivalence with the whole Glyph objective:

- [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence) documents checkpointed graph state for continuity, interruption and recovery. A strong conversation baseline must include such durable-state workflows, not only a short pasted prompt.
- [LMCache L2 storage](https://docs.lmcache.ai/mp/l2_storage.html) documents persistent KV objects and adapter-specific recovery, with a separately documented volatile DAX path. Persisting tensors alone is therefore not the category's differentiator.
- [Letta's AgentFile notice](https://docs.letta.com/v1-sdk/concepts/agent-file) currently says the old import/export route is retired; the described backup restore creates a new agent with settings/files and an empty chat, with saved messages available as reference. File availability and resumed active state are distinct promises.
- [OpenUSD](https://openusd.org/release/intro.html) already provides structured scene composition, overrides and common operations. A structured scene representation needs to be compared with such source formats, not only with rendered video size.

The existing [landscape](LANDSCAPE.md) retains naming collisions and broader prior work. Glyph remains an internal name; this audit does not claim novelty clearance, legal exclusivity, market demand or a replacement for every file format.

## Verification and limits

Fixes use temporary-store regression checks, HTTP integration tests, CLI checks and source review. They do not control the user's screen, change file associations, launch paid generation or rerun models. Full-suite results and exact changed paths are retained in the YAIML milestone record; the [harness guide](HARNESS.md) summarizes current verification. That initial repair did not include fresh visual inspection. Later [continuation work](AGENT_WORK_COMPARISON.md) separately checked rendered save/retry controls, actual child downloads and independent reopening.

There is no universal capture proof, independent semantic certifier, cross-provider bridge or released recipient application here. The audit improves the path to testing those propositions without converting optimism into evidence or treating present limitations as a reason to abandon the idea.

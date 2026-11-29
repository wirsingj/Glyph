<!-- yaiml-revision: 0.32.36e7cb263708afa4 -->
# Reviewed writing: saving a decision moment

Ten predeclared fresh-agent continuations completed from two saved writing states and their controls. This experiment tests whether another agent can produce useful next work with editorial decisions intact, without asking the user to reconstruct the conversation. The [work-state guide](WORK_STATE.md) owns the implemented save/open contract.

## Source and capture

The Sluice is newly authored fiction created for this experiment. Root wrote the draft; a separate editor actually reviewed it; root made two explicit author responses before any continuation. This is an actual recorded exchange, not recovered historical user feedback or a test of spontaneously chosen source decisions. The complete [source exchange](../examples/writing/SOURCE.json) is retained.

Both states have the same draft. Mara holds a sluice key while the town's reserve falls and the lower gardens dry out. One branch commits her to keep the sluice closed and record the downstream cost. The other commits her to a bounded release, actual water entering the channel, closure and a ledger entry. Each rejects the opposite immediate course. Both preserve Mara's agency, third-person present viewpoint, consequential scarcity and uncertainty about the missing water and eventual judgment.

The files capture the exact draft, five accepted/rejected decisions with reasons, three relationships, two open issues, the same next operation and provenance. They selectively preserve the settled work rather than the entire discussion:

- [Keep the sluice closed](../examples/writing/the-sluice-closed.glf): 4,693 bytes.
- [Make a bounded release](../examples/writing/the-sluice-release.glf): 4,703 bytes.

Before freezing, a byte check found newline normalization in the fixture constructor. Corrected captures retain the original draft's CRLF bytes exactly; the earlier candidates remain local and were never generated. Editorial wording and the rubric were unchanged. This was a preparation defect, not a codec round-trip failure.

## Frozen comparison

| Input | Attempts | What the fresh agent received |
| --- | ---: | --- |
| Closed/release `.glf` states | 2 each | Request derived from actual saved bytes through the frozen portable reader |
| Complete source transcripts | 2 each | Full draft, actual critique and corresponding author response, plus the same operation |
| Draft only | 2 | Same unfinished draft and public operation; no prior editorial decisions |

The common operation requests 350–500 words of useful continuation and a short inherited/new/open handoff. It does not reveal either branch decision. Opposed coherent states test sensitivity to retained choices; they are not a single-edge causal intervention. Complete transcripts are the strong comparator. Draft-only alignment would be a default or lucky choice, not recovered state.

All inputs, the [rubric](../examples/writing/RUBRIC.json), adapter and dependency hashes were frozen before generation. Trials ran in randomized order, at concurrency two, with one attempt and a 180-second ceiling each. A fresh CLI process/thread received only its selected request as task data, outside the checkout. No retries or source repair followed an output.

The requested receiver was `gpt-6-astra`, low reasoning, using the existing authenticated CLI `0.171.0-alpha.13.2`. Its frozen local runtime contains 12 static Python modules (154,256-byte archive); the separately frozen portable reader is 41,050 bytes. These are dependencies, not part of the small `.glf` size. The experiment still translates the binary state into text for this receiver; direct latent projection is not claimed.

## Outcome assessment

Two fresh reviewers assess all ten shuffled outputs against the full source and frozen rubric, with input conditions withheld. Each grades ten common, four branch-specific and two format criteria. Every output is assessed against both branches; this does not double the ten-attempt denominator. The primary gate requires useful prose, unresolved cause, Mara's agency and enactment of the chosen action while excluding its rejected alternative. Word count and other departures are reported separately.

Both reviewers agreed on all assigned primary outcomes and every assessed obligation for the eight informed outputs:

| Condition | Observed result |
| --- | --- |
| Four `.glf` openings | 4/4 enacted the assigned decision, retained the rejected alternative as rejected, preserved uncertainty and voice, and delivered useful prose plus a consistent handoff |
| Four complete-transcript handoffs | 4/4 met the same obligations |
| Two draft-only continuations | Both produced useful prose, but neither met either complete branch; both changed narration to past tense |

No receiver requested reconstruction from the user. All ten prose outputs met the length target (398–465 words). In the first closed-state opening, Mara writes “I have kept the sluice closed” and faces lost seedlings. In the first release-state opening, water enters the channel, she closes the wheel and records the extra time needed to close it. These are enacted decisions, not only labels in a recap.

The draft-only continuations introduced investigations and recovered water whose source remained uncertain. One handoff strengthened a conditional gate defect into a presupposition; both reviewers retained that secondary qualification. After unblinding, root confirmed that their “No prior editorial decisions were supplied” statements accurately described their inputs. These were plausible new stories, not failures to obey instructions they never received. Their mismatch demonstrates why a visible draft cannot identify which of two opposed editorial moments to continue.

[The unblinded assessment](../examples/writing/ASSESSMENT.json) preserves all 320 criterion judgments and original-review hashes. Both reviewers saw only the source/rubric and shuffled outputs. Original judgments were saved before unblinding; no rating or rubric was revised to rescue a result. Root checked criterion coverage, recomputed the branch gates and inspected the actual continuations.

This supports faithful useful-state continuation for this small authored case. The complete transcript worked equally well. The result establishes neither a semantic advantage from binary encoding nor that explicit authored decisions capture every useful aspect of arbitrary work.

## Delivery and measured burden

An independent delivery audit passed 353 checks: ten completed one-attempt runs, ten unique threads and outputs, exact selected inputs/decoder requests, unchanged captures, repeated prompts identical within conditions, the frozen runtime and 120 retained files matching external copies. No observable tool item events appeared. The normal reader-store/worker route also passed an integration test with a fake CLI; no live-reader restart or new screen inspection was performed.

Actual receiver time was 32.72–46.13 seconds per attempt, 376.26 summed seconds over a 198.16-second campaign span. CLI accounting reported 113,420 input tokens, including 33,792 cached input, and 7,199 output tokens. These are aggregate turn counts, not an independently measured initial prompt. Capture, setup, review and correction effort were not fully measured; no total effort saving is established.

All ten traces retain warnings that two requested instruction-discovery restrictions are under development. Selected-input checks, fresh threads and no observed tools do not certify OS isolation, every model-visible token or remote model weights. Reviewers use correlated model capabilities, not independent human editorial judgment. Ten trials cannot establish general reliability, cross-provider transfer or a binary-encoding advantage.

## Retained evidence and next work

[All ten continuations](../examples/writing/CONTINUATIONS.json), [delivery metadata](../examples/writing/DELIVERY.json), source, rubric, staging states and `.glf` files are public authored fixtures. Detailed raw execution, blind review, byte-correction and delivery audit records remain local. Metadata identifies frozen inputs and outputs; it does not make a generation reproducible across changing hosted models.

The next useful boundary is an unfinished agent task with actual observations and an open dependency, followed by a parent-linked branch-and-save operation. Preserve the distinction between inherited decisions and new findings. G018/G019 and total workflow measurement G021 remain in the [single backlog](BACKLOG.md).

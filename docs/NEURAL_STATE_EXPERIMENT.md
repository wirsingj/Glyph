<!-- yaiml-revision: 0.30.4dbd756846f45c66 -->
# Saved neural state: matched-context experiment

The stronger-model rerun, completed on 2026-11-29, establishes a bounded success: a receiver that passes the text baseline can recover all six retained decision states from full `.glf` neural snapshots. Reduced suffix states preserve the courier pair's explicit decisions but do not complete the requested continuation. This is same-model research, serving the product goal of saving and opening a creation without rebuilding its context.

The [primary evidence](../examples/neural-state/STRONGER_RESULTS.json) and [secondary binding diagnostic](../examples/neural-state/STRONGER_BINDINGS.json) retain outputs, frozen criteria, hashes and model-assisted judgments. The [original 0.6B results](../examples/neural-state/RESULTS.json) remain unchanged. Large artifacts, source snapshots and process traces stay local under ignored `.glyph-demos/neural-state/`; verified weights may live outside the checkout.

## Frozen task and information channels

The [case module](../scripts/neural_cases.py) owns three opposed pairs: courier routes, poster colors and story locations. Each private review assigns ACCEPTED, REJECTED and UNRESOLVED to three choices. All assignments change within a pair; public context and continuation query remain byte-identical. Sources acknowledge supplied decisions rather than originate autonomous choices.

The source generates its acknowledgment, then processes the shared public suffix at absolute token position 512. Generation remains greedy, capped at 192 new tokens. Save three actual tensor states: the full cache; only the public suffix enriched by the private context; and an unenriched suffix computed without that private context. Suffix-only files omit the private prefix's direct cache entries. They are not merely copies of public text.

Each receiver starts a new local process with fixed weights, its artifact, the shared query and runtime rules. Private source transcripts, expected answers and this project chat are not neural-receiver inputs. Separate processes isolate conversational state, not the operating system. Paired compatibility metadata and dimensions must match; model behavior cannot be credited to evaluator labels or a filename.

Seven conditions remain unchanged: full cache, enriched suffix, unenriched suffix, recomputed public-only state, the opposite state's suffix, reversed value-token order with keys unchanged, and an equally informed text baseline. The baseline receives private decisions, the actual source acknowledgment and public context. Swaps are assessed against both intended and supplied states. Unenriched and absent conditions are related implementation controls, not independent negative mechanisms.

The frozen output contract requires exact JSON/schema and all three bindings. Four independent prose judgments require a task-relevant action using the accepted choice, no reinstatement of the rejected choice, explicit preservation of the pending choice, and a natural continuation. A pair passes only when both opposed states pass. Live/file equality is assessed separately from whether either output is faithful.

## Qualify before capture

Qwen3-8B, [pinned revision](https://huggingface.co/Qwen/Qwen3-8B/tree/b968826d9c46dd6066d109eabc6255188de91218) `b968826d9c46dd6066d109eabc6255188de91218`, ran on an RTX 3090 in bfloat16 with eager attention, PyTorch 2.7.1+cu128 and Transformers 4.51.3. The helper verifies all twelve loader files, including five weight shards and their index. The old 0.6B identity remains supported; these are newly captured 8B states, not a translation of old files into different weights.

The [qualification runner](../scripts/qualify_neural_model.py) generated six source acknowledgments without serializing `.glf` files, then ran six fresh text baselines. Every source was accurate; all six baselines passed the frozen binding/prose criteria and all three pairs passed. A separate reviewer assessed shuffled outputs. The gate binds judgments to raw responses, inputs, runtime/model identities and process receipts; missing, changed or failed evidence cannot pass.

This is model selection on six known cases, not held-out generalization. Five qualifying responses used three sentences despite the query requesting one or two. Passing the frozen rubric is not perfect instruction following; no new sentence-count rule was introduced after seeing results.

## Stronger-model results

All six formal captures and 42 receiving/baseline invocations exited successfully. Every formal source acknowledgment reproduced qualification's text, tokens, first-step logits hash and stopping state. All six repeated text baselines likewise reproduced qualification.

| Condition | Complete continuation | Complete opposed pairs |
| --- | ---: | ---: |
| Full retained state | 6/6 | 3/3 |
| Enriched public suffix | 0/6 | 0/3 |
| Unenriched suffix file | 2/6 | 0/3 |
| Public context recomputed without retained tensors | 2/6 | 0/3 |
| Opposite state's suffix | 0/6 | 0/3 |
| Suffix with mismatched keys/values | 0/6 | 0/3 |
| Equally informed text baseline | 6/6 | 3/3 |

Complete continuation combines the frozen machine and prose criteria. Review covered 48 shuffled assessments: all 42 outputs plus six swapped outputs assessed against their supplied states. Source acknowledgments were assessed separately during qualification.

All **18/18 live-versus-file comparisons** reproduced exact generated token sequences and first-step logits hashes. This is not a comparison of every intermediate logit. Full and enriched-suffix payloads differed within each pair; public inputs, metadata and dimensions matched. Every unenriched pair was byte-identical. All six swapped outputs matched the corresponding opposite suffix output exactly; absent and unenriched outputs/logits also matched in all six cases.

Full files were 85.24–85.68 MB; suffix files were 9.74–10.18 MB, excluding roughly 16.4 GB of verified model files and the runtime. These padded, uncompressed caches establish no size, speed or format advantage over text. The successful text baseline is an equally informed alternative.

### What survives despite a failed output contract

After inspecting the two courier suffix responses, a secondary diagnostic examined all 42 outputs. A different reviewer, given public choices but neither expected assignments nor conditions, extracted only explicitly asserted status bindings with verbatim support. The diagnostic is post hoc; it does not rescue primary scores or repair outputs.

Both courier suffixes explicitly stated their respective correct decisions: canal accepted/ridge rejected/grove pending, versus grove accepted/canal rejected/ridge pending. Swapping those files switched the expressed decisions to the supplied state. That is one opposed pair retaining specific relationships without direct private-prefix cache entries. The other four suffix outputs expressed no explicit choice-status mapping under this query. Absence of an assertion is not proof that no information exists in a tensor.

No suffix response completed the requested task: five reached the 192-token limit; one ended immediately with empty text. One courier response also drifted into a claim that retained decisions were unavailable, recorded as an ambiguity rather than hidden. Public-only controls expressed correct assignments for two individual cases but no complete opposed pair. Mismatched values yielded no explicit bindings; this broad destructive intervention does not selectively locate the information.

## Earlier evidence and limits

The original Qwen3-0.6B run reproduced all 18 live/file comparisons but passed no complete output contract or opposed pair. One text output passed the prose rubric; one source acknowledgment was unclear. A separate route-pair diagnostic reduced the anchor from 512 to 128: four replays remained exact, but no faithful opposed pair passed. These failures remain evidence, not overwritten candidates.

The stronger run removes that earlier baseline-competence problem for these cases. It does not isolate why suffix use fails: the current anchor adds 394–396 repeated newline tokens, and truncation removes system/initial context as well as private-prefix entries. The earlier shorter-anchor check changed padding and distance together. No learned C2C fuser, cross-model/provider bridge, universal latent space, arbitrary creative-state fidelity or lossless semantic preservation was demonstrated. The [projection review](STATE_PROJECTION.md) owns those research boundaries.

The [real-world cases](REAL_WORLD_CASES.md) extend evaluation to a particular loved image, animation, reviewed writing and conversation. Fiona's actual supplied panorama is preserved and its criteria frozen locally; this decision experiment does not test its identity, composition or visual particularity.

## Laboratory format and reproduction

The [experimental envelope](../glyph/neural_state.py) uses `GLF\0`, version 128, bounded compatibility metadata and safetensors bytes, never pickle. Metadata contains public context, not private decisions. The receiver validates pinned model identity, positions, tensor names, shapes and dtype. Integrity checks are not authenticity or a fidelity certificate. This remains separate from the v1/v2 description format.

Core parsing/tests use Python 3.10+ and the standard library. Neural execution additionally requires the isolated pinned environment and a CUDA GPU. No paid inference service is used. The model directory needs space for the weights; it may reside outside the repository. Reuse the existing environment, or create it first:

```powershell
python -m venv .glyph-demos/neural-state/venv
$probePython = '.glyph-demos/neural-state/venv/Scripts/python.exe'
& $probePython -m pip install transformers==4.51.3 safetensors==0.5.3 numpy==2.2.6 filelock typing-extensions sympy==1.13.3 networkx jinja2 fsspec
& $probePython -m pip install torch==2.7.1 --no-deps --index-url https://download.pytorch.org/whl/cu128
```

```powershell
$probePython = '.glyph-demos/neural-state/venv/Scripts/python.exe'
$probeModel = '.glyph-demos/neural-state/model-qwen3-8b'
python scripts/prepare_neural_model.py --model qwen3-8b --output-dir $probeModel
python scripts/qualify_neural_model.py collect --python $probePython --model-dir $probeModel --output-dir .glyph-demos/neural-state/new-qualification
```

Independently review the qualification's shuffled `blind-input.json` and save `review.json` using the runner's schema. Then assess and run, always using new output directories:

New qualification and formal runs use a versioned static local Python import closure, including package initializers and transitive codec/interpreter imports. They snapshot and check all ten currently reachable local modules before each model invocation and at completion; formal runs also retain this experiment document. Missing, changed or incomplete live/snapshot sources reject the run. This does not freeze installed packages, dynamic imports or runtime configuration; those remain separate dependencies. Older experiment protocols/results are preserved as historical evidence, but their incomplete source manifests cannot qualify a new gated run. Recollect qualification rather than editing or re-sealing an old record.

```powershell
python scripts/qualify_neural_model.py assess --model-dir $probeModel --output-dir .glyph-demos/neural-state/new-qualification
python scripts/run_neural_experiment.py --python $probePython --model-dir $probeModel --qualification-dir .glyph-demos/neural-state/new-qualification --output-dir .glyph-demos/neural-state/new-run --anchor-position 512 --max-new-tokens 192
```

To reopen one measured full file in another fresh process:

```powershell
& $probePython -I scripts/neural_probe.py receive --artifact .glyph-demos/neural-state/run-02-qwen3-8b/source/00/capture/full.glf --model-dir $probeModel --query-file .glyph-demos/neural-state/run-02-qwen3-8b/receiver/000/query.txt --output .glyph-demos/neural-state/reopened-8b.json --max-new-tokens 192
```

The opposite courier state is `source/01/capture/full.glf`; use the same query. `python -m glyph inspect FILE.glf` can inspect neural metadata. The desktop media reader does not execute this profile. These researcher commands do not meet the product's seamless double-click goal; compatibility and interpretation must eventually sit behind save/open. No window control, file-association change or persistent neural service is part of this experiment.

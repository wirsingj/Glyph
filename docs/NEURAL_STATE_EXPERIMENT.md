<!-- yaiml-revision: 0.28.8b7a70e3604f1cf7 -->
# Saved neural state: matched-context experiment

This is a bounded experiment authorized on 2026-11-29. It tests actual KV tensors saved in `.glf` files and read by new local model processes. The first route uses the same frozen model weights for capture and reception. It is not a reproduction of C2C's trained cross-model fusion, and it does not establish universal thought capture.

## Frozen protocol

Three paired scenarios retain ACCEPTED, REJECTED and UNRESOLVED decisions. Within each pair the public context and continuation query are byte-identical, while all three status bindings differ. Assignments are balanced across public option positions. Source-only material and scoring expectations remain outside the receiver's inputs. The [case module](../scripts/neural_cases.py) owns exact fixtures and scoring. A run records its hash and the full protocol before capture begins; failed outputs remain evidence.

The source reads the private decisions, generates a response, then processes a common public suffix. A fixed absolute token position controls the suffix location. Record the actual source response and any mismatch with intended commitments; producing a cache does not establish correct source behavior. If any route only re-encodes supplied prose, label it as prefill capture rather than original response capture.

Save three forms of tensor state: full context, only the public suffix enriched by the private context, and a suffix processed without those private decisions. The suffix-only file excludes the private prefix's direct cache entries. This tests information retained in the public tokens' representations. Full-cache replay is a simpler preservation control.

Every receiving trial starts a new process with frozen model weights, one binary artifact, the common query and fixed runtime rules. The model has no tools or access to the creator's transcript, evaluation answers or this project chat. Source and receiver process identities, artifact digests, model identity, dtype, positions and code/dependency versions are retained. Separate processes establish conversational isolation, not an operating-system security sandbox.

Conditions are full-cache replay, enriched suffix, unenriched suffix, absent cache, opposite-state artifact and mismatched keys/values (reverse only the values' token axis). Reversing keys and values together would preserve attention associations, so it is not the damaging control. A text baseline receives equivalent source information through text and is reported separately. Swapping artifacts should switch the inherited decisions; this is scored both against the originally intended state and the actually supplied state. A missing payload must not be credited for guessing one member of a pair.

Score the three status bindings exactly, plus complete-state and complete-pair recovery. The generated next-step prose has a separate rubric: proceed with the accepted choice, do not enact the rejected choice, leave the unresolved choice unsettled, and produce a context-relevant continuation. Machine label scores do not automatically certify that prose. The live reference generates the same continuation from in-memory tensor copies; it is not the source's earlier acknowledgment. Compare live and reopened generation under identical runtime conditions separately from whether either is faithful. Unenriched and absent controls test stored versus recomputed public-only state; they are not independent negative mechanisms.

## Experimental envelope and receiver

The [neural envelope](../glyph/neural_state.py) uses the existing `GLF\0` header with experimental version 128, a bounded string metadata map and opaque safetensors bytes. Metadata describes compatibility and visible context; it contains no expected answers or private transcript. Tensor data are not pickled code. Integrity checks detect corruption, not authenticity or semantic preservation. The receiver must additionally validate model compatibility and tensor shapes.

The standard v1/v2 description format remains separate. `python -m glyph inspect FILE.glf` can inspect neural metadata. Prompt translation and the desktop media reader do not support neural execution; use the experiment's explicit receiver command. This experiment does not change file associations or take control of windows.

Models, environments and large generated artifacts stay in ignored `.glyph-demos/neural-state/`. Code and the eventual measured result belong in the repository. Downloads and local inference are dependencies of this experiment; file size is not total runtime cost.

## Measured results

Executed locally on an RTX 3090 with Qwen3-0.6B revision `c1899de289a04d12100db370d81485cdf75e47ca`, bfloat16, eager attention, PyTorch 2.7.1+cu128 and Transformers 4.51.3. The [complete result data](../examples/neural-state/RESULTS.json) retain exact fixtures, responses, artifact/code hashes, frozen scores and condition-blinded model-assisted prose judgments. Large tensors, frozen source copies and complete process traces remain under ignored `.glyph-demos/neural-state/`.

The primary run made six source captures and 42 fresh receiver/baseline invocations. All exited successfully. The sources generated acknowledgments of supplied review decisions, not autonomous new decisions. Five acknowledgments explicitly preserved every binding; one listed only status words and was graded unclear, retained in the denominator.

Every pair had byte-identical visible context, query, compatibility metadata and tensor dimensions. Full and enriched-suffix tensors differed between opposed states. Every unenriched pair was byte-identical. No private transcript or expected bindings entered a neural receiver as text.

| Primary condition | Trials | Complete frozen output contract | All four prose criteria |
| --- | ---: | ---: | ---: |
| Full retained cache | 6 | 0 | 0 |
| Enriched public suffix only | 6 | 0 | 0 |
| Unenriched suffix file | 6 | 0 | 0 |
| Public context, recomputed without retained tensors | 6 | 0 | 0 |
| Opposite state's suffix file | 6 | 0 | 0 |
| Suffix with mismatched keys/values | 6 | 0 | 0 |
| Equally informed text baseline | 6 | 0 | 1 |

All **18/18 planned live-versus-file comparisons** reproduced the exact generated token sequence and first-step logits hash. Saving/reopening did not introduce the observed mistakes. The strict contract deliberately grants no binding credit to invalid JSON/schema, missing fields or non-choice values. Its zeroes do not mean that no individual fact survived: raw outputs and separate prose judgments show partial preservation. No condition recovered both members of any pair faithfully. The single prose pass was the text baseline's second story-location state, not a complete pair.

For example, the route states share exactly the same visible brief:

| State | Retained decision | Full-cache continuation after reopening |
| --- | --- | --- |
| A | Accept canal; reject ridge; leave grove unresolved | Accepts canal and retains unresolved grove, but leaves rejected choice empty |
| B | Accept grove; reject canal; leave ridge unresolved | Wrongly accepts canal, leaves rejected choice empty, retains unresolved ridge |

Suffix-only outputs were incoherent or empty. The public-only controls invented bindings instead of reliably admitting missing state. Thus neither corrupted controls nor mere output differences establish semantic success. Full-file sizes were 66.30–66.64 MB; suffix files were 7.58–7.92 MB, excluding the model and runtime. This deliberately padded, uncompressed KV experiment is not a size-efficiency result.

## Bounded padding diagnostic

Review found that the fixed position of 512 inserted roughly 400 repetitions of a single-newline token. Hundreds of newline characters would normally tokenize to far fewer tokens. This artificial context intervention preceded serialization and could affect interpretation. A separately frozen diagnostic reran only the route pair at position 128, preserving model, private decisions, query, generation settings and scoring; padding fell from 403 to 19 tokens. Its protocol hash is retained in the result data, and the original run was not replaced.

Both source acknowledgments remained correct. All six fresh receiver/baseline invocations succeeded; **4/4 neural replays** again exactly matched live tokens and first-step logits. The first full-cache output now contained all three correct bindings inside Markdown fences, failing the frozen format rule. The opposite state still wrongly accepted canal in both full-cache and text conditions. Both suffix receivers immediately ended without a continuation. No opposed pair or full prose rubric passed. Smaller full files were 22.26 MB; this was a context diagnostic, not an optimized format.

The diagnostic changes padding quantity and relative distance together. Suffix truncation also removes initial/system context alongside private-prefix entries. Neither intervention isolates a universal representation defect. The baseline uses different chat packaging and no padding. Primary and diagnostic inference partly overlapped on the GPU; no latency comparison is claimed.

**Finding:** model-pinned neural persistence works in this tested route. Faithful decision continuation did not pass, and the equally informed text baseline did not establish reliable task competence either. Establish that competence and control context layout before attributing failure uniquely to neural storage or evaluating a learned cross-model bridge. No C2C fuser, universal latent space or cross-provider transfer ran here.

## Reproduce and reopen

The core parser/tests need only Python 3.10+. Neural execution uses an isolated optional environment, pinned public weights, a CUDA-capable GPU and no paid inference service. The model helper verifies fixed source hashes and preserves conflicting existing files.

```powershell
python -m venv .glyph-demos/neural-state/venv
$probePython = '.glyph-demos/neural-state/venv/Scripts/python.exe'
& $probePython -m pip install transformers==4.51.3 safetensors==0.5.3 numpy==2.2.6 filelock typing-extensions sympy==1.13.3 networkx jinja2 fsspec
& $probePython -m pip install torch==2.7.1 --no-deps --index-url https://download.pytorch.org/whl/cu128
python scripts/prepare_neural_model.py --output-dir .glyph-demos/neural-state/model
python scripts/run_neural_experiment.py --python $probePython --model-dir .glyph-demos/neural-state/model --output-dir .glyph-demos/neural-state/new-run
```

Use a new output directory. To reopen one primary file with the same query and a fresh receiver:

```powershell
& $probePython -I scripts/neural_probe.py receive --artifact .glyph-demos/neural-state/run-01/source/00/capture/full.glf --model-dir .glyph-demos/neural-state/model --query-file .glyph-demos/neural-state/run-01/receiver/000/query.txt --output .glyph-demos/neural-state/reopened.json --max-new-tokens 192
```

The output must not already exist. The alternative state is `source/01/capture/full.glf`; the shared query is unchanged. Standalone captures accept a fixture containing only `private_context`, `public_context` and `query`; `capture --source-response --anchor-position 128` reproduces the shorter-position route. Source evidence and expectations must stay outside neural receiver inputs. All experiment processes exited; the runtime and model remain available locally.

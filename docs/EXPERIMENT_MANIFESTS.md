<!-- yaiml-revision: 0.32.36e7cb263708afa4 -->
# Freezing an experiment

The [manifest tool](../scripts/experiment_manifest.py) binds an experimental claim to actual inputs before generation. It is harness infrastructure, separate from the `.glf` format. It does not run an agent, certify fidelity or prepare an isolated recipient.

Keep two local JSON documents: a plan with opaque asset IDs and declarations, and bindings mapping those IDs to existing files. Binding paths resolve relative to the bindings document. Plans require:

| Field | Meaning |
| --- | --- |
| `schema_version`, `experiment_id` | Version 1 and a bounded identifier for a new experiment. |
| `origin_mode`, `capture_boundary` | `recorded_state`, `native_authorship` or `observational_reconstruction`, with the scope actually captured. |
| `operation`, `allowed_variation` | Intended use and a list of permitted differences. |
| `assets` | `{id, role}` entries for actual source, capture, request, adapter and rubric files; optional dependency files. |
| `conditions`, `trial_count` | Each condition has `id`, `kind`, `description`, `trials`, `input_assets`; trial totals must match. |

Condition kinds are `glyph`, `informed_baseline`, `wrong_state` and `diagnostic`. Each names its actual request and adapter; Glyph and wrong-state conditions also name their actual capture. The tool checks references and roles, not whether a purported wrong-state control is scientifically useful. The [synthetic test fixture](../tests/test_experiment.py) supplies a complete schema example; it is not evidence from a real creation.

```powershell
python -m scripts.experiment_manifest freeze --plan plan.json --bindings local-bindings.json --output new-manifest.json
python -m scripts.experiment_manifest verify --manifest new-manifest.json --bindings local-bindings.json --sha256 SAVED_MANIFEST_HASH
```

Retain the returned hash independently. Freeze creates a new canonical manifest containing declarations, byte sizes and SHA-256 hashes, never the bindings or asset contents. Existing output is not overwritten. Verification detects changed manifest bytes and missing/changed inputs. A new source, capture, request, adapter or rubric requires a new run; never repair old evidence to pass verification.

Publication uses a temporary file and exclusive atomic hardlink, requiring a supporting filesystem. Files must be regular and within bounds: 128 assets, 128 MiB per asset, 512 MiB combined, 64 conditions, 1,000 trials and 1 MiB JSON. Paths may be rebound after moving evidence only when hashes still match. Declarations can themselves contain private information; this is not a sanitization or publication tool. Hashes are not signatures or a guarantee against hostile concurrent writers. Verify again before use.

The tool has synthetic failure/relocation/CLI coverage. The [real-world cases](REAL_WORLD_CASES.md) own actual protocols and the [backlog](BACKLOG.md) owns implementation status.

## Recipient, result and review packages

The [package tool](../scripts/experiment_packs.py) consumes a verified manifest and local bindings. `prepare` creates a private coordinator index and separate opaque recipient folders containing exactly their declared capture/request/adapter/dependency files. Source/rubric roles, byte-identical aliases, complete raw/base64 embeddings and explicit original references are rejected. This does not certify absence of semantic leakage or isolate operating-system access. Copy the selected folder to the recipient; never supply the coordinator index, source or rubric.

`record` verifies the files actually handed off and retains one exclusive receipt with success, failure or unsupported status, optional output, supporting evidence and duration. `review` verifies all declared trials, labels missing ones not attempted, and creates a shuffled `reviewers/` folder with the original/rubric and opaque outputs. Its private condition mapping stays outside that folder. `export` produces metadata only: counts, hashes, statuses and timings; no source, result, free-text explanation or personal path is published by default. These are agent tools, not steps the eventual recipient should have to manage.

```powershell
python -m scripts.experiment_packs prepare --manifest manifest.json --bindings local-bindings.json --sha256 MANIFEST_HASH --output new-pack
python -m scripts.experiment_packs record --help
python -m scripts.experiment_packs review --help
python -m scripts.experiment_packs export --help
```

The [fixed image receiver](../scripts/experiment_image_receiver.py) supports this bounded experiment. A description file is decoded by a fresh isolated Python process through a hash-pinned portable reader; the text baseline supplies the exact decoded request. Both use one fixed Codex image route, a new external working directory, frozen code/configuration/binary identities, selected environment variables and requested instruction/tool restrictions. Source pixels and rubric are not supplied to generation. A terminal receipt retains each attempt and duration without supervisor retries.

The receiver is pinned to the locally verified CLI version and needs existing authentication. Instruction separation is not an OS sandbox or proof of every model-visible token: prompt diagnostics can still show generic host guidance, and CLI traces may omit image-tool arguments. Report those limits. Fake-command tests establish routing, refusal and exact Glyph/text prompt equality; actual generation and semantic preservation need their own evidence. Changes to this experimental adapter do not silently modify the installed reader's default runtime policy.

## Fixed writing receiver

`scripts/experiment_text_receiver.py` retains one fresh text attempt from an exact, hash-bound UTF-8 request. Its descriptor freezes the installed CLI, requested model/configuration, static local import closure, environment-key allowlist and 180-second single-attempt bound. For a file opening, first run the frozen portable reader against the actual `.glf` in the recipient directory and retain the decoder and derived request. The adapter preserves the prompt, CLI events, final structured output, request/result hashes and terminal receipt; no automatic retry runs. It checks the descriptor before and after generation.

The [writing comparison](WRITING_COMPARISON.md) uses this route with complete source-transcript baselines and draft-only controls. Fresh processes, selected inputs and requested instruction/tool restrictions do not establish OS isolation or complete visibility into model context. Static dependency coverage does not freeze remote model weights. The original Fiona runtime remains retained unchanged; current image descriptors include the newly imported work-state module.

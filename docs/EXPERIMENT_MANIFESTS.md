<!-- yaiml-revision: 0.30.4dbd756846f45c66 -->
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

The tool has synthetic failure/relocation/CLI coverage; it has not frozen or executed the Fiona comparison. Its capture and adapter inputs must exist first. Recipient isolation, shuffled review packs and attributable output collection remain G014; the [real-world cases](REAL_WORLD_CASES.md) own the actual protocol and the [backlog](BACKLOG.md) owns implementation status.

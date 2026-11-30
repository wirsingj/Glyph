<!-- yaiml-revision: 0.34.e455e9f141664f16 -->
# Bounded video realization

`glyph-stage-plan-1` is an experimental rendering profile for a small, articulated two-puppet stage. A receiving agent translates the selected Glyph request into a validated data plan; trusted local code renders that plan. The creation remains `.glf`. The resulting MP4 is one realization, not a replacement file or proof that every video concept can be reconstructed.

A video `REALIZE` record must explicitly opt into the profile. Its style string begins with the exact, case-sensitive prefix **`glyph-stage-plan-1; `**, including the semicolon and following space. For example, using the Python record API:

```python
Record("REALIZE", (
    "video",
    "glyph-stage-plan-1; A silent miniature with explicit motion and captions",
))
```

The prefix selects a limited adapter; it does not supply the creation's meaning. The captured entities, relationships, requirements and allowed variation remain the creative input. An agent should report inability when those requirements exceed the adapter rather than quietly omit them.

## Data contract

[film_plan.py](../reader/film_plan.py) exports `PLAN_SCHEMA`, `plan_json_schema()`, `validate_plan()`, `loads_plan()`, `load_plan()` and `sample_plan()`. The plan schema identifier is `glyph-stage-plan-1` without the style-prefix semicolon.

The plan explicitly supplies two actors named by data, with IDs `a` and `b`; each selects the `dwarf` or `elf` puppet library, colors, initial position, facing and whether a ring is worn. It also supplies title/subtitle text, scenery flags and palette, and camera keyframes.

The optional timeline supports `move`, `face`, `hold`, `caption`, `lean`, `forehead`, `kiss`, `spark` and `spark_between_rings`. Each event declares its interval and relevant actors or parameters, ordered by start time. Facing overrides direction only during its interval. The ring-relative spark tracks the actual posed ring centers; the absolute spark uses coordinates. Both ring-bearing actors must be declared for the former. Adjacent same-pair holds preserve shared hands, and a hold lasting to the film cut stays joined through the last frame; actual gaps still release. No dialogue, contact, spark, departure, return or story sequence is inserted automatically. An empty timeline with a fixed camera is static.

Validation rejects unknown/missing fields, invalid cast references, duplicate JSON keys, nonfinite or out-of-range numbers, conflicting event intervals, excessive text and external references or executable-shaped payloads. Sparks must include an actual sampled frame strictly inside their interval; positive duration alone can render no glint. This is not a guarantee of perceptual visibility. Plans are limited to 64 KiB, 64 events and eight camera keyframes. Film duration is 2–30 seconds at 12–30 integer fps and must span whole frames; even dimensions range from 320×180 to 1280×720. Plan data cannot choose code, plugins, asset URLs or filesystem paths.

The [four-kind opener test](OPENER_VALIDATION.md) exposed delayed inner-hand contact at a correctly declared start. The adapter now establishes inner contact on the first active frame, including a hold starting between frame times. This currently snaps into contact rather than anticipating it; outer-hand entry and nonterminal release retain their easing. A terminal hold stays joined through the cut. This correction does not rewrite the earlier failed film or establish unrestricted contact semantics.

## Trusted execution

[blender_film.py](../reader/blender_film.py) constructs and animates the scene. [codex_worker.py](../reader/codex_worker.py) connects planning to validation and rendering. The planner receives the selected decoded request and generic schema; its output is data, not executable Python.

The current runtime is Python 3.10+ for the reader and a locally installed Blender 5.1 runtime with Workbench and FFmpeg/H.264 support. The worker probes that capability before advertising video support. Other Blender versions are not currently supported. The rendering check used Blender 5.1.2.

For an already validated plan, from the repository root:

```sh
blender --background --factory-startup --python-exit-code 1 \
  --python reader/blender_film.py -- \
  --plan plan.json --outdir render-output --render
```

The caller chooses these paths. Output is `render-output/realization.mp4` plus `render-evidence.json`; `--preview` additionally emits five representative PNGs. `--python-exit-code 1` makes script failure visible to the caller. Renderer receipts and MP4 structure checks establish execution evidence; they do not establish semantic fidelity.

The output is silent, with literal captions when requested. The stage has a fixed limited puppet/scenery library and simplified articulation. It has no speech synthesis, arbitrary imported assets, photoreal character model or unrestricted video generation. Meaningful motion changes limbs, heads, hands and positions rather than merely moving a camera over a still image.

## Observed controls

On 2026-11-29, the initial 11 [contract/timeline tests](../tests/test_film_plan.py) passed. Separate background renders produced two six-second, 640×360 H.264 MP4s at 20 fps; Blender decoded 120 frames from each.

- The negative control had no events, a fixed camera, no rings and disabled optional scenery. Its five preview pixel buffers were identical, and inspected frames showed no invented caption, contact or spark. PNG file hashes differed because of metadata; decoded pixels were compared.
- A neutral control supplied movement, a spark, a caption, hand holding, leaning, contact and camera changes. It rendered successfully; representative gesture and caption frames were inspected. These checks exercised the adapter, not a source-to-recipient fidelity comparison.

Local ignored evidence is retained under `.glyph-demos/film-adapter-check/verification.json`, with plans, logs, previews and MP4s alongside it. Verification comprised sampled-frame inspection and actual MP4 decoding, not full human playback or a claim of universal concept capture.

A source-to-recipient trial then exposed relational failures: an absolute spark missed the rings, walking left both actors facing away, and animation fades broke required hand contact. The candidate remains retained. Explicit facing, ring anchors and continuous declared holds address those receiving-adapter failures without changing the captured file. Seventeen expanded contract tests and background geometry checks passed; eight sampled poses verified ring anchoring and hand continuity, with four previews inspected. Detailed local evidence is in `.glyph-demos/film-adapter-check/relations/`.

A fresh second film corrected those observed relationships in its actual encoded frames. Its captured file and selected request were unchanged, and the exact receiving modules were snapshotted and hash-checked. Subsequent spark-frame regressions bring the contract suite to 19 passing tests; the second trial's unchanged plan still validates. Quiet spark visibility and fast teasing captions remain presentation limitations, and the finite puppet library remains a material dependency.

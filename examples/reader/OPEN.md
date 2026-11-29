<!-- yaiml-revision: 0.30.4dbd756846f45c66 -->
# Open a Glyph with an agent

This reader requires Python 3.10+ and no installed Python packages. Give the receiving agent `glyph-reader.pyz` once; subsequent creations need only their `.glf` file. The reader interprets the captured state; the agent supplies the requested capability.

From a directory containing the reader and the received artifact:

```powershell
python -I glyph-reader.pyz inspect creation.glf
python -I glyph-reader.pyz inspect creation.glf --json
python -I glyph-reader.pyz run creation.glf --output request.txt
python -I glyph-reader.pyz run creation.glf --as text --output text-request.txt
```

Ask a capable agent to realize the exact UTF-8 contents of the selected request, without adding a remembered source, external source references or a new creative brief. `--as` selects a form declared by the creation; omission uses its first declared form. Save the result beside the received file. Existing output paths are protected; use fresh names for another realization.

The current archive supports single-form v1 and multi-form v2 files, plus metadata inspection of experimental version-128 neural snapshots. Neural continuation uses the separate pinned runtime in the [neural-state experiment](../../docs/NEURAL_STATE_EXPERIMENT.md); `run` refuses to substitute a description prompt for those tensors. The exact original image-request archive used for the first clean-recipient experiment is retained as [glyph-reader-v1.pyz](glyph-reader-v1.pyz); its historical evidence remains attributed to that version. Neither archive is an offline model or desktop installer. The [local reader](../../docs/READER.md) supplies Windows opening, form and agent selection, and delivery for description files. The shared artifact remains `.glf`; saved media is realization evidence.

To rebuild this portable reader from the repository:

```powershell
python scripts/build_reader.py --output another-reader.pyz
```

Structured inspection reports the detected profile, container integrity and supported forms. It does not certify authenticity, semantic fidelity or model/tensor compatibility. The checkout also provides `python scripts/doctor.py creation.glf --json` for non-generating opening guidance; the doctor is separate from this portable archive.

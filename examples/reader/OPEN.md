<!-- yaiml-revision: 0.21.5926d4c0e75d0e9f -->
# Open a Glyph with an agent

This reader requires Python 3.10+ and no installed Python packages. Give the receiving agent `glyph-reader.pyz` once; subsequent creations need only their `.glf` file. The reader interprets the file; the agent provides its image-generation capability.

From a directory containing the reader and the received artifact:

```powershell
python -I glyph-reader.pyz inspect creation.glf
python -I glyph-reader.pyz run creation.glf --output request.txt
```

Ask the agent to generate an image using the exact UTF-8 contents of `request.txt`, without adding a remembered source, other image references or a new creative brief. Save the resulting image beside the received file. Existing output paths are protected; use a fresh request/output name for another realization.

The first reader supports image requests. It is not an offline image model or an automatic desktop file association. A clickable reader is the next integration; it must expose missing renderer capability rather than imply that every AI already understands this extension.

To rebuild this portable reader from the repository:

```powershell
python scripts/build_reader.py --output another-reader.pyz
```

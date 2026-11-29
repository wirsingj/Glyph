<!-- yaiml-revision: 0.23.015853b3f9531e7a -->
# Open a Glyph with an agent

This reader requires Python 3.10+ and no installed Python packages. Give the receiving agent `glyph-reader.pyz` once; subsequent creations need only their `.glf` file. The reader interprets the file; the agent provides its image-generation capability.

From a directory containing the reader and the received artifact:

```powershell
python -I glyph-reader.pyz inspect creation.glf
python -I glyph-reader.pyz run creation.glf --output request.txt
```

Ask the agent to generate an image using the exact UTF-8 contents of `request.txt`, without adding a remembered source, other image references or a new creative brief. Save the resulting image beside the received file. Existing output paths are protected; use a fresh request/output name for another realization.

This retained archive is the original image-request reader used for the first clean-recipient experiment. It is not an offline image model or a desktop installer. The newer [local reader](../../docs/READER.md) supplies Windows opening, an agent selector and image/text delivery. Neither bundles a permanently running model service. The shared artifact remains `.glf`; saved media is realization evidence.

To rebuild this portable reader from the repository:

```powershell
python scripts/build_reader.py --output another-reader.pyz
```

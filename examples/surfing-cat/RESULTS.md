<!-- yaiml-revision: 0.21.5926d4c0e75d0e9f -->
# Surfing-cat round trip

## Capture and import

The generated [source](source.png) was visually inspected and captured as 18 explicit concept records. The [criteria](CRITERIA.md) were fixed before generation of a candidate. The original prompt is retained for provenance, not supplied to the recipient.

| Artifact | Observed value |
| --- | --- |
| [surfing-cat.glf](surfing-cat.glf) | 2,520 bytes; binary GLF v1; 18 records |
| Artifact SHA-256 | `f9ad2d905fa5cf35afc9a69177abc2b2a950964c1e9ac8b34d10e86a6191ea8a` |
| [realization-request.txt](realization-request.txt) | 3,116 UTF-8 bytes, derived from the imported artifact |
| Request SHA-256 | `d7115a807fb61386d873e8ee0167a5c1b4134b1403058a5097f9690cf603f4f0` |
| Source SHA-256 | `97da7554e06cc82695564b86b1e9428bcf6f4d1dd73aa2af4c16b27357591ea6` |

Executed from the repository root:

```powershell
python scripts/capture_surfing_cat.py --output examples/surfing-cat/surfing-cat.glf
python -m glyph inspect examples/surfing-cat/surfing-cat.glf
python -m glyph run examples/surfing-cat/surfing-cat.glf --output examples/surfing-cat/realization-request.txt
```

The exporter and request writer refuse existing destinations; use a new filename to repeat them. An independent test agent verified exact decode/re-encode equality and byte equality between the saved request and the interpreter's result. It also ran a copied reader and artifact in an isolated directory containing no source image, original prompt or capture script; the request was byte-identical.

## Realization and assessment

A fresh recipient agent was started without the parent conversation. It received only the portable reader and `.glf` in a separate directory, generated its own request with `python -I`, and passed that exact request to the built-in image tool with no reference images or prompt additions. The source and request hashes matched the values above.

The [first realization](realized-01.png) was generated successfully. Its SHA-256 is `f4811e4765bf1288f9ed55493243bdfad620766fe87a3c166facab7dcf26e03f`. Root visual inspection finds the tabby, surfing relationship, board colors and wave arrangement recognizable; the closer framing, more frontal face and larger foreground board are visible differences. A separate fidelity challenge follows; no numerical score or general reliability claim is assigned.

The reader used for this run is [glyph-reader.pyz](../reader/glyph-reader.pyz), SHA-256 `0010c93f67f5075ed64d2333b91e28b34828cd3ef4e32880bf51cc63e1e7a880`. It is 12,945 bytes and requires Python 3.10+; image generation remains an agent capability. The fresh-agent procedure separates conversational context by assignment, not an OS security sandbox or proof about the image provider's internal state.

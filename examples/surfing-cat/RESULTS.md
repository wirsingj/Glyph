<!-- yaiml-revision: 0.20.985f3f2c3dc0759f -->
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

Pending: generate an image from the decoded request and compare it with the frozen source criteria. Export/import is observed; image fidelity is not yet established.

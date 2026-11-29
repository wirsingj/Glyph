<!-- yaiml-revision: 0.23.015853b3f9531e7a -->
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

The [first realization](realized-01.png) was generated successfully. Its SHA-256 is `f4811e4765bf1288f9ed55493243bdfad620766fe87a3c166facab7dcf26e03f`.

Two specialist agents independently viewed both images against the frozen criteria. Both found the photographic surfing essence and substantial scene continuity preserved: wet tabby-and-white cat, cream/yellow board, upper-left wave curl, right-side spray/sky and low water perspective. Both also identified consequential differences:

- The face/gaze turns toward the viewer rather than decisively image-right.
- Cat and board occupy much more of the frame; the board nose dominates the foreground.
- The forward leg's white-versus-striped coat distribution differs; tail angle and exact face markings also change.

**Observed judgment: successful execution and retained broad essence; partial particularity with meaningful composition and gaze drift.** The original criteria allowed small framing/pose differences but did not quantify them; they have not been loosened to excuse this result. This is one model-assisted comparison, not a fidelity percentage, blind human study or repeatability result.

The actionable capture gap is the coupled relationship among camera, gaze, body, board direction and spatial proportions. Merely retaining those words did not enforce the intended geometry. A later revised capture should be evaluated as a new candidate while retaining this original case and its result.

The reader used for this run is [glyph-reader.pyz](../reader/glyph-reader.pyz), SHA-256 `0010c93f67f5075ed64d2333b91e28b34828cd3ef4e32880bf51cc63e1e7a880`. It is 12,945 bytes and requires Python 3.10+; image generation remains an agent capability. The fresh-agent procedure separates conversational context by assignment, not an OS security sandbox or proof about the image provider's internal state.

## What another click means

An actual click in the local reader queued a second image job. The connected agent used the exact same decoded request, with no source image, and delivered [realized-02.png](realized-02.png), 2,747,069 bytes, SHA-256 `745f79ec154286a9e33de55446c8b5810ba5e55a8d1b06eebaeffc85d9647327`. The viewer displayed the returned image. This establishes another executed realization through the bridge, not an independent fidelity assessment of the second candidate. The original `.glf` remained unchanged and is the reader's **Save Glyph** output.

Create a fresh candidate realization from the unchanged captured state using the preferred available capable agent. A new result is not automatically a verified match; a cached image must remain labeled as an existing realization. Novelty alone neither proves nor defeats fidelity. Turning this still into new events requires continuation or an authored dynamic definition; the still-image result does not establish a previously captured five-second animation.

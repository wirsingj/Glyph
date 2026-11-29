<!-- yaiml-revision: 0.24.c4c2bd29f8d1d48f -->
# Opening a Glyph

**The file you create, save and share is `.glf`.** The reader interprets its captured creation and asks a capable agent to bring it into form. Images and prose generated during the first experiment are realizations and assessment evidence, not replacement deliverables for the Glyph.

## On this Windows checkout

The current-user opener is installed. Opening the [surfing cat](../examples/surfing-cat/surfing-cat.glf) requests a fresh realization, starting or reusing the local Codex image worker when needed. The previous result stays visible while generation runs. [Tomorrow's Train](../examples/story/tomorrows-train.glf) currently needs a separately connected text-capable agent. **Save Glyph** downloads the creation's unchanged `.glf`; it does not recapture the displayed result or claim lossless stabilization.

The reader is a local Python application with a browser view. It binds only to `127.0.0.1`, keeps its runtime store in `%LOCALAPPDATA%/Glyph/reader`, and needs Python 3.10+. The checkout must remain at its installed path. Reinstall after moving it:

```powershell
python scripts/install_windows_reader.py install
python scripts/install_windows_reader.py status
```

Registration preserves an existing different Windows choice and keeps a local backup. `remove` restores registration values still owned by this installation. It does not override protected Windows UserChoice. The approach follows [Microsoft's file-type registration guidance](https://learn.microsoft.com/en-us/windows/win32/shell/fa-file-types).

For other systems or development:

```powershell
python -m reader examples/surfing-cat/surfing-cat.glf --state-dir .glyph-reader --port 8765
```

The [portable reader](../examples/reader/OPEN.md) separately demonstrates interpretation without this checkout; it is an image-request CLI, not the desktop viewer installer.

## Connected agents and fresh realizations

Opening a file, importing one through the picker, clicking its image or choosing **Realize again** requests a fresh realization. An already pending request for the same creation is reused. A job retains the imported artifact and exact derived request. The agent returns a new realization without changing the creation. Previous, queued and fresh results remain distinguishable; unavailable capability is reported explicitly. Polling, saving and merely refreshing the page do not generate anything. A preferred capable agent is selected when available.

The local image adapter uses the installed, signed-in Codex CLI in a background worker. Each claimed job starts one bounded CLI generation turn; no UI control or separate API key is involved. It preserves the Glyph identity, verifies a fresh PNG from that exact CLI thread, and delivers it through the bridge. It fails explicitly on missing authentication, generation failure or timeout, without automatically retrying. Another deliberate opening can start a new worker after failure. Other agents can register through the same bridge; arbitrary running applications are not assumed compatible.

The worker is also available directly with `python -m reader.codex_worker --state-dir PATH`. Its local status file reports readiness, active job and errors. This is an image adapter, not a universal provider or media runtime. The [Glyph realization method](../.yaiml/skills/yaiml-glyph-realize/SKILL.md) preserves the reusable agent workflow.

Agents use the local bridge explicitly:

```powershell
python -m reader.agent --state-dir "$env:LOCALAPPDATA/Glyph/reader" register --id codex-session --name "Codex in this chat" --capabilities image text conversation
python -m reader.agent --state-dir "$env:LOCALAPPDATA/Glyph/reader" next --id codex-session
```

`next` returns an assigned job, expected creation hash and artifact/request paths. Use the exact request as creative input, then call `complete --id ID --job JOB --result PATH`; retain the claim token for explicit ownership checks. Use `fail` for an actual failure. Registration/claim refreshes availability; agents expire after 120 seconds without a heartbeat, or become unavailable immediately through `/api/agent/offline`. Unclaimed jobs and claims each expire after five minutes. The local worker bounds generation to 260 seconds and keeps availability heartbeats; those do not extend a claim. The bridge does not grant permission for unrelated actions.

Current delivery supports generated PNG images and UTF-8 text/conversation realizations internally. Video descriptions can be opened, but no video delivery adapter is available. The reader reports this instead of pretending that moving a still image establishes captured animation. [Fiona's future demo](../examples/fiona/BRIEF.md) keeps `.glf` as its output.

## Observed checks and remaining boundary

The [cat experiment](../examples/surfing-cat/RESULTS.md) records clean-recipient generation, a browser-click job, and two later automatic opening jobs completed by the local worker. Both returned distinct fresh PNGs while preserving the same `.glf`. Their CLI logs establish submitted input, completion and thread-local output; they omit image-tool arguments, so exact downstream forwarding and semantic fidelity are not certified. The story case exercises text delivery. Unit and HTTP checks verify parsing, dispatch, claims and delivery separately from fidelity.

The UI uses an original editorial, photo-led composition informed by the [Story](https://html5up.net/uploads/demos/story/) and [Multiverse](https://html5up.net/uploads/demos/multiverse/) references. No template code or assets were copied. Image and text flows were inspected in the in-app browser. Direct inspection inside Firefox was stopped by Computer Use because URL-policy enforcement is unsupported for that Windows browser; that check remains incomplete. The later **Save Glyph** change passed byte-level HTTP and JavaScript checks but was not rechecked visually. The user objected to screen control; subsequent verification uses files and command-line tests.

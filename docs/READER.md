<!-- yaiml-revision: 0.23.015853b3f9531e7a -->
# Opening a Glyph

**The file you create, save and share is `.glf`.** The reader interprets its captured creation and asks a capable agent to bring it into form. Images and prose generated during the first experiment are realizations and assessment evidence, not replacement deliverables for the Glyph.

## On this Windows checkout

The current-user opener is installed. Open the [surfing cat](../examples/surfing-cat/surfing-cat.glf) or [Tomorrow's Train](../examples/story/tomorrows-train.glf) with Windows to launch the local reader. It shows the most recent available realization immediately. **Save Glyph** downloads the creation's unchanged `.glf`; it does not claim to capture a newly generated frame as a new concept-state.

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

Choose an available agent and click the image or **Realize again**. A job retains the imported artifact and exact derived request. The agent returns a new realization, which appears without changing the creation. Existing and pending realizations are labeled separately. A preferred capable agent is selected when available; the reader does not guess that an arbitrary running application has rendering capabilities.

The current bridge is an actively participating agent, such as Codex in this chat. It is not an installed, permanently running model service. Without one, files and previous realizations still open; fresh-generation controls explain the missing capability. Image generation in the observed run used the built-in image tool; story text came from a fresh receiving agent.

Agents use the local bridge explicitly:

```powershell
python -m reader.agent --state-dir "$env:LOCALAPPDATA/Glyph/reader" register --id codex-session --name "Codex in this chat" --capabilities image text conversation
python -m reader.agent --state-dir "$env:LOCALAPPDATA/Glyph/reader" next --id codex-session
```

`next` returns an assigned job and paths to its artifact/request. Use the exact request as creative input with the required capability, then call `complete --id ID --job JOB --result PATH`. Use `fail` for an actual failure. Registration/claim refreshes availability; agents disappear from the available list after 120 seconds without a heartbeat. Unclaimed jobs and claims each expire after five minutes. A capable tool must be present; the bridge does not create credentials or grant permission for unrelated actions.

Current delivery supports generated PNG images and UTF-8 text/conversation realizations internally. Video descriptions can be opened, but no video delivery adapter is available. The reader reports this instead of pretending that moving a still image establishes captured animation. [Fiona's future demo](../examples/fiona/BRIEF.md) keeps `.glf` as its output.

## Observed checks and remaining boundary

The [cat experiment](../examples/surfing-cat/RESULTS.md) records clean-recipient generation and a second actual image produced through a browser click. The story case exercises the same flow with a text capability. Unit and HTTP checks verify parsing, dispatch, claims and delivery; they do not certify semantic fidelity.

The UI uses an original editorial, photo-led composition informed by the [Story](https://html5up.net/uploads/demos/story/) and [Multiverse](https://html5up.net/uploads/demos/multiverse/) references. No template code or assets were copied. Image and text flows were inspected in the in-app browser. Direct inspection inside Firefox was stopped by Computer Use because URL-policy enforcement is unsupported for that Windows browser; that check remains incomplete. The later **Save Glyph** change passed byte-level HTTP and JavaScript checks but was not rechecked visually. The user objected to screen control; subsequent verification uses files and command-line tests.

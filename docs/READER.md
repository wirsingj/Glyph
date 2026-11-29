<!-- yaiml-revision: 0.32.36e7cb263708afa4 -->
# Opening a Glyph

**The file you create, save and share is `.glf`.** The reader interprets its captured thought-state and asks a capable agent to bring it into form. Generated images, prose and video are realizations and assessment evidence. Agents can also use captured state without producing media; this reader's adapters do not define Glyph's scope.

## On this Windows checkout

The current-user opener is installed. Opening the [surfing cat](../examples/surfing-cat/surfing-cat.glf) or [Tomorrow's Train](../examples/story/tomorrows-train.glf) requests a fresh realization, starting or reusing the local Codex worker when needed. The previous result stays visible while generation runs. **Save Glyph** downloads the creation's unchanged `.glf`; it does not recapture the displayed result or claim lossless stabilization.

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

The [portable reader](../examples/reader/OPEN.md) separately demonstrates interpretation without this checkout. It derives selected-form requests; it is not the desktop viewer installer or a bundled model.

Experimental neural-state `.glf` files use the explicit receiver described in the [saved-state experiment](NEURAL_STATE_EXPERIMENT.md). Repository and portable CLI inspection recognize their metadata; this desktop media reader and Codex worker do not execute that profile.

Inspect a received file before opening or troubleshooting it:

```powershell
python -m glyph inspect creation.glf --json
python scripts/doctor.py creation.glf --json
```

Both validate bounded container structure and integrity without running a model. The doctor explains the supported route; optional `--check-executables` checks only PATH presence, not authentication or capability. Authenticity, fidelity and runtime readiness remain unverified. The Windows opener recognizes a valid neural container and explains its explicit receiver requirement without starting a reader/worker; corrupt containers are rejected. This is preflight, not automatic neural execution.

## Connected agents and fresh realizations

Opening a file, importing one through the picker, selecting **Open as**, clicking its image or choosing **Realize again** requests a fresh realization. A multi-form file defaults to its first declared form. An already pending request for the same creation and form is reused. Each job retains the imported artifact and exact selected-form request; results and history stay separate by form. Changing form never rewrites the Glyph. Previous, queued and fresh results remain distinguishable; unavailable capability is reported explicitly. Polling, saving and refreshing the page do not generate anything. A preferred capable agent is selected when available.

The local worker uses the installed, signed-in Codex CLI. Each claim starts one bounded generation turn; no UI control or separate API key is involved. Image jobs return a fresh PNG from that exact CLI thread. Text jobs return bounded UTF-8 prose. The [video adapter](VIDEO_ADAPTER.md) asks for a strictly validated data plan and renders it with installed Blender in the background. Model-produced code is never executed. Missing authentication, unsupported profiles, generation failures and timeouts fail explicitly without automatic retries. Another deliberate opening can restart a failed worker. Other agents may register through the bridge; arbitrary running applications are not assumed compatible.

The worker is also available directly with `python -m reader.codex_worker --state-dir PATH`. Its status file reports readiness, active job and errors. Installed capabilities determine what it registers. The [Glyph realization method](../.yaiml/skills/yaiml-glyph-realize/SKILL.md) preserves the reusable agent workflow.

Agents use the local bridge explicitly:

```powershell
python -m reader.agent --state-dir "$env:LOCALAPPDATA/Glyph/reader" register --id codex-session --name "Codex in this chat" --capabilities image text conversation
python -m reader.agent --state-dir "$env:LOCALAPPDATA/Glyph/reader" next --id codex-session
```

`next` returns an assigned job, expected creation hash, artifact/request paths and a claim token. Use the exact request as creative input, then call `complete --id ID --job JOB --result PATH --lease-token TOKEN`. Failure uses `fail --id ID --job JOB --error REASON --lease-token TOKEN`. Completion, failure and renewal require the exact token; session access alone does not establish claim ownership. Agents expire after 120 seconds without a heartbeat, or immediately through `/api/agent/offline`. Unclaimed jobs and initial claims expire after five minutes. Availability heartbeats do not renew claims. Authenticated `/api/agent/renew` extends a live video claim only within its fixed 30-minute ceiling; expired claims cannot be revived. The worker has separate finite generation deadlines. The bridge grants no permission for unrelated actions.

Browser mutations `/api/realize` and `/api/form` require `expected_creation_id`, `expected_kind` and `expected_view` from the displayed state (`creation.id`, `creation.kind`, `view_id`). A stale opening/form returns HTTP 409 and must be refreshed before another deliberate action. A click on A cannot silently create work for B opened elsewhere.

Served results must match their receipt identity, completion time, size and content hash. New completions also pin the receipt hash in stored state. Changed or missing evidence returns an integrity conflict; it is not served as the recorded realization. Older receipts are checked but cannot acquire retrospective anchoring. This remains a local shared-session application, not isolation against all same-user processes.

Startup validates the stored schema, references, timestamps and managed paths before dispatch. Invalid or unsupported state makes `python -m reader` exit 2 with a structured JSON diagnostic on stderr; original state and connection data are preserved. Restore a validated backup or inspect a copy before explicit repair. No automatic migration, deletion or repair is attempted. Failed file-opening writes retain the previous selected creation/view; an unindexed artifact may remain for recovery. Transactional recovery across all job/result/receipt writes is still tracked in G006 of the [backlog](BACKLOG.md).

Delivery accepts PNG, UTF-8 text/conversation and bounded self-contained H.264 MP4. Video responses support single byte ranges for playback seeking. Container checks do not prove decodability or fidelity. Automatic video generation currently requires the explicit two-puppet stage profile; the Codex worker also supports the bounded `glyph.work-state/1` conversation profile via its text generator. Generic conversation graphs and arbitrary video still need other capabilities. [Fiona's future demo](../examples/fiona/BRIEF.md) remains a separate `.glf` case.

## Observed checks and remaining boundary

The [cat experiment](../examples/surfing-cat/RESULTS.md) records clean-recipient generation, a browser-click job, and two later automatic opening jobs completed by the local worker. Both returned distinct fresh PNGs while preserving the same `.glf`. Their CLI logs establish submitted input, completion and thread-local output; they omit image-tool arguments, so exact downstream forwarding and semantic fidelity are not certified. The story case exercises text delivery. Unit and HTTP checks verify parsing, dispatch, claims and delivery separately from fidelity.

The later [shared-state experiment](HARNESS.md) completed actual text and video jobs through the local worker, including native structured planning, background Blender rendering, unchanged `.glf` downloads and served-result byte checks. A first animation's relational failures remain recorded; improved receiving semantics corrected them without recapturing the creation. This verifies that bounded media route. The later [writing comparison](WRITING_COMPARISON.md) separately tests actual fresh-agent continuation from the [work-state profile](WORK_STATE.md). Its normal reader-store/worker path passed an isolated delivery test; no live reader restart or new screen inspection was performed.

The UI uses an original editorial composition informed by [Story](https://html5up.net/uploads/demos/story/) and [Multiverse](https://html5up.net/uploads/demos/multiverse/); no template code or assets were copied. Earlier image and text flows were inspected in the in-app browser. Firefox inspection stopped because Computer Use could not enforce URL policy for that browser. Later save/form/video changes have source, JavaScript and HTTP verification, not renewed visual inspection. The user objected to screen control; subsequent checks use files and command-line tools.

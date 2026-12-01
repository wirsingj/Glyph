<!-- yaiml-revision: 0.42.dbb1d759ef12f240 -->
# Opening a Glyph

**The file you create, save and share is `.glf`.** The reader interprets its captured thought-state and asks a capable agent to bring it into form. Generated images, prose and video are realizations and assessment evidence. Agents can also use captured state without producing media; this reader's adapters do not define Glyph's scope.

## Recipient experience

Adoption is judged by mindless copy/paste/open. **Zero setup is ideal:** reuse the device's existing compatible agent and authorized access. The fallback ceiling is one normal reader installation and, only if necessary, one AI account connection. These are acceptance criteria, not claims that the prototype already meets them:

- Copy or receive the `.glf` itself, open it through the OS, and get the appropriate supported realization or continuation. No repository, sidecar, prompt reconstruction, technical walkthrough or per-file setup may be required.
- No recipient-installed Python, PATH editing, terminal commands or developer environment. Necessary runtimes and routing belong to the receiving software; a one-time reader installation must use an ordinary application flow.
- With compatible capability available, opening chooses the route without manual agent registration, worker startup or routine provider selection. Necessary account, resource or permission choices have an understandable in-app path. Recovery controls must not become the normal opening workflow.
- Missing support gives a specific, truthful outcome and a usable next step while preserving the file. Captured-state inspection or a prior rendering must not be presented as a completed fresh realization. Diagnostics for developers can remain available separately.
- Verify these steps in a clean supported environment and measure setup, waiting, recovery and repeated-use effort. A developer-machine pass is insufficient. The eventual any-OS ambition requires platform-specific evidence; current packaged support is Windows only.

The package already bundles its runtime. [Recorded relocated checks](../examples/reader/RECOVERY_CHECKS.json) passed with system Python absent from PATH. The [recipient-opening checks](../examples/reader/RECIPIENT_OPENING_CHECKS.json) separately verify simplified instructions and native unsupported-profile response; no fresh generation was rerun. Manual agent setup, Windows association choice, initial-opening progress and clean-machine verification remain gaps in [G011, G024, G043–G044 and G047](BACKLOG.md). Requiring a separate Blender installation exceeds the setup ceiling: receiving software must absorb or route that dependency before claiming recipient readiness. Manual handoff is a fallback, not the finished workflow.

## Sharing one creation

The [surfing-cat sample](../examples/surfing-cat/surfing-cat.glf) is one 2,520-byte file. Its scene, relationships and constraints produce the retained image request without the original PNG, prompt or sidecar. A recipient with compatible image capability can realize it from that file. This capture does not contain the original image's pixels; the [comparison](OPENER_VALIDATION.md) records retained scene continuity and visual drift. **Save Glyph** returns the unchanged imported file, not a new capture of the displayed image. Uploading a binary `.glf` to an arbitrary AI chat is not an implemented or verified opening route.

## Portable Windows opener

The experimental Windows reader now has a **single delivered `Glyph-Reader.exe`**. Open it and choose a `.glf`, or drag a creation onto it. The executable contains the reader and Python runtime and prepares its own local copy automatically. There is no ZIP to extract, supporting folder to manage or Python to install. This is a portable application, not an installer: direct `.glf` double-clicking still needs Windows **Open with → Glyph-Reader.exe** once. Keep that executable at a stable location if you choose it as the opener.

The single executable targets Windows 10/11 x64 with .NET Framework 4.5+ and a browser. It is unsigned and has not undergone clean-machine or native-picker acceptance; Windows download/trust prompts remain possible. The existing folder/ZIP package remains available for development: its inner `Glyph.exe` requires the whole extracted folder. Do not distribute that inner executable alone.

The wrapper checks its embedded archive and every cached file against compiled size/hash information. It prepares private copies under `%LOCALAPPDATA%/Glyph/packages/<PACKAGE.json SHA256>/copy-<identity>`, serializes preparation, and verifies before launch. A damaged copy is preserved and replaced by a fresh verified sibling, within a bounded capacity; no cache, creation or history is automatically deleted. The wrapper's default reader state belongs to that verified copy, outside its indexed files, so a repaired application cannot silently attach to the old copy's running reader. Repair preserves earlier history but starts a separate history; migration remains unfinished. Explicit `--cache-dir` and `--state-dir` are developer isolation/override options, not recipient setup. These checks detect damaged or changed content; they do not authenticate the publisher or isolate a hostile process running as the same user.

Opening a valid file and realizing it are separate capabilities. **View captured state** and **Save agent handoff** work without a connected agent and do not generate anything. The latter exports the exact selected-form request, bound to the creation hash; **Save Glyph** preserves the original file. Fresh realization currently uses the recipient's installed, signed-in Codex CLI; bounded video also requires compatible Blender. No model, account, credentials, Codex or Blender is bundled.

Completed supported writing or agent-work results also offer **Save this continuation**. Choose a complete replacement or append the contribution to its context, state what should happen next, and download a new parent-linked `.glf`. This preserves inherited decisions and questions without automatically accepting generated prose as new decisions. The [work-state guide](WORK_STATE.md#save-the-continuation) owns limits, lineage and the agent-authoring API. The original remains available through **Save Glyph**.

The single executable keeps default history under its cache root at `state/<PACKAGE.json SHA256>/<copy-identity>/reader`; moving the executable while reusing the same verified copy preserves it. The older folder launcher uses `%LOCALAPPDATA%/Glyph/portable/<PACKAGE.json SHA256>/reader`. Changed builds start separate history, avoiding accidental attachment to an older reader. Neither route migrates checkout history or changes the registry. An explicit `--state-dir` overrides this isolation and remains the caller's responsibility. Upgrade/migration and clean-machine acceptance remain open.

The [four-kind opening assessment](OPENER_VALIDATION.md) records actual delivery, fidelity and remaining setup limits. Package building and the commands below are developer procedures, not recipient setup. Build a fresh package from the checkout with:

```powershell
python scripts/build_windows_package.py --runtime-zip python-3.15.2-embed-amd64.zip --output .glyph-demos/Glyph-Windows-x64 --archive .glyph-demos/Glyph-Windows-x64.zip --sample examples/surfing-cat/surfing-cat.glf --sample examples/video-opener/small-agreement.glf --sample examples/story/tomorrows-train.glf --sample examples/concept/lending-pilot.glf
```

Output paths must be new. Supply the already downloaded [official embeddable CPython archive](https://www.python.org/ftp/python/3.15.2/python-3.15.2-embed-amd64.zip) through `--runtime-zip`. The builder verifies its pinned hash, records exact input/staged hashes in `PACKAGE.json`, includes its license and excludes development stores and credentials.

To build the single delivered executable, reuse that pinned archive with the wrapper builder:

```powershell
python scripts/build_windows_singlefile.py --runtime-zip python-3.15.2-embed-amd64.zip --output .glyph-demos/Glyph-Reader.exe --work-dir .glyph-demos/singlefile-build --sample examples/surfing-cat/surfing-cat.glf
```

The output and work directory must be new, with their parent directories present. Only the executable is needed by the recipient. The work directory retains the portable payload, generated index and `SINGLEFILE.json` build evidence; these are not sidecars for opening. The wrapper uses the existing Windows compiler and [ZIP APIs](https://learn.microsoft.com/en-us/dotnet/api/system.io.compression.ziparchive?view=netframework-4.8.1), with explicit validation and direct child-process launch. The [single-executable checks](../examples/reader/SINGLEFILE_CHECKS.json) record 11 actual isolated native calls, including exact cat-file export/open, moving and reopening, concurrent extraction, and repair while the old reader remained alive. Sixteen focused tests and the full offline suite passed; no graphical picker, clean machine or new generation was tested.

For non-generating inspection use `Glyph-Reader.exe --check creation.glf --report new-check.json`. `--export-request new-request.txt --no-browser` derives a handoff without a reader or worker. Operational `--no-browser --wait 900 --report new-opening.json` observes the exact opening's job without retrying; a completed receipt is delivery evidence, not a fidelity judgment. `--no-worker` suppresses worker startup but does not disable an already connected agent. Use a new isolated store when testing absence of agents. HTTP failures preserve bounded diagnostics and warn that acceptance may be partial; inspect history before another deliberate opening.

Settled text/conversation read failures offer **Retry loading**, which reads the same completed result without generating again. History selection survives; late responses cannot replace another selected result. Never-settling requests and broader image/video recovery remain open. The [continuation assessment](AGENT_WORK_COMPARISON.md) owns the fresh child, headless UI and relocated package evidence.

## File compatibility and automatic routing

The reader now matches the selected file/form to declared receiver profiles before queueing. It uses a compatible preferred agent or another compatible available agent without changing the file or requested form. The native launcher evaluates the incoming file, independently of the previous selection. Unsupported video does not disable a supported text/image form of the same file. The [compatibility evidence](../examples/reader/COMPATIBILITY_CHECKS.json) separates actual native routing and synthetic UI checks from generation or fidelity.

This is a bounded bridge contract, not the universal Glyph encoding. A registration may provide `profiles`, mapping every advertised kind to a unique bounded list of supported identifiers:

| Profile | Forms and meaning |
| --- | --- |
| `description` | Generic description for an explicitly advertised form. The local worker supplies image/text; other agents must explicitly declare generic video/conversation support. |
| `glyph.work-state/1`, `glyph.work-state/2` | Fully validated conversation continuation, including parent-linked children for version 2. |
| `glyph-stage-plan-1` | The existing bounded stage-video adapter and exact declared style prefix. |

Legacy registrations lacking profiles retain image/text descriptive eligibility only. Omitted profiles on later registration cannot widen explicit scopes. Malformed/future reserved work-state or stage profiles are not downgraded to generic description. Queued jobs pin a requirement derived from their exact artifact; claim and queue-extension checks repeat that match. A later capability downgrade blocks new claims while preserving valid active delivery and historical receipts. These are declarations and structural checks, not independent model qualification or semantic fidelity proof.

## Connection readiness and recovery

The reader distinguishes missing receiving software, sign-in required, a timed-out check, incompatible software, startup failure and a disconnected agent. **Check again** starts or reuses the local connection without requesting a realization. Once a connection is ready, **Realize this**, **Realize again** or another deliberate file opening requests new work. Passive polling does neither. A pending earlier request or an unconfirmed retained delivery prevents a recheck from restarting that work; captured state, original files and prior results remain available. Installing receiving software and signing in inside Glyph remain unfinished.

`POST /api/receiver/check` accepts the exact creation/form/view context and reader token; it returns bounded `state.receiver` codes, never private worker errors, paths or credentials. Concurrent checks coalesce and new starts have a three-second cooldown. Local availability requires current-session status, registration, freshness and a live process. Old local workers without this evidence are not advertised as ready by the new reader. Other registered agents keep their existing contract. Readiness is not independent capability or fidelity qualification.

Basic image/text/conversation registration now precedes optional video discovery. The native opener waits against a 20-second monotonic budget, with a final bounded state request able to extend that slightly; the sign-in probe has a 15-second timeout. Browser-triggered checks stop displaying startup after 30 seconds. Windows status reads permit atomic replacement, and only transient Windows status-write sharing/access failures get up to four identical writes with 100 ms total backoff. Generation is never retried by these checks. The [readiness evidence](../examples/reader/READINESS_CHECKS.json) owns actual verification and remaining limits.

Future sign-in work has a structured route: the installed Codex `0.171.0-alpha.13.2` schema supports device-code login through a dedicated app-server session, avoiding terminal-output parsing. Help/schema inspection did not query an account or initiate login. Any implementation must use an explicit sign-in action, bounded process lifetime, trusted verification URL, memory-only challenge state and cancellation; completion must not automatically generate. The [official authentication interfaces](https://learn.chatgpt.com/docs/app-server#auth-endpoints) and [Sign in with ChatGPT](https://developers.openai.com/siwc) should inform the eventual application-specific integration. No sign-in adapter or public distribution choice is implemented by this readiness milestone.

## Existing checkout installation

The current-user opener is installed. Opening the [surfing cat](../examples/surfing-cat/surfing-cat.glf) or [Tomorrow's Train](../examples/story/tomorrows-train.glf) requests a fresh realization, starting or reusing the local Codex worker when needed. The previous result stays visible while generation runs. **Save Glyph** downloads the creation's unchanged `.glf`; it does not recapture the displayed result or claim lossless stabilization.

The checkout reader is a local Python application with a browser view. It binds only to `127.0.0.1`, keeps its runtime store in `%LOCALAPPDATA%/Glyph/reader`, and needs Python 3.10+. This earlier association still depends on its installed checkout path and can address an older running reader; portable-package checks do not upgrade that service. Reinstall after moving the checkout:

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
python -m reader.agent --state-dir "$env:LOCALAPPDATA/Glyph/reader" register --id codex-session --name "Codex in this chat" --capabilities image text conversation --profile image=description --profile text=description --profile conversation=glyph.work-state/1 --profile conversation=glyph.work-state/2
python -m reader.agent --state-dir "$env:LOCALAPPDATA/Glyph/reader" next --id codex-session
```

`next` returns an assigned job, expected creation hash, artifact/request paths and a claim token. Use the exact request as creative input, then call `complete --id ID --job JOB --result PATH --lease-token TOKEN`. Failure uses `fail --id ID --job JOB --error REASON --lease-token TOKEN`. Completion, failure and renewal require the exact token; session access alone does not establish claim ownership. Agents expire after 120 seconds without a heartbeat, or immediately through `/api/agent/offline`. Initial claims still expire after five minutes. Waiting jobs have a separate five-minute inactivity deadline: accepted claims or authenticated renewals refresh only unexpired, currently compatible work assigned to that same agent. Heartbeats, passive reads and new arrivals do not refresh it. Total waiting is capped at 8 hours 5 minutes from original enqueue (16 bounded slots × 30-minute maximum video plus pickup time). Expiry is evaluated on reader activity; after the deadline a job cannot be claimed even if its stored status has not yet been refreshed. Availability heartbeats do not renew claims. Authenticated `/api/agent/renew` extends a live video claim only within its fixed 30-minute ceiling; expired claims cannot be revived. The worker has separate finite generation deadlines. The bridge grants no permission for unrelated actions.

Browser mutations `/api/realize` and `/api/form` require `expected_creation_id`, `expected_kind` and `expected_view` from the displayed state (`creation.id`, `creation.kind`, `view_id`). A stale opening/form returns HTTP 409 and must be refreshed before another deliberate action. A click on A cannot silently create work for B opened elsewhere.

Served results must match their receipt identity, completion time, size and content hash. New completions also pin the receipt hash in stored state. Changed or missing evidence returns an integrity conflict; it is not served as the recorded realization. Older receipts are checked but cannot acquire retrospective anchoring. This remains a local shared-session application, not isolation against all same-user processes.

Startup validates the stored schema, references, timestamps and managed paths before dispatch. Invalid or unsupported state makes `python -m reader` exit 2 with a structured JSON diagnostic on stderr; original state and connection data are preserved. Restore a validated backup or inspect a copy before explicit repair. No automatic migration, deletion or repair is attempted. Failed file-opening writes retain the previous selected creation/view; an unindexed artifact may remain for recovery. Transactional recovery across all job/result/receipt writes is still tracked in G006 of the [backlog](BACKLOG.md).

Delivery accepts PNG, UTF-8 text/conversation and bounded self-contained H.264 MP4. Worker and bridge share text acceptance: reject whitespace-only content, NUL, invalid UTF-8 and output beyond 2 MiB, while preserving valid Unicode and newlines exactly. Video responses support single byte ranges for playback seeking. Container checks do not prove decodability or fidelity. Automatic video generation currently requires the explicit two-puppet stage profile; the Codex worker also supports bounded `glyph.work-state/1` and `/2` conversation profiles via its text generator. Generic conversation graphs and arbitrary video still need other capabilities. [Fiona's future demo](../examples/fiona/BRIEF.md) remains a separate `.glf` case.

## Recovering accepted output

The worker retains its exact generated bytes and private claim identity before submitting completion. A lost, malformed or transiently unavailable acknowledgement permits at most one retransmission of those same bytes. It does not invoke the model again. The worker validates the returned job, receipt and receipt pin before reporting success; terminal HTTP refusals are not retried automatically.

The reader persists acceptance of one exact result before writing result/receipt files, then publishes completion only after the final state is confirmed. An identical completed delivery returns the original receipt without writes or timestamp changes, even after its old generation lease expires. Wrong owners/tokens or different bytes remain rejected. Retrying a prepared delivery may fill missing files; existing divergent files are preserved and refused.

On startup, only indexed accepted deliveries with complete, matching evidence can become historical completions. Queued work and incomplete old claims are not resumed as generation. Unpinned orphan files are not silently adopted. If a completion write fails after replacement, strict readback distinguishes the committed candidate from the preceding state; unreadable or unexpected state stops further mutations until a trustworthy store is reopened. This is bounded completion recovery, not a general backup/repair system or a hardware power-loss guarantee.

After both transmission attempts remain uncertain, the worker keeps a `delivery-unconfirmed` status with the job ID, retains the bytes and avoids cleanup that would fail an accepted result. Explicit recovery is available without Codex discovery, registration, claiming or generation:

```text
python -m reader.codex_worker --state-dir PATH --resume-delivery JOB_ID
```

Resume holds the worker lock and checks the retained bytes, original artifact/request and identity before sending. Keep `jobs/JOB_ID/codex/delivery.bin`, `delivery-state.json` and any `delivery-ack.json` together; the identity file contains the claim secret and is not public export material. Corrupt/missing evidence is not reconstructed by running the model again. Normal provider failures remain separate from delivery uncertainty.

## Observed checks and remaining boundary

The [recovery verification record](../examples/reader/RECOVERY_CHECKS.json) identifies the later package containing queue, shared text-validation and completion-recovery changes. Its relocated native opener preserves the real child and exact handoff; the bundled runtime also recovered a synthetic accepted delivery and replayed its original receipt without new generation or server writes. This is separate from fresh-model fidelity evidence and is not a clean-machine or native-picker test.

The [cat experiment](../examples/surfing-cat/RESULTS.md) records clean-recipient generation, a browser-click job, and two later automatic opening jobs completed by the local worker. Both returned distinct fresh PNGs while preserving the same `.glf`. Their CLI logs establish submitted input, completion and thread-local output; they omit image-tool arguments, so exact downstream forwarding and semantic fidelity are not certified. The story case exercises text delivery. Unit and HTTP checks verify parsing, dispatch, claims and delivery separately from fidelity.

The later [shared-state experiment](HARNESS.md) completed actual text and video jobs through the local worker, including native structured planning, background Blender rendering, unchanged `.glf` downloads and served-result byte checks. A first animation's relational failures remain recorded; improved receiving semantics corrected them without recapturing the creation. This verifies that bounded media route. The later [writing comparison](WRITING_COMPARISON.md) separately tests actual fresh-agent continuation from the [work-state profile](WORK_STATE.md). Its normal reader-store/worker path passed an isolated delivery test; no live reader restart or new screen inspection was performed.

The UI uses an original editorial composition informed by [Story](https://html5up.net/uploads/demos/story/) and [Multiverse](https://html5up.net/uploads/demos/multiverse/); no template code or assets were copied. Earlier image/text flows were inspected in the in-app browser; Firefox inspection stopped at its URL-policy limit. The portable no-agent view and expanded captured-state controls were subsequently rendered and visually inspected with a fresh headless Chrome profile, including literal hostile-markup display and no horizontal overflow. This did not manipulate the user's screen or test the native file picker. Other historical form/video UI claims retain their original source/HTTP scope.

The retained diagnostic identifies a cached failed read: `renderedResultKey` remains set after the GET fails. The implementation below keeps that key to suppress passive retries and adds a deliberate retry bound to the displayed result. It is a new proposal, not an applied or tested change.

Retained decisions: retry only the same completed text/conversation media URL using GET; preserve historical selection and labeling; ignore stale responses; retain the editorial UI with plain controls and no dependencies. Image/video recovery and never-settling requests remain unresolved and outside this change.

### 1. Minimal globals and helpers

Insert immediately after `let handoffLoadId = 0;`:

```javascript
let displayedTextLoad = null;

function updateTextLoadControls() {
  const load = displayedTextLoad;
  ui["text-load-controls"].hidden = !load;
  ui["retry-text-load"].hidden = load?.phase !== "failed";
  ui["retry-text-load"].disabled = load?.phase !== "failed";
  ui["text-load-status"].textContent = !load ? ""
    : load.phase === "loading" ? "Opening the completed text realization…"
    : load.phase === "success" ? "Text realization loaded."
    : `${load.error} Retry loading reads the same completed realization.`;
}

async function loadDisplayedText(load) {
  if (displayedTextLoad !== load || load.phase === "loading"
      || load.loadId !== resultLoadId) return;

  load.phase = "loading";
  load.error = "";
  ui["realization-text"].textContent = "Opening the text…";
  updateTextLoadControls();

  try {
    const response = await fetch(load.url, {cache: "no-store"});
    if (!response.ok) throw new Error("This text realization could not be opened.");
    const text = await response.text();
    if (displayedTextLoad !== load || load.loadId !== resultLoadId) return;
    load.phase = "success";
    ui["realization-text"].textContent = text;
    updateTextLoadControls();
  } catch (error) {
    if (displayedTextLoad !== load || load.loadId !== resultLoadId) return;
    load.phase = "failed";
    load.error = typeof error?.message === "string" && error.message
      ? error.message : "This text realization could not be opened.";
    ui["realization-text"].textContent = "";
    updateTextLoadControls();
  }
}
```

The load object records the URL, attempt's display identity, and loading/success/failure state. Its error lives in the new result-load status, so successful recovery does not clear unrelated action errors from `error-message`. No existing `setError` behavior outside text loading changes.

### 2. Standalone `showResult` replacement

Replace the entire existing `showResult` function with:

```javascript
async function showResult(result, historical = false) {
  const url = mediaURL(result);
  const key = url ? `${url}|${result.kind}|${historical}` : "empty";
  const belongsToLatest = state?.latest_job?.status === "completed"
    && mediaURL(state.latest_job.result) === url;
  const noFreshOpening = openingWithoutFresh();
  const fresh = Boolean(result && !historical && !result.existing && !result.cached && belongsToLatest && !noFreshOpening);
  ui["realization-label"].textContent = historical ? "Earlier realization" : fresh ? "Fresh agent realization" : result ? "Previous realization" : "Not realized yet";
  ui["image-caption"].textContent = historical
    ? "An earlier realization. Creating again still uses the captured file, not this image."
    : result && noFreshOpening
      ? "You’re viewing a previous realization. No fresh realization was made for this opening."
    : result && busyJob()
      ? state.latest_job.status === "queued"
        ? "A previous realization is shown while the fresh request waits for your agent."
        : "A previous realization stays visible while your agent makes a new one."
      : fresh
        ? "A new realization from the captured file. Similarity to the original is something to assess, not assume."
        : result
          ? "A previous realization of this creation. Click to ask a connected agent for a fresh one."
          : noFreshOpening ? "No fresh realization was made for this opening. The Glyph is available to save or open with a capable agent."
          : "The captured creation stays the reference. Each realization can be different.";
  if (!url) {
    ui["empty-title"].textContent = state?.creation ? "The creation is here." : "A file is the beginning.";
    ui["empty-detail"].textContent = noFreshOpening
      ? "The captured state is available above. A capable agent is needed for a fresh realization."
      : state?.creation ? "Choose a capable agent and realize it for the first time." : "Open a creation to see what it can become.";
    ui["empty-open"].hidden = Boolean(state?.creation);
  }

  // Keep loading, successful and failed displays cached. Only the explicit
  // retry binding below retries a settled failure in the current display.
  if (key === renderedResultKey) return;
  ui["realization-video"].pause();
  ui["realization-video"].removeAttribute("src");
  ui["realization-video"].load();
  renderedResultKey = key;
  const loadId = ++resultLoadId;
  displayedTextLoad = null;
  updateTextLoadControls();
  ui["image-action"].hidden = true;
  ui["realization-text"].hidden = true;
  ui["realization-video"].hidden = true;
  ui["empty-stage"].hidden = Boolean(url);
  if (!url) return;

  if (result.kind === "image") {
    ui["realization-image"].alt = `Realization of ${state.creation?.title || "this Glyph"}`;
    ui["realization-image"].src = url;
    ui["image-action"].hidden = false;
  } else if (result.kind === "video") {
    ui["realization-video"].src = url;
    ui["realization-video"].hidden = false;
  } else if (result.kind === "text" || result.kind === "conversation") {
    ui["realization-text"].hidden = false;
    const load = {url, loadId, phase: "idle", error: ""};
    displayedTextLoad = load;
    await loadDisplayedText(load);
  } else {
    ui["empty-stage"].hidden = false;
    ui["empty-title"].textContent = "This realization needs another viewer.";
    ui["empty-detail"].textContent = "Save the Glyph and open it with a reader that supports this kind.";
  }
}
```

The existing label and caption logic is retained. Retry does not call `showResult`, modify `selectedHistory`, or consult `state.result`; it reads the URL captured for the displayed result. Display changes invalidate older reads through both object identity and the existing `resultLoadId`, including A → B → A transitions.

### 3. UI map, markup and binding

Add these IDs inside the array used to construct `ui`, immediately after `"captured-state", "captured-state-text", "save-handoff",`:

```javascript
  "text-load-controls", "text-load-status", "retry-text-load",
```

In `reader/web/index.html`, insert immediately after the existing `realization-text` article and before `realization-video`:

```html
        <div id="text-load-controls" hidden>
          <p id="text-load-status" role="status" aria-live="polite" aria-atomic="true"></p>
          <button id="retry-text-load" class="text-button" type="button" hidden disabled>Retry loading</button>
        </div>
```

Insert this binding immediately after the existing `ui.realize.addEventListener("click", realize);`:

```javascript
ui["retry-text-load"].addEventListener("click", () => {
  const load = displayedTextLoad;
  if (!load || load.phase !== "failed") return;
  void loadDisplayedText(load);
});
```

The button uses the existing plain `text-button` class. It appears only after a settled failure. Starting a retry synchronously changes the phase to loading and disables/hides the button, preventing overlapping retries. No agent availability or generation controls gate this media read.

### 4. Check plan and remaining limitations

No tools, tests, repository changes, browser rendering, network requests, or model runs were performed for this proposal. The supplied diagnostic remains inherited evidence for the original defect only.

Exercise the shipped script with a minimal DOM fixture that captures click listeners and controls both fetch and body settlement:

- For both text and conversation, fail the first GET. Assert an empty article, failure status and enabled retry button. Redisplay the same result repeatedly and assert the request count stays at one. Click retry, return text, and assert exactly one additional GET to the identical media URL, success status and hidden retry. Include a second settled failure followed by another deliberate successful retry.
- Reject the fetch, return a non-OK response, and reject `response.text()` separately. Each must reach the same recoverable failure state. During pending headers or body reads, repeated clicks and same-result redisplays must not start another request.
- Retry historical A while the latest result is B. Assert that the request targets A and that `selectedHistory`, the earlier-realization label, and its caption remain unchanged. Check fresh and previous labels separately.
- Switch from pending A to B, then settle A successfully or unsuccessfully after B. Assert that A changes neither B's content nor its load controls. Repeat with A → B → A, a creation/form change using the same URL, and a switch to empty/image/video displays.
- Return hostile HTML as text and as an error message. Assert literal `textContent`, no HTML writes, and no script execution. Confirm an unrelated `error-message` survives text recovery.
- Record every request: result loading and retries must use only the validated `/media/...` URL with `cache: "no-store"`, no POST, generation endpoint, or model invocation. Verify initial display, normal successful loading, history selection and the existing handoff fixture still work.
- Inspect the rendered controls for keyboard operation, readable focus, status announcements and responsive placement within the existing editorial layout. This visual check remains unperformed.

Image/video recovery is unchanged. A GET whose headers or body never settle remains loading; no timeout, cancellation, or retry deadline is introduced. Passive polling never retries a failed current display. Explicitly switching away and back or reopening retains the existing behavior of starting a new display load. The implementation ignores obsolete reads rather than cancelling them; a broader cancellation policy remains open.
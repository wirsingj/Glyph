This patch adds deliberate “Retry loading” for a settled text/conversation read failure. Retry reads the same completed media URL; it does not request generation. Ordinary state refreshes do not retry failed reads. Historical selection remains unchanged.

1. Add globals and UI-map entries

Add these IDs to the existing `ui` ID array:

```javascript
"result-load-status", "retry-result-load",
```

Immediately after `let resultLoadId = 0;`, add:

```javascript
let textResultLoad = null;

function updateTextLoadControls() {
  const load = textResultLoad;
  const current = Boolean(load && load.key === renderedResultKey);
  const failed = current && load.status === "failed";
  const loading = current && load.status === "loading";
  ui["retry-result-load"].hidden = !failed;
  ui["retry-result-load"].disabled = !failed;
  ui["result-load-status"].textContent = loading
    ? "Opening the text…"
    : failed
      ? `${load.error} Retry loading reads this same completed realization.`
      : "";
}
```

2. Add minimal markup

Immediately after the existing `realization-text` article in `reader/web/index.html`, insert:

```html
<p id="result-load-status" role="status" aria-live="polite" aria-atomic="true"></p>
<button id="retry-result-load" class="text-button" type="button" hidden disabled>Retry loading</button>
```

This uses the existing plain text-button styling and leaves the editorial layout intact. Load errors have their own status element so a successful retry does not erase an unrelated action error.

3. Replace `showResult` completely

```javascript
async function showResult(result, historical = false, retryLoad = null) {
  const url = mediaURL(result);
  const key = url ? `${url}|${result.kind}|${historical}` : "empty";
  const retrying = retryLoad !== null;

  if (retrying && (
    retryLoad !== textResultLoad ||
    retryLoad.status !== "failed" ||
    retryLoad.key !== key ||
    renderedResultKey !== key
  )) return;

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

  // A failed read remains selected. Only an explicit retry bypasses this guard.
  if (key === renderedResultKey && !retrying) return;

  ui["realization-video"].pause();
  ui["realization-video"].removeAttribute("src");
  ui["realization-video"].load();
  renderedResultKey = key;
  const loadId = ++resultLoadId;
  textResultLoad = null;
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
    const load = {
      key,
      result: {...result},
      historical,
      status: "loading",
      error: "",
    };
    textResultLoad = load;
    const isCurrent = () => loadId === resultLoadId
      && textResultLoad === load
      && renderedResultKey === key;
    ui["realization-text"].textContent = "";
    ui["realization-text"].hidden = false;
    updateTextLoadControls();

    try {
      const response = await fetch(url, {cache: "no-store"});
      if (!response.ok) throw new Error("This text realization could not be opened.");
      const text = await response.text();
      if (!isCurrent()) return;
      ui["realization-text"].textContent = text;
      load.status = "success";
      updateTextLoadControls();
      if (retrying) ui["realization-text"].focus();
    } catch (error) {
      if (!isCurrent()) return;
      ui["realization-text"].textContent = "";
      load.status = "failed";
      load.error = typeof error?.message === "string" && error.message
        ? error.message
        : "This text realization could not be opened.";
      updateTextLoadControls();
      if (retrying) ui["retry-result-load"].focus();
    }
  } else {
    ui["empty-stage"].hidden = false;
    ui["empty-title"].textContent = "This realization needs another viewer.";
    ui["empty-detail"].textContent = "Save the Glyph and open it with a reader that supports this kind.";
  }
}
```

4. Bind the retry button

Insert this alongside the existing event bindings, before the final `refresh();`:

```javascript
ui["retry-result-load"].addEventListener("click", () => {
  const load = textResultLoad;
  if (!load || load.status !== "failed" || load.key !== renderedResultKey) return;
  void showResult(load.result, load.historical, load);
});
```

The retry captures both the completed result and its historical flag. It does not modify `selectedHistory`, call `realize`, or depend on a capable agent. Starting a retry synchronously changes the tracked status to loading, preventing duplicate clicks from issuing overlapping retries. Switching results invalidates earlier completions through the load ID and load-object identity checks.

Check plan — not executed

Extend the supplied minimal-DOM approach with captured button listeners and a no-op `focus()` method:

- Reject the first `/media/resultA` GET. Confirm failed status, blank article, and a visible enabled retry button. Repeat `showResult` for the same result and confirm the request count remains one.
- Invoke the retry listener. Confirm exactly one additional GET to `/media/resultA`, `cache: "no-store"`, and no POST or generation request. Invoke it again before settlement and confirm no third request. Resolve successfully; confirm the returned text appears and retry controls clear.
- Exercise HTTP failure, fetch rejection, and body-read rejection for both text and conversation. Confirm each settled failure allows another deliberate retry. An empty successful body must count as success.
- Start A, select B, then resolve or reject A after B. Repeat with A’s body pending and with an A → B → A sequence. Confirm stale reads cannot alter current text, status, or retry controls.
- Fail an earlier history entry and retry it. Confirm its URL, “Earlier realization” label, and `selectedHistory` remain unchanged, including during state refreshes.
- Switch to an image, video, or empty result while a text read is pending. Confirm text recovery controls disappear and stale settlement cannot restore them.
- Return hostile markup as text or an error message. Confirm literal `textContent` rendering and no HTML writes. Verify a successful retry leaves unrelated `error-message` content intact.
- Inspect the rendered page for keyboard access, live status announcements, focus after retry, and compatibility with the existing editorial styling.

Remaining limitations

G031 remains unresolved: no timeout or cancellation policy is selected for a GET whose headers or body never settle. Such a read remains loading; this patch only recovers settled failures. Image/video recovery remains a separate scope. No tools, repository changes, tests, browser rendering, network requests, or model calls were performed for this proposal.
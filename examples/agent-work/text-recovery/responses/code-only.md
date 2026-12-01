The failed GET currently leaves `renderedResultKey` set, so redisplaying the same result returns before fetching. This patch adds an explicit retry for the retained text or conversation result. Polling does not repeatedly retry a failure, and recovery makes only a media GET—not a generation request. Load IDs continue to prevent stale responses from changing the current view.

1. Add this global immediately after `let resultLoadId = 0;`:

```javascript
let failedTextLoad = null;
```

2. Add `"retry-text-result"` to the `ui` ID array, alongside `"realization-text"`.

Insert this markup immediately after the existing `realization-text` article in `reader/web/index.html`:

```html
<button id="retry-text-result" type="button" class="text-button" hidden>Retry opening this text</button>
```

The failure message appears as plain text in the existing focusable article. The retry button uses the existing text-button class. This keeps load errors local to the result instead of clearing or replacing unrelated action errors in `error-message`.

3. Replace `showResult` with this complete function:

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
  if (key === renderedResultKey) return;
  ui["realization-video"].pause();
  ui["realization-video"].removeAttribute("src");
  ui["realization-video"].load();
  renderedResultKey = key;
  const loadId = ++resultLoadId;
  failedTextLoad = null;
  ui["retry-text-result"].hidden = true;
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
    const retainedResult = {...result};
    ui["realization-text"].textContent = "Opening the text…";
    ui["realization-text"].hidden = false;
    try {
      const response = await fetch(url, {cache: "no-store"});
      if (!response.ok) throw new Error("This text realization could not be opened.");
      const text = await response.text();
      if (loadId === resultLoadId && key === renderedResultKey) {
        ui["realization-text"].textContent = text;
      }
    } catch (error) {
      if (loadId === resultLoadId && key === renderedResultKey) {
        const detail = typeof error?.message === "string" ? error.message : "";
        const message = "This text realization could not be opened.";
        ui["realization-text"].textContent = detail && detail !== message
          ? `${message} ${detail}` : message;
        failedTextLoad = {result: retainedResult, historical, key, loadId};
        ui["retry-text-result"].hidden = false;
        announce("The text could not be opened. Retry opening this text is available.");
      }
    }
  } else {
    ui["empty-stage"].hidden = false;
    ui["empty-title"].textContent = "This realization needs another viewer.";
    ui["empty-detail"].textContent = "Save the Glyph and open it with a reader that supports this kind.";
  }
}
```

4. Insert this binding immediately after the existing `image-action` click binding:

```javascript
ui["retry-text-result"].addEventListener("click", () => {
  const failed = failedTextLoad;
  if (!failed || failed.loadId !== resultLoadId || failed.key !== renderedResultKey) return;
  renderedResultKey = "";
  void showResult(failed.result, failed.historical);
});
```

`showResult` synchronously consumes the failure state and hides the button before awaiting the retry. Repeated clicks during that read cannot start duplicate requests. A history retry retains its historical result and label without changing `selectedHistory`. Switching results invalidates the retry state.

Check plan—proposed, not executed:

- Extend the supplied minimal DOM fixture to record and dispatch click listeners. After the simulated first failure, assert that the article contains the failure message and the retry button is visible. Redisplay the same result and assert that the GET count remains one.
- Dispatch the retry click. Assert that the second request targets `/media/resultA`, has `cache: "no-store"`, and has no POST method. Resolve it successfully; assert the recovered text is displayed and the retry button is hidden. Redisplay again and assert no third GET.
- Hold the retry response pending and dispatch another click; assert no duplicate GET. Cover repeated rejection, non-OK responses, and rejection from `response.text()`; each settled failure should offer another retry.
- Exercise both text and conversation results, including a historical result while `state.result` points elsewhere. Assert that retry loads the historical URL and preserves its selection.
- Switch to another result, form, creation, or empty view while a read is pending. Settle the old read with both success and failure; assert it cannot overwrite the current content or expose a stale retry button.
- Return hostile markup as text and as an error message; assert literal `textContent` output and no HTML writes. Verify unrelated action errors remain unchanged.
- In a browser, check button placement, keyboard activation, focus behavior, and failure announcements.

Limitations: this is an unapplied implementation based solely on the supplied source and diagnostic. No tests, browser inspection, network calls, or repository actions were performed. Recovery is explicit and covers settled text/conversation read failures; it adds no timeout, cancellation, automatic retry, image/video recovery, or handoff recovery. The existing freshness labels and generation behavior remain as supplied.
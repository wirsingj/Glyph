# Actual unfinished Glyph engineering task: recover a failed text-result load

Source snapshot: commit 9627c86d684ba49847519120d39cd44af4f365ab. The diagnostic below executed the actual current app.js in a minimal Node DOM. This is source/diagnostic evidence, not a browser rendering or a network/model run.

## Exact reader/web/app.js
```javascript
"use strict";

const $ = (id) => document.getElementById(id);
const ui = Object.fromEntries([
  "file-input", "open-file", "empty-open", "creation-title", "filename",
  "agent-select", "agent-note", "realize", "realize-label", "status-block",
  "status-title", "status-detail", "error-message", "realization-label",
  "stage", "image-action", "realization-image", "realization-text",
  "realization-video", "empty-stage", "empty-title", "empty-detail",
  "working-note", "working-label", "image-caption", "save-glyph",
  "history-section", "history-items", "connection-state", "drop-overlay", "announcer",
  "form-control", "form-select",
  "captured-state", "captured-state-text", "save-handoff",
].map((id) => [id, $(id)]));

let state = null;
let requestPending = false;
let mutationEpoch = 0;
let connectionLost = false;
let renderedResultKey = "";
let historyKey = "";
let selectedHistory = null;
let lastAnnouncement = "";
let dragDepth = 0;
let pollTimer = null;
let resultLoadId = 0;
let polling = false;
let handoffKey = "";
let handoffLoadId = 0;

const busyStatuses = new Set(["queued", "pending", "running", "claimed"]);
const noFreshOpeningStatuses = new Set(["no_capable_agent", "unsupported", "blocked"]);
const busyJob = () => state?.latest_job && busyStatuses.has(state.latest_job.status);
const currentOpening = () => state?.open_outcome?.creation_id === state?.creation?.id ? state?.open_outcome : null;
const openingWithoutFresh = () => noFreshOpeningStatuses.has(currentOpening()?.status) ? currentOpening() : null;
const kindName = (kind) => ({image: "image", text: "text", conversation: "conversation", video: "video"}[kind] || "creation");
const supportedKind = () => (state?.supported_kinds || ["image", "text", "conversation"]).includes(state?.creation?.kind);
const capableAgents = () => supportedKind() ? (state?.agents || []).filter((agent) => agent.online && agent.capabilities?.includes(state?.creation?.kind)) : [];
const mediaURL = (result) => typeof result?.url === "string" && /^\/media\/[A-Za-z0-9_-]+$/.test(result.url) ? result.url : null;

function updateGlyphDownload() {
  const creation = state?.creation;
  const link = ui["save-glyph"];
  const validId = typeof creation?.id === "string" && /^[a-f0-9]{64}$/i.test(creation.id);
  link.hidden = !validId;
  if (!validId) {
    link.removeAttribute("href");
    link.removeAttribute("download");
    return;
  }
  const filename = creation.filename;
  const safeName = typeof filename === "string"
    && /^[^<>:"/\\|?*\x00-\x1f]{1,240}\.glf$/i.test(filename)
    && filename === filename.trim()
    && !/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(filename);
  link.href = `/glyph/${creation.id}.glf`;
  link.download = safeName ? filename : "creation.glf";
}

async function updateHandoff() {
  const creation = state?.creation;
  const valid = typeof creation?.id === "string" && /^[a-f0-9]{64}$/.test(creation.id)
    && ["image", "text", "video", "conversation"].includes(creation.kind);
  const key = valid ? `${creation.id}/${creation.kind}` : "";
  ui["captured-state"].hidden = !valid;
  if (key === handoffKey) return;
  handoffKey = key;
  const loadId = ++handoffLoadId;
  ui["captured-state-text"].textContent = "";
  ui["save-handoff"].removeAttribute("href");
  if (!valid) return;
  // Each URL is bound to the original file and selected form, never "current".
  const url = `/request/${key}.txt`;
  ui["save-handoff"].href = url;
  ui["captured-state"].open = !capableAgents().length;
  ui["captured-state-text"].textContent = "Reading the captured state…";
  try {
    const response = await fetch(url, {cache: "no-store"});
    if (!response.ok) {
      const problem = await response.json();
      throw new Error(problem.error || "This profile cannot be translated by this reader.");
    }
    const text = await response.text();
    if (loadId === handoffLoadId && key === handoffKey) ui["captured-state-text"].textContent = text;
  } catch (error) {
    if (loadId === handoffLoadId && key === handoffKey) {
      ui["captured-state-text"].textContent = error.message;
      ui["save-handoff"].removeAttribute("href");
    }
  }
}

function announce(message) {
  if (message !== lastAnnouncement) {
    ui.announcer.textContent = message;
    lastAnnouncement = message;
  }
}

function setError(message) {
  ui["error-message"].textContent = message || "";
  ui["error-message"].hidden = !message;
}

async function parseResponse(response) {
  let body;
  try { body = await response.json(); }
  catch { throw new Error("The reader returned an unreadable response."); }
  if (!response.ok) throw new Error(body.error || `The reader could not complete that action (${response.status}).`);
  return body;
}

async function action(path, body, headers = {}) {
  if (!state?.token) throw new Error("The reader is not connected yet. Please try again in a moment.");
  const response = await fetch(path, {
    method: "POST",
    headers: {"X-Glyph-Token": state.token, ...headers},
    body,
    cache: "no-store",
  });
  return parseResponse(response);
}

function viewContext() {
  return {expected_creation_id: state?.creation?.id,
    expected_kind: state?.creation?.kind, expected_view: state?.view_id};
}

function beginMutation() {
  if (requestPending) return false;
  requestPending = true;
  mutationEpoch += 1;
  ui["open-file"].disabled = true;
  ui["empty-open"].disabled = true;
  if (state) {
    updateForms();
    updateStatus(updateAgents());
  }
  return true;
}

function finishMutation(next = state) {
  // Polls begun before or during this mutation must not replace its response.
  mutationEpoch += 1;
  requestPending = false;
  ui["open-file"].disabled = false;
  ui["empty-open"].disabled = false;
  if (next) applyState(next);
}

function updateForms() {
  const forms = state?.creation?.forms || [];
  const select = ui["form-select"];
  ui["form-control"].hidden = forms.length < 2;
  const signature = JSON.stringify(forms);
  if (select.dataset.signature !== signature) {
    select.replaceChildren();
    for (const kind of forms) {
      select.add(new Option({image: "Image", text: "Text", video: "Video", conversation: "Conversation"}[kind] || kind, kind));
    }
    select.dataset.signature = signature;
  }
  select.value = state?.creation?.kind || "";
  select.disabled = requestPending || connectionLost;
}

function updateAgents() {
  const select = ui["agent-select"];
  const available = capableAgents();
  const oldSelection = select.value;
  const choice = available.some((a) => a.id === oldSelection) ? oldSelection
    : available.some((a) => a.id === state.preferred_agent) ? state.preferred_agent
    : available[0]?.id || "";
  const options = (state.agents || []).map((agent) => ({
    id: agent.id,
    name: `${agent.name}${!agent.online ? " — disconnected" : !agent.capabilities?.includes(state.creation?.kind) ? " — unavailable for this creation" : ""}`,
    disabled: !available.some((item) => item.id === agent.id),
  }));
  const signature = JSON.stringify(options);
  if (select.dataset.signature !== signature) {
    select.replaceChildren();
    if (!available.length) {
      const option = new Option("No capable agent connected", "");
      select.add(option);
    }
    for (const item of options) {
      const option = new Option(item.name, item.id);
      option.disabled = item.disabled;
      select.add(option);
    }
    select.dataset.signature = signature;
  }
  select.value = choice;
  select.disabled = !state.creation || !available.length || requestPending || Boolean(busyJob()) || connectionLost;
  const chosen = available.find((agent) => agent.id === choice);
  ui["agent-note"].textContent = !state.creation
    ? "Open a creation to find an agent that can realize it."
    : !supportedKind() ? `This reader does not yet have a ${kindName(state.creation.kind)} rendering adapter.`
    : chosen ? `${chosen.name} can make a fresh ${kindName(state.creation.kind)} from this file.`
    : `Connect an agent that can create this ${kindName(state.creation.kind)}. Existing realizations remain available.`;
  return Boolean(chosen);
}

function updateStatus(canRealize) {
  const job = state.latest_job;
  const busy = Boolean(busyJob());
  const opening = currentOpening();
  const noFreshOpening = openingWithoutFresh();
  let title, detail, tone = "quiet";
  if (connectionLost) {
    title = "Reader connection interrupted";
    detail = "Your current realization stays here. Reconnecting to the local reader…";
  } else if (!state.creation) {
    title = "Ready to open a creation";
    detail = "Choose a .glf file or drop one onto this page.";
  } else if (noFreshOpening) {
    title = "No fresh realization for this opening";
    if (noFreshOpening.status === "no_capable_agent") {
      detail = canRealize
        ? `No capable agent was available when the file opened. One is connected now; choose ${state.result ? "Realize again" : "Realize this"} to make a fresh realization.`
        : "Your file is open. View its captured state or save an agent handoff below. A fresh realization needs a capable agent; the local Codex route requires an installed, signed-in CLI.";
    } else if (noFreshOpening.status === "unsupported") {
      detail = "This reader has no renderer for this kind of creation. No fresh realization was made.";
    } else {
      detail = noFreshOpening.message || "The reader could not request a fresh realization for this opening. Try again when the agent is available.";
    }
    if (state.result) detail += " The displayed realization is from before this opening.";
  } else if (busy) {
    const agent = (state.agents || []).find((item) => item.id === job.agent_id);
    const queued = job.status === "queued" || job.status === "pending";
    title = queued
      ? opening?.status === "coalesced" ? "A fresh realization is already requested" : "Fresh realization requested"
      : "Your agent is realizing the creation";
    detail = queued
      ? `Waiting for ${agent?.name || "your agent"} to pick up this request.`
      : `${agent?.name || "Your agent"} has picked up the request and is working from the captured state.`;
    if (state.result) detail += " The previous realization stays visible while you wait.";
    tone = "working";
  } else if (job?.status === "failed" || job?.status === "expired") {
    title = "That realization did not finish";
    detail = job.error || "The agent could not complete this request. You can try again with a capable agent.";
  } else if (!supportedKind()) {
    title = "This kind needs another renderer";
    detail = "The creation is open, but this reader cannot make a fresh realization of this kind yet.";
  } else if (!canRealize) {
    title = "Waiting for a capable agent";
    detail = "Your file is open. View its captured state or save an agent handoff. A fresh realization needs a capable agent; the local Codex route requires an installed, signed-in CLI.";
  } else {
    title = state.result ? "Ready for another realization" : "Ready to realize this creation";
    detail = state.creation.kind === "image" && state.result
      ? "Click the image or the button. The captured creation stays unchanged."
      : "Ask your selected agent for a fresh realization of the same captured creation.";
  }
  ui["status-title"].textContent = title;
  ui["status-detail"].textContent = detail;
  ui["status-block"].dataset.tone = tone;
  ui.stage.setAttribute("aria-busy", String(busy || requestPending));
  ui["working-note"].hidden = !busy || Boolean(noFreshOpening);
  ui["working-label"].textContent = job?.status === "queued" ? "Waiting for your agent to start a fresh realization." : "Your agent has picked up this realization.";
  const disabled = !state.creation || !canRealize || busy || requestPending || connectionLost;
  ui.realize.disabled = disabled;
  ui["image-action"].disabled = disabled;
  ui["realize-label"].textContent = busy ? job.status === "queued" ? "Requested…" : "Realizing…" : state.result ? "Realize again" : "Realize this";
  ui["connection-state"].textContent = connectionLost ? "Reader disconnected" : canRealize ? "Reader connected · agent available" : "Reader connected · waiting for agent";
  announce(title);
}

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
    ui["realization-text"].textContent = "Opening the text…";
    ui["realization-text"].hidden = false;
    try {
      const response = await fetch(url, {cache: "no-store"});
      if (!response.ok) throw new Error("This text realization could not be opened.");
      const text = await response.text();
      if (loadId === resultLoadId) ui["realization-text"].textContent = text;
    } catch (error) {
      if (loadId === resultLoadId) {
        ui["realization-text"].textContent = "";
        setError(error.message);
      }
    }
  } else {
    ui["empty-stage"].hidden = false;
    ui["empty-title"].textContent = "This realization needs another viewer.";
    ui["empty-detail"].textContent = "Save the Glyph and open it with a reader that supports this kind.";
  }
}

function updateHistory() {
  const entries = (state.history || []).filter((job) => mediaURL(job.result));
  const signature = JSON.stringify(entries.map((job) => [job.id, job.result.url, job.result.kind])) + selectedHistory;
  if (signature === historyKey) return;
  historyKey = signature;
  ui["history-section"].hidden = entries.length < 2;
  ui["history-items"].replaceChildren();
  entries.slice(0, 8).forEach((job, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.setAttribute("aria-label", `View realization ${index + 1}`);
    button.setAttribute("aria-pressed", String(selectedHistory === job.id || (!selectedHistory && job.result.url === state.result?.url)));
    if (job.result.kind === "image") {
      const image = document.createElement("img");
      image.src = mediaURL(job.result);
      image.alt = "";
      image.loading = "lazy";
      button.append(image);
    } else {
      const label = document.createElement("span");
      label.className = "history-type";
      label.textContent = kindName(job.result.kind);
      button.append(label);
    }
    const number = document.createElement("span");
    number.className = "history-label";
    number.textContent = String(index + 1).padStart(2, "0");
    button.append(number);
    button.addEventListener("click", () => {
      selectedHistory = job.id;
      showResult(job.result, true);
      updateHistory();
    });
    ui["history-items"].append(button);
  });
}

function applyState(next) {
  const creationChanged = state?.creation?.id !== next.creation?.id;
  const formChanged = state?.creation?.kind !== next.creation?.kind;
  const freshResult = state?.result?.url !== next.result?.url;
  const openingChanged = Boolean(next.open_outcome?.open_id && next.open_outcome.open_id !== state?.open_outcome?.open_id);
  if (creationChanged || formChanged || freshResult || openingChanged) selectedHistory = null;
  if (creationChanged || formChanged) renderedResultKey = "";
  state = next;
  ui["creation-title"].textContent = state.creation?.title || "Open something worth keeping.";
  ui.filename.textContent = state.creation?.filename || "Drop a .glf anywhere on this page.";
  document.title = state.creation ? `${state.creation.title} — Glyph` : "Glyph — Reader";
  updateGlyphDownload();
  updateHandoff();
  updateForms();
  const available = updateAgents();
  updateStatus(available);
  if (!selectedHistory) showResult(state.result);
  updateHistory();
  if (openingChanged) announce(`Opened ${state.creation?.title || "the Glyph"}. ${ui["status-title"].textContent}. ${ui["status-detail"].textContent}`);
}

async function refresh() {
  if (polling) return;
  polling = true;
  const startedEpoch = mutationEpoch;
  clearTimeout(pollTimer);
  try {
    const response = await fetch("/api/state", {cache: "no-store"});
    const next = await parseResponse(response);
    if (!requestPending && startedEpoch === mutationEpoch) {
      connectionLost = false;
      applyState(next);
    }
  } catch (error) {
    if (requestPending || startedEpoch !== mutationEpoch) return;
    connectionLost = true;
    if (state) updateStatus(false);
    else {
      ui["status-title"].textContent = "Cannot reach the reader";
      ui["status-detail"].textContent = "Keep the local reader running. This page will reconnect automatically.";
      ui["connection-state"].textContent = "Reader disconnected";
    }
  } finally {
    polling = false;
    pollTimer = window.setTimeout(refresh, document.hidden ? 5000 : 1800);
  }
}

async function realize() {
  if (requestPending || ui.realize.disabled) return;
  const agentId = ui["agent-select"].value;
  if (!beginMutation()) return;
  setError("");
  selectedHistory = null;
  try {
    const next = await action("/api/realize", JSON.stringify({agent_id: agentId, ...viewContext()}), {"Content-Type": "application/json"});
    finishMutation(next);
  } catch (error) {
    setError(error.message);
    finishMutation();
  }
}

async function openFile(file) {
  if (!file || requestPending) return;
  if (!file.name.toLowerCase().endsWith(".glf")) { setError("Choose a .glf file to open in this reader."); return; }
  if (file.size > 1048617) { setError("This file is larger than this reader can open."); return; }
  if (!beginMutation()) return;
  setError("");
  try {
    const next = await action("/api/open", await file.arrayBuffer(), {"Content-Type": "application/octet-stream", "X-Filename": encodeURIComponent(file.name)});
    renderedResultKey = "";
    finishMutation(next);
    if (!next.open_outcome) announce(`Opened ${next.creation?.title || file.name}`);
  } catch (error) {
    setError(error.message);
    finishMutation();
  } finally {
    ui["file-input"].value = "";
  }
}

ui["open-file"].addEventListener("click", () => ui["file-input"].click());
ui["empty-open"].addEventListener("click", () => ui["file-input"].click());
ui["file-input"].addEventListener("change", () => openFile(ui["file-input"].files[0]));
ui.realize.addEventListener("click", realize);
ui["image-action"].addEventListener("click", realize);
ui["realization-image"].addEventListener("error", () => setError("This image realization could not be loaded. The captured file is still open."));
ui["form-select"].addEventListener("change", async () => {
  if (requestPending || !state?.creation || !ui["form-select"].value) return;
  const kind = ui["form-select"].value;
  if (!beginMutation()) return;
  setError("");
  try {
    const next = await action("/api/form", JSON.stringify({kind, ...viewContext()}), {"Content-Type": "application/json"});
    finishMutation(next);
  } catch (error) {
    setError(error.message);
    finishMutation();
  }
});
ui["agent-select"].addEventListener("change", async () => {
  if (requestPending || !ui["agent-select"].value) return;
  const agentId = ui["agent-select"].value;
  if (!beginMutation()) return;
  setError("");
  try {
    const next = await action("/api/preference", JSON.stringify({agent_id: agentId}), {"Content-Type": "application/json"});
    finishMutation(next);
  } catch (error) {
    setError(error.message);
    finishMutation();
  }
});
document.addEventListener("dragenter", (event) => {
  if (!event.dataTransfer?.types.includes("Files")) return;
  event.preventDefault();
  dragDepth += 1;
  ui["drop-overlay"].hidden = false;
});
document.addEventListener("dragover", (event) => {
  if (event.dataTransfer?.types.includes("Files")) { event.preventDefault(); event.dataTransfer.dropEffect = "copy"; }
});
document.addEventListener("dragleave", () => {
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) ui["drop-overlay"].hidden = true;
});
document.addEventListener("drop", (event) => {
  event.preventDefault();
  dragDepth = 0;
  ui["drop-overlay"].hidden = true;
  const files = event.dataTransfer?.files;
  if (files?.length > 1) setError("Open one Glyph at a time.");
  else if (files?.length) openFile(files[0]);
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) { clearTimeout(pollTimer); refresh(); }
});
refresh();

```

## Exact reader/web/index.html
```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light">
  <title>Glyph — Reader</title>
  <link rel="stylesheet" href="/style.css">
  <script src="/app.js" defer></script>
</head>
<body>
  <header class="masthead">
    <a class="wordmark" href="/" aria-label="Glyph reader home"><span aria-hidden="true">✳</span> Glyph</a>
    <span class="edition">A reader for captured creations</span>
    <button class="open-button" id="open-file" type="button">Open a .glf <span aria-hidden="true">↗</span></button>
    <input id="file-input" class="visually-hidden" type="file" accept=".glf" aria-label="Choose a Glyph file">
  </header>

  <main class="reader-layout">
    <section class="context" aria-labelledby="creation-title">
      <p class="eyebrow">One creation. <br>Another realization.</p>
      <h1 id="creation-title">Open something<br>worth keeping.</h1>
      <p class="filename" id="filename">Drop a .glf anywhere on this page.</p>

      <div class="controls">
        <div id="form-control" class="form-control" hidden>
          <label for="form-select">Open as</label>
          <select id="form-select" disabled></select>
        </div>
        <label for="agent-select">Realize with</label>
        <select id="agent-select" disabled><option value="">Waiting for an agent</option></select>
        <p id="agent-note" class="agent-note">Your agent supplies the imagination. The file keeps the creation.</p>
        <button class="realize-button" id="realize" type="button" disabled><span id="realize-label">Realize again</span><span aria-hidden="true">↗</span></button>
      </div>

      <div class="status-block" data-tone="quiet" id="status-block">
        <p id="status-title" class="status-title">Connecting to your reader…</p>
        <p id="status-detail" class="status-detail">Opening requests a fresh realization through a capable agent.</p>
      </div>
      <p class="error-message" id="error-message" role="alert" hidden></p>
    </section>

    <section class="view" aria-labelledby="realization-heading">
      <details class="captured-state" id="captured-state" hidden>
        <summary>View captured state</summary>
        <p>This is the saved creation translated for an agent, not a new realization. Keep the original .glf with it. <a id="save-handoff" href="#" download="glyph-handoff.txt">Save agent handoff <span aria-hidden="true">↓</span></a></p>
        <pre id="captured-state-text" tabindex="0" aria-label="Captured state for an agent"></pre>
      </details>
      <div class="view-heading">
        <h2 id="realization-heading">The realization</h2>
        <span id="realization-label">Nothing opened yet</span>
      </div>
      <div class="stage" id="stage" aria-busy="false">
        <button class="image-action" id="image-action" type="button" aria-label="Create a fresh realization" hidden disabled>
          <img id="realization-image" alt="" draggable="false">
          <span class="image-hint" aria-hidden="true">Click to realize again <span>↗</span></span>
        </button>
        <article id="realization-text" class="story" tabindex="0" hidden></article>
        <video id="realization-video" controls loop playsinline preload="metadata" hidden></video>
        <div class="empty-stage" id="empty-stage">
          <span class="file-extension" aria-hidden="true">.glf</span>
          <p id="empty-title">A file is the beginning.</p>
          <p id="empty-detail">Open a creation to see what it can become.</p>
          <button id="empty-open" type="button" class="text-button">Choose a Glyph file <span aria-hidden="true">↗</span></button>
        </div>
        <div class="working-note" id="working-note" aria-live="polite" hidden><span class="working-mark" aria-hidden="true"></span><span id="working-label">A fresh realization is on its way.</span></div>
      </div>
      <div class="view-caption">
        <p id="image-caption">The captured creation stays the reference. Each realization can be different.</p>
        <a id="save-glyph" href="#" download hidden>Save Glyph <span aria-hidden="true">↓</span></a>
      </div>
      <section class="history" id="history-section" aria-label="Earlier realizations" hidden>
        <h3>Earlier realizations</h3>
        <div id="history-items" class="history-items"></div>
      </section>
    </section>
  </main>

  <footer class="footer"><span>Glyph / local reader</span><span id="connection-state" role="status">Connecting</span></footer>
  <div class="drop-overlay" id="drop-overlay" hidden aria-hidden="true"><span>Open your .glf</span></div>
  <div class="visually-hidden" id="announcer" role="status" aria-live="polite" aria-atomic="true"></div>
</body>
</html>

```

## Exact tests/fixtures/request_handoff_browser.cjs
```javascript
"use strict";

// Exercise the shipped script with a hostile text value and overlapping reads.
// This deliberately models only DOM text/attribute operations, not visual layout.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const elements = new Map();
const requests = new Map();
function element(id) {
  if (!elements.has(id)) {
    elements.set(id, {
      textContent: "", hidden: false, open: false,
      removeAttribute(name) { delete this[name]; },
      addEventListener() {},
      set innerHTML(value) { throw new Error(`Untrusted HTML write on ${id}: ${value}`); },
    });
  }
  return elements.get(id);
}
const context = vm.createContext({
  document: {getElementById: element, addEventListener() {}},
  window: {setTimeout() { throw new Error("Unexpected polling during isolated test"); }},
  clearTimeout() {},
  fetch(url, options) {
    assert.equal(options.cache, "no-store");
    assert.equal(options.method, undefined, "handoff must be a read, not a work request");
    if (url === "/api/state") return new Promise(() => {}); // Isolate the initial poll.
    assert.match(url, /^\/request\/[a-f0-9]{64}\/(image|text|video|conversation)\.txt$/);
    return new Promise((resolve) => requests.set(url, resolve));
  },
});
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), context, {filename: "app.js"});
function load(id, kind) {
  return vm.runInContext(`state = {creation: {id: "${id}", kind: "${kind}"}, agents: []}; updateHandoff();`, context);
}
function respond(id, kind, text) {
  const url = `/request/${id}/${kind}.txt`;
  const resolve = requests.get(url);
  assert.equal(typeof resolve, "function", `expected request ${url}`);
  requests.delete(url);
  resolve({ok: true, text: async () => text});
}
(async () => {
  const first = "a".repeat(64), second = "b".repeat(64);
  const stale = load(first, "image");
  const current = load(second, "text");
  const hostile = '<script>globalThis.injected = true</script><img src=x onerror="bad()">';
  respond(second, "text", hostile);
  await current;
  assert.equal(element("captured-state-text").textContent, hostile);
  assert.equal(context.injected, undefined);
  assert.equal(element("save-handoff").href, `/request/${second}/text.txt`);
  assert.equal(element("captured-state").open, true, "no-agent state is readable immediately");
  respond(first, "image", "OLD FILE MUST NOT REPLACE CURRENT VIEW");
  await stale;
  assert.equal(element("captured-state-text").textContent, hostile);
  assert.equal(element("save-handoff").href, `/request/${second}/text.txt`);

  const changedForm = load(second, "video");
  respond(second, "video", "Video-specific retained context");
  await changedForm;
  assert.equal(element("captured-state-text").textContent, "Video-specific retained context");
  assert.equal(element("save-handoff").href, `/request/${second}/video.txt`);

  const unavailable = load(first, "conversation");
  requests.get(`/request/${first}/conversation.txt`)({ok: false, json: async () => ({error: hostile})});
  await unavailable;
  assert.equal(element("captured-state-text").textContent, hostile);
  assert.equal(element("save-handoff").href, undefined, "unsupported context has no misleading download");
  await vm.runInContext("state = null; updateHandoff();", context);
  assert.equal(element("captured-state").hidden, true);
  assert.equal(element("captured-state-text").textContent, "");
  assert.equal(element("save-handoff").href, undefined);
  process.stdout.write("Handoff text safety, form binding, stale reads and failure state passed.\n");
})().catch((error) => { console.error(error); process.exitCode = 1; });

```

## Actual diagnostic implementation
```javascript
"use strict";
// Diagnostic only: execute the actual shipped script in an isolated minimal DOM.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const crypto = require("node:crypto");
const vm = require("node:vm");
const source = fs.readFileSync(process.argv[2]);
const elements = new Map(), calls = [];
function element(id) {
  if (!elements.has(id)) elements.set(id, {
    textContent: "", hidden: false, dataset: {}, disabled: false,
    removeAttribute(name) { delete this[name]; },
    addEventListener() {}, setAttribute(name,value) {this[name]=value;},
    pause() {}, load() {},
    set innerHTML(value) { throw new Error("Untrusted HTML write: " + id); },
  });
  return elements.get(id);
}
const context = vm.createContext({
  document: {getElementById: element, addEventListener() {}},
  window: {setTimeout() {throw new Error("Unexpected timer");}},
  clearTimeout() {},
  fetch(url,options={}) {
    if (url === "/api/state") return new Promise(() => {});
    calls.push({url,method:options.method || "GET"});
    assert.equal(options.method,undefined,"A text load must not request generation");
    assert.equal(url,"/media/resultA");
    if (calls.length === 1) return Promise.reject(new Error("simulated transient read failure"));
    return Promise.resolve({ok:true,text:async()=>"Previously completed text, successfully reloaded."});
  },
});
vm.runInContext(source.toString("utf8"),context,{filename:process.argv[2]});
(async()=>{
  const state = {creation:{id:"a".repeat(64),kind:"text",title:"Completed retained work"},
    latest_job:{status:"completed",result:{url:"/media/resultA",kind:"text"}},agents:[]};
  vm.runInContext("state = " + JSON.stringify(state),context);
  await vm.runInContext("showResult(state.latest_job.result)",context);
  const afterFailure={text:element("realization-text").textContent,error:element("error-message").textContent,
    renderedResultKey:vm.runInContext("renderedResultKey",context),requests:calls.length};
  await vm.runInContext("showResult(state.latest_job.result)",context);
  const afterSameResult={text:element("realization-text").textContent,error:element("error-message").textContent,
    renderedResultKey:vm.runInContext("renderedResultKey",context),requests:calls.length};
  assert.equal(afterFailure.requests,1);
  assert.equal(afterFailure.text,"");
  assert.equal(afterSameResult.requests,1,"Expected to reproduce the existing suppressed reload");
  assert.equal(afterSameResult.text,"");
  const result={source_sha256:crypto.createHash("sha256").update(source).digest("hex"),
    node:process.version,behavior:"A failed text GET leaves renderedResultKey set; redisplaying the same result makes no new GET and remains blank.",
    first:afterFailure,second:afterSameResult,calls,generation_requests:0,
    scope:"Actual app.js under minimal DOM; no browser layout, network, server, worker or model."};
  process.stdout.write(JSON.stringify(result,null,2)+"\n");
})().catch(error=>{console.error(error);process.exitCode=1;});

```

## Observed diagnostic result
```json
{
  "source_sha256": "e7bfe618c59d864f5119245e2647634feab3476be01268cc1c545f87bf8c1bf2",
  "node": "v22.22.3",
  "behavior": "A failed text GET leaves renderedResultKey set; redisplaying the same result makes no new GET and remains blank.",
  "first": {
    "text": "",
    "error": "simulated transient read failure",
    "renderedResultKey": "/media/resultA|text|false",
    "requests": 1
  },
  "second": {
    "text": "",
    "error": "simulated transient read failure",
    "renderedResultKey": "/media/resultA|text|false",
    "requests": 1
  },
  "calls": [
    {
      "url": "/media/resultA",
      "method": "GET"
    }
  ],
  "generation_requests": 0,
  "scope": "Actual app.js under minimal DOM; no browser layout, network, server, worker or model."
}

```

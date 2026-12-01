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
  "text-load-controls", "text-load-status", "retry-text-load",
  "save-continuation", "continuation-form", "continuation-mode", "continuation-next",
  "continuation-download", "continuation-cancel",
  "receiver-controls", "check-receiver",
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
let branchFormKey = "";

const busyStatuses = new Set(["queued", "pending", "running", "claimed"]);
const noFreshOpeningStatuses = new Set(["no_capable_agent", "unsupported", "blocked"]);
const busyJob = () => state?.latest_job && busyStatuses.has(state.latest_job.status);
const currentOpening = () => state?.open_outcome?.creation_id === state?.creation?.id ? state?.open_outcome : null;
const openingWithoutFresh = () => noFreshOpeningStatuses.has(currentOpening()?.status) ? currentOpening() : null;
const kindName = (kind) => ({image: "image", text: "text", conversation: "conversation", video: "video"}[kind] || "creation");
const supportedKind = () => (state?.supported_kinds || ["image", "text", "conversation"]).includes(state?.creation?.kind);
const supportsCreation = (agent) => agent.compatible !== false && agent.capabilities?.includes(state?.creation?.kind);
const capableAgents = () => supportedKind() ? (state?.agents || []).filter((agent) => agent.online && supportsCreation(agent)) : [];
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

function selectedBranchResult() {
  const result = selectedHistory
    ? state?.history?.find((job) => job.id === selectedHistory)?.result : state?.result;
  return state?.branch_context && state?.creation?.kind === "conversation"
    && result?.kind === "conversation" && /^[a-f0-9]{32}$/.test(result.job_id || "")
    && /^[a-f0-9]{64}$/.test(result.receipt_sha256 || "") ? result : null;
}

function updateBranchControls() {
  const result = selectedBranchResult();
  const key = result ? `${state.creation.id}/${state.view_id}/${result.job_id}` : "";
  if (key !== branchFormKey) {
    branchFormKey = key;
    ui["continuation-form"].hidden = true;
    ui["continuation-mode"].value = state?.branch_context?.work_kind === "writing" ? "replace" : "append";
    ui["continuation-next"].value = "Continue from this version, preserving the retained decisions and unresolved questions.";
  }
  ui["save-continuation"].hidden = !result;
  const disabled = !result || requestPending || connectionLost;
  for (const id of ["save-continuation", "continuation-download", "continuation-mode", "continuation-next", "continuation-cancel"]) {
    ui[id].disabled = disabled;
  }
}

async function exportContinuation(event) {
  event.preventDefault();
  const result = selectedBranchResult();
  const operation = ui["continuation-next"].value.trim();
  if (!result || requestPending || connectionLost) return;
  if (!operation) { setError("Describe what should happen next before saving."); return; }
  const context = viewContext();
  const request = {job_id: result.job_id, expected_receipt_sha256: result.receipt_sha256,
    next_operation: operation, artifact_mode: ui["continuation-mode"].value, ...context};
  const token = state.token;
  if (!beginMutation()) return;
  setError("");
  try {
    const response = await fetch("/api/branch", {method: "POST", cache: "no-store",
      headers: {"Content-Type": "application/json", "X-Glyph-Token": token}, body: JSON.stringify(request)});
    if (!response.ok) await parseResponse(response);
    if (response.headers.get("X-Glyph-Parent") !== context.expected_creation_id
        || response.headers.get("X-Glyph-Receipt") !== result.receipt_sha256) {
      throw new Error("The continuation did not match the selected creation and result.");
    }
    const blob = await response.blob();
    if (state?.creation?.id !== context.expected_creation_id || state?.view_id !== context.expected_view
        || state?.creation?.kind !== context.expected_kind) {
      throw new Error("The open creation changed. Select its continuation before saving again.");
    }
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "continuation.glf";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    ui["continuation-form"].hidden = true;
    announce("Saved a new continuation Glyph. The original stays unchanged.");
  } catch (error) {
    setError(error.message);
  } finally {
    finishMutation();
  }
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

async function action(path, body, headers = {}, signal) {
  if (!state?.token) throw new Error("The reader is not connected yet. Please try again in a moment.");
  const response = await fetch(path, {
    method: "POST",
    signal,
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
    name: `${agent.name}${!agent.online ? " — disconnected" : !agent.capabilities?.includes(state.creation?.kind) ? " — unavailable for this form" : agent.compatible === false ? " — incompatible with this creation" : ""}`,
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
    : chosen ? `${chosen.name} is available to work from this file.`
    : "Your captured state and earlier realizations remain available while the connection is unavailable.";
  return Boolean(chosen);
}

function receiverPresentation() {
  const receiver = state?.receiver;
  const retained = " You can still view the captured state and save the original file.";
  if (receiver?.checking) return ["Checking your connection", "Checking whether a receiving agent is ready. No realization is requested by this check."];
  if (receiver?.code === "ready" && state?.creation?.kind === "video") {
    return receiver.video_code === "checking"
      ? ["Checking video support", "Text and images are ready. This connection is still checking whether it can make this video."]
      : ["Video support is unavailable", "This connection cannot currently make a fresh video." + retained];
  }
  const messages = {
    software_missing: ["Receiving software is missing", "This reader could not find its Codex connection. Agent setup is not yet included in this prototype." + retained],
    sign_in_required: ["Your agent needs a sign-in", "The Codex connection needs you to sign in. Sign-in is not yet available inside this reader; once connected, choose Check again." + retained],
    check_timed_out: ["The connection check took too long", "Your file is safe. Choose Check again to check readiness without requesting another realization."],
    software_incompatible: ["The receiving software could not run", "This reader could not use the installed Codex connection. It may need to be repaired or updated." + retained],
    startup_failed: ["The connection could not start", "Choose Check again to retry the connection. This will not request a realization." + retained],
    offline: ["Your agent is disconnected", "Choose Check again to reconnect before making a fresh realization." + retained],
    delivery_unconfirmed: ["A previous result needs recovery", "An earlier result is retained, but delivery was not confirmed. This connection will not create a replacement automatically." + retained],
    work_pending: ["Earlier work is still pending", "Checking again cannot restart or duplicate that work. The connection can be checked after the earlier request finishes or expires." + retained],
    profile_mismatch: ["This creation needs a compatible connection", "The connected agent does not support the format used by this creation."
      + (receiver?.can_check ? " Choose Check again to look for another local connection." : " Another compatible connection is needed.") + retained],
  };
  return Object.prototype.hasOwnProperty.call(messages, receiver?.code)
    ? messages[receiver.code]
    : ["No receiving agent is connected", "Choose Check again to look for a ready connection." + retained];
}

function updateReceiverControls(canRealize) {
  const receiver = state?.receiver;
  const visible = Boolean(state?.creation && supportedKind() && !canRealize && !busyJob() && receiver
    && (receiver.code !== "profile_mismatch" || receiver.can_check));
  ui["receiver-controls"].hidden = !visible;
  ui["check-receiver"].disabled = !visible || receiver?.can_check !== true || requestPending || connectionLost;
  ui["check-receiver"].textContent = receiver?.checking ? "Checking…" : "Check again";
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
      if (canRealize) {
        detail = `No capable agent was available when the file opened. One is connected now; choose ${state.result ? "Realize again" : "Realize this"} to make a fresh realization.`;
      } else {
        [title, detail] = receiverPresentation();
        detail += " No fresh realization was made for this opening.";
      }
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
    [title, detail] = receiverPresentation();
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
  updateBranchControls();
  updateReceiverControls(canRealize);
  announce(title);
}

async function checkReceiver() {
  if (requestPending || ui["check-receiver"].disabled || !beginMutation()) return;
  setError("");
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 10000);
  try {
    const next = await action("/api/receiver/check", JSON.stringify(viewContext()),
      {"Content-Type": "application/json"}, controller.signal);
    finishMutation(next);
    announce(`${ui["status-title"].textContent}. ${ui["status-detail"].textContent}`);
  } catch (error) {
    setError(error?.name === "AbortError"
      ? "The connection check did not finish. You can check again; no realization was requested."
      : error.message);
    finishMutation();
  } finally {
    window.clearTimeout(timeout);
  }
}

async function showResult(result, historical = false) {
  updateBranchControls();
  const url = mediaURL(result);
  const key = url ? `${url}|${result.kind}|${historical}` : "empty";
  const belongsToLatest = state?.latest_job?.status === "completed"
    && mediaURL(state.latest_job.result) === url;
  const noFreshOpening = openingWithoutFresh();
  const fresh = Boolean(result && !historical && !result.existing && !result.cached && belongsToLatest && !noFreshOpening);
  ui["realization-label"].textContent = historical ? "Earlier realization" : fresh ? "Fresh agent realization" : result ? "Previous realization" : "Not realized yet";
  ui["image-caption"].textContent = historical
    ? "An earlier realization. Creating again still uses the captured file, not this result."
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
ui["save-continuation"].addEventListener("click", () => {
  if (ui["save-continuation"].disabled || !selectedBranchResult()) return;
  ui["continuation-form"].hidden = false;
  ui["continuation-next"].focus();
});
ui["continuation-cancel"].addEventListener("click", () => { ui["continuation-form"].hidden = true; });
ui["continuation-form"].addEventListener("submit", exportContinuation);
ui["empty-open"].addEventListener("click", () => ui["file-input"].click());
ui["file-input"].addEventListener("change", () => openFile(ui["file-input"].files[0]));
ui.realize.addEventListener("click", realize);
ui["retry-text-load"].addEventListener("click", () => {
  const load = displayedTextLoad;
  if (!load || load.phase !== "failed") return;
  void loadDisplayedText(load);
});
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
ui["check-receiver"].addEventListener("click", checkReceiver);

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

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

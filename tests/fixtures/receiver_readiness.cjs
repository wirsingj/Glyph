"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const passed = [];
const allCalls = [];
const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return {promise, resolve, reject};
};
async function settle() { for (let i = 0; i < 40; ++i) await Promise.resolve(); }

function harness(source, {postRoutes = ["/api/receiver/check"]} = {}) {
  const elements = new Map(), polls = [], posts = [], timers = new Map();
  let timer = 0;
  function element(id) {
    const listeners = new Map();
    const node = {
      id, textContent: "", hidden: false, disabled: false, value: "", open: false,
      dataset: {}, style: {}, children: [], files: [], className: "",
      classList: {add() {}, remove() {}, toggle() {}},
      addEventListener(name, fn) { listeners.set(name, fn); },
      click() { if (!node.disabled) listeners.get("click")?.({target: node, preventDefault() {}}); },
      change(value) {
        if (node.disabled || node.children.some(option => option.value === value && option.disabled)) return;
        node.value = value;
        listeners.get("change")?.({target: node, preventDefault() {}});
      },
      setAttribute(name, value) { node[name] = String(value); },
      removeAttribute(name) { delete node[name]; },
      getAttribute(name) { return node[name] ?? null; },
      append(...items) { node.children.push(...items); },
      appendChild(item) { node.children.push(item); },
      replaceChildren(...items) { node.children = items; },
      add(item) { node.children.push(item); },
      pause() {}, load() {}, focus() {}, remove() {},
      get options() { return node.children; },
      set innerHTML(value) { throw new Error(`Unsafe markup write: ${id}`); },
    };
    return node;
  }
  const get = id => {
    if (!elements.has(id)) elements.set(id, element(id));
    return elements.get(id);
  };
  const schedule = (fn, delay) => { const id = ++timer; timers.set(id, {fn, delay}); return id; };
  const calls = [];
  const context = vm.createContext({
    document: {getElementById: get, createElement: element, addEventListener() {}, hidden: false, body: element("body")},
    window: {setTimeout: schedule, clearTimeout: id => timers.delete(id)},
    setTimeout: schedule, clearTimeout: id => timers.delete(id), AbortController,
    Option: function(text, value) { return {...element("option"), textContent: text, value}; },
    fetch(url, options = {}) {
      const call = {url: String(url), method: options.method || "GET", headers: options.headers, body: options.body};
      calls.push(call); allCalls.push(call);
      const pending = deferred();
      if (call.url === "/api/state" && call.method === "GET") polls.push(pending);
      else if (postRoutes.includes(call.url) && call.method === "POST") {
        const item = {...pending, call, signal: options.signal};
        posts.push(item);
        options.signal?.addEventListener("abort", () => pending.reject(new DOMException("Aborted", "AbortError")));
      } else if (call.url.startsWith("/request/") && call.method === "GET") {
        pending.resolve({ok: true, text: async () => "Retained original state"});
      } else if (call.url.startsWith("/media/") && call.method === "GET") {
        pending.resolve({ok: true, text: async () => "An earlier captured result"});
      } else pending.reject(new Error(`Unexpected request: ${call.method} ${call.url}`));
      return pending.promise;
    },
  });
  const run = code => vm.runInContext(code, context);
  vm.runInContext(source, context, {filename: process.argv[2]});
  async function initial(next) {
    polls[0].resolve({ok: true, json: async () => next});
    await settle();
  }
  async function poll(next) {
    const length = polls.length;
    const done = run("refresh()");
    polls[length].resolve({ok: true, json: async () => next});
    await done; await settle();
  }
  const audit = () => assert.ok(calls.every(c => c.method === "GET" || c.url === "/api/receiver/check"), "No generation/open/form requests");
  return {get, run, initial, poll, polls, posts, calls, timers, audit, elements};
}

function snapshot(code = "software_missing", changes = {}) {
  const id = "a".repeat(64);
  return {
    token: "synthetic-reader-token", creation: {id, kind: "text", title: "A saved thought", filename: "thought.glf", forms: ["text"]},
    view_id: "view-a", agents: [], history: [], latest_job: null, result: null,
    supported_kinds: ["image", "text", "conversation", "video"],
    open_outcome: {creation_id: id, kind: "text", status: "no_capable_agent", job_id: null},
    receiver: {code, can_check: true, checking: false, agent_available: false, video_code: "not_checked"},
    ...changes,
  };
}
const ready = () => snapshot("ready", {
  agents: [{id: "connected", name: "Connected agent", online: true, capabilities: ["text"]}],
  receiver: {code: "ready", can_check: true, checking: false, agent_available: true, video_code: "unavailable"},
});

async function test(name, body) { await body(); passed.push(name); }

module.exports = {harness, snapshot, settle};

if (require.main === module) (async () => {
  const source = fs.readFileSync(process.argv[2], "utf8");
  await test("legacy states without receiver remain readable without a false connection failure", async () => {
    const h = harness(source), legacy = snapshot();
    delete legacy.receiver;
    await h.initial(legacy);
    for (const next of [legacy, {...legacy, receiver: null}]) {
      await h.poll(next);
      assert.equal(h.get("status-title").textContent, "No receiving agent is connected");
      assert.equal(h.get("connection-state").textContent, "Reader connected · waiting for agent");
      assert.equal(h.get("filename").textContent, "thought.glf");
      assert.equal(h.get("captured-state").hidden, false);
      assert.equal(h.get("captured-state-text").textContent, "Retained original state");
      assert.equal(h.get("receiver-controls").hidden, true);
      assert.equal(h.get("check-receiver").disabled, true);
      assert.equal(h.get("realize").disabled, true);
      assert.equal(h.get("error-message").textContent, "");
    }
    const connected = ready(); delete connected.receiver;
    await h.poll(connected);
    assert.equal(h.get("realize").disabled, false);
    assert.equal(h.get("receiver-controls").hidden, true);
    assert.equal(h.posts.length, 0); h.audit();
  });
  await test("distinct bounded readiness reasons and passive reads", async () => {
    const h = harness(source);
    await h.initial(snapshot());
    const titles = new Set();
    for (const code of ["software_missing", "sign_in_required", "check_timed_out", "software_incompatible", "startup_failed", "offline"]) {
      await h.poll(snapshot(code));
      titles.add(h.get("status-title").textContent);
      assert.equal(h.get("check-receiver").disabled, false);
      assert.equal(h.get("receiver-controls").hidden, false);
      assert.match(h.get("status-detail").textContent, /No fresh realization/);
    }
    assert.equal(titles.size, 6);
    assert.equal(h.posts.length, 0); h.audit();
  });
  await test("unknown and prototype names do not expose private readiness text", async () => {
    const h = harness(source); await h.initial(snapshot());
    for (const code of ["new_future_code", "toString", "__proto__", "constructor"]) {
      const next = snapshot(); next.receiver.code = code;
      next.receiver.error = "PRIVATE RAW LOG secret token C:/private";
      await h.poll(next);
      assert.equal(h.get("status-title").textContent, "No receiving agent is connected");
      assert.ok([...h.elements.values()].every(e => !e.textContent.includes("PRIVATE RAW LOG")));
    }
    h.audit();
  });
  await test("explicit check is bound to view and coalesces duplicate clicks", async () => {
    const h = harness(source); await h.initial(snapshot());
    h.get("check-receiver").click(); h.get("check-receiver").click(); await settle();
    assert.equal(h.posts.length, 1);
    assert.deepEqual(JSON.parse(h.posts[0].call.body), {expected_creation_id: "a".repeat(64), expected_kind: "text", expected_view: "view-a"});
    assert.equal(h.posts[0].call.headers["X-Glyph-Token"], "synthetic-reader-token");
    assert.equal(h.get("open-file").disabled, true);
    h.posts[0].resolve({ok: true, json: async () => ready()}); await settle();
    assert.equal(h.get("open-file").disabled, false);
    assert.equal(h.get("receiver-controls").hidden, true);
    assert.equal(h.get("realize").disabled, false);
    assert.match(h.get("status-detail").textContent, /choose Realize this/);
    assert.equal(h.posts.length, 1); h.audit();
  });
  await test("a stale pre-check poll cannot replace the readiness response", async () => {
    const h = harness(source); await h.initial(snapshot());
    const stale = h.run("refresh()");
    h.get("check-receiver").click(); await settle();
    h.posts[0].resolve({ok: true, json: async () => ready()}); await settle();
    h.polls[1].resolve({ok: true, json: async () => snapshot()}); await stale; await settle();
    assert.equal(h.get("realize").disabled, false);
    assert.equal(h.get("receiver-controls").hidden, true); h.audit();
  });
  await test("check timeout releases controls and never resends automatically", async () => {
    const h = harness(source); await h.initial(snapshot());
    h.get("check-receiver").click(); await settle();
    const deadline = [...h.timers.values()].find(t => t.delay === 10000);
    assert.ok(deadline); deadline.fn(); await settle();
    assert.equal(h.get("open-file").disabled, false);
    assert.equal(h.get("check-receiver").disabled, false);
    assert.match(h.get("error-message").textContent, /no realization was requested/);
    assert.equal(h.posts.length, 1);
    h.get("check-receiver").click(); await settle(); assert.equal(h.posts.length, 2);
    h.posts[1].resolve({ok: true, json: async () => snapshot("offline")}); await settle(); h.audit();
  });
  await test("checking and retained-delivery blocks prevent retry dispatch", async () => {
    const h = harness(source);
    let next = snapshot("checking_sign_in"); next.receiver.checking = true; next.receiver.can_check = false;
    await h.initial(next);
    assert.equal(h.get("check-receiver").textContent, "Checking…");
    h.get("check-receiver").click(); assert.equal(h.posts.length, 0);
    next = snapshot("delivery_unconfirmed"); next.receiver.can_check = false;
    await h.poll(next); assert.match(h.get("status-title").textContent, /previous result/);
    h.get("check-receiver").click(); assert.equal(h.posts.length, 0); h.audit();
  });
  await test("cached output remains previous when readiness becomes available", async () => {
    const h = harness(source), cached = {url: "/media/old-job", kind: "text", cached: true};
    const next = snapshot("offline", {result: cached, history: [{id: "old-job", status: "completed", result: cached}]});
    await h.initial(next);
    assert.equal(h.get("realization-label").textContent, "Previous realization");
    h.get("check-receiver").click(); await settle();
    h.posts[0].resolve({ok: true, json: async () => ({...ready(), result: cached, history: next.history})}); await settle();
    assert.equal(h.get("realization-label").textContent, "Previous realization");
    assert.match(h.get("status-detail").textContent, /from before this opening/); h.audit();
  });
  await test("earlier work disables readiness retry even on a different open file", async () => {
    const h = harness(source), next = snapshot("work_pending");
    next.receiver.can_check = false;
    await h.initial(next);
    assert.equal(h.get("status-title").textContent, "Earlier work is still pending");
    assert.match(h.get("status-detail").textContent, /cannot restart or duplicate/);
    assert.equal(h.get("check-receiver").disabled, true);
    assert.equal(h.get("realize").disabled, true);
    assert.equal(h.get("open-file").disabled, false);
    h.get("check-receiver").click();
    await h.poll(next);
    assert.equal(h.posts.length, 0); h.audit();
  });
  await test("rejected check restores controls without changing the file", async () => {
    const h = harness(source); await h.initial(snapshot());
    h.get("check-receiver").click(); await settle();
    h.posts[0].resolve({ok: false, json: async () => ({error: "Selection changed; check the current file."})}); await settle();
    assert.equal(h.get("check-receiver").disabled, false);
    assert.equal(h.get("filename").textContent, "thought.glf");
    assert.match(h.get("error-message").textContent, /Selection changed/); h.audit();
  });
  console.log(JSON.stringify({status: "passed", cases: passed, receiver_checks: allCalls.filter(c => c.method === "POST").length,
    generation_or_model_requests: allCalls.filter(c => c.method === "POST" && c.url !== "/api/receiver/check").length}));
})().catch(error => { console.error(error.stack || error); process.exitCode = 1; });

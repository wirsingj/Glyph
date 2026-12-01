The accepted implementation and its scope are retained. The recorded 22-case verification is inherited evidence; the following regression fixture is new and unexecuted. It runs the supplied application script without rewriting it and adds no production changes or dependencies.

Run with `node text_result_recovery.cjs reader/web/app.js`.

```javascript
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const passed = [];
const observed = [];

function deferred() {
  let resolve, reject;
  const promise = new Promise((yes, no) => {
    resolve = yes;
    reject = no;
  });
  return {promise, resolve, reject};
}

// Drain controlled promise continuations, without running polling timers.
async function settle() {
  for (let i = 0; i < 40; i += 1) await Promise.resolve();
}

function harness(source) {
  const elements = new Map();
  const media = [];
  const polls = [];
  const calls = [];
  const timers = new Map();
  let timerId = 0;

  function element(id = "anonymous") {
    const listeners = new Map();
    const attributes = new Map();
    const node = {
      id, textContent: "", hidden: false, disabled: false,
      open: false, value: "", dataset: {}, style: {}, children: [],
      files: [], className: "", tabIndex: 0,
      classList: {add() {}, remove() {}, toggle() {}, contains() { return false; }},
      addEventListener(type, listener) {
        if (!listeners.has(type)) listeners.set(type, []);
        listeners.get(type).push(listener);
      },
      removeEventListener(type, listener) {
        listeners.set(type, (listeners.get(type) || []).filter(x => x !== listener));
      },
      dispatch(type) {
        const event = {target: node, currentTarget: node, preventDefault() {}, stopPropagation() {}};
        for (const listener of listeners.get(type) || []) listener(event);
      },
      click() { if (!node.disabled) node.dispatch("click"); },
      setAttribute(name, value) {
        attributes.set(name, String(value));
        if (name === "hidden" || name === "disabled") node[name] = true;
        else node[name] = String(value);
      },
      getAttribute(name) { return attributes.get(name) ?? null; },
      removeAttribute(name) {
        attributes.delete(name);
        if (name === "hidden" || name === "disabled") node[name] = false;
        else delete node[name];
      },
      append(...items) { node.children.push(...items); },
      appendChild(item) { node.children.push(item); return item; },
      replaceChildren(...items) { node.children = items; },
      add(item) { node.children.push(item); },
      pause() {}, load() {}, focus() {}, remove() {},
      get options() { return node.children; },
      set innerHTML(value) { throw new Error(`Unsafe HTML write on ${id}: ${value}`); },
    };
    return node;
  }

  function get(id) {
    if (!elements.has(id)) elements.set(id, element(id));
    return elements.get(id);
  }

  const document = {
    getElementById: get,
    createElement: tag => element(tag),
    addEventListener() {},
    hidden: false,
    title: "",
    body: element("body"),
  };
  function schedule(callback, delay) {
    const id = ++timerId;
    timers.set(id, {callback, delay});
    return id;
  }
  function cancel(id) { timers.delete(id); }

  const context = vm.createContext({
    document,
    window: {setTimeout: schedule, clearTimeout: cancel},
    setTimeout: schedule,
    clearTimeout: cancel,
    Option: function Option(text, value) {
      const option = element("option");
      option.textContent = text;
      option.value = value;
      return option;
    },
    fetch(url, options = {}) {
      const call = {url: String(url), method: options.method || "GET", cache: options.cache};
      calls.push(call);
      observed.push(call);
      const pending = deferred();
      if (call.method !== "GET") {
        pending.reject(new Error("Unexpected non-GET request"));
      } else if (call.url === "/api/state") {
        polls.push(pending);
      } else if (/^\/media\/[A-Za-z0-9_-]+$/.test(call.url)) {
        media.push({...pending, url: call.url});
      } else if (/^\/request\/[a-f0-9]{64}\/(text|conversation|image|video)\.txt$/.test(call.url)) {
        pending.resolve({ok: true, text: async () => "Retained captured state"});
      } else {
        pending.reject(new Error(`Unexpected request: ${call.url}`));
      }
      return pending.promise;
    },
  });

  const run = code => vm.runInContext(code, context);
  vm.runInContext(source, context, {filename: process.argv[2]});

  async function poll(next, initial = false) {
    const index = initial ? 0 : polls.length;
    const completion = initial ? null : run("refresh()");
    assert.ok(polls[index], "refresh must request state");
    polls[index].resolve({ok: true, json: async () => next});
    if (completion) await completion;
    await settle();
  }

  function audit() {
    for (const call of calls) {
      assert.equal(call.method, "GET", "no POST or generation request");
      assert.equal(call.cache, "no-store");
      assert.ok(
        call.url === "/api/state"
        || /^\/media\/[A-Za-z0-9_-]+$/.test(call.url)
        || /^\/request\/[a-f0-9]{64}\/(text|conversation|image|video)\.txt$/.test(call.url),
        `Unexpected endpoint: ${call.url}`,
      );
    }
    assert.equal(context.injected, undefined);
  }

  return {get, media, run, poll, audit};
}

function result(name, kind = "text") {
  return {url: `/media/${name}`, kind};
}

function snapshot(item, id = "a".repeat(64)) {
  const job = {id: "latest", status: "completed", result: item};
  return {
    creation: {id, kind: item.kind, title: "Completed work", filename: "work.glf", forms: [item.kind]},
    result: item, latest_job: job, agents: [], history: [job],
    supported_kinds: ["text", "conversation", "image", "video"], view_id: "view-1",
  };
}

function show(h, item, historical = false) {
  return h.run(`showResult(${JSON.stringify(item)}, ${historical})`);
}

function loading(h) {
  assert.equal(h.get("realization-text").textContent, "Opening the text…");
  assert.equal(h.get("retry-text-load").disabled, true);
  assert.equal(h.get("retry-text-load").hidden, true);
}

function failed(h, message) {
  assert.equal(h.get("realization-text").textContent, "");
  assert.equal(h.get("text-load-controls").hidden, false);
  assert.equal(h.get("retry-text-load").disabled, false);
  assert.equal(h.get("retry-text-load").hidden, false);
  assert.ok(h.get("text-load-status").textContent.includes(message));
}

function succeeded(h, text) {
  assert.equal(h.get("realization-text").textContent, text);
  assert.equal(h.get("realization-text").hidden, false);
  assert.equal(h.get("text-load-status").textContent, "Text realization loaded.");
  assert.equal(h.get("retry-text-load").hidden, true);
  assert.equal(h.get("retry-text-load").disabled, true);
}

function ok(request, text) {
  request.resolve({ok: true, text: async () => text});
}

async function test(name, body) {
  await body();
  passed.push(name);
}

(async () => {
  assert.ok(process.argv[2], "Usage: node text_result_recovery.cjs reader/web/app.js");
  const source = fs.readFileSync(process.argv[2], "utf8");
  const hostile = '<script>globalThis.injected = true</script><img src=x onerror="bad()">';

  for (const kind of ["text", "conversation"]) {
    for (const failure of ["network", "http", "body"]) {
      await test(`${kind}: ${failure}, passive suppression and deliberate recovery`, async () => {
        const h = harness(source);
        const item = result("completedA", kind);
        const state = snapshot(item);
        await h.poll(state, true);
        assert.equal(h.media.length, 1);
        loading(h);
        const first = h.media[0];
        let message = hostile;
        if (failure === "network") first.reject(new Error(hostile));
        if (failure === "http") {
          message = "This text realization could not be opened.";
          first.resolve({ok: false, status: 503});
        }
        if (failure === "body") {
          first.resolve({ok: true, text: async () => { throw new Error(hostile); }});
        }
        await settle();
        failed(h, message);
        h.run('setError("Unrelated action failure")');
        for (let i = 0; i < 3; i += 1) await h.poll(state);
        assert.equal(h.media.length, 1, "polling cannot retry a settled failure");
        failed(h, message);

        h.get("retry-text-load").click();
        loading(h);
        for (let i = 0; i < 3; i += 1) {
          h.get("retry-text-load").dispatch("click");
          await h.poll(state);
        }
        assert.equal(h.media.length, 2, "pending headers suppress duplicate retries");
        assert.equal(h.media[1].url, item.url);
        h.media[1].reject(new Error("Second settled failure"));
        await settle();
        failed(h, "Second settled failure");
        await h.poll(state);
        assert.equal(h.media.length, 2);

        h.get("retry-text-load").click();
        assert.equal(h.media.length, 3);
        const body = deferred();
        h.media[2].resolve({ok: true, text: () => body.promise});
        await settle();
        loading(h);
        for (let i = 0; i < 3; i += 1) {
          h.get("retry-text-load").dispatch("click");
          await h.poll(state);
        }
        assert.equal(h.media.length, 3, "pending body suppresses duplicate retries");
        body.resolve(hostile);
        await settle();
        succeeded(h, hostile);
        assert.equal(h.get("error-message").textContent, "Unrelated action failure");
        assert.equal(h.get("error-message").hidden, false);
        assert.equal(h.get("realization-label").textContent, "Fresh agent realization");
        await h.poll(state);
        assert.equal(h.media.length, 3, "successful display stays cached");
        assert.ok(h.media.every(request => request.url === item.url));
        h.audit();
      });
    }
  }

  for (const mode of ["success", "rejection", "body-success", "body-rejection"]) {
    for (const returnToA of [false, true]) {
      await test(`stale ${mode}: ${returnToA ? "A → B → A" : "A → B"}`, async () => {
        const h = harness(source);
        const a = result("A");
        const b = result("B");
        await h.poll(snapshot(a), true);
        const old = h.media[0];
        const body = deferred();
        if (mode.startsWith("body-")) {
          old.resolve({ok: true, text: () => body.promise});
          await settle();
        }
        await h.poll(snapshot(b));
        ok(h.media[1], "Current B");
        await settle();
        if (returnToA) {
          await h.poll(snapshot(a));
          ok(h.media[2], "New A");
          await settle();
        }
        const current = returnToA ? "New A" : "Current B";
        succeeded(h, current);
        const status = h.get("text-load-status").textContent;
        const label = h.get("realization-label").textContent;
        if (mode === "success") ok(old, "Obsolete A");
        if (mode === "rejection") old.reject(new Error("Obsolete error"));
        if (mode === "body-success") body.resolve("Obsolete body");
        if (mode === "body-rejection") body.reject(new Error("Obsolete body error"));
        await settle();
        succeeded(h, current);
        assert.equal(h.get("text-load-status").textContent, status);
        assert.equal(h.get("realization-label").textContent, label);
        assert.equal(h.media.length, returnToA ? 3 : 2);
        h.audit();
      });
    }
  }

  await test("history click retries A while latest B and preserves selection", async () => {
    const h = harness(source);
    const a = result("historicalA", "conversation");
    const b = result("latestB", "conversation");
    const state = snapshot(b);
    state.history.push({id: "older", status: "completed", result: a});
    await h.poll(state, true);
    ok(h.media[0], "Latest B");
    await settle();
    h.get("history-items").children[1].click();
    assert.equal(h.media[1].url, a.url);
    h.media[1].reject(new Error("Historical read failed"));
    await settle();
    failed(h, "Historical read failed");
    const caption = h.get("image-caption").textContent;
    assert.equal(h.run("selectedHistory"), "older");
    assert.equal(h.get("realization-label").textContent, "Earlier realization");
    await h.poll(state);
    assert.equal(h.media.length, 2);
    h.get("retry-text-load").click();
    assert.equal(h.media[2].url, a.url);
    ok(h.media[2], hostile);
    await settle();
    succeeded(h, hostile);
    assert.equal(h.run("selectedHistory"), "older");
    assert.equal(h.get("realization-label").textContent, "Earlier realization");
    assert.equal(h.get("image-caption").textContent, caption);
    h.audit();
  });

  await test("previous-result labeling survives recovery", async () => {
    const h = harness(source);
    const item = {...result("previous"), existing: true};
    await h.poll(snapshot(item), true);
    h.media[0].reject(new Error("Read failed"));
    await settle();
    const caption = h.get("image-caption").textContent;
    assert.equal(h.get("realization-label").textContent, "Previous realization");
    h.get("retry-text-load").click();
    ok(h.media[1], "Recovered previous text");
    await settle();
    succeeded(h, "Recovered previous text");
    assert.equal(h.get("realization-label").textContent, "Previous realization");
    assert.equal(h.get("image-caption").textContent, caption);
    h.audit();
  });

  for (const change of ["creation", "form"]) {
    await test(`same URL with changed ${change} invalidates old read`, async () => {
      const h = harness(source);
      const item = result("shared");
      await h.poll(snapshot(item), true);
      const next = change === "creation"
        ? snapshot(item, "b".repeat(64))
        : snapshot({...item, kind: "conversation"});
      await h.poll(next);
      assert.equal(h.media.length, 2);
      ok(h.media[1], "Current identity");
      await settle();
      h.media[0].reject(new Error("Old identity failed"));
      await settle();
      succeeded(h, "Current identity");
      h.audit();
    });
  }

  for (const destination of [null, result("imageB", "image"), result("videoB", "video")]) {
    await test(`switch to ${destination?.kind || "empty"} invalidates text load`, async () => {
      const h = harness(source);
      await h.poll(snapshot(result("oldText")), true);
      await show(h, destination);
      assert.equal(h.get("text-load-controls").hidden, true);
      assert.equal(h.get("realization-text").hidden, true);
      if (destination?.kind === "image") assert.equal(h.get("realization-image").src, destination.url);
      if (destination?.kind === "video") assert.equal(h.get("realization-video").src, destination.url);
      if (!destination) assert.equal(h.get("empty-stage").hidden, false);
      h.media[0].reject(new Error("Obsolete text failure"));
      await settle();
      assert.equal(h.get("text-load-controls").hidden, true);
      assert.equal(h.get("realization-text").hidden, true);
      assert.equal(h.get("retry-text-load").disabled, true);
      assert.equal(h.media.length, 1);
      h.audit();
    });
  }

  await test("new open/view identity retains failed display and manual retry", async () => {
    const h = harness(source);
    const item = result("sameOpeningMedia");
    const state = snapshot(item);
    await h.poll(state, true);
    h.media[0].reject(new Error("Retained failure"));
    await settle();
    const next = {
      ...state, view_id: "view-2",
      open_outcome: {creation_id: state.creation.id, open_id: "open-2", status: "coalesced"},
    };
    await h.poll(next);
    assert.equal(h.media.length, 1);
    failed(h, "Retained failure");
    h.get("retry-text-load").click();
    assert.equal(h.media[1].url, item.url);
    ok(h.media[1], "Recovered same opening media");
    await settle();
    succeeded(h, "Recovered same opening media");
    h.audit();
  });

  process.stdout.write(JSON.stringify({
    status: "passed", checks: passed.length,
    requests: observed.length,
    media_gets: observed.filter(call => call.url.startsWith("/media/")).length,
    non_get_requests: observed.filter(call => call.method !== "GET").length,
    generation_or_model_requests: observed.filter(call =>
      call.url !== "/api/state"
      && !call.url.startsWith("/media/")
      && !call.url.startsWith("/request/")
    ).length,
    scope: "Actual supplied script in controlled Node VM/minimal DOM; no real network or browser rendering",
  }) + "\n");
})().catch(error => {
  process.stdout.write(JSON.stringify({
    status: "failed", completed_checks: passed.length,
    error: error.stack || String(error),
  }) + "\n");
  process.exitCode = 1;
});
```

This fixture has not been executed. Its generic elements tolerate additional control IDs, but do not verify save-continuation behavior, browser layout, keyboard focus, or screen-reader announcements. Fetches are controlled promises; image/video source assignments do not perform browser media requests. Endpoint auditing rejects requests outside state, captured handoff, and validated media reads.

G031 deadlines and cancellation remain undecided. Pending promises here test duplicate suppression and stale-read protection, not a timeout policy. Image/video recovery and the full post-integration suite remain outside this fixture.
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const {harness, snapshot, settle} = require("./receiver_readiness.cjs");
const passed = [], allCalls = [];
const FILE = "a".repeat(64);

function receiver(id, compatible, capabilities = ["video", "text"]) {
  return {id, name: id === "stage" ? "Stage connection" : "Descriptive connection", online: true,
    capabilities, compatible, compatibility_reason: compatible ? "compatible" : "profile_mismatch"};
}
function state(kind = "video", agents = [receiver("stage", false)]) {
  const compatible = agents.some(agent => agent.online && agent.compatible && agent.capabilities.includes(kind));
  return snapshot(compatible ? "ready" : "profile_mismatch", {
    creation: {id: FILE, kind, title: "One creation, two forms", filename: "two-forms.glf",
      forms: ["video", "text"], required_profile: "description"},
    view_id: `view-${kind}`, preferred_agent: "stage", agents,
    receiver: {code: compatible ? "ready" : "profile_mismatch", can_check: false,
      checking: false, agent_available: compatible, video_code: "ready"},
    open_outcome: {creation_id: FILE, kind, status: "no_capable_agent", job_id: null},
  });
}
const posts = h => h.calls.filter(call => call.method === "POST");
const option = (h, id) => h.get("agent-select").options.find(value => value.value === id);
function fixture(source) {
  const h = harness(source, {postRoutes: ["/api/form", "/api/realize", "/api/preference", "/api/receiver/check"]});
  allCalls.push(h.calls); return h;
}
async function test(name, body) { await body(); passed.push(name); }

(async () => {
  const source = fs.readFileSync(process.argv[2], "utf8");
  await test("online stage-only video mismatch preserves inspection without retry or realization", async () => {
    const h = fixture(source); await h.initial(state());
    assert.equal(h.get("agent-select").disabled, true);
    assert.equal(option(h, "stage").disabled, true);
    assert.match(option(h, "stage").textContent, /incompatible with this creation/);
    assert.equal(h.get("realize").disabled, true);
    assert.equal(h.get("image-action").disabled, true);
    assert.equal(h.get("receiver-controls").hidden, true);
    assert.equal(h.get("check-receiver").disabled, true);
    assert.equal(h.get("form-select").disabled, false);
    assert.equal(h.get("captured-state").hidden, false);
    assert.equal(h.get("save-glyph").href, `/glyph/${FILE}.glf`);
    assert.match(h.get("status-title").textContent, /needs a compatible connection/);
    h.get("realize").click(); h.get("check-receiver").click();
    await h.poll(state()); assert.equal(posts(h).length, 0);
  });
  await test("deliberate text-form opening uses exact video-view context and preserves file identity", async () => {
    const h = fixture(source); await h.initial(state());
    h.get("form-select").change("text"); await settle();
    assert.equal(posts(h).length, 1);
    assert.equal(h.posts[0].call.url, "/api/form");
    assert.deepEqual(JSON.parse(h.posts[0].call.body), {kind: "text", expected_creation_id: FILE,
      expected_kind: "video", expected_view: "view-video"});
    assert.equal(h.posts[0].call.headers["X-Glyph-Token"], "synthetic-reader-token");
    h.posts[0].resolve({ok: true, json: async () => state("text", [receiver("stage", true)])});
    await settle();
    assert.equal(h.get("filename").textContent, "two-forms.glf");
    assert.equal(h.get("save-glyph").href, `/glyph/${FILE}.glf`);
    assert.equal(h.get("form-select").value, "text");
    assert.equal(h.get("realize").disabled, false);
    assert.match(h.get("agent-note").textContent, /available to work from this file/);
    assert.equal(posts(h).length, 1, "Form selection causes no additional realization POST");
  });
  await test("external mismatch permits deliberate local discovery only when the server allows it", async () => {
    const h = fixture(source), next = state("conversation", [receiver("external", false, ["conversation"])]);
    next.creation.forms = ["conversation"];
    next.creation.required_profile = "glyph.work-state/1";
    next.receiver.can_check = true;
    await h.initial(next);
    assert.equal(h.get("receiver-controls").hidden, false);
    assert.equal(h.get("check-receiver").disabled, false);
    assert.match(h.get("status-detail").textContent, /look for another local connection/);
    assert.equal(h.get("realize").disabled, true);
    assert.equal(posts(h).length, 0);
    h.get("check-receiver").click(); h.get("check-receiver").click(); await settle();
    assert.equal(posts(h).length, 1);
    assert.equal(h.posts[0].call.url, "/api/receiver/check");
    assert.deepEqual(JSON.parse(h.posts[0].call.body), {expected_creation_id: FILE,
      expected_kind: "conversation", expected_view: "view-conversation"});
    const checking = {...next, receiver: {...next.receiver, code: "checking_sign_in", checking: true, can_check: false}};
    h.posts[0].resolve({ok: true, json: async () => checking}); await settle();
    assert.equal(h.get("status-title").textContent, "Checking your connection");
    const signIn = {...next, receiver: {...next.receiver, code: "sign_in_required"}};
    await h.poll(signIn);
    assert.equal(h.get("status-title").textContent, "Your agent needs a sign-in");
    const ready = state("conversation", [receiver("local", true, ["conversation"])]);
    ready.creation.forms = ["conversation"]; ready.creation.required_profile = "glyph.work-state/1";
    await h.poll(ready);
    assert.equal(h.get("realize").disabled, false);
    assert.equal(h.get("receiver-controls").hidden, true);
    assert.equal(posts(h).length, 1, "Discovery and readiness never request a realization");
  });
  await test("incompatible preferred receiver yields to an explicitly compatible receiver", async () => {
    const h = fixture(source), next = state("video", [receiver("stage", false), receiver("general", true)]);
    await h.initial(next);
    assert.equal(h.get("agent-select").value, "general");
    assert.equal(option(h, "stage").disabled, true);
    assert.equal(option(h, "general").disabled, false);
    assert.equal(h.get("realize").disabled, false);
    h.get("agent-select").change("stage"); await settle();
    assert.equal(h.get("agent-select").value, "general");
    assert.equal(posts(h).length, 0);
    h.get("realize").click(); await settle();
    assert.equal(posts(h).length, 1);
    assert.equal(h.posts[0].call.url, "/api/realize");
    assert.equal(JSON.parse(h.posts[0].call.body).agent_id, "general");
    h.posts[0].resolve({ok: true, json: async () => next}); await settle();
  });
  await test("downgrading a selected receiver clears its selection without automatically rerouting work", async () => {
    const h = fixture(source); await h.initial(state("video", [receiver("stage", true)]));
    assert.equal(h.get("agent-select").value, "stage");
    await h.poll(state("video", [receiver("stage", false), receiver("general", true)]));
    assert.equal(h.get("agent-select").value, "general");
    assert.equal(option(h, "stage").disabled, true);
    assert.equal(posts(h).length, 0);
    await h.poll(state());
    assert.equal(h.get("agent-select").value, "");
    assert.equal(h.get("realize").disabled, true);
    assert.equal(posts(h).length, 0);
  });
  await test("unknown private reason fields never become public compatibility messages", async () => {
    const h = fixture(source); await h.initial(state());
    for (const reason of ["PRIVATE /home/secret token", "constructor", "__proto__", "future_reason"]) {
      const next = state(); next.agents[0].compatibility_reason = reason;
      next.receiver.reason = reason; next.creation.required_profile = "PRIVATE unrecognized profile";
      await h.poll(next);
      assert.ok([...h.elements.values()].every(element => !element.textContent.includes("PRIVATE")));
      assert.match(h.get("status-title").textContent, /needs a compatible connection/);
      assert.equal(h.get("realize").disabled, true);
    }
    assert.equal(posts(h).length, 0);
  });
  await test("a compatible declaration cannot override offline or wrong-form limits", async () => {
    const h = fixture(source), offline = receiver("stage", true); offline.online = false;
    await h.initial(state("video", [offline, receiver("general", true, ["text"])]));
    assert.equal(h.get("realize").disabled, true);
    assert.equal(option(h, "stage").disabled, true);
    assert.equal(option(h, "general").disabled, true);
    assert.match(option(h, "stage").textContent, /disconnected/);
    assert.match(option(h, "general").textContent, /unavailable for this form/);
    assert.equal(posts(h).length, 0);
  });
  await test("previous realization remains previous when a compatible receiver arrives", async () => {
    const h = fixture(source), cached = {url: "/media/earlier", kind: "text", cached: true};
    const before = state("text", [receiver("stage", false)]); before.result = cached;
    await h.initial(before); assert.equal(h.get("realization-label").textContent, "Previous realization");
    const after = state("text", [receiver("stage", true)]); after.result = cached;
    await h.poll(after);
    assert.equal(h.get("realize").disabled, false);
    assert.equal(h.get("realization-label").textContent, "Previous realization");
    assert.equal(posts(h).length, 0);
  });
  const mutations = allCalls.flat().filter(call => call.method === "POST");
  assert.deepEqual(mutations.map(call => call.url).sort(), ["/api/form", "/api/realize", "/api/receiver/check"]);
  console.log(JSON.stringify({status: "passed", cases: passed, automatic_mutations: 0,
    deliberate_mocked_form_requests: 1, deliberate_mocked_realize_requests: 1,
    receiver_checks: mutations.filter(call => call.url === "/api/receiver/check").length,
    model_requests: 0}));
})().catch(error => { console.error(error.stack || error); process.exitCode = 1; });

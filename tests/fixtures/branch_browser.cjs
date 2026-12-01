"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const elements = new Map(), downloads = [], calls = [];
let resolveBranch;
function element(id) {
  if (!elements.has(id)) elements.set(id, {hidden:false, disabled:false, value:"", textContent:"", dataset:{},
    addEventListener(){}, removeAttribute(name){delete this[name];}, focus(){},
    set innerHTML(value){throw new Error("Unsafe HTML");}});
  return elements.get(id);
}
const context = vm.createContext({
  document:{getElementById:element,addEventListener(){},createElement(tag){
    assert.equal(tag,"a");return {click(){downloads.push({href:this.href,download:this.download});}};
  }},
  window:{setTimeout(){return 1;}},clearTimeout(){},
  URL:{createObjectURL(){return "blob:verified-child";},revokeObjectURL(){}},
  fetch(url, options){
    if(url==="/api/state")return new Promise(()=>{});
    assert.equal(url,"/api/branch");assert.equal(options.method,"POST");
    calls.push(JSON.parse(options.body));
    return new Promise(resolve=>{resolveBranch=resolve;});
  }
});
vm.runInContext(fs.readFileSync(process.argv[2],"utf8"),context,{filename:"app.js"});
// Isolate export state binding from the separately tested polling/render layer.
vm.runInContext("beginMutation = () => {requestPending=true; return true;}; finishMutation = () => {requestPending=false;};",context);
const id="a".repeat(64), receipt="b".repeat(64), oldReceipt="c".repeat(64), job="d".repeat(32), oldJob="e".repeat(32), view="f".repeat(32);
function ready(kind="agent-work"){
  const current={job_id:job,kind:"conversation",receipt_sha256:receipt};
  const previous={job_id:oldJob,kind:"conversation",receipt_sha256:oldReceipt};
  const state={creation:{id,kind:"conversation"},branch_context:{work_kind:kind},view_id:view,token:"test-session",
    result:current,history:[{id:job,result:current},{id:oldJob,result:previous}]};
  vm.runInContext(`state=${JSON.stringify(state)}; selectedHistory=null; updateBranchControls();`,context);
}
function response(parent=id,pin=receipt,ok=true){
  resolveBranch({ok,status:ok?200:409,headers:{get(name){return {"X-Glyph-Parent":parent,"X-Glyph-Receipt":pin}[name]||null;}},
    blob:async()=>({binary:"child"}),json:async()=>({error:"The selected receipt changed."})});
}
(async()=>{
  ready();assert.equal(element("save-continuation").hidden,false);assert.equal(element("continuation-mode").value,"append");
  element("continuation-next").value="Prepare the next check.";
  await vm.runInContext("updateBranchControls()",context);
  assert.equal(element("continuation-next").value,"Prepare the next check.","polling must preserve typed instruction");
  vm.runInContext(`selectedHistory="${oldJob}"; updateBranchControls();`,context);
  element("continuation-next").value="Review this earlier version.";
  let pending=vm.runInContext("exportContinuation({preventDefault(){}})",context);
  assert.equal(calls[0].job_id,oldJob);assert.equal(calls[0].expected_receipt_sha256,oldReceipt);
  assert.equal(calls[0].expected_creation_id,id);assert.equal(calls[0].expected_view,view);
  assert.equal(calls[0].artifact_mode,"append");assert.equal(calls[0].artifact,undefined);
  vm.runInContext(`state.creation.id="${"9".repeat(64)}"`,context);
  response(id,oldReceipt);await pending;
  assert.equal(downloads.length,0);assert.match(element("error-message").textContent,/changed/);
  assert.equal(vm.runInContext("requestPending",context),false);
  ready("writing");assert.equal(element("continuation-mode").value,"replace");
  pending=vm.runInContext("exportContinuation({preventDefault(){}})",context);
  response(id,"0".repeat(64));await pending;
  assert.equal(downloads.length,0);assert.match(element("error-message").textContent,/did not match/);
  pending=vm.runInContext("exportContinuation({preventDefault(){}})",context);
  response(id,receipt,false);await pending;
  assert.equal(downloads.length,0);assert.match(element("error-message").textContent,/receipt changed/);
  pending=vm.runInContext("exportContinuation({preventDefault(){}})",context);
  response();await pending;
  assert.deepEqual(downloads,[{href:"blob:verified-child",download:"continuation.glf"}]);
  assert.equal(element("continuation-form").hidden,true);
  vm.runInContext("state.branch_context=null; updateBranchControls();",context);
  assert.equal(element("save-continuation").hidden,true);
  assert.equal(calls.length,4,"no automatic retry or generation request");
  process.stdout.write("Historical result, parent/receipt binding, stale response and exclusive export action passed.\n");
})().catch(error=>{console.error(error);process.exitCode=1;});

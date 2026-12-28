import test from "node:test";
import assert from "node:assert/strict";
import {mkdtemp,writeFile,mkdir,rm} from "node:fs/promises";
import {spawnSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import path from "node:path";
import os from "node:os";
import {makePlan,conflicts} from "../scripts/plan.js";
import {nextOperation,batchId} from "../scripts/batch.js";
import {scan,authorize} from "../scripts/clean.js";
import {digest} from "../scripts/control.js";

async function isolated(fn){
  const dir=await mkdtemp(path.join(os.tmpdir(),"crosspost-"));
  try{await fn(dir);}
  finally{await rm(dir,{recursive:true,force:true});}
}

test("公众号异常或缺省动作不授权群发",()=>isolated(async folder=>{
  await writeFile(path.join(folder,"发布文案.txt"),"标题\n正文");
  await writeFile(path.join(folder,"01.png"),Buffer.from("89504e470d0a1a0a","hex"));
  const snap={accounts:{mp:{display:"样例"}},preferences:{}};
  const plan=target=>makePlan({type:"photo",folder,targets:[target]},snap);
  const [row]=(await plan("mp")).rows;
  assert.equal(row.action,"pending");
  assert.match(row.blocked,/未授权群发/);
  snap.preferences[JSON.stringify(["mp-photo","样例"])]={action:"draft"};
  assert.equal((await plan("mp")).rows[0].action,"draft");
  await assert.rejects(plan({platform:"mp",action:null}),/动作 action 无效/);
}));

test("提交临界点中断后不得再次准备提交",()=>{
  assert.equal(nextOperation({state:"submitting"},{state:"uncertain"}),"recover");
  assert.equal(nextOperation({state:"pending",clicked:true},null),"recover");
  assert.equal(nextOperation({state:"uncertain"},null),"recover");
  assert.equal(nextOperation({state:"pending"},{state:"receipt",verified:true}),"skip");
});

test("删除只接受有效原清单中逐项确认的原生编号",()=>{
  const a={workId:"9".repeat(19),platform:"douyin",account:"样例",title:"示例",media:"video",
    pinned:false,state:"published",time:"2020-01-02 10:00",metrics:{likes:3},seen:"batch"};
  const plan=scan({id:a.seen,rows:[a],pending:[]},{platform:a.platform,id:a.workId});
  const approve="douyin:"+a.workId;
  const allow=(id,p=plan)=>authorize(p,{plan:plan.id,"expect-plan":p.plan_sha256,approve:id},a.seen);
  assert.deepEqual(allow(approve),[a]);
  for(const id of ["","douyin:示例","douyin:"+"8".repeat(19)])assert.throws(()=>allow(id),/逐项/);
  assert.throws(()=>allow(approve,{...plan,rows:[]}),/摘要/);
  const {plan_sha256,...expired}={...plan,created:0};
  assert.throws(()=>allow(approve,{...expired,plan_sha256:digest(expired)}),/过期/);
});

test("查询或续跑不得跨账号组接管原批",()=>isolated(async home=>{
  const cli=fileURLToPath(new URL("../scripts/publish.js",import.meta.url));
  const run=(...args)=>spawnSync(process.execPath,[cli,...args],{
    env:{...process.env,CROSSPOST_HOME:home,CROSSPOST_DATA:home},encoding:"utf8"
  });
  const {id}=JSON.parse(run("profile","add","另一组").stdout);
  const key=batchId({},"default"),dir=path.join(home,"batches",key);
  await mkdir(dir,{recursive:true});
  await writeFile(path.join(dir,"input.json"),"{}");
  for(const cmd of [["query","--batch",key,"--local"],["run","--resume",key]]){
    const r=run(...cmd,"--profile",id);
    assert.equal(r.status,1);
    assert.match(r.stderr,/归属冲突/);
  }
}));

test("严格排期拦截同账号跨日间隔不足",()=>{
  const t={platform:"xhs",accountId:"样例",key:"甲",at:"2099-01-01 23:50"};
  assert.throws(()=>conflicts(t,[{...t,key:"乙",at:"2099-01-02 00:10"}],
    {mode:"block",minMinutes:45}),/间隔不足/);
});

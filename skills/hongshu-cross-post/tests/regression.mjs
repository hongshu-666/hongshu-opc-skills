import test from "node:test";
import assert from "node:assert/strict";
import {mkdtemp,writeFile,symlink,rm} from "node:fs/promises";
import {spawnSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import path from "node:path";
import os from "node:os";
import {normalizeReceipt} from "../scripts/control.js";
import {locate} from "../scripts/scheduled-receipt.js";
import {nextOperation} from "../scripts/batch.js";
import {makePlan} from "../scripts/plan.js";
import {rowKey,submitButton} from "../scripts/photo-receipt.js";

test("已核验回执清掉历史续查动作和原因",()=>{
  assert.deepEqual(normalizeReceipt({state:"receipt",key:"123",next:"recover",reason:"列表延迟"}),{state:"receipt",key:"123"});
  assert.equal(normalizeReceipt({state:"receipt",verified:false}).state,"uncertain");
  assert.equal(normalizeReceipt({state:"uncertain",next:"recover"}).next,"recover");
});
test("抖音预约只认唯一新稿的明确状态和目标分钟",async()=>{
  const t={platform:"douyin",media:"photo",includeTitle:false,title:"开头",scheduleAt:"2099-01-03 18:00"};
  function card(id,time,status="定时发布中",v2=false,extra=""){
    const stamp=(v2?"":"定时: ")+"2099年1月3日 "+time;
    return {scrollIntoViewIfNeeded:async()=>{},evaluate:async()=>v2?["","",id,id]:[id,"","",""],
      locator:()=>({allInnerTexts:async()=>["开头正文"],first:()=>({count:async()=>0}),
        evaluateAll:async()=>[{text:status+" "+stamp+extra,states:status?[status]:[],times:[stamp]}]})};
  }
  const cards=[card("old","18:00"),card("early","15:00"),card("new","18:00")];
  const page={locator:()=>({filter(){return this;},all:async()=>cards})};
  const match=()=>locate(page,t,{baseline:["old"]});
  const hit=await match();
  assert.equal(hit.key.id,"new");assert.equal(hit.booking.minute,t.scheduleAt);
  assert.equal(await locate(page,{...t,includeTitle:true},{}),undefined);
  const legacy={...t,includeTitle:undefined};
  await assert.rejects(locate(page,legacy,{}),/缺少标题模式/);
  assert.equal((await locate(page,legacy,{key:"new"})).booking.minute,t.scheduleAt);
  assert.equal(await locate(page,legacy,{key:"other"}),undefined);
  cards.push(card("second","18:00"));await assert.rejects(match(),/多条/);
  cards.splice(0,cards.length,card("/a.webp","18:00","定时发布",true));
  assert.equal((await match()).booking.status,"定时发布");
  for(const extra of ["预约待确认","预约尚未确认","提交失败","待复核"]){
    cards[0]=card("/a.webp","18:00","定时发布",true,extra);
    assert.equal((await match()).booking,undefined);
  }
  for(const status of ["发布失败","审核未通过","","已发布"]){
    cards[0]=card("/b.webp","18:00",status,true);
    assert.equal((await match()).booking,undefined);
  }
});
test("提交边界中断只能续查，已成功只跳过",async()=>{
  assert.equal(nextOperation({state:"submitting"},{state:"uncertain"}),"recover");
  assert.equal(nextOperation({state:"uncertain",clicked:true},null),"recover");
  assert.equal(nextOperation({state:"submitting"},null),"prepare");
  assert.equal(nextOperation({state:"pending"},{state:"receipt"}),"skip");
  // A blocked QR cancellation after the final click must preserve the reservation.
  const record={state:"pending"};
  const ui={count:async()=>1,isEnabled:async()=>true,filter(){return this;},first(){return this;},
    or(){return this;},getByRole(){return this;},getByText(){return this;},locator(sel){return sel.includes("timer-wrp")?{count:async()=>0}:this;},
    innerText:async()=>"无需开启群发通知",waitFor:async()=>{},click:async()=>{}};
  const page={...ui,url:()=>"https://mp.weixin.qq.com/editor",context:()=>({}),
    bringToFront:async()=>{throw Object.assign(Error(),{handoff:{status:"needs_user"}});},
    locator(sel){
      if(sel.includes("dialog"))return {...ui,waitFor:async opts=>{if(opts.state==="hidden")throw Error("still visible");}};
      return ui;
    }};
  await assert.rejects(submitButton(page,{platform:"mp",action:"broadcast"},async()=>{record.state="uncertain";}),/仅可续查/);
  assert.equal(nextOperation({state:"submitting"},record),"recover");
});
test("从软链调用体检仍输出环境状态",async()=>{
  const dir=await mkdtemp(path.join(os.tmpdir(),"crosspost-check-"));
  try{
    const src=fileURLToPath(new URL("../scripts",import.meta.url));
    const alias=path.join(dir,"linked");
    await symlink(src,alias,process.platform==="win32"?"junction":"dir");
    const child=spawnSync(process.execPath,[path.join(alias,"environment.js")],{env:{...process.env,CROSSPOST_HOME:path.join(dir,"empty")},encoding:"utf8"});
    assert.equal(child.status,1,child.stderr);
    const status=JSON.parse(child.stdout);assert.equal(status.ready,false);assert.ok(status.needs.length);
  }finally{await rm(dir,{force:true,recursive:true});}
});
test("清单的预约或草稿意图不能降为即时发表",async()=>{
  const dir=await mkdtemp(path.join(os.tmpdir(),"crosspost-mp-"));
  try{
    await writeFile(path.join(dir,"发布文案.txt"),"标题\n\n正文\n");
    await writeFile(path.join(dir,"01.png"),Buffer.from("89504e470d0a1a0a","hex"));
    const snap={accounts:{mp:{display:"测试号"}},preferences:{}};
    const plan=(targets,ex)=>makePlan({...ex,items:[{type:"photo",folder:dir,targets}]},snap);
    const item=extra=>makePlan({items:[{type:"photo",folder:dir,targets:[{platform:"mp",action:null}],...extra}]},snap);
    snap.preferences[JSON.stringify(["mp-photo","测试号"])]={action:"draft"};
    await assert.rejects(item({}),/动作 action 无效/);
    delete snap.preferences[JSON.stringify(["mp-photo","测试号"])];
    await assert.rejects(item({action:"draft"}),/动作 action 无效/);
    await assert.rejects(plan([{platform:"mp",scheduleAt:null}]),/预约时刻无效/);
    await assert.rejects(item({mode:"scheduled",targets:["mp"]}),/mode 仅支持/);
    await assert.rejects(plan(["mp"],{action:"draft"}),/对应篇目/);
    await assert.rejects(plan(["mp"],{mode:"scheduled"}),/预约未接入/);
    await assert.rejects(plan(["mp"],{scheduleAt:"2099-01-03 18:00"}),/预约未接入/);
    assert.equal((await plan([{platform:"mp",action:"draft"}],{scheduleAt:"2099-01-03 18:00"})).rows[0].action,"draft");
  }finally{await rm(dir,{force:true,recursive:true});}
});
test("公众号发表标识跨日稳定且能区分同名稿",async()=>{
  const key=(when,id)=>rowKey({innerText:async()=>when+"\n已发表\n标题",locator:()=>({count:async()=>1,first:()=>({getAttribute:async()=>"https://mp.weixin.qq.com/s/"+id})})},"mp","broadcast");
  const first=await key("今天 13:30","id1"),second=await key("今天 13:30","id2");
  assert.match(first,/^[a-f0-9]{64}$/);assert.match(second,/^[a-f0-9]{64}$/);
  assert.equal(first,await key("昨天 13:30","id1"));assert.notEqual(first,second);
});

import {batchId} from "../scripts/batch.js";
import {digest} from "../scripts/material.js";
import {dyPage,mpLink,native,cst} from "../scripts/collect.js";
import {reconcile,render} from "../scripts/ledger.js";
import {scan,authorize,compareLive,reserveDelete} from "../scripts/clean.js";
import {read,save} from "../scripts/control.js";

test("批次在原账号组续接且不会跨组执行",async()=>{
  const dir=await mkdtemp(path.join(os.tmpdir(),"slot-"));
  try{
    const cli=fileURLToPath(new URL("../scripts/publish.js",import.meta.url));
    const run=(...args)=>spawnSync(process.execPath,[cli,...args],{env:{...process.env,CROSSPOST_HOME:dir},encoding:"utf8"});
    const id=JSON.parse(run("profile","add","第二组").stdout).id;
    const old=batchId({},"default"),second=batchId({},id);
    assert.equal(old,digest({}).slice(0,24));assert.notEqual(old,second);
    assert.match(run("pref","show").stderr,/多个账号组/);
    const {mkdir}=await import("node:fs/promises");
    for(const [base,key] of [[dir,old],[path.join(dir,"profiles",id),second]]){
      const folder=path.join(base,"batches",key);
      await mkdir(folder,{recursive:true});await save(path.join(folder,"input.json"),{});
      await save(path.join(folder,"state.json"),{status:"done",items:{}});
      assert.equal(JSON.parse(run("run","--resume",key).stdout).batchId,key);
    }
    assert.match(run("run","--status",second,"--profile","default").stderr,/归属冲突/);
  }finally{await rm(dir,{recursive:true,force:true});}
});
const sample=()=>({workId:"9".repeat(19),platform:"douyin",account:"示例",title:"示例稿",caption:"内容",media:"video",pinned:false,state:"published",time:"2020-01-02 10:00",metrics:{likes:3},seen:"batch"});
test("单篇按原生编号或规范链接对账，缺失不清零",()=>{
  const a=sample(),id=a.workId;
  assert.equal(dyPage('{"status_code":0,"total":1,"aweme_list":[{"aweme_id":'+id+'}]}').rows[0].workId,id);
  const link=mpLink("https://mp.weixin.qq.com/s/demo?scene=1");
  assert.equal(link,"https://mp.weixin.qq.com/s/demo");
  for(const n of [15,16,18,19,20,22,23])assert.equal(native("douyin","1".repeat(n)),n>=16&&n<=22);
  const edited={...a,title:"改题",metrics:{likes:7}};
  const updated=reconcile({rows:[a]},[{platform:a.platform,account:a.account,rows:[edited]}],"next");
  assert.equal(updated.pending.length,0);assert.equal(updated.rows[0].title,edited.title);assert.equal(updated.rows[0].metrics.likes,7);
  const runs=[{platform:"douyin",account:a.account,rows:[{...a,metrics:{}}]},
    {platform:"xhs",account:a.account,rows:[{...a,workId:"a".repeat(24)}],analysis:[a,a]},
    {platform:"mp",account:a.account,rows:[{...a,workId:null,link}],analysis:[{...a,link:link+"x"}]}];
  const result=reconcile({rows:[a]},runs,"last");
  assert.equal(result.pending.length,2);assert.equal(result.rows[0].metrics.likes,3);
  assert.ok(result.rows[0].missing.includes("likes"));assert.match(render(result),/抖音 · 2020-01/);
});
test("删除只接受未过期清单中逐项确认的原生编号",()=>{
  const a=sample(),data={id:"batch",rows:[a],pending:[]};
  assert.throws(()=>scan(data,{platform:"douyin"}),/指定体裁/);
  const today={...a,time:cst()},fresh={...data,rows:[today]},rules={media:"both",days:1,likesBelow:8,exclude:[]};
  assert.throws(()=>scan(fresh,{platform:"douyin"},{...rules,days:0}),/至少/);
  assert.equal(scan(fresh,{platform:"douyin"},rules).rows.length,0);
  const named=scan(fresh,{platform:"douyin",title:today.title});
  assert.deepEqual(authorize(named,{plan:named.id,"expect-plan":named.plan_sha256,approve:"douyin:"+today.workId},data.id),[today]);
  const p=scan(data,{platform:"douyin",id:a.workId}),opts={plan:p.id,"expect-plan":p.plan_sha256,approve:"douyin:"+a.workId};
  assert.deepEqual(authorize(p,opts,data.id),[a]);
  assert.throws(()=>authorize(p,{...opts,approve:""},data.id));
  assert.throws(()=>authorize({...p,action:"other"},opts,data.id));
  for(const changes of [{rows:[{...a,workId:"",receiptKey:a.workId}]},{created:0},{rows:Array(21).fill(a)}]){
    const {plan_sha256,...body}={...p,...changes},hash=digest(body);
    assert.throws(()=>authorize({...body,plan_sha256:hash},{...opts,"expect-plan":hash},data.id));
  }
});
test("清理实时复验与崩溃占位独立于发稿账本",async()=>{
  const a=sample();
  for(const change of [{pinned:true},{state:"scheduled"},{metrics:{likes:4}}])assert.throws(()=>compareLive(a,{...a,...change},{}));
  const today={...a,time:cst()};
  assert.throws(()=>compareLive(today,today,{}));
  compareLive(today,today,{},{id:today.workId});
  const failed={...today,platform:"xhs",workId:"a".repeat(24),state:"failed"};
  compareLive(failed,failed,{},{failed:true});
  const dir=await mkdtemp(path.join(os.tmpdir(),"guard-"));
  try{
    const submission=path.join(dir,"post"),marker=path.join(dir,"attempt");
    await save(submission,{state:"receipt"});await reserveDelete(marker,a);
    await assert.rejects(reserveDelete(marker,a),{code:"EEXIST"});
    assert.equal((await read(marker)).state,"uncertain");
    await save(marker,{confirmed_gone:true});assert.equal(nextOperation({},await read(submission)),"skip");
  }finally{await rm(dir,{recursive:true,force:true});}
});

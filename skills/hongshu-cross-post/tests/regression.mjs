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

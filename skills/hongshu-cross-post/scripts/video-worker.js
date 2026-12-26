import path from "node:path";
import {readFile} from "node:fs/promises";
import {createHash} from "node:crypto";
import {writeProof} from "./evidence.js";
import {home,backgroundTab} from "./runtime.js";
import {save,read,availableSubmission,reserveSubmission} from "./control.js";
import {digest} from "./material.js";
import {config} from "./platforms.js";
import {videoEntry,prepare,clickSubmit,baseline,receipt} from "./workflow.js";

export async function runVideo({ctx,id,job,dir,out=job.receiptDir??dir},s,cmd){
  const {t,assets}=s,k=t.platform;
  const marker=path.join(home,"submissions",digest([t.platform,t.account.selfPath||t.account.value,assets.video.sha256])+".json");
  const approval=s.approval;
  s.edit??=await backgroundTab(ctx);
  s.list??=await backgroundTab(ctx);
  if(cmd.op==="prepare"){
    const previous=await read(marker);
    if(!availableSubmission(previous,id))throw Error("已有提交记录；请先查回执");
    s.prepared=null;
    const old=await baseline(s.list,t);
    if(k==="channels")s.edit=await videoEntry(ctx,s.edit,k);
    const ready=await prepare(s.edit,t,assets,dir,{opened:k==="channels"});
    s.previous=previous;s.old=old;s.prepared=ready;return ready;
  }
  let record=await read(marker);
  if(cmd.op==="submit"||cmd.op==="recover"){
    if(cmd.op==="submit"&&(!s.prepared||cmd.approval!==approval||cmd.seen?.[k]!==s.prepared.proof.sha256))
      throw Error("请按本批发布清单核对封面并传入成稿散列");
    if(cmd.op==="submit" && (!record||record.state==="removed")){
      if(s.edit.url()!==s.prepared.url)throw Error("编辑页面已切换");
      const pending={state:"uncertain",session:id,approval,platform:k,media:"video",title:t.title,account:t.account.value,testBatch:job.testBatch,utc:new Date().toISOString(),baseline:s.old};
      s.signal=await clickSubmit(s.edit,t,()=>reserveSubmission(marker,id,s.previous,pending));
      record=pending;
    }
    if(!record||record.approval!==approval||record.state==="removed")throw Error("没有本批待核提交");
    if(record.state==="receipt")return record;
    if(s.list.url()==="about:blank")await s.list.goto(config(k).list,{waitUntil:"domcontentloaded"});
    let row;try{row=await receipt(s.list,t,record,dir,job.durationSeconds);}catch(e){return {state:"uncertain",signal:s.signal,error:e.message};}
    const shots=[row.image,...(row.player?[row.player.image]:[])];
    const desktop=[];
    for(const [i,shot] of shots.entries()){
      const dest=path.join(out,id+"-"+k+(i?"-player":"-receipt")+".png");
      const file=await writeProof(dest,await readFile(shot.file));
      const sha256=createHash("sha256").update(await readFile(file)).digest("hex");
      if(sha256!==shot.sha256)throw Error("回执文件与截图不一致，只能续查");
      desktop.push({file,sha256});
    }
    record={...record,...row,media:"video",state:"receipt",desktop};await save(marker,record);return {status:row.status,time:row.time,duration:row.duration,desktop,signal:s.signal};
  }
  throw Error("未知命令");
}

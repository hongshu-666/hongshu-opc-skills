import {randomUUID} from "node:crypto";
import {spawn} from "node:child_process";
import {mkdir} from "node:fs/promises";
import path from "node:path";
import {setTimeout as delay} from "node:timers/promises";
import {root,launch} from "./runtime.js";
import {read,save} from "./control.js";
import {accountVerifier,boundAccount,challengeOn} from "./account.js";
import {config} from "./platforms.js";
import {openXhsDrafts} from "./photo-receipt.js";
import {withLease} from "./lease.js";

const reports=path.join(root,"open");
const report=id=>path.join(reports,id+".json");

export async function openDrafts(target,extra){
  if(target!=="xhs-drafts" || extra)throw Error("用法：sh scripts/run.sh open xhs-drafts");
  await mkdir(reports,{recursive:true,mode:0o700});
  const id=randomUUID(), started=Date.now();
  const child=spawn(process.execPath,[process.argv[1],"open-worker",id],{detached:true,stdio:"ignore",windowsHide:true});
  await new Promise((resolve,reject)=>{child.once("spawn",resolve);child.once("error",reject);});
  child.unref();
  while(Date.now()-started<45000){
    const info=await read(report(id));
    if(info)return {...info,requestId:id};
    await delay(200);
  }
  return {opened:false,status:"starting",requestId:id,message:"专用浏览器仍在启动，请留意窗口"};
}

export async function openDraftWorker(id){
  if(!/^[a-f0-9-]{36}$/.test(id||""))throw Error("打开草稿箱请求编号无效");
  const file=report(id);
  try{
    await withLease("profile",async()=>{
      const expected=await boundAccount("xhs"),cfg=config("xhs");
      const ctx=await launch({visible:true});
      let closed=false;
      ctx.once("close",()=>{closed=true;});
      try{
        const page=ctx.pages()[0]||await ctx.newPage();
        const verifier=accountVerifier(ctx), deadline=Date.now()+900000;
        let waiting=false,account;
        while(!account){
          try{account=await verifier.verify(cfg,expected);}
          catch(e){
            if(e.handoff?.status!=="needs_user" || Date.now()>=deadline)throw e;
            if(!waiting){
              waiting=true;await save(file,{opened:false,status:"needs_login",message:e.message});
            }
            // Keep the existing QR live. Closing the browser also cancels the wait.
            while(!closed && Date.now()<deadline){
              await delay(800);
              const pages=ctx.pages();
              if(!pages.length)return;
              if(!(await Promise.all(pages.map(p=>challengeOn(p,cfg).catch(()=>null)))).some(Boolean))break;
            }
            if(closed)return;
          }
        }
        const {count}=await openXhsDrafts(page);
        await page.bringToFront();
        await save(file,{opened:true,account,draftCount:count});
        while(!closed && ctx.pages().length)await delay(500);
      }finally{if(!closed)await ctx.close();}
    });
  }catch(e){
    await save(file,{opened:false,error:e.code==="BUSY"
      ?"分发浏览器正由另一任务使用。若已打开草稿箱，请在该窗口继续操作"
      :e.message.split("Call log")[0].trim()});
  }
}

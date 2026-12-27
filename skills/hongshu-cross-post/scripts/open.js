import {randomUUID} from "node:crypto";
import {spawn} from "node:child_process";
import {mkdir} from "node:fs/promises";
import path from "node:path";
import {setTimeout as delay} from "node:timers/promises";
import {root,slot,launch} from "./runtime.js";
import {read,save} from "./control.js";
import {accountVerifier,boundAccount,challengeOn} from "./account.js";
import {config} from "./platforms.js";
import {mpHome} from "./photo-entry.js";
import {openXhsDrafts} from "./photo-receipt.js";
import {withLease} from "./lease.js";

const draftTarget="xhs-drafts";
const allowed=new Set([draftTarget,"mp","douyin","xhs","bilibili","channels"]);
const reports=path.join(root,"open");
const report=id=>path.join(reports,id+".json");
const errorText=e=>e.message.split("Call log")[0].trim();
const busyMessage="专用浏览器正被占用。加开后台可在已打开的专用窗口新建标签。要分发或查询，请先保存编辑、关闭专用 Chrome 窗口后重试，或等待占用任务结束。";

function validTargets(args){
  if(!args.length || args.some(t=>!allowed.has(t)))
    throw Error("用法：sh scripts/run.sh open <目标...>（xhs-drafts、mp、douyin、xhs、bilibili、channels）");
  return [...new Set(args)];
}

export async function openTargets(args){
  const targets=validTargets(args);
  await mkdir(reports,{recursive:true,mode:0o700});
  const id=randomUUID(), started=Date.now();
  const child=spawn(process.execPath,[process.argv[1],"open-worker",id,...targets,"--profile",slot],{detached:true,stdio:"ignore",windowsHide:true});
  await new Promise((resolve,reject)=>{child.once("spawn",resolve);child.once("error",reject);});
  child.unref();
  while(Date.now()-started<45000){
    const info=await read(report(id));
    if(info)return {...info,requestId:id};
    await delay(200);
  }
  return {opened:false,status:"starting",requestId:id,message:"专用浏览器仍在启动，请留意窗口"};
}

async function openHomepage(page,target){
  try{
    const response=await page.goto(target==="mp"?mpHome:config(target).home,{
      waitUntil:"domcontentloaded",timeout:12000
    });
    if(!response || response.status()>=400)throw Error("后台页面加载失败");
    return {state:"opened"};
  }catch{
    return {state:"load_failed",message:"后台页面未加载成功，可在专用窗口的对应标签页刷新"};
  }
}

async function openDrafts(ctx,page,expected,onLogin){
  const cfg=config("xhs"),verifier=accountVerifier(ctx),deadline=Date.now()+900000;
  const existing=new Set(ctx.pages());
  let waiting=false,account;
  while(!account){
    try{account=await verifier.verify(cfg,expected);}
    catch(e){
      if(e.handoff?.status!=="needs_user" || Date.now()>=deadline)throw e;
      if(!waiting){
        waiting=true;
        await onLogin(e.message);
      }
      // The verifier opens its own tab. Keep its QR live while other tabs remain usable.
      const tab=ctx.pages().find(p=>!existing.has(p) && cfg.hosts.includes(new URL(p.url()).hostname));
      if(!tab)throw Error("小红书登录页已关闭");
      do{
        await delay(800);
        if(page.isClosed() || tab.isClosed())throw Error("小红书登录页已关闭");
        if(Date.now()>=deadline)throw Error("等待小红书扫码超时");
      }while(await challengeOn(tab,cfg).catch(()=>false));
    }
  }
  const {count}=await openXhsDrafts(page);
  return {account,draftCount:count};
}

export async function openTargetWorker(id,args){
  if(!/^[a-f0-9-]{36}$/.test(id||""))throw Error("打开后台请求编号无效");
  const targets=validTargets(args),file=report(id);
  const singleDraft=targets.length===1 && targets[0]===draftTarget;
  try{
    await withLease("profile",async()=>{
      const expected=singleDraft?await boundAccount("xhs"):null;
      const ctx=await launch({visible:true});
      let closed=false;
      ctx.once("close",()=>{closed=true;});
      try{
        // A single slow page must leave enough time to report the other tabs.
        if(!singleDraft)ctx.setDefaultNavigationTimeout(12000);
        const pages=new Map(),results=new Map();
        const initial=ctx.pages()[0];
        for(const target of targets)
          pages.set(target,!pages.size && initial?.url()==="about:blank"?initial:await ctx.newPage());
        await Promise.all(targets.filter(t=>t!==draftTarget).map(async target=>{
          results.set(target,await openHomepage(pages.get(target),target));
        }));

        const saveTargets=()=>save(file,{opened:true,targets:targets.map(target=>({target,...results.get(target)}))});
        if(pages.has(draftTarget)){
          try{
            const account=expected||await boundAccount("xhs");
            const result=await openDrafts(ctx,pages.get(draftTarget),account,async message=>{
              if(singleDraft)await save(file,{opened:false,status:"needs_login",message});
              else {
                results.set(draftTarget,{state:"needs_login",message});
                await saveTargets();
              }
            });
            results.set(draftTarget,{state:"opened",...result});
          }catch(e){
            if(singleDraft)throw e;
            results.set(draftTarget,{state:"failed",message:errorText(e)});
          }
        }

        if(closed || !ctx.pages().length)throw Error("专用浏览器已关闭");
        const first=[...pages.values()].find(p=>!p.isClosed());
        if(first)await first.bringToFront().catch(()=>{});
        if(singleDraft){
          const {account,draftCount}=results.get(draftTarget);
          await save(file,{opened:true,account,draftCount});
        }else await saveTargets();
        while(!closed && ctx.pages().length)await delay(500);
      }finally{if(!closed)await ctx.close();}
    });
  }catch(e){
    await save(file,e.code==="BUSY"
      ?{opened:false,status:"busy",error:busyMessage}
      :{opened:false,error:errorText(e)});
  }
}

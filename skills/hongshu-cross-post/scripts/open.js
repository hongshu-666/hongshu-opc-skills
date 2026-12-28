import {goto} from "./page.js";
import {randomUUID} from "node:crypto";
import path from "node:path";
import {setTimeout as delay} from "node:timers/promises";
import {privateDir,root,launch,busyHint} from "./runtime.js";
import {read,save,worker,message as errorText,fail} from "./control.js";
import {verify,boundAccount} from "./account.js";
import {config,platforms} from "./platforms.js";
import {withLease} from "./lease.js";

const draftTarget="xhs-drafts";
const allowed=new Set([draftTarget,...Object.keys(platforms)]);
const reports=path.join(root,"open");
const report=id=>path.join(reports,id+".json");

function validTargets(args){
  if(!args.length || args.some(t=>!allowed.has(t)))
    fail("用法：sh scripts/run.sh open <目标...>（xhs-drafts、mp、douyin、xhs、bilibili、channels）");
  return [...new Set(args)];
}

export async function openTargets(args){
  const targets=validTargets(args);
  await privateDir(reports);
  const id=randomUUID(), started=Date.now();
  await worker("open-worker",id,...targets);
  while(Date.now()-started<45000){
    const info=await read(report(id));
    if(info)return {...info,requestId:id};
    await delay(200);
  }
  return {opened:false,status:"starting",requestId:id,message:"专用浏览器仍在启动，请留意窗口"};
}

async function openPages(file,targets,singleDraft){
  const expected=singleDraft?await boundAccount("xhs"):null;
  const ctx=await launch({visible:true});
  let closed=false;
  ctx.once("close",()=>{closed=true;});
  try{
    // 并行打开，单页限时。
    if(!singleDraft)ctx.setDefaultNavigationTimeout(12000);
    const rows=targets.map(target=>({target})),pages=[];
    const initial=ctx.pages()[0];
    for(const row of rows)
      pages.push(!pages.length&&initial?.url()==="about:blank"?initial:await ctx.newPage());
    const reportTargets=()=>save(file,{opened:true,targets:rows});
    await Promise.all(rows.map(async(row,i)=>{
      if(row.target===draftTarget)return;
      try{
        const response=await goto(pages[i],config(row.target).home,12000);
        if(response&&response.status()<400){row.state="opened";return;}
      }catch{}
      row.state="load_failed";row.message="后台页面未加载成功，可在专用窗口的对应标签页刷新";
    }));
    const index=targets.indexOf(draftTarget);
    if(index>=0){
      const page=pages[index],row=rows[index];
      const login=message=>{
        if(singleDraft)return save(file,{opened:false,status:"needs_login",message});
        Object.assign(row,{state:"needs_login",message});
        return reportTargets();
      };
      try{
        const {account}=await verify(ctx,"xhs",expected,{login,keeper:page});
        const {openXhsDrafts}=await import("./photo-receipt.js");
        const {count}=await openXhsDrafts(page);
        rows[index]={target:draftTarget,state:"opened",account,draftCount:count};
      }catch(e){
        if(singleDraft)throw e;
        rows[index]={target:draftTarget,state:"failed",message:errorText(e)};
      }
    }
    if(closed||!ctx.pages().length)fail("专用浏览器已关闭");
    await pages.find(p=>!p.isClosed())?.bringToFront().catch(()=>{});
    if(singleDraft)await save(file,{opened:true,account:rows[0].account,draftCount:rows[0].draftCount});
    else await reportTargets();
    while(!closed&&ctx.pages().length)await delay(500);
  }finally{if(!closed)await ctx.close();}
}
export async function openTargetWorker(id,args){
  if(!/^[a-f0-9-]{36}$/.test(id||""))fail("打开后台请求编号无效");
  const targets=validTargets(args),file=report(id);
  const singleDraft=targets.length===1 && targets[0]===draftTarget;
  try{
    await withLease("profile",()=>openPages(file,targets,singleDraft));
  }catch(e){
    await save(file,e.code==="BUSY"
      ?{opened:false,status:"busy",error:busyHint+"加开后台可在当前专用窗口新建标签。"}
      :{opened:false,error:errorText(e)});
  }
}

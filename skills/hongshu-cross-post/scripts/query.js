import {setTimeout as delay} from "node:timers/promises";
import path from "node:path";
import {home,launch,backgroundTab} from "./runtime.js";
import {read} from "./control.js";
import {ledger} from "./batch.js";
import {boundAccount,accountVerifier} from "./account.js";
import {config,receiptDate,normalizedDate,immediateStatus} from "./platforms.js";
import {listing,locate,confirmBooking} from "./scheduled-receipt.js";
import {openList,rowKey,openXhsDrafts} from "./photo-receipt.js";
import {photoIdentity} from "./photo-entry.js";
import {withLease} from "./lease.js";

function argsMap(args){
  const opts={};
  for(let i=0;i<args.length;i++){
    const k=args[i];
    if(["--local","--login","--drafts"].includes(k)){opts[k.slice(2)]=true;continue;}
    if(!["--batch","--item","--platform","--type","--date"].includes(k)||!args[i+1]||args[i+1].startsWith("--"))throw Error("query --batch 批次 [--item 键] 或 --platform 平台 [--date 日期] [--local]");
    opts[k.slice(2)]=args[++i];
  }
  if(opts.drafts && (opts.platform!=="xhs" || opts.batch || (opts.type && opts.type!=="photo")))throw Error("--drafts 用于 query --platform xhs，当前只查图文草稿");
  if(opts.item&&!opts.batch)throw Error("查询单项需要批次号");
  if(opts.date&&!/^\d{4}-\d\d-\d\d$/.test(opts.date))throw Error("日期使用 YYYY-MM-DD");
  return opts;
}
function mpQueryAction(r){
  return r?.action==="broadcast"||r?.action==="publish"?"broadcast":"draft";
}
function recordDay(r){
  if(r.scheduleAt)return normalizedDate(r.scheduleAt).slice(0,10);
  const absolute=typeof r.time==="number" || /T.*(?:Z|[+-]\d\d:?\d\d)$/.test(r.time);
  if(!absolute && typeof r.time==="string"){
    const day=normalizedDate(r.time).match(/^20\d\d-\d\d-\d\d/)?.[0];
    if(day)return day;
  }
  const stamp=absolute?r.time:r.utc??r.started;
  if(stamp==null)return;
  const ms=new Date(stamp).getTime();
  if(Number.isFinite(ms))return new Date(ms+8*3600000).toISOString().slice(0,10);
}
async function checkPage(ctx,page,k,rows,opts){
  const saved=await read(path.join(home,"accounts",k+".json"));
  if(!saved?.display)throw Error("未绑定账号");
  if(k==="mp")await photoIdentity(page,k,saved.display);
  else await accountVerifier(ctx).verify(config(k),await boundAccount(k),{readOnly:true});
  const xhsDraft=r=>r.action==="draft";
  const results=new Array(rows.length), visible=[];
  let draftCount;
  const views=k==="mp"
    ?[{action:"broadcast",sel:".publish_record_history .weui-desktop-mass__content",tag:"[发表记录] "},{action:"draft",sel:".weui-desktop-card[data-appid]",tag:"[草稿箱] "}]
    :opts.drafts?[{action:"draft",tag:""}]:[{action:null,sel:config(k).listCard,tag:""}];
  if(k==="xhs" && opts.batch && rows.some(xhsDraft))views.push({action:"draft",tag:""});
  const matchesDate=s=>{
    if(!opts.date)return true;
    const text=normalizedDate(s);
    const booking=text.match(/^\s*(?:预约|定时|将于).*?(20\d\d-\d\d-\d\d)/m);
    return booking?booking[1]===opts.date:text.includes(opts.date);
  };
  for(const v of views){
    const bucket=rows.map((r,i)=>[r,i]).filter(([r])=>k==="xhs"
      ? xhsDraft(r)===(v.action==="draft") : !v.action||mpQueryAction(r)===v.action);
    if(!bucket.length && opts.batch && (v.action || k==="xhs"))continue;
    const xhsDraftView=k==="xhs" && v.action==="draft";
    let cards;
    if(xhsDraftView){
      ({count:draftCount,cards}=await openXhsDrafts(page));
    }else{
      if(v.action)await openList(page,{platform:k,action:v.action});
      else await listing(page,{platform:k});
      cards=page.locator(v.sel).filter({visible:true});
    }
    const allCards=await cards.all(),social=!v.action && (k==="douyin" || k==="xhs");
    for(const [r,i] of bucket){
      const row={file:r.file,title:r.title,at:r.scheduleAt,...(v.action?{action:v.action}:{}),ledgerState:r.state};
      try{
        if(r.account!==saved.display)throw Error("记录账号与当前绑定不一致");
        if(r.scheduleAt){
          const t={platform:k,media:r.media||"video",title:r.title,scheduleAt:r.scheduleAt,includeTitle:r.includeTitle,captionPrefix:r.captionPrefix};
          const hit=await locate(page,t,r);
          if(!hit)throw Error("当前列表未唯一核实该稿，保留原状态");
          const text=await hit.r.innerText();
          const {booking,reason}=await confirmBooking(hit,t);
          Object.assign(row,{key:hit.key.id,display:text.slice(0,180)},booking
            ? {verified:true,status:booking.status,observedMinute:booking.minute}
            : {verified:false,status:"预约待核实",reason,next:"recover"});
        }else{
          if(!r.key)throw Error(xhsDraftView?"尚无已核实草稿 ID，请续跑原批次只查草稿回执":"旧记录缺作品编号，保留原状态");
          const hits=[];
          for(const card of allCards){
            const id=v.action==="draft"?await card.getAttribute(xhsDraftView?"data-draft-id":"data-appid"):await rowKey(card,k,v.action);
            if(id===r.key)hits.push(card);
          }
          if(hits.length!==1)throw Error("当前列表未唯一核实该稿");
          row.key=r.key;
          row.display=(await hits[0].innerText()).slice(0,180);
          if(social){
            const result=await immediateStatus(hits[0],k);
            Object.assign(row,result.ok?{verified:true,status:result.status}
              :{verified:false,status:"发布待核实",reason:result.reason,next:"recover"});
          }else row.verified=true;
        }
      }catch(e){
        row.verified=false;row.reason=e.message.split("Call log")[0];
        if(r.scheduleAt)row.next="recover";
        else if(social)Object.assign(row,{status:"发布待核实",next:"recover"});
      }
      results[i]=row;
    }
    if(!opts.batch)for(const s of (await cards.allInnerTexts()).map(t=>t.trim()).filter(Boolean))
      if(matchesDate(s)){const tail=s.split("\n").find(l=>receiptDate.test(l));visible.push(v.tag+(s.length>350&&tail&&!s.slice(0,350).includes(tail)?s.slice(0,300)+" … "+tail.trim():s.slice(0,350)));}
  }
  const output={platform:k,account:saved.display,results:results.filter(Boolean)};
  if(opts.drafts)return {...output,scope:"当前专用浏览器的图文草稿箱",draftCount,visible};
  return opts.batch?output:{...output,scope:k==="mp"?"当前可见的发表记录与草稿箱":"当前可见的作品或草稿列表",visible};
}
export async function query(args) {
  const opts=argsMap(args);
  let rows=await ledger(), plan,state;
  if(opts.batch){
    if(!/^[0-9a-f]{24}$/.test(opts.batch))throw Error("批次号无效");
    const dir=path.join(home,"batches",opts.batch);
    plan=await read(path.join(dir,"plan.json"));state=await read(path.join(dir,"state.json"));
    if(!plan||!state)throw Error("批次尚无已冻结的任务清单");
    if(opts.item&&!state.items[opts.item])throw Error("批次内没有该任务键");
    const sessions=new Map(plan.rows.filter(t=>!opts.item||opts.item===t.key).map(t=>[state.items[t.key].session,t]));
    rows=rows.filter(r=>sessions.has(r.session)).map(r=>{
      const t=sessions.get(r.session),src=t.job.items?.[0]||t.job;
      const compiled=t.execution?.tasks?.[0]?.t;
      return {...r,platform:t.platform,media:t.type,account:t.account,action:r.action||t.action,
        includeTitle:Boolean(compiled?.includeTitle??src.targets[0].includeTitle),
        captionPrefix:compiled?.captionPrefix??r.captionPrefix};
    });
  }else if(!opts.platform)throw Error("请指定批次或平台");
  if(opts.platform && opts.platform!=="mp")config(opts.platform);
  if(opts.platform)rows=rows.filter(r=>r.platform===opts.platform);
  if(opts.platform==="xhs" && !opts.batch)rows=rows.filter(r=>(r.action==="draft")===!!opts.drafts);
  // Legacy immediate video markers used utc without media. Never rewrite them during queries.
  if(opts.type)rows=rows.filter(r=>(r.media??(r.utc && !r.scheduleAt && r.platform!=="mp"?"video":undefined))===opts.type);
  if(opts.date)rows=rows.filter(r=>recordDay(r)===opts.date);
  const local=rows.map(r=>({file:r.file,platform:r.platform,account:r.account,title:r.title,at:r.scheduleAt,...(r.platform==="xhs"&&r.action==="draft"?{action:"draft"}:{}),state:r.state}));
  const items=state&&Object.entries(state.items).filter(([key])=>!opts.item||key===opts.item)
    .map(([key,r])=>({key,state:r.state,clicked:rows.some(v=>v.session===r.session && v.state==="receipt")?true:r.clicked??(["submitting","uncertain"].includes(r.state)||rows.some(v=>v.session===r.session)?null:false),reason:r.reason,next:r.next}));
  if(opts.local)return {local,items};
  const platforms=opts.platform?[opts.platform]:[...new Set(rows.map(r=>r.platform))];
  if(!platforms.length)return {local,items,message:"本批所选目标尚无提交记录"};
  return withLease("profile",async()=>{
    const ctx=await launch({visible:!!opts.login});const output=[];
    try{
      for(const k of platforms){
        const page=await backgroundTab(ctx);
        try{
          const until=Date.now()+900000;
          let prompted=false;
          for(;;){
            try{output.push(await checkPage(ctx,page,k,rows.filter(r=>r.platform===k),opts));break;}
            catch(e){if(!opts.login || e.handoff?.status!=="needs_user" || Date.now()>=until)throw e;
              if(!prompted){console.error("等待本人完成官网验证");prompted=true;}await delay(4000);}
          }
        }
        catch(e){output.push({platform:k,verified:false,reason:e.message});}
        finally{await page.close();}
      }
    }finally{await ctx.close();}
    return {local,items,backends:output};
  });
}

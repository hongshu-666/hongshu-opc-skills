import {withBrowser,backgroundTab} from "./runtime.js";
import {read,batchFiles,ledger,flags,message,taskOf,fail,check,livePolicy} from "./control.js";
import {config,social,receiptDate,normalizedDate,statusAreas,cst,validMinute} from "./platforms.js";
import {withLease} from "./lease.js";


const bookings=new WeakMap();
export async function backendSlots(ctx,t,refresh=false){
  const k=t.platform,key=JSON.stringify([k,t.accountId]),cache=bookings.get(ctx)||new Map();
  if(!refresh&&cache.has(key))return cache.get(key);
  cache.delete(key);
  const {challengeOn}=await import("./account.js");
  const {bookingEvidence}=await import("./scheduled-receipt.js");
  const {verifiedPage,socialList}=await import("./collect.js");
  const {page}=await verifiedPage(ctx,k,t.account);
  try{
    const {rows,complete}=await socialList(page,k,{bookings:true});
    if(!complete||await challengeOn(page,config(k))||new URL(page.url()).pathname!==new URL(config(k).list).pathname||
      rows.some(r=>!validMinute(r.at)))fail("后台排期覆盖不完整，核对登录与分页后续跑");
    // 可见预约须与全表相符。
    for(const card of await page.locator(config(k).listCard).filter({visible:true}).all()){
      const text=(await card.locator(statusAreas[k]).allInnerTexts()).join(" ");
      if(!text||/定时|预约|待发布|将于/.test(text)){
        const {booking}=await bookingEvidence(card,{platform:k},true);
        if(!booking||!rows.some(r=>r.at===booking.minute))fail("后台预约卡片与分页证据不一致");
      }
    }
    const result=rows.map(r=>({...r,platform:k,accountId:t.accountId}));
    cache.set(key,result);bookings.set(ctx,cache);
    return result;
  }finally{await page.close();}
}
function argsMap(args){
  const opts=flags(args,["batch","item","platform","type","date","check"],["local","login","drafts"],true);
  if(opts.drafts && (opts.platform!=="xhs" || opts.batch || (opts.type && opts.type!=="photo")))fail("--drafts 用于 query --platform xhs，当前只查图文草稿");
  if(opts.item&&!opts.batch)fail("查询单项需要批次号");
  if(opts.date&&!/^\d{4}-\d\d-\d\d$/.test(opts.date))fail("日期使用 YYYY-MM-DD");
  return opts;
}
function viewOf(k,r){
  if(k==="mp")return ["broadcast","publish"].includes(r.action)?"broadcast":"draft";
  return k==="xhs"&&r.action==="draft"?"draft":null;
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
  if(Number.isFinite(ms))return cst(ms).slice(0,10);
}
async function checkPage(ctx,page,k,rows,opts){
  const {immediateStatus,visible:visibleCards}=await import("./page.js");
  const {verify}=await import("./account.js");
  const login=opts.login&&(()=>console.error("等待本人完成官网验证"));
  const {account}=await verify(ctx,k,null,{page,login,interval:4000});
  const {listing,locate,confirmBooking}=await import("./scheduled-receipt.js");
  const indexed=rows.map((r,i)=>({r,i,view:viewOf(k,r)}));
  const views=k==="mp"?["broadcast","draft"]:opts.drafts?["draft"]:[null];
  if(k==="xhs"&&opts.batch&&indexed.some(e=>e.view))views.push("draft");
  const results=[],visible=[];
  let draftCount;
  const matchesDate=s=>{
    if(!opts.date)return true;
    const text=normalizedDate(s);
    const booking=text.match(/^\s*(?:预约|定时|将于).*?(20\d\d-\d\d-\d\d)/m);
    return booking?booking[1]===opts.date:text.includes(opts.date);
  };
  for(const action of views){
    const bucket=indexed.filter(e=>e.view===action);
    if(!bucket.length&&opts.batch&&(action||k==="xhs"))continue;
    const draft=k==="xhs"&&action,immediate=!action&&social(k);
    const photo=action||bucket.some(e=>!e.r.scheduleAt)?await import("./photo-receipt.js"):null;
    let cards;
    if(draft)({count:draftCount,cards}=await photo.openXhsDrafts(page));
    else{
      if(action)await photo.openList(page,{platform:k,action});
      else await listing(page,{platform:k});
      cards=visibleCards(page,config(k)[action||"listCard"]);
    }
    const all=await cards.all();
    for(const {r,i} of bucket){
      const row=results[i]={file:r.file,title:r.title,at:r.scheduleAt,...(action?{action}:{}),ledgerState:r.state};
      try{
        check(r.account===account,"记录账号与当前绑定不一致");
        if(r.scheduleAt){
          const t={...r,platform:k,media:r.media||"video"},hit=await locate(page,t,r);
          check(hit,"当前列表未唯一核实该稿，保留原状态");
          const display=(await hit.r.innerText()).slice(0,180);
          const {booking,reason}=await confirmBooking(hit,t);
          Object.assign(row,{key:hit.key.id,display},booking?{verified:true,status:booking.status,observedMinute:booking.minute}
            :{verified:false,status:"预约待核实",reason,next:"recover"});
          continue;
        }
        if(!r.key)fail(draft?"尚无已核实草稿 ID，请续跑原批次只查草稿回执":"旧记录缺作品编号，保留原状态");
        const hits=[];
        for(const card of all){
          const id=action==="draft"?await card.getAttribute(draft?"data-draft-id":"data-appid"):await photo.rowKey(card,k,action);
          if(id===r.key)hits.push(card);
        }
        check(hits.length===1,"当前列表未唯一核实该稿");
        row.key=r.key;
        row.display=(await hits[0].innerText()).slice(0,180);
        if(immediate){
          const state=await immediateStatus(hits[0],k);
          if(!state.ok)fail(state.reason);
          row.status=state.status;
        }
        row.verified=true;
      }catch(e){
        row.verified=false;row.reason=message(e);
        if(r.scheduleAt||immediate)row.next="recover";
        if(!r.scheduleAt&&immediate)row.status="发布待核实";
      }
    }
    if(opts.batch)continue;
    const tag=k!=="mp"?"":action==="draft"?"[草稿箱] ":"[发表记录] ";
    for(const s of (await cards.allInnerTexts()).map(t=>t.trim()).filter(Boolean))if(matchesDate(s)){
      const tail=s.split("\n").find(l=>receiptDate.test(l)),head=s.slice(0,350);
      visible.push(tag+(tail&&!head.includes(tail)?s.slice(0,300)+" … "+tail.trim():head));
    }
  }
  const output={platform:k,account,results:results.filter(Boolean)};
  if(opts.drafts)return {...output,scope:"当前专用浏览器的图文草稿箱",draftCount,visible};
  return opts.batch?output:{...output,scope:k==="mp"?"当前可见的发表记录与草稿箱":"当前可见的作品或草稿列表",visible};
}
export async function query(args) {
  const opts=argsMap(args);
  let rows=await ledger(),state;
  if(opts.check){
    const {platform,check:at}=opts;
    check(!opts.batch&&!opts.drafts&&validMinute(at)&&social(platform),"请指定抖音或小红书及北京时间 YYYY-MM-DD HH:mm");
    const {localSlots,interval,conflicts}=await import("./config.js");
    const policy=await livePolicy(platform),account=policy.binding?.display;
    check(account,"请先绑定账号");
    const t={platform,account,accountId:account,key:"查询",at},rule=interval(policy,platform);
    const blocks=[],warnings=[],out={platform,account,at,rule,blocks,warnings,complete:false};
    const compare=list=>conflicts(t,list,rule,s=>warnings.push(s),s=>blocks.push(s));
    compare(localSlots(t,rows));
    if(!opts.local)try{
      const remote=await withLease("profile",()=>withBrowser(ctx=>backendSlots(ctx,t)));
      compare(remote);
      out.complete=true;out.checked=remote.length;
    }catch(e){out.error=message(e);}
    if(!out.complete)out.message="仅核对本机，后台未核全，不能判定无冲突";
    out.result=blocks.length?"冲突":warnings.length?"间隔不足":out.complete?"未见冲突":"待核实";
    return out;
  }
  if(opts.batch){
    const files=batchFiles(opts.batch);
    const plan=await read(files.plan);
    state=await read(files.state);
    if(!plan||!state)fail("批次尚无已冻结的任务清单");
    if(opts.item&&!state.items[opts.item])fail("批次内没有该任务键");
    const sessions=new Map(plan.rows.filter(t=>!opts.item||opts.item===t.key).map(t=>[state.items[t.key].session,t]));
    rows=rows.filter(r=>sessions.has(r.session)).map(r=>{
      const t=sessions.get(r.session),compiled=taskOf(t).t;
      return {...r,platform:t.platform,media:t.type,account:t.account,action:r.action||t.action,
        includeTitle:Boolean(compiled?.includeTitle??(t.job?.items?.[0]||t.job)?.targets[0].includeTitle),
        captionPrefix:compiled?.captionPrefix??r.captionPrefix};
    });
  }else if(!opts.platform)fail("请指定批次或平台");
  if(opts.platform){
    config(opts.platform);
    rows=rows.filter(r=>r.platform===opts.platform);
  }
  if(opts.platform==="xhs" && !opts.batch)rows=rows.filter(r=>(r.action==="draft")===!!opts.drafts);
  // 旧视频仅有 utc，只读。
  if(opts.type)rows=rows.filter(r=>(r.media??(r.utc && !r.scheduleAt && r.platform!=="mp"?"video":undefined))===opts.type);
  if(opts.date)rows=rows.filter(r=>recordDay(r)===opts.date);
  const local=rows.map(({file,platform,account,title,scheduleAt:at,action,state})=>
    ({file,platform,account,title,at,...(platform==="xhs"&&action==="draft"?{action}:{}),state}));
  const items=state&&Object.entries(state.items).filter(([key])=>!opts.item||key===opts.item)
    .map(([key,r])=>{
      const matches=rows.filter(v=>v.session===r.session);
      const clicked=matches.some(v=>v.state==="receipt")?true:r.clicked??(["submitting","uncertain"].includes(r.state)||matches.length?null:false);
      return {key,state:r.state,clicked,reason:r.reason,next:r.next};
    });
  if(opts.local)return {local,items};
  const platforms=opts.platform?[opts.platform]:[...new Set(rows.map(r=>r.platform))];
  if(!platforms.length)return {local,items,message:"本批所选目标尚无提交记录"};
  return withLease("profile",()=>withBrowser(async ctx=>{
    const backends=[];
    for(const k of platforms){
      const page=await backgroundTab(ctx);
      try{backends.push(await checkPage(ctx,page,k,rows.filter(r=>r.platform===k),opts));}
      catch(e){backends.push({platform:k,verified:false,reason:e.message});}
      finally{await page.close();}
    }
    return {local,items,backends};
  },!!opts.login));
}

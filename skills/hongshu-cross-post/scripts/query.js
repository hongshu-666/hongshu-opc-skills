import {withBrowser,backgroundTab,read,batchFiles,ledger,flags,message,taskOf,fail,check,livePolicy,
  config,social,normalizedDate,cst,validMinute,withProfile} from "./control.js";


const bookings=new WeakMap();
export async function backendSlots(ctx,t,refresh=false){
  const k=t.platform,key=JSON.stringify([k,t.accountId]),cache=bookings.get(ctx)||new Map();
  if(!refresh&&cache.has(key))return cache.get(key);
  cache.delete(key);
  const {challengeOn}=await import("./account.js");
  const {verifiedPage,socialList}=await import("./collect.js");
  const {page}=await verifiedPage(ctx,k,t.account);
  try{
    const {rows,complete}=await socialList(page,k,{bookings:true});
    if(!complete||await challengeOn(page,config(k))||new URL(page.url()).pathname!==new URL(config(k).list).pathname||
      rows.some(r=>!validMinute(r.at)))fail("后台排期覆盖不完整，核对登录与分页后续跑");
    const result=rows.map(r=>({key:r.title||r.caption.slice(0,40)||r.workId,at:r.at,platform:k,accountId:t.accountId}));
    cache.set(key,result);bookings.set(ctx,cache);
    return result;
  }finally{await page.close();}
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
  const {verify}=await import("./account.js"),{works,match}=await import("./collect.js");
  const login=opts.login&&(()=>console.error("等待本人完成官网验证"));
  const {account,uid}=await verify(ctx,k,null,{page,login,interval:4000});
  const output={platform:k,account,results:[]},visible=[];
  const views=k==="mp"?["broadcast","draft"]:opts.drafts?["draft"]:[null];
  if(k==="xhs"&&opts.batch&&rows.some(r=>r.action==="draft"))views.push("draft");
  for(const action of views){
    const bucket=rows.filter(r=>{
      if(k==="mp")return action===(["broadcast","publish"].includes(r.action)?"broadcast":"draft");
      return k!=="xhs"||!!action===(r.action==="draft");
    });
    if(opts.batch&&!bucket.length)continue;
    let list;
    if(!action)list=await works(page,k,uid);
    else{
      const {openList,openXhsDrafts,rowKey}=await import("./photo-receipt.js");
      let cards;
      if(k==="mp"){
        await openList(page,{platform:k,action});
        cards=page.locator(config(k)[action]).filter({visible:true});
      }else ({count:output.draftCount,cards}=await openXhsDrafts(page));
      list=[];
      for(const card of await cards.all())list.push({
        workId:action==="draft"?await card.getAttribute(k==="mp"?"data-appid":"data-draft-id"):await rowKey(card,action),
        title:(await card.innerText()).trim(),status:action==="draft"?"草稿箱":"发表记录"
      });
    }
    const display=a=>[a.title||a.caption,a.status,a.at||a.time].filter(Boolean).join(" ").slice(0,350);
    if(!opts.batch)for(const a of list){
      const text=display(a);
      if((!opts.date||normalizedDate(text).includes(opts.date))&&(!opts.type||!a.media||a.media===opts.type))visible.push(text);
    }
    for(const r of bucket){
      const row={file:r.file,title:r.title,at:r.scheduleAt,action,ledgerState:r.state,verified:false};
      output.results.push(row);
      try{
        check(account===r.account,"记录账号与当前绑定不一致");
        const hits=action?list.filter(a=>r.key&&a.workId===r.key):[match(list,r)].filter(Boolean);
        check(hits.length===1,"未唯一核实该稿，保留原状态");
        const a=hits[0];
        Object.assign(row,{key:a.workId,display:display(a),status:a.status});
        if(r.scheduleAt){
          row.observedMinute=a.at;
          check(a.at===r.scheduleAt&&a.status==="定时发布","预约状态或分钟待核实");
        }else check(action||["已发布","审核中"].includes(a.status),"发布状态待核实");
        row.verified=true;
      }catch(e){row.reason=message(e);row.next="recover";}
    }
  }
  return opts.batch?output:{...output,scope:opts.drafts?"当前专用浏览器的图文草稿箱":"后台作品或草稿列表",visible};
}
export async function query(args) {
  const opts=flags(args,["batch","item","platform","type","date","check"],["local","login","drafts"],true);
  const {platform,batch,item,type,date,drafts,local:offline,check:at}=opts;
  if(drafts && (platform!=="xhs" || batch || (type && type!=="photo")))fail("--drafts 用于 query --platform xhs，当前只查图文草稿");
  if(item&&!batch)fail("查询单项需要批次号");
  if(date&&!/^\d{4}-\d\d-\d\d$/.test(date))fail("日期使用 YYYY-MM-DD");
  let rows=await ledger(),state;
  if(at){
    check(!batch&&!drafts&&validMinute(at)&&social(platform),"请指定抖音或小红书及北京时间 YYYY-MM-DD HH:mm");
    const {localSlots,interval,conflicts}=await import("./config.js");
    const policy=await livePolicy(platform),account=policy.binding?.display;
    check(account,"请先绑定账号");
    const t={platform,account,accountId:account,key:"查询",at},rule=interval(policy,platform);
    const blocks=[],warnings=[],out={platform,account,at,rule,blocks,warnings,complete:false};
    const compare=list=>conflicts(t,list,rule,s=>warnings.push(s),s=>blocks.push(s));
    compare(localSlots(t,rows));
    if(!offline)try{
      const remote=await withProfile(()=>withBrowser(ctx=>backendSlots(ctx,t)));
      compare(remote);
      out.complete=true;out.checked=remote.length;
    }catch(e){out.error=message(e);}
    if(!out.complete)out.message="仅核对本机，后台未核全，不能判定无冲突";
    out.result=blocks.length?"冲突":warnings.length?"间隔不足":out.complete?"未见冲突":"待核实";
    return out;
  }
  if(batch){
    const files=batchFiles(batch);
    const plan=await read(files.plan);
    state=await read(files.state);
    if(!plan||!state)fail("批次尚无已冻结的任务清单");
    if(item&&!state.items[item])fail("批次内没有该任务键");
    const sessions=new Map(plan.rows.filter(t=>!item||item===t.key).map(t=>[state.items[t.key].session,t]));
    rows=rows.filter(r=>sessions.has(r.session)).map(r=>{
      const t=sessions.get(r.session),compiled=taskOf(t).t;
      return {...r,platform:t.platform,media:t.type,account:t.account,action:r.action||t.action,
        includeTitle:Boolean(compiled?.includeTitle??(t.job?.items?.[0]||t.job)?.targets[0].includeTitle),
        captionPrefix:compiled?.captionPrefix??r.captionPrefix};
    });
  }else if(!platform)fail("请指定批次或平台");
  if(platform)config(platform);
  // 旧视频仅有 utc，只读。
  rows=rows.filter(r=>(!platform||r.platform===platform)&&
    (platform!=="xhs"||batch||(r.action==="draft")===!!drafts)&&
    (!type||(r.media??(r.utc&&!r.scheduleAt&&r.platform!=="mp"?"video":undefined))===type)&&
    (!date||recordDay(r)===date));
  const local=rows.map(({file,platform,account,title,scheduleAt:at,action,state})=>
    ({file,platform,account,title,at,...(platform==="xhs"&&action==="draft"?{action}:{}),state}));
  const items=state&&Object.entries(state.items).filter(([key])=>!item||key===item)
    .map(([key,r])=>{
      const matches=rows.filter(v=>v.session===r.session);
      const clicked=matches.some(v=>v.state==="receipt")?true:r.clicked??(["submitting","uncertain"].includes(r.state)||matches.length?null:false);
      return {key,state:r.state,clicked,reason:r.reason,next:r.next};
    });
  if(offline)return {local,items};
  const platforms=platform?[platform]:[...new Set(rows.map(r=>r.platform))];
  if(!platforms.length)return {local,items,message:"本批所选目标尚无提交记录"};
  return withProfile(()=>withBrowser(async ctx=>{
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

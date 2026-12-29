import {uint,object,validMedia,absent,privateDir,loadJson,slot,backgroundTab,withBrowser,withProfile,binding,groupSettings,save,
  read,digest,flags,check,fail,config,platforms,cst,norm,native,minute,receiptTime,statusAreas,
  statusConflict,social,join,readdir,randomUUID} from "./control.js";
import {compactText} from "./page.js";
import {analytics,writeLedger,age} from "./ledger.js";

const dir=join(analytics,"cleanup"),ttl=2*3600000,limit=20;
const ref=a=>a.platform+":"+a.workId;
const same=(a,b)=>a.title===b.title&&a.time===b.time;
const words=v=>Array.isArray(v)&&v.every(s=>typeof s==="string"&&s.trim());
export function validateRules(r){
  check(object(r),"清理规则无效");
  for(const [k,v] of Object.entries(r)){
    if(k==="exclude")check(words(v),"排除词需为非空文字数组");
    else if(k==="media")check(validMedia(v),"请指定体裁");
    else if(k==="tiers"){
      check(object(v),"分档无效");
      for(const [p,list] of Object.entries(v)){
        let end=0;
        check(Object.hasOwn(platforms,p)&&Array.isArray(list)&&list.length,"平台或档位无效");
        for(const t of list){
          check(Array.isArray(t)&&t.length===3&&uint(t[0])&&t[0]>end&&
            (t[1]===null||uint(t[1])&&t[1]>=t[0])&&uint(t[2]),"档位须从第 1 天起递增且不重叠");
          end=t[1]??Infinity;
        }
      }
    }else if(k==="protect")check(object(v)&&Object.keys(v).every(f=>["chars","prefix","dayNumber"].includes(f))&&
      uint(v.chars)&&v.chars>0&&words(v.prefix)&&typeof v.dayNumber==="boolean","请指定保护范围、前缀词和编号开关");
    else if(["includeFailed","autoListOnStats"].includes(k))check(typeof v==="boolean","开关须为布尔值");
    else if(k==="startMonth")check(typeof v==="string"&&/^20\d\d-(0[1-9]|1[012])$/.test(v),"起算月需用 YYYY-MM");
    else check(["days","likesBelow","readsBelow"].includes(k)&&uint(v),"筛选规则不明或数值无效");
  }
}
const folded=s=>norm(s).normalize("NFKC").toLowerCase();
function protectedText(a,r){
  return [a.title,a.caption,a.localTitle].some(s=>{
    const text=folded(s),p=r.protect;
    if(r.exclude?.some(w=>text.includes(folded(w))))return true;
    if(!p)return false;
    const head=[...text].slice(0,p.chars).join("");
    return p.prefix.some(w=>head.includes(folded(w)))||p.dayNumber&&/第\s*[0-9零〇一二两三四五六七八九十百千万]+\s*天/.test(head);
  });
}
const exact=o=>o.id||o.title||o.date;
const metric=k=>k==="mp"?"reads":"likes";
const scoped=(a,r)=>(!r.startMonth||a.time?.slice(0,7)>=r.startMonth)&&(!r.media||r.media==="both"||r.media===a.media);
// 单档旧输入按开放末档解释。
function tiers(r,k){
  const min=r[metric(k)+"Below"];
  return r.tiers?.[k]??(r.days>=1&&uint(min)?[[r.days,null,min]]:[]);
}
function threshold(a,r){
  const d=age(a);
  return tiers(r,a.platform).find(([lo,hi])=>d>=lo&&(hi===null||d<=hi))?.[2];
}
export function qualified(a,r){
  const f=metric(a.platform),v=a.metrics?.[f],min=threshold(a,r);
  if(scoped(a,r)&&a.state==="published"&&uint(v)&&!a.missing?.includes(f)&&uint(min))return v>=min;
}
export function watchDelta(data,keys,rules){
  return data.rows.filter(a=>keys.includes(a.platform)&&a.lifecycle==="watch"&&scoped(a,rules)).map(a=>{
    const base=a.watchBase,fields={},f=metric(a.platform),min=threshold(a,rules);
    for(const [name,value] of Object.entries(a.metrics)){
      const now=a.seen===data.id&&!a.missing?.includes(name)?value:null;
      const prev=(now==null?a.observations:a.previous)?.[name],start=base?.baseline[name];
      const diff=n=>uint(now)&&uint(n)?now-n:null;
      fields[name]={previous:prev??null,now,period:diff(prev?.value),cumulative:diff(start)};
    }
    return {platform:a.platform,account:a.account,id:a.workId||a.link,title:a.title,observedAt:data.observedAt,
      watchBase:base??null,fields,metric:f,threshold:min??null,
      remaining:uint(min)&&uint(fields[f]?.now)?Math.max(0,min-fields[f].now):null};
  });
}
function eligible(a,r,criteria={}){
  const {platform:k,workId,media,time,title,caption,state,metrics,missing,pinned}=a;
  if(!scoped(a,r)||!["photo","video"].includes(media)||!["published","failed"].includes(state)||
    !(title||caption)||protectedText(a,r)||!/^\d{4}-\d\d-\d\d(?: \d\d:\d\d)?$/.test(time))return false;
  const now=cst(),{id,title:name,failed}=criteria;
  if(time>now||time.slice(0,10)===now.slice(0,10)&&!(id&&id===workId||name&&[title,a.localTitle].includes(name)||
    failed===true&&k==="xhs"&&state==="failed"))return false;
  return k==="mp"||time.length===16&&native(k,workId)&&pinned===false&&
    (state==="failed"?k==="xhs":!missing?.includes("likes")&&uint(metrics?.likes));
}
function select(data,keys,rules,opts,auto=false){
  const rows=[],manual=[];
  for(const a of data.rows){
    const failed=a.state==="failed";
    if(a.seen!==data.id||!keys.includes(a.platform)||(auto?failed&&!rules.includeFailed:failed!==!!opts.failed))continue;
    if(!eligible(a,rules,auto?{failed}:opts))continue;
    if(opts.title&&![a.title,a.localTitle].includes(opts.title)||opts.id&&opts.id!==a.workId||opts.date&&a.time.slice(0,10)!==opts.date)continue;
    if(!failed&&!exact(opts)&&qualified(a,rules)!==false)continue;
    if(data.pending.some(b=>b.platform===a.platform&&same(a,b)))continue;
    if(!social(a.platform)){if(a.link||a.workId)manual.push(a);continue;}
    if(data.rows.filter(b=>b.platform===a.platform&&b.account===a.account&&same(a,b)&&b.caption===a.caption).length===1)rows.push(a);
  }
  return {rows,manual};
}
export function autoList(data,keys,rules){
  const {rows,manual}=select(data,keys,rules,{},true);
  return {rows:rows.filter(a=>a.state!=="failed"),failed:rows.filter(a=>a.state==="failed"),manual};
}
export function scan(data,opts,saved={},override={}){
  validateRules(saved);validateRules(override);
  check(!override.startMonth&&!(saved.protect&&override.protect),"不能覆盖历史边界或保护配置");
  const rules={...saved,...override,exclude:[...new Set([...(saved.exclude||[]),...(override.exclude||[])])]};
  const keys=opts.platform?.split(",")||[];
  check(keys.length&&keys.every(k=>Object.hasOwn(platforms,k)),"明确指定筛查平台");
  if(opts.failed)check(keys.length===1&&keys[0]==="xhs","未通过仅用于小红书");
  else if(!exact(opts))check(rules.media&&(saved.exclude||override.exclude)&&
    keys.every(k=>tiers(rules,k).length),"请明确体裁、天数、阈值和排除词");
  const {rows,manual}=select(data,keys,rules,opts);
  check(rows.length+manual.length<=limit,"超过 20 条，请缩小清单");
  const plan={id:randomUUID(),slot,created:Date.now(),collection:data.id,action:"delete",configHash:digest(saved),rules,criteria:opts,rows,manual};
  return {...plan,plan_sha256:digest(plan)};
}
function fresh(plan,current){
  const age=Date.now()-plan.created;
  check(current===plan.collection&&age>=0&&age<ttl,"清单已过期或重新采集，请重新确认");
}
export function authorize(plan,opts,current,checkOnly=false){
  const {plan_sha256:hash,...body}=plan;
  const {id,slot:group,action,rows,manual,rules,criteria,collection}=body;
  check(id===opts.plan&&group===slot&&action==="delete"&&hash===opts["expect-plan"]&&digest(body)===hash,"清单、账号组或摘要不符");
  check(rows.length&&rows.length+manual.length<=limit&&rows.every(a=>social(a.platform)&&
    eligible(a,rules,criteria)&&a.account&&a.seen===collection),"清单超限或不具备原生身份");
  if(!checkOnly)fresh(body,current);
  const ids=opts.approve?.split(",")||[],set=new Set(ids);
  const chosen=rows.filter(a=>set.has(ref(a)));
  check(ids.length&&set.size===ids.length&&chosen.length===set.size&&new Set(chosen.map(ref)).size===set.size,"必须逐项指定 --approve 平台:原生编号");
  return chosen;
}
export function compareLive(a,b,r,criteria){
  check(b&&social(a.platform)&&eligible(a,r,criteria)&&eligible({...b,localTitle:a.localTitle},r,criteria)&&a.workId===b.workId&&a.platform===b.platform&&
    same(a,b)&&a.caption===b.caption&&a.media===b.media&&a.state===b.state,"身份、文案、时间或保护状态变化");
  check(a.metrics.likes===b.metrics.likes,"likes_changed");
}
// 同一已锁卡片内一次取证。状态排除文案、按钮与不可见内容，不能拿标题充当发布证明。
async function cardInfo(card,k,failed){
  const dy=k==="douyin";
  const {body,likes,raw,tags,labels,all,modern}=await card.evaluate((el,{dy,area})=>{
    const visible=e=>e.checkVisibility?.({checkOpacity:true,checkVisibilityCSS:true})&&e.getClientRects().length;
    const select=(s,root=el)=>[...root.querySelectorAll(s)].filter(visible);
    const title=dy?'[class*="creator-work-card__title-"]':'.note-card__title';
    const ignore=title+',button,a,[role=button],[class*="op-btn"],[class*="__action"],[class^="info-title-text-"],[class^="info-desc-"],[class*="__desc"],.note-card__excerpt,.note-card__summary,.note-card__body:not(:has(.note-card__row--time))';
    const text=e=>[...e.childNodes].map(n=>n.nodeType===3?n.data:visible(n)&&!n.matches(ignore)?text(n):"").join(" ");
    const areas=select(area).filter(e=>!e.closest(ignore)),block=areas[0];
    if(areas.length!==1||el.querySelector('[class^="schedule-time-"],.note-card__schedule'))return {};
    const modern=block.matches('[class^="creator-work-card__publish-"]');
    const tags=dy?select(modern?'[data-status-tag]':'[class^="info-status-"]',block).map(text):[];
    const labels=select('[class*="__labels"] span,[data-status-tag],[class*="badge"],[class*="status"],[class*="tag"],[class*="note-card__cover-top-"]')
      .filter(e=>!e.closest(ignore)&&!block.contains(e)).map(text);
    const metrics=dy?select('[class*="metric-label-"]').filter(e=>e.innerText.trim()==="点赞"):select('.note-card__row--stats .note-card__stat');
    const metric=dy?metrics.length===1&&metrics[0].nextElementSibling:metrics.length===5&&metrics[2];
    const titles=select(title);
    return {body:titles.length===1?titles[0].innerText:"",likes:metric&&visible(metric)?metric.innerText:"",
      raw:text(block),all:text(el),modern,tags,labels};
  },{dy,area:statusAreas[k]});
  const time=receiptTime(raw||""),state=compactText(all||"");
  check(time&&!/置顶|私密|仅自己|仅我|定时|预约|待发布|处理中|异常|受限|待核验|审核中|转码中/.test(state),"卡片时间、状态区或保护态变化");
  const conflict=state.match(statusConflict);
  if(failed)check(!dy&&conflict&&/失败|未通过|不通过|被拒/.test(conflict[0]),"卡片未通过状态不符");
  else{
    const date=compactText(time),stamp=compactText(raw),tag=compactText(tags[0]||"");
    check(!conflict,"卡片显示异常状态");
    if(dy){
      check((!tags.length&&modern||tags.length===1&&/^(已发布|已发表)$/.test(tag))&&
        [date,"发布于"+date,"发表于"+date].some(d=>stamp===tag+d||stamp===d+tag),"卡片发布状态不符");
    }else{
      const states=new Set(state.match(/已发布|已发表|已声明原创/g));
      check(states.size<=1&&stamp.endsWith(date)&&/^(已发布|已发表|已声明原创)?(发布于)?$/.test(stamp.slice(0,-date.length))&&
        labels.every(v=>/^(已发布|已发表|已声明原创|图文|视频|原创|\d+张图|\d+(?:[.,:]\d+)*[万亿wWkK]?\+?)$/.test(compactText(v))),"笔记发布状态不符");
    }
  }
  return {body:norm(body),time:minute(time),likes};
}
export async function prepareCard(page,a,rules,criteria){
  const {socialList,findCard,cardIds}=await import("./collect.js");
  const k=a.platform,dy=k==="douyin",failed=a.state==="failed";
  check(social(k)&&eligible(a,rules,criteria),"作品未通过保护检查");
  const {rows}=await socialList(page,k,{failed,target:a.workId});
  const live=rows.find(b=>b.workId===a.workId);
  compareLive(a,live&&{...live,platform:k},rules,criteria);
  check(rows.filter(b=>same(a,b)&&b.caption===a.caption).length===1,"同分钟文案不唯一");
  const card=await findCard(page,k,a.workId),selector=dy?'[class*="creator-work-card__actions-"] [class*="op-btn-"]':".note-card__action-btn--del";
  const verify=async()=>{
    const url=new URL(page.url()),expected=new URL(config(k).list);
    check(url.origin===expected.origin&&url.pathname.replace(/\/$/,"")===expected.pathname,"作品管理页已变化");
    const ids=await card.evaluate(cardIds,dy);
    const {body,time,likes}=await cardInfo(card,k,failed);
    check(ids.length===1&&ids[0]===a.workId&&await card.isVisible()&&time===a.time,"卡片归属或发布时间变化");
    check(body&&[a.title,a.caption].some(s=>body===s||dy&&body.length>=12&&s?.startsWith(body)),"卡片文案不符");
    if(protectedText({caption:body},rules))fail("命中保护规则");
    if(!failed){
      const shown=norm(likes).replace(/,/g,"");
      check(/^\d+$/.test(shown)&&+shown===a.metrics.likes,"卡片点赞未核准");
    }
  };
  await card.hover();await verify();
  const buttons=[];
  for(const button of await card.$$(selector))if(await button.isVisible()&&(!dy||norm(await button.textContent())==="删除作品"))buttons.push(button);
  check(buttons.length===1&&await buttons[0].isEnabled(),"删除按钮归属不唯一");
  await buttons[0].hover();
  return {card,button:buttons[0],check:verify};
}
export async function confirmation(page,a,prepared){
  const dy=a.platform==="douyin",dialogs=page.locator(".semi-modal:visible,[role=dialog]:visible,.d-modal:visible,.reds-modal:visible");
  check(!await dialogs.count(),"已有弹窗，停止");
  await prepared.check();
  check(await prepared.card.evaluate((el,btn)=>el.contains(btn),prepared.button),"操作不属于当前卡片");
  await prepared.button.click();
  const dialog=dialogs.filter({hasText:dy?/确定要移除此作品吗/:/删除.*笔记|笔记.*删除/});
  await dialog.waitFor({timeout:6000});
  const buttons=dialog.locator("button:visible"),cancel=buttons.filter({hasText:/^\s*取消\s*$/});
  const yes=buttons.filter({hasText:dy?/^\s*确定\s*$/:/^\s*(确定|确认|删除|确认删除)\s*$/});
  const verify=async()=>{
    check(await dialog.count()===1&&await cancel.count()===1&&await yes.count()===1&&await yes.isEnabled(),"确认框归属或按钮不唯一");
    check(await dialogs.count()===1&&await dialog.evaluate((el,id)=>
      [el.dataset.noteId,el.dataset.awemeId,el.dataset.itemId].every(v=>!v||v===id),a.workId),"存在其他弹窗或作品编号不符");
  };
  await verify();
  return {dialog,cancel,yes,check:verify,owner:await dialog.elementHandle(),button:await yes.elementHandle()};
}
export const savedRules=g=>({...(g.media?{media:g.media}:{}),...g.rules,...(g.startMonth?{startMonth:g.startMonth}:{})});
const readCurrent=()=>read(join(analytics,"current.json"));
async function currentRules(){
  const g=await groupSettings();
  check(g.management!=="external","本组由外部流程管理，未运行内置清理");
  return savedRules(g);
}
async function rulesMatch(plan){
  check(digest(await currentRules())===plan.configHash,"清理保护规则已变化");
}
const marker=a=>"attempt-"+digest([slot,a.account,ref(a)])+".json";
function settle(data,a){
  const row=data.rows.find(b=>b.account===a.account&&ref(b)===ref(a));
  if(!row||row.state==="deleted")return false;
  Object.assign(row,{state:"deleted",lifecycle:null,confirmed_gone:true});
  delete row.watchBase;
  return true;
}
const confirmed=a=>a?.confirmed_gone&&a.state==="confirmed_gone";
// 本组本号凭据补账，绝不重放点击。
export async function heal(data,folder=analytics){
  const dir=join(folder,"cleanup");
  let changed=false;
  for(const f of await readdir(dir).catch(absent)||[]){
    if(!/^attempt-[a-f0-9]{64}\.json$/.test(f))continue;
    const a=await read(join(dir,f));
    if(confirmed(a)&&marker(a)===f&&settle(data,a))changed=true;
  }
  if(changed)await writeLedger(data,folder);
}
async function gone(page,a,socialList){
  const failed=a.state==="failed",tabs=a.platform==="xhs"?[failed,!failed]:[failed];
  for(const delay of [2000,3000]){
    await page.waitForTimeout(delay);
    let absent=true;
    for(const tab of tabs){
      const list=await socialList(page,a.platform,{failed:tab});
      if(!list.complete||list.rows.some(b=>b.workId===a.workId)){absent=false;break;}
    }
    if(absent)return;
  }
  fail("删除后未能完整核销，只可续查");
}
export async function reserveDelete(file,row){
  await save(file,{...row,state:"uncertain",started:Date.now()},{exclusive:true});
}
const execute=(plan,chosen,dry,verify,data)=>withBrowser(async ctx=>{
  const {socialList,verifiedPage}=await import("./collect.js");
  let failures=0;
  const results=[];
  const recheck=a=>verifiedPage(ctx,a.platform,a.account,false);
  const valid=async()=>fresh(plan,(await readCurrent())?.id);
  const {criteria,rules}=plan;
  for(const a of new Map(chosen.map(a=>[a.platform,a])).values())await recheck(a);
  for(const a of chosen){
    const file=join(dir,marker(a)),r={platform:a.platform,workId:a.workId};
    let page,attempted=false;
    try{
      const prior=await read(file);
      if(prior)check(prior.account===a.account&&prior.workId===a.workId&&prior.platform===a.platform,"历史清理记录不一致");
      if(prior&&!verify){
        if(confirmed(prior))r.confirmed_gone=true;
        else r.state="verify_only";
        continue;
      }
      if(verify&&!prior)fail("无操作记录，仅支持已有记录核查");
      page=await backgroundTab(ctx);
      if(!prior){
        check(data.id===plan.collection&&data.rows.some(b=>digest(a)===digest(b)),"台账已变化");
        const ready=await prepareCard(page,a,rules,criteria);
        if(dry){failures=0;r.state="ready";continue;}
        const guard=async final=>{
          await valid();
          if(final)await recheck(a);
          check((await binding(a.platform))?.display===a.account,"绑定账号变化");
          await rulesMatch(plan);
          if(!exact(criteria)&&!criteria.failed)
            check(qualified(a,rules)===false,"日龄或阈值已变化，请重新筛选");
          await ready.check();
          await valid();
        };
        await guard();
        const modal=await confirmation(page,a,ready);
        await guard(true);
        await modal.check();
        check(await modal.dialog.evaluate((el,original)=>el===original,modal.owner)&&await modal.yes.evaluate((el,btn)=>el===btn,modal.button),"弹窗已变化");
        await reserveDelete(file,{...r,account:a.account,plan:plan.id,plan_sha256:plan.plan_sha256});
        attempted=true;
        await modal.button.click();await modal.dialog.waitFor({state:"hidden",timeout:6000});
      }
      await gone(page,a,socialList);
      await recheck(a);
      await save(file,{...await read(file),state:"confirmed_gone",confirmed_gone:true,checked:Date.now()});
      if(settle(data,a))await writeLedger(data);
      r.confirmed_gone=true;failures=0;
    }catch(e){
      r.state=attempted?"uncertain":"blocked";r.reason=e.message.split("\n")[0].replace(/https?:\S+/g,"[页面]");
      if(attempted||++failures>=2){r.stop=true;break;}
    }finally{results.push(r);await page?.close();}
  }
  return {results,skipped:chosen.slice(results.length).map(ref)};
});
export async function clean([op,...args]){
  await currentRules();
  const {"dry-run":dry,failed=false,...opts}=flags(args,op==="scan"?["platform","title","id","date","rules"]:op==="mark"?["platform","id","status"]:
    ["plan","expect-plan","approve"],["dry-run","failed"]);
  check(["mark","scan","apply","verify"].includes(op)&&(!dry||op==="apply")&&(!failed||op==="scan"),"clean mark | scan | apply | verify");
  return withProfile(async()=>{
    const data=await read(join(analytics,"ledger.json")),snapshot=await readCurrent();
    check(data?.slot===slot&&snapshot,"请先采集本组数据");
    await heal(data);
    if(op==="mark"){
      const initial=await currentRules();
      const ids=opts.id?.split(",")||[];
      check(ids.length&&new Set(ids).size===ids.length&&snapshot.id===data.id&&["watch","pending_delete"].includes(opts.status),"核对编号、标记和最新采集");
      for(const id of ids){
        const matches=data.rows.filter(a=>a.platform===opts.platform&&(a.workId||a.link)===id&&id);
        const [a]=matches;
        check(matches.length===1&&a.seen===data.id&&a.state==="published"&&scoped(a,initial),"请核对当轮作品编号、范围和标记");
        if(opts.status==="watch"&&a.lifecycle!=="watch"&&!a.watchBase){
          const baseline={...a.metrics};
          for(const f of a.missing||[])baseline[f]=null;
          a.watchBase={markedAt:cst(),baselineObservedAt:data.observedAt,baseline};
        }
        a.lifecycle=opts.status;
      }
      await writeLedger(data);
      return opts;
    }
    if(op==="scan"){
      check(snapshot.id===data.id,"最新采集未完成");
      const plan=scan(data,{...opts,failed},await currentRules(),opts.rules?await loadJson(opts.rules):{});
      await privateDir(dir);
      await save(join(dir,plan.id+".json"),plan,{exclusive:true});
      return {...plan,watchDelta:watchDelta(data,opts.platform.split(","),plan.rules),expires:new Date(plan.created+ttl).toISOString(),manualHint:plan.manual.length?"manual 仅供本人按平台 open 后手删，标记后重采核销":undefined};
    }
    check(/^[a-f0-9-]{36}$/.test(opts.plan||""),"请指定清单编号");
    const plan=await read(join(dir,opts.plan+".json"));
    check(plan,"清单不存在");
    const verify=op==="verify",chosen=authorize(plan,opts,snapshot.id,verify);
    if(!verify)await rulesMatch(plan);
    return execute(plan,chosen,dry,verify,data);
  });
}

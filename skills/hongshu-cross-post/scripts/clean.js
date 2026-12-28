import path from "node:path";
import {randomUUID} from "node:crypto";
import {privateDir,loadJson,slot,withBrowser} from "./runtime.js";
import {withLease} from "./lease.js";
import {groupSettings,save,read,digest,flags,check,fail} from "./control.js";
import {config,platforms,cst,norm,native,minute} from "./platforms.js";
import {analytics,writeLedger,age} from "./ledger.js";

const dir=path.join(analytics,"cleanup"),ttl=2*3600000,limit=20;
const manualOnly=new Set(["mp","bilibili","channels"]);
const ref=a=>a.platform+":"+a.workId;
const same=(a,b)=>a.title===b.title&&a.time===b.time;
const words=v=>Array.isArray(v)&&v.every(s=>typeof s==="string"&&s.trim());
const uint=v=>Number.isSafeInteger(v)&&v>=0;
const object=v=>v&&typeof v==="object"&&!Array.isArray(v);
export function validateRules(r){
  check(object(r),"清理规则无效");
  for(const [k,v] of Object.entries(r)){
    if(k==="exclude")check(words(v),"排除词需为非空文字数组");
    else if(k==="media")check(["photo","video","both"].includes(v),"请指定体裁");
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
const metric=k=>k==="mp"?"reads":"likes";
const scoped=(a,r)=>(!r.startMonth||a.time?.slice(0,7)>=r.startMonth)&&(!r.media||r.media==="both"||r.media===a.media);
// 返回 true/false/未知。缺数、档位空档均不自动清标。
export function qualified(a,r){
  const k=a.platform,d=age(a),f=metric(k),v=a.metrics?.[f],tiers=r.tiers?.[k];
  if(!scoped(a,r)||a.state!=="published"||!uint(v)||a.missing?.includes(f))return;
  const limit=tiers?tiers.find(([lo,hi])=>d>=lo&&(hi===null||d<=hi))?.[2]:d>=r.days&&r.days>=1?r[f+"Below"]:null;
  if(uint(limit))return v>=limit;
}
function safe(a,r,criteria={}){
  const now=cst(),day=a.time?.slice(0,10);
  const named=criteria.id&&criteria.id===a.workId||criteria.title&&[a.title,a.localTitle].includes(criteria.title);
  const failed=criteria.failed===true&&a.platform==="xhs"&&a.state==="failed";
  if(!scoped(a,r)||a.time>now||day===now.slice(0,10)&&!named&&!failed)return false;
  return ["photo","video"].includes(a.media)&&["published","failed"].includes(a.state)&&
    /^\d{4}-\d\d-\d\d(?: \d\d:\d\d)?$/.test(a.time)&&(a.platform==="mp"||a.time.length===16)&&
    !!(a.title||a.caption)&&!protectedText(a,r);
}
function eligible(a,r,criteria){
  return native(a.platform,a.workId)&&a.pinned===false&&safe(a,r,criteria)&&
    (a.state==="failed"?a.platform==="xhs":!a.missing?.includes("likes")&&Number.isSafeInteger(a.metrics?.likes)&&a.metrics.likes>=0);
}
function select(data,keys,rules,opts,auto=false){
  const rows=[],manual=[];
  for(const a of data.rows){
    const failed=a.state==="failed";
    if(a.seen!==data.id||!keys.includes(a.platform)||(auto?failed&&!rules.includeFailed:failed!==!!opts.failed))continue;
    if(!(a.platform==="mp"?safe:eligible)(a,rules,auto?{failed}:opts))continue;
    if(opts.title&&![a.title,a.localTitle].includes(opts.title)||opts.id&&opts.id!==a.workId||opts.date&&a.time.slice(0,10)!==opts.date)continue;
    if(!failed&&!opts.id&&!opts.title&&!opts.date&&qualified(a,rules)!==false)continue;
    if(data.pending.some(b=>b.platform===a.platform&&same(a,b)))continue;
    if(manualOnly.has(a.platform)){if(a.link||a.workId)manual.push(a);continue;}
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
  else if(!opts.id&&!opts.title&&!opts.date)check(rules.media&&(saved.exclude||override.exclude)&&
    keys.every(k=>rules.tiers?.[k]||rules.days>=1&&rules[metric(k)+"Below"]!=null),"请明确体裁、天数、阈值和排除词");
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
  check(body.id===opts.plan&&body.slot===slot&&body.action==="delete"&&hash===opts["expect-plan"]&&digest(body)===hash,"清单、账号组或摘要不符");
  check(body.rows.length&&body.rows.length+body.manual.length<=limit&&body.rows.every(a=>!manualOnly.has(a.platform)&&eligible(a,body.rules,body.criteria)&&a.account&&a.seen===body.collection),"清单超限或不具备原生身份");
  if(!checkOnly)fresh(body,current);
  const ids=opts.approve?.split(",")||[],set=new Set(ids);
  const chosen=body.rows.filter(a=>set.has(ref(a)));
  check(ids.length&&set.size===ids.length&&chosen.length===set.size&&new Set(chosen.map(ref)).size===set.size,"必须逐项指定 --approve 平台:原生编号");
  return chosen;
}
export function compareLive(a,b,r,criteria){
  check(b&&eligible(a,r,criteria)&&eligible({...b,localTitle:a.localTitle},r,criteria)&&a.workId===b.workId&&a.platform===b.platform&&
    same(a,b)&&a.caption===b.caption&&a.media===b.media&&a.state===b.state,"身份、文案、时间或保护状态变化");
  check(a.metrics.likes===b.metrics.likes,"likes_changed");
}
// 仅取本行和组件编号。
function cardIds(el,dy){
  const values=[el.dataset.id,dy?el.dataset.awemeId:el.dataset.noteId];
  if(dy){
    let x=el[Object.keys(el).find(k=>k.startsWith("__reactFiber$"))];
    for(let i=0;i<6&&x;i++,x=x.return){
      const p=x.memoizedProps;
      values.push(p?.item?.aweme_id,p?.data?.aweme_id);
    }
  }else{
    try{
      const info=JSON.parse(el.getAttribute("data-impression")||"{}");
      values.push(info?.noteTarget?.value?.noteId);
    }catch{}
  }
  return [...new Set(values.filter(v=>typeof v==="string"||typeof v==="bigint"||Number.isSafeInteger(v)).map(String))];
}
async function cardInfo(card,dy){
  return card.evaluate((el,dy)=>{
    const text=s=>el.querySelector(s)?.innerText;
    const labels=[...el.querySelectorAll(dy?'[class*="creator-work-card__labels"] span,[data-status-tag]':'[class*="note-card__cover-top-"],[data-status-tag]')].map(e=>e.innerText);
    const metrics=dy?[...el.querySelectorAll('[class*="metric-label-"]')].filter(e=>e.innerText.trim()==="点赞"):
      el.querySelectorAll('.note-card__row--stats .note-card__stat');
    return {body:text(dy?'[class*="creator-work-card__title-"]':'.note-card__title'),labels,
      likes:dy?metrics.length===1&&metrics[0].nextElementSibling?.innerText:metrics.length===5&&metrics[2].innerText,
      protected:!!el.querySelector('[class^="schedule-time-"],.note-card__schedule')||labels.some(v=>/置顶|私密|定时|待发布|仅自己|仅我|受限/.test(v))};
  },dy);
}
export async function prepareCard(page,a,rules,criteria){
  const {immediateStatus}=await import("./page.js");
  const {socialList}=await import("./collect.js");
  const k=a.platform,dy=k==="douyin",failed=a.state==="failed";
  check(eligible(a,rules,criteria),"作品未通过保护检查");
  const {rows}=await socialList(page,k,{failed,target:a.workId});
  const live=rows.find(b=>b.workId===a.workId);
  compareLive(a,live&&{...live,platform:k},rules,criteria);
  check(rows.filter(b=>same(a,b)&&b.caption===a.caption).length===1,"同分钟文案不唯一");
  const cards=page.locator(config(k).listCard);
  await cards.first().waitFor();
  await page.waitForTimeout(500);
  const matches=[];
  for(const node of await cards.elementHandles()){
    const ids=await node.evaluate(cardIds,dy);
    if(ids.includes(a.workId)&&ids.length===1)matches.push(node);
  }
  check(matches.length===1,"无法唯一定位原生编号卡片");
  const card=matches[0],selector=dy?'[class*="creator-work-card__actions-"] [class*="op-btn-"]':".note-card__action-btn--del";
  const verify=async()=>{
    const url=new URL(page.url()),expected=new URL(config(k).list);
    check(url.origin===expected.origin&&url.pathname.replace(/\/$/,"")===expected.pathname,"作品管理页已变化");
    const ids=await card.evaluate(cardIds,dy);
    const info=await cardInfo(card,dy),status=await immediateStatus(card,k);
    const body=norm(info.body),sources=[a.title,a.caption].filter(Boolean);
    check(ids.length===1&&ids[0]===a.workId&&await card.isVisible()&&!info.protected,"卡片归属或保护态变化");
    check(minute(status.time)===a.time&&(failed?status.failed&&/失败|未通过|不通过|被拒/.test(status.reason):status.ok&&(["已发布","已发表"].includes(status.status)||!dy&&status.status==="已声明原创")),"卡片发布时间或状态不符");
    check(body&&sources.some(s=>body===s||dy&&s.startsWith(body)&&body.length>=12),"卡片文案不符");
    if(protectedText({caption:body},rules))fail("命中保护规则");
    if(!failed){
      const shown=norm(info.likes).replace(/,/g,"");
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
const currentFile=path.join(analytics,"current.json");
async function rulesMatch(plan){
  const g=await groupSettings();
  check(g.management!=="external"&&digest(savedRules(g))===plan.configHash,"清理保护规则已变化");
}
const marker=a=>path.join(dir,"attempt-"+digest([slot,a.account,ref(a)])+".json");
async function gone(page,a,socialList){
  const failed=a.state==="failed";
  for(const delay of [2000,3000]){
    await page.waitForTimeout(delay);
    let absent=true;
    for(const tab of a.platform==="xhs"?[failed,!failed]:[failed]){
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
  for(const a of new Map(chosen.map(a=>[a.platform,a])).values())await recheck(a);
  for(const a of chosen){
    const file=marker(a),r={platform:a.platform,workId:a.workId};
    let page,attempted=false;
    try{
      const prior=await read(file);
      if(prior)check(prior.account===a.account&&prior.workId===a.workId&&prior.platform===a.platform,"历史清理记录不一致");
      if(prior&&!verify){
        if(prior.confirmed_gone)r.confirmed_gone=true;
        else r.state="verify_only";
        continue;
      }
      if(verify&&!prior)fail("无操作记录，仅支持已有记录核查");
      ({page}=await verifiedPage(ctx,a.platform,a.account));
      if(!prior){
        check(data.id===plan.collection&&data.rows.some(b=>digest(a)===digest(b)),"台账已变化");
        const ready=await prepareCard(page,a,plan.rules,plan.criteria);
        if(dry){failures=0;r.state="ready";continue;}
        const guard=async()=>{
          fresh(plan,(await read(currentFile))?.id);
          await recheck(a);
          await rulesMatch(plan);
          if(!plan.criteria.id&&!plan.criteria.title&&!plan.criteria.date&&!plan.criteria.failed)
            check(qualified(a,plan.rules)===false,"日龄或阈值已变化，请重新筛选");
          await ready.check();
          fresh(plan,(await read(currentFile))?.id);
        };
        await guard();
        const modal=await confirmation(page,a,ready);
        await guard();
        await modal.check();
        check(await modal.dialog.evaluate((el,original)=>el===original,modal.owner)&&await modal.yes.evaluate((el,btn)=>el===btn,modal.button),"弹窗已变化");
        await reserveDelete(file,{...r,account:a.account,plan:plan.id,plan_sha256:plan.plan_sha256});
        attempted=true;
        await modal.button.click();await modal.dialog.waitFor({state:"hidden",timeout:6000});
      }
      await gone(page,a,socialList);
      await recheck(a);
      await save(file,{...await read(file),state:"confirmed_gone",confirmed_gone:true,checked:Date.now()});
      const row=data.rows.find(b=>b.account===a.account&&ref(b)===ref(a));
      if(row){row.state="deleted";row.lifecycle=null;row.confirmed_gone=true;await writeLedger(data);}
      r.confirmed_gone=true;failures=0;
    }catch(e){
      r.state=attempted?"uncertain":"blocked";r.reason=e.message.split("\n")[0].replace(/https?:\S+/g,"[页面]");
      if(attempted||++failures>=2){r.stop=true;break;}
    }finally{results.push(r);await page?.close();}
  }
  return {results,skipped:chosen.slice(results.length).map(ref)};
});
export async function clean([op,...args]){
  if((await groupSettings()).management==="external")fail("本组由外部流程管理，未运行内置清理");
  const {"dry-run":dry,failed=false,...opts}=flags(args,op==="scan"?["platform","title","id","date","rules"]:op==="mark"?["platform","id","status"]:
    ["plan","expect-plan","approve"],["dry-run","failed"]);
  check(["mark","scan","apply","verify"].includes(op)&&(!dry||op==="apply")&&(!failed||op==="scan"),"clean mark | scan | apply | verify");
  return withLease("profile",async()=>{
    const data=await read(path.join(analytics,"ledger.json")),current=await read(currentFile);
    check(data?.slot===slot&&current,"请先采集本组数据");
    if(op==="mark"){
      const rules=savedRules(await groupSettings());
      const matches=data.rows.filter(a=>a.platform===opts.platform&&(a.workId||a.link)===opts.id&&opts.id);
      const [a]=matches;
      check(matches.length===1&&current.id===data.id&&a.seen===data.id&&a.state==="published"&&
        scoped(a,rules)&&["watch","pending_delete"].includes(opts.status),"请核对当轮作品编号、范围和标记");
      a.lifecycle=opts.status;
      await writeLedger(data);
      return opts;
    }
    if(op==="scan"){
      check(current.id===data.id,"最新采集未完成");
      const saved=await groupSettings(),override=opts.rules?await loadJson(opts.rules):{};
      const plan=scan(data,{...opts,failed},savedRules(saved),override);
      await privateDir(dir);
      await save(path.join(dir,plan.id+".json"),plan,{exclusive:true});
      return {...plan,expires:new Date(plan.created+ttl).toISOString(),manualHint:plan.manual.length?"manual 仅供本人按平台 open 后手删，标记后重采核销":undefined};
    }
    check(/^[a-f0-9-]{36}$/.test(opts.plan||""),"请指定清单编号");
    const plan=await read(path.join(dir,opts.plan+".json"));
    check(plan,"清单不存在");
    const verify=op==="verify",chosen=authorize(plan,opts,current.id,verify);
    if(!verify)await rulesMatch(plan);
    return execute(plan,chosen,dry,verify,data);
  });
}

import path from "node:path";
import {mkdir,readFile} from "node:fs/promises";
import {randomUUID} from "node:crypto";
import {slot,launch} from "./runtime.js";
import {withLease} from "./lease.js";
import {save,read} from "./control.js";
import {groupSettings} from "./profile.js";
import {config,immediateStatus} from "./platforms.js";
import {digest} from "./material.js";
import {flags,analytics,writeLedger} from "./ledger.js";
import {socialList,verifiedPage,cst,norm,native,minute} from "./collect.js";

const dir=path.join(analytics,"cleanup"),ttl=2*3600000,limit=20;
const ref=a=>a.platform+":"+a.workId;
const same=(a,b)=>a.title===b.title&&a.time===b.time;
function requireThat(ok,msg){if(!ok)throw Error(msg);}
export function validateRules(r){
  requireThat(r&&typeof r==="object"&&!Array.isArray(r),"清理规则无效");
  for(const [k,v] of Object.entries(r)){
    if(k==="exclude")requireThat(Array.isArray(v)&&v.every(s=>typeof s==="string"&&s.trim()),"排除词需为非空文字数组");
    else if(k==="media")requireThat(["photo","video","both"].includes(v),"请指定体裁");
    else requireThat(["days","likesBelow","readsBelow"].includes(k)&&Number.isSafeInteger(v)&&v>=0,"筛选规则不明或数值无效");
  }
}
function safe(a,r,criteria={}){
  const now=cst(),day=a.time?.slice(0,10);
  const named=criteria.id&&criteria.id===a.workId||criteria.title&&[a.title,a.localTitle].includes(criteria.title);
  const failed=criteria.failed===true&&a.platform==="xhs"&&a.state==="failed";
  if(a.time>now||day===now.slice(0,10)&&!named&&!failed)return false;
  return ["photo","video"].includes(a.media)&&["published","failed"].includes(a.state)&&
    /^\d{4}-\d\d-\d\d(?: \d\d:\d\d)?$/.test(a.time)&&(a.platform==="mp"||a.time.length===16)&&
    !!(a.title||a.caption)&&!(r.exclude||[]).some(s=>[a.title,a.caption,a.localTitle].some(t=>norm(t).normalize("NFKC").toLowerCase().includes(norm(s).normalize("NFKC").toLowerCase())));
}
function eligible(a,r,criteria){
  return native(a.platform,a.workId)&&a.pinned===false&&safe(a,r,criteria)&&
    (a.state==="failed"?a.platform==="xhs":!a.missing?.includes("likes")&&Number.isSafeInteger(a.metrics?.likes)&&a.metrics.likes>=0);
}
export function scan(data,opts,saved={},override={}){
  validateRules(saved);validateRules(override);
  const rules={...saved,...override,exclude:[...new Set([...(saved.exclude||[]),...(override.exclude||[])])]};
  const keys=opts.platform?.split(",")||[];
  requireThat(keys.length&&keys.every(k=>["xhs","mp","douyin"].includes(k)),"明确指定筛查平台");
  const failed=opts.failed===true,exact=opts.id||opts.title||opts.date;
  requireThat(!failed||keys.length===1&&keys[0]==="xhs","未通过仅用于小红书");
  if(!exact&&!failed)requireThat(rules.media&&rules.days>=1&&(saved.exclude||override.exclude)&&keys.every(k=>rules[k==="mp"?"readsBelow":"likesBelow"]!=null),
    "请指定体裁、天数（至少 1 天）、点赞或阅读上限和排除词，并说明是否记住");
  const rows=[],manual=[];
  for(const a of data.rows){
    if(a.seen!==data.id||!keys.includes(a.platform)||failed!==(a.state==="failed")||!safe(a,rules,opts))continue;
    if(opts.title&&![a.title,a.localTitle].includes(opts.title)||opts.id&&opts.id!==a.workId||opts.date&&a.time.slice(0,10)!==opts.date)continue;
    if(rules.media&&rules.media!=="both"&&rules.media!==a.media)continue;
    if(!exact&&!failed){
      const metric=a.platform==="mp"?"reads":"likes",v=a.metrics[metric];
      if((Date.parse(cst().slice(0,10))-Date.parse(a.time.slice(0,10)))/86400000<rules.days||
         a.missing?.includes(metric)||!Number.isSafeInteger(v)||v>=rules[metric+"Below"])continue;
    }
    if(data.pending.some(b=>b.platform===a.platform&&same(a,b)))continue;
    if(a.platform==="mp"){if(a.link)manual.push(a);continue;}
    if(eligible(a,rules,opts)&&data.rows.filter(b=>b.platform===a.platform&&b.account===a.account&&same(a,b)&&b.caption===a.caption).length===1)rows.push(a);
  }
  requireThat(rows.length+manual.length<=limit,"超过 20 条，请缩小清单");
  const plan={id:randomUUID(),slot,created:Date.now(),collection:data.id,action:"delete",configHash:digest(saved),rules,criteria:opts,rows,manual};
  return {...plan,plan_sha256:digest(plan)};
}
export function authorize(plan,opts,current,checkOnly=false){
  const {plan_sha256:hash,...body}=plan;
  requireThat(body.id===opts.plan&&body.slot===slot&&body.action==="delete"&&hash===opts["expect-plan"]&&digest(body)===hash,"清单、账号组或摘要不符");
  requireThat(body.rows.length&&body.rows.length+body.manual.length<=limit&&body.rows.every(a=>eligible(a,body.rules,body.criteria)&&a.account&&a.seen===body.collection),"清单超限或不具备原生身份");
  if(!checkOnly)requireThat(body.collection===current&&Date.now()>=body.created&&Date.now()-body.created<ttl,"清单已过期或重新采集，请重新确认");
  const ids=opts.approve?.split(",")||[],set=new Set(ids);
  const chosen=body.rows.filter(a=>set.has(ref(a)));
  requireThat(ids.length&&set.size===ids.length&&chosen.length===set.size&&new Set(chosen.map(ref)).size===set.size,"必须逐项指定 --approve 平台:原生编号");
  return chosen;
}
export function compareLive(a,b,r,criteria){
  requireThat(b&&eligible(a,r,criteria)&&eligible({...b,localTitle:a.localTitle},r,criteria)&&a.workId===b.workId&&a.platform===b.platform&&
    same(a,b)&&a.caption===b.caption&&a.media===b.media&&a.state===b.state,"身份、文案、时间或保护状态变化");
  requireThat(a.metrics.likes===b.metrics.likes,"likes_changed");
}
// Read only native work identifiers from this row (including the platform's own card component).
function cardIds(el,dy){
  const values=[el.dataset.id,dy?el.dataset.awemeId:el.dataset.noteId];
  if(dy){
    const fiber=el[Object.keys(el).find(k=>k.startsWith("__reactFiber$"))];
    let x=fiber;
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
  const k=a.platform,dy=k==="douyin",failed=a.state==="failed";
  requireThat(eligible(a,rules,criteria),"作品未通过保护检查");
  const {rows}=await socialList(page,k,{failed,target:a.workId});
  const live=rows.find(b=>b.workId===a.workId);
  compareLive(a,live&&{...live,platform:k},rules,criteria);
  requireThat(rows.filter(b=>same(a,b)&&b.caption===a.caption).length===1,"同分钟文案不唯一");
  await page.locator(config(k).listCard).first().waitFor();
  await page.waitForTimeout(500);
  const matches=[];
  for(const node of await page.locator(config(k).listCard).elementHandles()){
    const ids=await node.evaluate(cardIds,dy);
    if(ids.includes(a.workId)&&ids.length===1)matches.push(node);
  }
  requireThat(matches.length===1,"无法唯一定位原生编号卡片");
  const card=matches[0],selector=dy?'[class*="creator-work-card__actions-"] [class*="op-btn-"]':".note-card__action-btn--del";
  const check=async()=>{
    const url=new URL(page.url()),expected=new URL(config(k).list);
    requireThat(url.origin===expected.origin&&url.pathname.replace(/\/$/,"")===expected.pathname,"作品管理页已变化");
    const ids=await card.evaluate(cardIds,dy);
    const info=await cardInfo(card,dy),status=await immediateStatus(card,k);
    const body=norm(info.body),sources=[a.title,a.caption].filter(Boolean);
    requireThat(ids.length===1&&ids[0]===a.workId&&await card.isVisible()&&!info.protected,"卡片归属或保护态变化");
    requireThat(minute(status.time)===a.time&&(failed?status.failed&&/失败|未通过|不通过|被拒/.test(status.reason):status.ok&&(["已发布","已发表"].includes(status.status)||!dy&&status.status==="已声明原创")),"卡片发布时间或状态不符");
    requireThat(body&&sources.some(s=>body===s||dy&&s.startsWith(body)&&body.length>=12),"卡片文案不符");
    if(!failed){
      const shown=norm(info.likes).replace(/,/g,"");
      requireThat(/^\d+$/.test(shown)&&+shown===a.metrics.likes,"卡片点赞未核准");
    }
  };
  await card.hover();await check();
  const buttons=[];
  for(const button of await card.$$(selector))if(await button.isVisible()&&(!dy||norm(await button.textContent())==="删除作品"))buttons.push(button);
  requireThat(buttons.length===1&&await buttons[0].isEnabled(),"删除按钮归属不唯一");
  await buttons[0].hover();
  return {card,button:buttons[0],check};
}
export async function confirmation(page,a,prepared){
  const dy=a.platform==="douyin",dialogs=page.locator(".semi-modal:visible,[role=dialog]:visible,.d-modal:visible,.reds-modal:visible");
  requireThat(!await dialogs.count(),"已有弹窗，停止");
  await prepared.check();
  requireThat(await prepared.card.evaluate((el,btn)=>el.contains(btn),prepared.button),"操作不属于当前卡片");
  await prepared.button.click();
  const dialog=dialogs.filter({hasText:dy?/确定要移除此作品吗/:/删除.*笔记|笔记.*删除/});
  await dialog.waitFor({timeout:6000});
  const buttons=dialog.locator("button:visible"),cancel=buttons.filter({hasText:/^\s*取消\s*$/});
  const yes=buttons.filter({hasText:dy?/^\s*确定\s*$/:/^\s*(确定|确认|删除|确认删除)\s*$/});
  const check=async()=>{
    requireThat(await dialog.count()===1&&await cancel.count()===1&&await yes.count()===1&&await yes.isEnabled(),"确认框归属或按钮不唯一");
    requireThat(await dialogs.count()===1&&await dialog.evaluate((el,id)=>
      [el.dataset.noteId,el.dataset.awemeId,el.dataset.itemId].every(v=>!v||v===id),a.workId),"存在其他弹窗或作品编号不符");
  };
  await check();
  return {dialog,cancel,yes,check,owner:await dialog.elementHandle(),button:await yes.elementHandle()};
}
const savedRules=g=>({...(g.media?{media:g.media}:{}),...g.rules});
const marker=a=>path.join(dir,"attempt-"+digest([slot,a.account,ref(a)])+".json");
async function gone(page,a){
  const found=await socialList(page,a.platform,{failed:a.state==="failed",target:a.workId});
  requireThat(found.complete&&!found.rows.some(b=>b.workId===a.workId),"删除后未能完整核销，只可续查");
  if(a.platform==="xhs"){
    const other=await socialList(page,a.platform,{failed:a.state!=="failed",target:a.workId});
    requireThat(other.complete&&!other.rows.some(b=>b.workId===a.workId),"未核清小红书另一列表，只可续查");
  }
}
export async function reserveDelete(file,row){
  await save(file,{...row,state:"uncertain",started:Date.now()},{exclusive:true});
}
async function execute(plan,chosen,dry,verify,data){
  let failures=0;
  const results=[],ctx=await launch(),current=async()=> (await read(path.join(analytics,"current.json")))?.id;
  try{
    for(const [k,account] of new Map(chosen.map(a=>[a.platform,a.account]))){
      const user=await verifiedPage(ctx,k,account);await user.page.close();
    }
    for(const a of chosen){
      const file=marker(a),r={platform:a.platform,workId:a.workId};
      let page,attempted=false;
      try{
        const prior=await read(file);
        if(prior)requireThat(prior.account===a.account&&prior.workId===a.workId&&prior.platform===a.platform,"历史清理记录不一致");
        if(prior&&!verify){
          if(prior.confirmed_gone)r.confirmed_gone=true;
          else r.state="verify_only";
          continue;
        }
        if(verify&&!prior)throw Error("无操作记录，仅支持已有记录核查");
        ({page}=await verifiedPage(ctx,a.platform,a.account));
        if(!prior){
          requireThat(data.id===plan.collection&&data.rows.some(b=>digest(a)===digest(b)),"台账已变化");
          const ready=await prepareCard(page,a,plan.rules,plan.criteria);
          if(dry){failures=0;r.state="ready";continue;}
          const guard=async()=>{
            requireThat(await current()===plan.collection&&Date.now()-plan.created<ttl&&Date.now()>=plan.created,"清单已过期");
            const user=await verifiedPage(ctx,a.platform,a.account);await user.page.close();
            requireThat(digest(savedRules(await groupSettings()))===plan.configHash,"清理保护规则已变化");
            await ready.check();
            requireThat(Date.now()-plan.created<ttl,"清单已过期");
          };
          await guard();
          const modal=await confirmation(page,a,ready);
          await guard();
          await modal.check();
          requireThat(await modal.dialog.evaluate((el,original)=>el===original,modal.owner)&&await modal.yes.evaluate((el,btn)=>el===btn,modal.button),"弹窗已变化");
          await reserveDelete(file,{...r,account:a.account,plan:plan.id,plan_sha256:plan.plan_sha256});
          attempted=true;
          await modal.button.click();await modal.dialog.waitFor({state:"hidden",timeout:6000});
        }
        await gone(page,a);
        const user=await verifiedPage(ctx,a.platform,a.account);await user.page.close();
        await save(file,{...await read(file),state:"confirmed_gone",confirmed_gone:true,checked:Date.now()});
        const row=data.rows.find(b=>b.account===a.account&&ref(b)===ref(a));
        if(row){row.state="deleted";row.confirmed_gone=true;await writeLedger(data);}
        r.confirmed_gone=true;failures=0;
      }catch(e){
        r.state=attempted?"uncertain":"blocked";r.reason=e.message.split("\n")[0].replace(/https?:\S+/g,"[页面]");
        if(attempted||++failures>=2){r.stop=true;break;}
      }finally{results.push(r);await page?.close();}
    }
  }finally{await ctx.close();}
  return {results,skipped:chosen.slice(results.length).map(ref)};
}
export async function clean([op,...args]){
  const dry=args.includes("--dry-run");
  if(dry)args.splice(args.indexOf("--dry-run"),1);
  const failed=args.includes("--failed");
  if(failed)args.splice(args.indexOf("--failed"),1);
  const opts=flags(args,op==="scan"?["platform","title","id","date","rules"]:["plan","expect-plan","approve"]);
  requireThat(["scan","apply","verify"].includes(op)&&(!dry||op==="apply")&&(!failed||op==="scan"),"clean scan | apply | verify");
  return withLease("profile",async()=>{
    const data=await read(path.join(analytics,"ledger.json")),current=await read(path.join(analytics,"current.json"));
    requireThat(data?.slot===slot&&current,"请先采集本组数据");
    if(op==="scan"){
      requireThat(current.id===data.id,"最新采集未完成");
      const saved=await groupSettings(),override=opts.rules?JSON.parse(await readFile(opts.rules,"utf8")):{};
      const plan=scan(data,{...opts,failed},savedRules(saved),override);
      await mkdir(dir,{recursive:true,mode:0o700});
      await save(path.join(dir,plan.id+".json"),plan,{exclusive:true});
      return {...plan,expires:new Date(plan.created+ttl).toISOString(),manualHint:plan.manual.length?"公众号只读，请 open mp 手动处理，重新采集核销":undefined};
    }
    requireThat(/^[a-f0-9-]{36}$/.test(opts.plan||""),"请指定清单编号");
    const plan=await read(path.join(dir,opts.plan+".json"));
    requireThat(plan,"清单不存在");
    const verify=op==="verify",chosen=authorize(plan,opts,current.id,verify);
    if(!verify)requireThat(digest(savedRules(await groupSettings()))===plan.configHash,"清理保护规则已变化");
    return execute(plan,chosen,dry,verify,data);
  });
}

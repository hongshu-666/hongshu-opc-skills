import {visible,goto,compactText} from "./page.js";
import path from "node:path";
import {capture} from "./evidence.js";
import {config,social,normalizedDate,titleCards,statusAreas,statusConflict} from "./platforms.js";
import {digest,fail,check,message} from "./control.js";
import {verify} from "./account.js";

const tabs={douyin:/^(全部作品|已发布|定时发布|定时作品)$/,xhs:/^(全部笔记|全部|定时发布|待发布)$/,bilibili:/^(全部稿件|进行中|已发布|审核中|待发布|未通过)(?:\s*\d+)?$/,channels:/^(全部|定时发表|待发表)$/};
export async function listing(p,t) {
  await goto(p,config(t.platform).list);
  await p.locator(config(t.platform).listCard).or(p.getByText(/^(暂无作品|暂无笔记|暂无相关作品|暂无相关视频|暂无稿件|空空如也|暂无数据|还没有发表过内容)$/)).filter({visible:true}).first().waitFor({timeout:12000});
}
function matches(p,t){return titleCards(p,t.platform,t.title).filter({visible:true});}
async function identity(r,t) {
  await r.scrollIntoViewIfNeeded();
  const image=r.locator("img").first();
  if(await image.count())await image.evaluate(el=>el.decode().catch(()=>{}),null,{timeout:3000}).catch(()=>{});
  const data=await r.evaluate(el=>{
    const href=Array.from(el.querySelectorAll('a[href]'),a=>a.getAttribute('href')||'').find(s=>/BV[a-zA-Z0-9]+|\/(?:explore|discovery\/item|video)\/[a-zA-Z0-9]+|[?&](?:noteId|note_id|item_id|aweme_id|objectId)=[\w-]+/.test(s));
    const v2Cover=el.querySelector('img[class^="creator-work-card__image-"]')?.currentSrc;
    const asset=el.querySelector('img[class^="creator-work-card__image-"],img.content,img.thumb,img');
    const cover=el.querySelector('[class^="video-card-cover-"]');
    const background=cover && getComputedStyle(cover).backgroundImage.match(/^url\(["']?(.*?)["']?\)$/)?.[1];
    const src=asset?.currentSrc||background, realCover=background||v2Cover;
    return [el.getAttribute("data-id")||el.getAttribute("data-note-id")||"",href||"",src?new URL(src,location.href).pathname:"",realCover?new URL(realCover,location.href).pathname:""];
  });
  const id=data[0]||data[1].match(/(?:BV[a-zA-Z0-9]+|(?:item_id|aweme_id|objectId|note_id|noteId)=[\w-]+|(?:explore|discovery\/item|video)\/[\w-]+)/)?.[0];
  if(id)return {id,kind:"platform"};
  const cover=untitledPhoto(t)?data[3]:unknownMode(t)?data[3]||data[2]:data[2];
  if(!cover)return null;
  const byCover=src=>digest([t.platform,t.title,src]);
  const legacyId=data[2]&&data[2]!==cover?byCover(data[2]):null;
  return {id:byCover(cover),kind:"title-and-thumbnail",legacyId};
}
export async function beforeSubmission(p,t) {
  await listing(p,t);
  const items=[];
  for(const r of await matches(p,t).all()){
    const key=await identity(r,t);
    check(key,"原有同名稿尚无可核对标识，暂缓提交");
    items.push(key.id);
  }
  return items;
}
function untitledPhoto(t){return t.platform==="douyin" && t.media==="photo" && t.includeTitle===false;}
function unknownMode(t){return t.platform==="douyin" && t.media==="photo" && typeof t.includeTitle!=="boolean";}

// 同次读状态和时间。
const scheduled={
  douyin:/^(定时发布中|定时发布|待定时发布|预约发布)$/,
  xhs:/^定时发布$/,
  bilibili:/^(定时发布|待定时发布|定时发布中|将于)$/,
  channels:/^(定时发表|定时发表中|将于)$/
};
export async function bookingEvidence(card,t,anyMinute=false){
  const k=t.platform;
  const blocks=await card.locator(statusAreas[k]).evaluateAll((nodes,platform)=>{
    const visible=e=>e.getClientRects().length && e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true});
    return nodes.filter(visible).map(el=>{
      const texts=sel=>[...el.querySelectorAll(sel)].filter(visible).map(e=>e.innerText.trim());
      const text=el.innerText.trim();
      if(platform==="douyin"){
        const v2=el.matches('[class^="creator-work-card__publish-"]');
        const states=texts(v2?"[data-status-tag]":'[class^="info-status-"]');
        const rest=states.length===1 && text.startsWith(states[0])?text.slice(states[0].length):text;
        const times=v2?rest.split("\n").map(s=>s.trim()).filter(s=>/^20\d\d[年./-]/.test(s)):texts('[class^="schedule-time-"]');
        return {text,states,times};
      }
      if(platform==="xhs")return {text,states:texts(".note-card__schedule"),times:texts(".note-card__time")};
      const match=text.match(/^(定时发布中?|待定时发布|定时发表中?|将于(?=.*(?:发布|发表)$))\s*[:：]?\s*(20\d\d.+?)(?:\s*(?:发布|发表))?$/s);
      return {text,states:match?[match[1]]:[],times:match?[match[2]]:[]};
    });
  },k);
  const failed=compactText(blocks.map(b=>b.text).join(" ")).match(statusConflict);
  if(failed)return {reason:"后台显示"+failed[0]+"，预约未核实",failed:true};
  if(blocks.length!==1)return {reason:"未找到唯一的预约状态区"};
  const {text,states,times}=blocks[0];
  const date=times.length===1 && normalizedDate(times[0].normalize("NFKC").trim()).match(/^(?:定时\s*:\s*)?(20\d\d-\d\d-\d\d)\s+(\d{1,2}:\d{2})(?::00)?$/);
  const minute=date && date[1]+" "+date[2].padStart(5,"0");
  if(minute && !anyMinute && minute!==t.scheduleAt)return {otherMinute:true,reason:"作品的预约时间与目标不同"};
  if(!minute || states.length!==1 || !scheduled[k].test(states[0]))
    return {reason:"同稿已出现，未核实预约成功状态与目标分钟"};
  // 结构化字段须覆盖整块，另两端已全文匹配。
  if(social(k)){
    const [state,time,all]=[states[0],times[0],text].map(compactText);
    if(all!==state+time && all!==time+state)
      return {reason:"预约状态区还有未核实的文字，仅可续查"};
  }
  return {booking:{status:states[0],minute}};
}
export async function locate(p,t,record,requireKey=false) {
  const hits=[],byId=unknownMode(t),untitled=untitledPhoto(t),prior=record.baseline??[];
  if(byId && !record.key)fail("记录缺少标题模式且尚无作品编号，请用原批次号 query --batch 核对");
  const rows=byId?visible(p,config(t.platform).listCard):matches(p,t);
  for(const r of await rows.all()){
    if(t.platform==="xhs"){
      const titles=await r.locator(".note-card__title:visible").allInnerTexts();
      if(titles.length!==1 || titles[0].trim()!==t.title)continue;
    }else if(!byId){
      const dy=t.platform==="douyin";
      const captions=dy?await r.locator('[class^="info-title-text-"]:visible,[class^="creator-work-card__title-"]:visible').allInnerTexts():[];
      if(captions.length>1 || (untitled && !captions.length))fail("作品卡片未显示唯一的正文预览");
      const text=captions[0]??await r.evaluate((e,area)=>{
        const outside=n=>n.matches(area) ? "" : n.querySelector(area)
          ? [...n.children].map(outside).join("\n") : n.innerText;
        return outside(e);
      },statusAreas[t.platform]);
      const lines=text.split("\n").map(s=>s.trim());
      if(untitled ? !text.trimStart().startsWith(t.title) : !lines.some(line=>line===t.title ||
        line.startsWith(t.title+" #") || line.startsWith(t.title+"#") || dy && t.captionPrefix?.trim() && line.startsWith(t.title+"。"+t.captionPrefix)))continue;
    }
    const key=await identity(r,t);
    if(!key && (requireKey||untitled))fail("同题作品的封面标识仍未加载，不能判作已清理");
    if(!key || prior.includes(key.id) || (key.legacyId && prior.includes(key.legacyId)))continue;
    if(record.key && record.key!==key.id && record.key!==key.legacyId)continue;
    const evidence=await bookingEvidence(r,t);
    if(evidence.otherMinute && !record.key)continue;
    hits.push({r,key,matchedLegacy:!!record.key && record.key===key.legacyId,...evidence});
  }
  if(hits.length>1)fail("有多条同题新稿，保留记录核对");
  return hits[0];
}
async function searchNew(p,t,record) {
  const waitForBooking=t.platform==="xhs";
  const end=Date.now()+45000;
  do{
    await listing(p,t);
    let found=await locate(p,t,record);
    if(!found){
      const strip=p.locator('[role=tab],.secondTabs a.txt-item,[class*=tab-item i],[class*=tabItem],[class*=tab-label i]').filter({visible:true,hasText:tabs[t.platform]});
      for(const node of await strip.all()){
        if(!await node.isVisible())continue;await node.click();await p.waitForTimeout(350);
        found=await locate(p,t,record);if(found)break;
      }
    }
    if(found){
      if(!waitForBooking || found.booking || found.failed)return found;
      record={...record,key:found.key.id};
    }
    await p.waitForTimeout(waitForBooking ? 1500 : 800);
  }while(Date.now()<end);
  return waitForBooking ? locate(p,t,record) : null;
}
// 截图或读卡后再核。
export async function confirmBooking(hit,t){
  if(!hit.booking)return {reason:hit.reason};
  const current=await identity(hit.r,t);
  if(current?.id!==hit.key.id || hit.matchedLegacy && current.legacyId!==hit.key.legacyId)return {reason:"核对时作品标识变化"};
  return bookingEvidence(hit.r,t);
}
export async function bookedReceipt(p,t,record,dir,name) {
  const status="已点击，待核实",uncertain={verified:false,status,next:"recover"};
  try {
    if(untitledPhoto(t))await verify(p.context(),t.platform,t.account);
    const hit=await searchNew(p,t,record);
    check(hit,"当前列表尚无可核实的同稿");
    const desktop=[await capture(p,hit.r,path.join(dir,name+"-列表.png"))];
    const output={key:hit.key.id,keyType:hit.key.kind,title:t.title,desktop};
    const current=await confirmBooking(hit,t);
    if(!current.booking)return {...output,...uncertain,reason:current.reason};
    return {...output,verified:true,status:current.booking.status,scheduledAt:current.booking.minute};
  }catch(e){
    if(e.handoff){e.handoff={...e.handoff,submissionStatus:status,next:"recover"};throw e;}
    return {...uncertain,reason:message(e)};
  }
}

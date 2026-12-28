import {config,receiptTime,normalizedDate,statusAreas,statusConflict} from "./platforms.js";

export const goto=(page,url,timeout)=>page.goto(url,{waitUntil:"domcontentloaded",timeout});
export const exactText=(root,text)=>root.getByText(text,{exact:true});
export const visibleText=(root,text)=>exactText(root,text).filter({visible:true});
export const exactButton=(root,name)=>root.getByRole("button",{name,exact:true});
export const visibleButton=(root,name)=>exactButton(root,name).filter({visible:true});
export const visible=(root,selector)=>root.locator(selector).filter({visible:true});
export const waitHidden=(node,timeout)=>node.waitFor({state:"hidden",timeout});
export const waitAttached=(node,timeout)=>node.waitFor({state:"attached",timeout});
export const appears=(node,timeout,state)=>node.waitFor({timeout,state}).then(()=>true,()=>false);
// 仅操作目标平台网页。
export function owned(frame, cfg) {
  try {
    const url=frame instanceof URL?frame:new URL(frame.url());
    return url.protocol==="https:" && cfg.hosts.includes(url.hostname);
  } catch {
    return false;
  }
}
export async function find(page,cfg,q) {
  if(!q||typeof q!=="object")throw Error("需要按实际页面指定控件");
  const tabs=cfg.home==="https://channels.weixin.qq.com/"?[page.mainFrame()]:page.frames();
  const frames=tabs.filter(f=>owned(f,cfg));
  const hits=[];
  for(const frame of q.frame===undefined?frames:[frames[q.frame]].filter(Boolean)){
    const loc=q.css?visible(frame,q.css):visibleText(frame,q.text);
    hits.push(...await loc.all());
  }
  const matchCount=hits.length;
  if(matchCount!==1)throw Object.assign(Error("控件匹配数量 "+matchCount+"，请 inspect 后缩小定位"),{matchCount});
  return hits[0];
}
export function displayText(value) {
  return String(value).replace(/[\u200b\ufeff]/g,"").replace(/\r\n?/g,"\n").replace(/\u00a0/g," ").replace(/\s+/gu," ").trim();
}
export async function readText(node) {
  return node.evaluate(e => {
    if (e.matches("input,textarea,select")) return e.value;
    // 排除链接内隐藏的话题后缀。
    const hidden=".tiptap-topic[data-topic] .content-hide";
    if(!e.querySelector(hidden))return e.innerText;
    const copy=e.cloneNode(true);
    for(const suffix of copy.querySelectorAll(hidden)) suffix.remove();
    const blocks=Array.from(copy.children);
    return blocks.length && blocks.every(n=>n.tagName==="P") ? blocks.map(n=>n.textContent).join("\n") : copy.textContent;
  });
}
export async function editorStep(name, action, prefix="抖音图文") {
  try { return await action(); }
  catch (error) { throw new Error(`${prefix} · ${name}：${error.message}`, {cause:error}); }
}
export function editorOrigin(page,k){
  const origin=new URL(config(k).edit).origin;
  if(new URL(page.url()).origin!==origin)throw Error("编辑页站点已变化");
  return origin;
}
export async function enterEditor(page,button,timeout,popup=false){
  const next=popup?page.waitForEvent("popup",{timeout}):page.context().waitForEvent("page",{timeout});
  const pending=next.catch(()=>null);
  await button.click();
  const edit=await pending;
  if(edit)await page.close();
  return edit||page;
}
export async function submitControl(page,k,action){
  const booked=action==="schedule";
  let btn;
  if(k==="mp"){
    if(!["draft","broadcast"].includes(action))throw Error("公众号动作未确定");
    const label=action==="draft"?"保存为草稿":"发表";
    btn=visibleButton(page,label);
    if(!await btn.count())btn=visibleText(page,label);
  }else if(k==="xhs")btn=page.locator("xhs-publish-btn:visible");
  else if(k==="bilibili")btn=booked?visibleText(page,/^(立即投稿|定时投稿|提交稿件)$/):page.locator(':text-is("立即投稿"):visible');
  else if(k==="douyin")btn=visibleButton(page,booked?/^(发布|定时发布)$/:"发布");
  else btn=booked?visibleButton(page,/^(发表|定时发表)$/):page.locator('button:text-is("发表"):visible');
  editorOrigin(page,k);
  if(await btn.count()!==1||!await btn.isEnabled())throw Error("提交入口尚未就绪");
  if(k!=="xhs")return {btn};
  const label=booked?"定时发布":"发布";
  if(await btn.getAttribute("submit-text")!==label||await btn.getAttribute("submit-disabled")!=="false")
    throw Error("小红书发布栏尚未就绪："+label);
  const box=await btn.boundingBox();
  if(!box||box.width<415||box.height<47)throw Error("发布栏布局变化");
  return {btn,pos:{position:{x:411,y:45}}};
}

export const compactText=s=>s.replace(/\s+/gu,"");
const immediateStates=["已发布","已发表","审核中","原创审核中","已声明原创","转码中"];

// 排除隐藏、透明节点和卡片文案。
export async function immediateStatus(card,platform){
  const dy=platform==="douyin";
  const snap=await card.evaluate((root,{area,dy})=>{
    const copy=dy?'[class^="info-title-text-"],[class^="creator-work-card__title-"],[class^="info-desc-"],[class^="creator-work-card__desc-"],[class^="creator-work-card__description-"]'
      :'.note-card__title,.note-card__desc,.note-card__description,.note-card__body:not(:has(.note-card__row--time)),.note-card__excerpt,.note-card__summary';
    const excluded=copy+',button,a,[role=button],[class^="creator-work-card__actions-"],[class*="note-card__action"],[class*="op-btn"]';
    const visible=e=>!e.closest(excluded) && e.getClientRects().length && e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true});
    const select=(el,sel)=>[...el.querySelectorAll(sel)].filter(visible);
    const blocks=select(root,area), block=blocks[0], nodes=[];
    const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
    for(let n=walker.nextNode();n;n=walker.nextNode())if(n.data.trim() && visible(n.parentElement))nodes.push(n);
    const text=el=>nodes.filter(n=>el.contains(n)).map(n=>n.data.trim()).join(" ");
    const all=text(root);
    if(blocks.length!==1)return {all};
    const v2=block.matches('[class^="creator-work-card__publish-"]');
    const tags=dy?select(block,v2?"[data-status-tag]":'[class^="info-status-"]').map(text):[];
    const labels=new Map();
    if(!dy)for(const n of nodes){
      if(block.contains(n))continue;
      const badge=n.parentElement.closest('[data-status-tag],[class*="status"],[class*="badge"],[class*="tag"],[class*="note-card__cover-top-"]');
      const key=badge && root.contains(badge)?badge:n;
      labels.set(key,(labels.get(key)||"")+n.data.trim());
    }
    const outside=Array.from(labels,([key,label])=>[label,key.nodeType===Node.ELEMENT_NODE]);
    return {all,v2,tags,outside,text:text(block),scheduled:!dy && select(root,".note-card__schedule").length>0};
  },{area:statusAreas[platform],dy});
  const time=receiptTime(snap.text||"");
  const all=compactText(snap.all), failed=all.match(statusConflict);
  if(failed)return {ok:false,failed:true,time,reason:"后台显示"+failed[0]+"，发布待核实"};
  const unknown={ok:false,time,reason:"发布状态区缺失、重复或有未核实的文字"};
  if(!time || snap.scheduled || /定时发布|预约发布|待发布|处理中|异常|受限|待核验|审核中断/.test(all))return unknown;
  const raw=compactText(normalizedDate(snap.text)),date=compactText(normalizedDate(time));
  let status;
  if(dy){
    const times=[date,"发布于"+date,"发表于"+date];
    if(!snap.tags.length && snap.v2 && times.includes(raw))status="已发布";
    else if(snap.tags.length===1){
      const tag=compactText(snap.tags[0]);
      if(immediateStates.includes(tag) && times.some(t=>raw===tag+t || raw===t+tag))status=tag;
    }
  }else{
    if(!raw.endsWith(date))return unknown;
    const inside=raw.slice(0,-date.length).replace(/发布于$/,"");
    if(inside && !immediateStates.includes(inside))return unknown;
    const states=new Set(inside?[inside]:[]);
    for(const [label,badge] of snap.outside){
      const values=badge?[compactText(label)]:label.split(/[\s、，,/|·]+/u);
      for(const value of values){
        if(immediateStates.includes(value))states.add(value);
        else if(badge && !/^(?:置顶|已置顶|图文|视频|原创|\d+张图|\d+(?:[.,:]\d+)*[万亿wWkK]?\+?)$/.test(value))return unknown;
      }
    }
    if(states.size>1)return unknown;
    status=inside || [...states][0] || "已发布";
  }
  return status?{ok:true,status,time}:unknown;
}

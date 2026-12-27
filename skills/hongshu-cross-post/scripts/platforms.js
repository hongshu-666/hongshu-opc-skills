export const platforms = {
  douyin: {
    label: "抖音",
    home: "https://creator.douyin.com/",
    edit: "https://creator.douyin.com/creator-micro/content/upload",
    list: "https://creator.douyin.com/creator-micro/content/manage",
    hosts: ["creator.douyin.com"],
    listCard: "[class^=\"video-card-\"][class*=\" video-card-new-\"],article[class*=\"creator-work-card-\"]",
  },
  xhs: {
    label: "小红书",
    home: "https://creator.xiaohongshu.com/new/home",
    edit: "https://creator.xiaohongshu.com/publish/publish",
    list: "https://creator.xiaohongshu.com/new/note-manager",
    hosts: ["creator.xiaohongshu.com"],
    listCard: ".note-card",
  },
  bilibili: {
    label: "B站",
    home: "https://member.bilibili.com/platform/home",
    edit: "https://member.bilibili.com/platform/upload/video/frame",
    list: "https://member.bilibili.com/platform/upload-manager/article",
    hosts: ["member.bilibili.com", "space.bilibili.com"],
    listCard: ".article-card",
  },
  channels: {
    label: "微信视频号",
    home: "https://channels.weixin.qq.com/",
    edit: "https://channels.weixin.qq.com/platform/post/create",
    list: "https://channels.weixin.qq.com/platform/post/list",
    hosts: ["channels.weixin.qq.com"],
    listCard: ".post-feed-item",
  },
};
export function config(key) {
  if (!Object.hasOwn(platforms, key))
    throw Error("未知平台，请用 douyin、xhs、bilibili 或 channels");
  return platforms[key];
}

export const receiptDate=/20\d\d(?:年|-)\d{1,2}(?:月|-)\d{1,2}日?\s+\d{1,2}:\d{2}(?::\d{2})?/;

export function normalizedDate(text){
  return text.replace(/(?<!\d)(20\d\d)[年./-](\d{1,2})[月./-](\d{1,2})日?(?!\d)/g,
    (_,y,m,d)=>y+"-"+m.padStart(2,"0")+"-"+d.padStart(2,"0"));
}

export function titleCards(page,platform,title) {
  return page.locator(config(platform).listCard).filter({hasText:title});
}

export const statusAreas={
  douyin:'[class^="creator-work-card__publish-"],[class^="info-op-left-"]',
  xhs:'.note-card__row--time',
  bilibili:'.article-status,.article-state,.article-card__status,.schedule-time',
  channels:'.post-feed-status,.post-status,.publish-time,.post-feed-time'
};
export const statusConflict=/(?:发布|发表|预约|审核|投稿|提交|定时|转码)?(?:失败|未通过(?:审核)?|不通过|不成功|被拒)|(?:已|被)(?:驳回|退回|取消|撤回|下架)|冲突|待确认|尚?未确认|待复核/;
const immediateStates=["已发布","已发表","审核中","原创审核中","已声明原创","转码中"];

// Read visible text nodes once. innerText alone includes transparent badges and card copy.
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
  const compact=s=>s.replace(/\s+/gu,"");
  const text=snap.text||"",time=(text.match(receiptDate)??normalizedDate(text).match(receiptDate))?.[0];
  const all=compact(snap.all), failed=all.match(statusConflict);
  if(failed)return {ok:false,failed:true,time,reason:"后台显示"+failed[0]+"，发布待核实"};
  const unknown={ok:false,time,reason:"发布状态区缺失、重复或有未核实的文字"};
  if(!time || snap.scheduled || /定时发布|预约发布|待发布|处理中|异常|受限|待核验|审核中断/.test(all))return unknown;
  const raw=compact(normalizedDate(text)),date=compact(normalizedDate(time));
  let status;
  if(dy){
    const times=[date,"发布于"+date,"发表于"+date];
    if(!snap.tags.length && snap.v2 && times.includes(raw))status="已发布";
    else if(snap.tags.length===1){
      const tag=compact(snap.tags[0]);
      if(immediateStates.includes(tag) && times.some(t=>raw===tag+t || raw===t+tag))status=tag;
    }
  }else{
    if(!raw.endsWith(date))return unknown;
    const inside=raw.slice(0,-date.length).replace(/发布于$/,"");
    if(inside && !immediateStates.includes(inside))return unknown;
    const states=new Set(inside?[inside]:[]);
    for(const [label,badge] of snap.outside){
      const values=badge?[compact(label)]:label.split(/[\s、，,/|·]+/u);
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

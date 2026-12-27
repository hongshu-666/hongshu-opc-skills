import {home,launch} from "./runtime.js";
import {verifyPhotoHome} from "./photo-worker.js";
import {config,normalizedDate} from "./platforms.js";
import {mpHome} from "./photo-entry.js";
import {read} from "./control.js";
import path from "node:path";

export const norm=s=>String(s??"").replace(/[\s\u200b]+/g," ").trim();
export const cst=(ms=Date.now())=>new Date(ms+28800000).toISOString().slice(0,16).replace("T"," ");
function count(v){
  const s=norm(v).replace(/,/g,""),wan=s.match(/^(\d+)(?:\.(\d{1,4}))?[万w]$/i);
  const n=wan?Number(wan[1]+(wan[2]||"").padEnd(4,"0")):/^\d+$/.test(s)?Number(s):null;
  return Number.isSafeInteger(n)?n:null;
}
export function minute(v){
  if(/^\d{10}(?:\d{3})?$/.test(v))return cst(+v*(v<1e12?1000:1));
  const m=normalizedDate(norm(v)).match(/(20\d\d-\d\d-\d\d)(?: ([01]?\d|2[0-3]):([0-5]\d))?/);
  return m?.[2]?m[1]+" "+m[2].padStart(2,"0")+":"+m[3]:m?.[1]||"";
}
export const native=(k,id)=>typeof id==="string"&&(k==="douyin"?/^[1-9]\d{15,21}$/.test(id):k==="xhs"&&/^[a-f0-9]{24}$/.test(id));
const goto=(p,url)=>p.goto(url,{waitUntil:"domcontentloaded"});
export async function verifiedPage(ctx,k,expected){
  const saved=await read(path.join(home,"accounts",k+".json"));
  if(!saved?.display||expected&&expected!==saved.display)throw Error(k+" 账号与登记不符");
  const s={},account=await verifyPhotoHome(ctx,{platform:k,account:{value:saved.display}},s,{readOnly:true});
  if(k!=="mp"){
    const re=k==="xhs"?/^小红书账号[:：]\s*\S+$/:/^抖音号[:：]\s*\S+$/;
    const ids=await s.home.getByText(re).filter({visible:true}).allInnerTexts();
    if(ids.length!==1 || ids[0].trim()!==account)throw Error("本人账号栏不唯一");
  }
  return {page:s.home,account};
}
// Read only responses initiated by the platform's own list. Never retain a raw payload.
export function dyPage(text){
  const j=JSON.parse(text.replace(/("(?:aweme_id|item_id|id)"\s*:\s*)(\d+)(?=\s*[,}])/g,'$1"$2"'));
  if(j.success===false||j.status_code!==0||!Array.isArray(j.aweme_list)||!Number.isSafeInteger(j.total))throw Error("抖音作品列表不可用");
  const metrics=new Map((j.items||[]).map(m=>[m.id,m.metrics]));
  const rows=j.aweme_list.map(a=>{
    const id=a.aweme_id,s=a.status||{},m=metrics.get(id)||{},time=minute(a.create_time);
    // item_id may already be rounded by the site. Join only on exact aweme_id strings.
    const caption=norm(a.desc),title=norm(a.item_title);
    const pin=[a.is_pinned,a.is_top],pinned=pin.every(x=>[true,false,1,0,undefined].includes(x))?pin.some(Boolean):null;
    const state=s.is_delete?"deleted":time>cst()||minute(a.schedule_time)>cst()?"scheduled":
      s.is_private===false&&s.private_status===0&&s.self_see===false&&s.in_reviewing===false&&s.is_prohibited===false&&s.is_delete===false&&a.status_value===102?"published":"protected";
    const media=a.images?.length||a.is_pic_word===true||[2,68].includes(a.aweme_type)?"photo":a.video?.duration>0?"video":"unknown";
    return {workId:id,time,title,caption,pinned,state,media,metrics:{views:count(m.view_count??a.statistics?.play_count),likes:count(m.like_count??a.statistics?.digg_count),follows:count(m.subscribe_count)}};
  });
  return {rows,total:j.total,last:j.has_more===0||j.has_more===false,cursor:j.max_cursor};
}
function xhsPage(j,failed){
  if(j.success===false||j.code!==0||!Array.isArray(j.data?.notes))throw Error("小红书列表不可用");
  const {page,notes}=j.data;
  const rows=notes.map(n=>{
    if(n.note_id&&n.note_id!==n.id)throw Error("笔记编号冲突");
    const time=minute(n.time)||minute(n.visible_time);
    const state=n.permission_code!==0?"protected":time>cst()||minute(n.schedule_post_time)>cst()?"scheduled":
      failed?"failed":n.tab_status===1?"published":"protected";
    const media=n.type==="video"?"video":n.type==="normal"?"photo":"unknown";
    return {workId:n.id,title:norm(n.display_title||n.title),caption:norm(n.desc),time,state,media,
      pinned:typeof n.sticky==="boolean"?n.sticky:null,metrics:{views:count(n.view_count),likes:count(n.likes??n.like_count),follows:null}};
  });
  return {rows,page,last:page===-1};
}
function scroll(dy){
  let el=document.querySelector(dy?'[class^="list-scroll-"]':".note-card");
  if(!dy)while(el&&!(el.scrollHeight>el.clientHeight&&/auto|scroll/.test(getComputedStyle(el).overflowY)))el=el.parentElement;
  el||=document.scrollingElement;
  el.scrollTop=el.scrollHeight;el.dispatchEvent(new Event("scroll",{bubbles:true}));
}
export async function socialList(p,k,{failed=false,target}={}){
  const dy=k==="douyin",cfg=config(k),pages=[],seen=new Set(),rows=[];
  let cursor="0",total,prev,last=false;
  const listen=r=>{
    const u=new URL(r.url());
    if(u.protocol!=="https:"||!cfg.hosts.includes(u.hostname))return;
    if(dy?!/\/janus\/douyin\/creator\/pc\/work_list\/?$/.test(u.pathname)||u.searchParams.get("count")==="1":
      !u.pathname.endsWith("/api/galaxy/v2/creator/note/user/posted")||u.searchParams.get("tab")!==(failed?"3":"0"))return;
    pages.push(r.text().then(body=>{
      if(!r.ok())throw Error("列表请求失败");
      const part=dy?dyPage(body):xhsPage(JSON.parse(body),failed);
      return {...part,from:u.searchParams.get(dy?"max_cursor":"page")};
    }).catch(()=>null));
  };
  if(failed)await goto(p,cfg.list);
  p.on("response",listen);
  try{
    if(failed)await p.getByText(/^未通过(?:\s*\d+)?$/).filter({visible:true}).click();
    else await goto(p,cfg.list);
    for(let i=0;i<80;i++){
      for(let n=0;n<(i?24:50)&&!pages[i];n++){
        if(i&&n%6===0)await p.evaluate(scroll,dy);
        await p.waitForTimeout(200);
      }
      const part=await pages[i];
      if(!part)break;
      if(dy){
        if(part.from!==cursor||total!=null&&part.total!==total)break;
        total=part.total;cursor=String(part.cursor);
      }else{
        if(part.from!==String(prev??0)||!Number.isSafeInteger(part.page)||
           !(part.last&&part.page===-1)&&part.page<=(prev??0))break;
        prev=part.page;
      }
      for(const a of part.rows){
        if(!native(k,a.workId)||seen.has(a.workId))throw Error("作品编号缺失或重复，停止核对");
        seen.add(a.workId);rows.push(a);
      }
      if(part.last){last=!dy||rows.length===total;break;}
      if(target&&seen.has(target))break;
      await p.waitForTimeout(250);
    }
    if(!rows.length&&!last)throw Error(k+" 未取得有效作品列表");
    return {rows,complete:last};
  }finally{p.off("response",listen);}
}

export function mpLink(href){
  try{
    const u=new URL(href);
    if(!/^https?:$/.test(u.protocol)||u.host!=="mp.weixin.qq.com"||u.username||u.password||!/^\/s(?:\/[\w-]+)?$/.test(u.pathname))return "";
    const q=u.searchParams,keys=["__biz","mid","idx","sn","appmsgid","itemidx"];
    if(q.has("tempkey")||keys.some(k=>q.getAll(k).length>1||q.has(k)&&!q.get(k))||u.pathname==="/s"&&!["mid","sn","appmsgid"].some(k=>q.get(k)))return "";
    const params=new URLSearchParams(keys.filter(k=>q.get(k)).map(k=>[k,q.get(k)]));
    return "https://mp.weixin.qq.com"+u.pathname+(params.size?"?"+params:"");
  }catch{return "";}
}
function mpTime(raw){
  const [label,hm]=norm(raw).split(" "),today=cst().slice(0,10);
  let back=["今天","昨天","前天"].indexOf(label);
  if(/^(周|星期)[日天一二三四五六]$/.test(label))back=(new Date(today).getUTCDay()-"日一二三四五六".indexOf(label.at(-1).replace("天","日"))+7)%7||7;
  const candidate=normalizedDate(today.slice(0,5)+label);
  const date=back>=0?new Date(Date.parse(today)-back*86400000).toISOString().slice(0,10):
    minute(label)||minute(candidate>today?(+today.slice(0,4)-1)+"-"+label:candidate);
  return date&&hm?date+" "+hm:date;
}
async function analysis(p,mp){
  if(mp){
    const link=await p.getByText("内容分析",{exact:true}).locator("xpath=ancestor-or-self::a").first().getAttribute("href");
    const url=new URL(link,mpHome);
    if(url.origin!==new URL(mpHome).origin)throw Error("公众号分析入口异常");
    await goto(p,url.href);
    await p.getByText(/已通知内容/).first().click();
  }else{
    await p.getByText("数据看板",{exact:true}).first().click();
    await p.locator(".d-menu-item").filter({hasText:/^内容分析$/}).first().click();
    const month=p.getByText(/^近30[日天]$/).filter({visible:true}).first();
    if(await month.waitFor({timeout:4500}).then(()=>true,()=>false))await month.click();
    await p.locator("table tbody tr, .d-table-tbody tr").filter({visible:true}).first().waitFor({timeout:10000});
  }
  const out=[];
  let prior;
  for(let i=0;i<30;i++){
    await p.waitForTimeout(i?1600:2500);
    const data=await p.evaluate(mp=>{
      const headers=mp?"table.weui-desktop-table thead th":"table thead th, .d-table-thead th";
      const entries=mp?"table.weui-desktop-table tbody tr":"table tbody tr, .d-table-tbody tr";
      return {labels:[...document.querySelectorAll(headers)].map(h=>h.innerText),
        rows:[...document.querySelectorAll(entries)].map(tr=>({
          cells:[...tr.querySelectorAll("td")].map(e=>e.innerText),
          links:[...new Set([...tr.querySelectorAll("td:first-child a[href]")].map(e=>e.href))]
        }))};
    },mp);
    const {labels,rows}=data;
    const current=JSON.stringify(rows);
    if(!rows.length||prior===current)break;
    prior=current;
    for(const {cells,links} of rows){
      const first=norm(cells[0]),metric=re=>count(cells[labels.findIndex(l=>re.test(l))]);
      const title=first.split(/(?:发表时间：|发布于\s*)?20\d\d[-/.年]\d\d?[-/.月]\d\d?/)[0].trim();
      if(!title||!minute(first))continue;
      const permanent=[...new Set(links.map(mpLink).filter(Boolean))];
      out.push({title,time:minute(first),id:links[0]?.match(/\/(?:explore|discovery\/item)\/([a-f0-9]{24})\b/)?.[1],
        link:permanent[0],conflict:permanent.length>1,
        metrics:mp?{reads:metric(/阅读人数/),shares:metric(/分享人数/),follows:metric(/关注人数|新增关注|关注$/)}:
          {views:metric(/观看|播放|阅读/),likes:metric(/点赞/),follows:metric(/涨粉|转粉|新增关注/)}});
    }
    const next=mp?p.locator(".weui-desktop-pagination__nav a").filter({visible:true,hasText:/下一页/}).first():
      p.locator(".d-pagination-next,button[aria-label*='下']").or(p.locator("a,button").filter({hasText:/^下一页$|^>$/})).filter({visible:true}).first();
    if(!await next.count()||await next.evaluate(el=>el.disabled||/disabled/i.test(el.className)||el.getAttribute("aria-disabled")==="true"))break;
    await next.click();
  }
  return out;
}
async function mpRecords(p){
  const url=new URL(p.url());
  if(url.origin!==new URL(mpHome).origin||!url.searchParams.get("token"))throw Error("请重新登录公众号");
  const rows=[];
  for(let i=0;i<35;i++){
    const u=new URL("/cgi-bin/appmsgpublish",mpHome);
    u.search=new URLSearchParams({sub:"list",begin:i*10,count:10,token:url.searchParams.get("token"),lang:"zh_CN"});
    await goto(p,u.href);
    await p.locator(".publish_record_history").waitFor();
    await p.waitForTimeout(800);
    const [size,part]=await p.locator(".publish_record_history .weui-desktop-mass__content").evaluateAll(list=>[list.length,list.flatMap(e=>
      [...e.querySelectorAll("a.weui-desktop-mass-appmsg__title")].map(a=>({title:a.innerText,href:a.getAttribute("href"),
        raw:e.querySelector(".weui-desktop-mass__time")?.innerText,status:e.querySelector(".weui-desktop-mass__status_text")?.innerText})))]);
    for(const a of part)rows.push({title:norm(a.title),link:mpLink(a.href),time:mpTime(a.raw),media:"photo",
      temporary:/^https:\/\/mp\.weixin\.qq\.com\/s\?/.test(a.href)&&/[?&]tempkey=[^&]+/.test(a.href),
      state:/^(已删除|已手动删除|已被删除|已由作者删除)$/.test(norm(a.status))?"deleted":/^(已发表|已群发|群发成功|已发送群发通知)$/.test(norm(a.status))?"published":"pending_verify"});
    if(size<10)return rows;
  }
  return rows;
}
export async function collect(keys){
  const ctx=await launch(),output=[];
  try{
    for(const k of keys){
      const result={platform:k,rows:[],analysis:[],gaps:[]};
      let page;
      try{
        const target=await verifiedPage(ctx,k);
        page=target.page;result.account=target.account;
        if(k==="mp")result.rows=await mpRecords(page);
        else{
          const main=await socialList(page,k);
          result.rows=main.rows;
          if(!main.complete)result.gaps.push("作品列表未覆盖全部页");
          if(k==="xhs"){
            const failed=await socialList(page,k,{failed:true}).catch(()=>null);
            if(failed)result.rows.push(...failed.rows);
            if(!failed?.complete)result.gaps.push("未通过列表覆盖不足");
          }
        }
        if(k!=="douyin"){
          try{
            if(k==="mp")await goto(page,mpHome);
            result.analysis=await analysis(page,k==="mp");
            if(!result.analysis.length)result.gaps.push("内容分析未读到可匹配的指标");
            result.gaps.push("内容分析仅限后台可见时间范围");
          }catch{result.gaps.push("内容分析未核实");}
        }
        const confirm=await verifiedPage(ctx,k,target.account);
        await confirm.page.close();
      }catch(e){
        result.rows=[];result.analysis=[];result.gaps.push(e.handoff?.status==="needs_user"?"请先登录":"账号或列表未核实");
      }finally{await page?.close();}
      output.push(result);
    }
    return output;
  }finally{await ctx.close();}
}

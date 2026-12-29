import {fail,check,digest,withBrowser,config,social,normalizedDate,validMinute,cst,norm,minute,native,
  mpHome,statusConflict,minuteEpoch} from "./control.js";
import {owned,visible,appears,goto,exactText,visibleText} from "./page.js";
export {cst,norm,minute,native};
function count(v){
  const s=norm(v).replace(/,/g,""),wan=s.match(/^(\d+)(?:\.(\d{1,4}))?[万w]$/i);
  const n=wan?Number(wan[1]+(wan[2]||"").padEnd(4,"0")):/^\d+$/.test(s)?Number(s):null;
  return Number.isSafeInteger(n)?n:null;
}
export async function verifiedPage(ctx,k,expected,keep=true){
  const {verify}=await import("./account.js");
  const bili=k==="bilibili";
  const target=await verify(ctx,k,expected&&!bili?{value:expected}:undefined,{keep,photo:true,strict:true});
  if(bili&&expected)check(target.uid===expected,"B站空间 UID 已变化");
  return bili?{page:target.page,account:target.uid}:target;
}
// 只读站内列表响应，不留原包。
const parseDy=text=>JSON.parse(text.replace(/("(?:aweme_id|item_id|id)"\s*:\s*)(\d+)(?=\s*[,}])/g,'$1"$2"'));
export function dyPage(text){
  const j=typeof text==="string"?parseDy(text):text;
  if(j.success===false||j.status_code!==0||!Array.isArray(j.aweme_list)||!Number.isSafeInteger(j.total))fail("抖音作品列表不可用");
  const metrics=new Map((j.items||[]).map(m=>[m.id,m.metrics]));
  const rows=j.aweme_list.map(a=>{
    const id=a.aweme_id,s=a.status||{},m=metrics.get(id)||{},time=minute(a.create_time);
    // item_id 可能已取整，只按精确 aweme_id 关联。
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
  if(j.success===false||j.code!==0||!Array.isArray(j.data?.notes))fail("小红书列表不可用");
  const {page,notes}=j.data;
  const rows=notes.map(n=>{
    if(n.note_id&&n.note_id!==n.id)fail("笔记编号冲突");
    const time=minute(n.time)||minute(n.visible_time);
    const state=n.permission_code!==0?"protected":time>cst()||minute(n.schedule_post_time)>cst()?"scheduled":
      failed?"failed":n.tab_status===1?"published":"protected";
    const media=n.type==="video"?"video":n.type==="normal"?"photo":"unknown";
    return {workId:n.id,title:norm(n.display_title||n.title),caption:norm(n.desc),time,state,media,
      pinned:typeof n.sticky==="boolean"?n.sticky:null,metrics:{views:count(n.view_count),likes:count(n.likes??n.like_count),follows:null}};
  });
  return {rows,page,last:page===-1};
}
// 创建可早于发表，疑似未来时段必核。
function bookingMinute(item,dy,state){
  const value=dy?item.schedule_time:item.schedule_post_time;
  function stamp(v){
    if(v==null||v===0||v==="0")return "";
    if(!["string","number"].includes(typeof v)||!/^(?:\d{10}(?:\d{3})?|20\d\d-\d\d-\d\d \d\d:\d\d(?::00)?)$/.test(v))fail("后台时间格式不明");
    const at=minute(v);
    check(validMinute(at),"后台时间无效");
    return at;
  }
  const created=stamp(dy?item.create_time:item.time),visible=dy?"":stamp(item.visible_time),scheduled=stamp(value);
  const now=cst(),timed=dy?stamp(item.timer?.public_time):"",at=scheduled||timed||visible||created;
  if(!created&&!visible)fail("排期状态不明");
  if(dy&&item.timer!==undefined&&(!timed||timed!==at||item.timer.status!==(timed>now?0:1))||
    [created,visible].some(t=>t>now&&t!==at)||!dy&&at>now&&
    (item.tab_status!==1||item.permission_code!==0||!scheduled&&visible>now&&created&&created!==visible))
    fail("后台时间或状态矛盾，请核对 "+[created,visible,scheduled,timed].filter(Boolean).join(" / "));
  // 已过时的私密作品不需要指标佐证。未知或未来状态仍须有明确预约证据。
  if(value==null&&!["published","scheduled"].includes(state)&&
    !(dy&&state==="protected"&&(timed>now||at<=now&&item.status?.is_private===true)))fail("排期状态不明");
  return at;
}
function scroll(dy){
  let el=document.querySelector(dy?'[class^="list-scroll-"]':".note-card");
  if(!dy)while(el&&!(el.scrollHeight>el.clientHeight&&/auto|scroll/.test(getComputedStyle(el).overflowY)))el=el.parentElement;
  el||=document.scrollingElement;
  el.scrollTop=el.scrollHeight;el.dispatchEvent(new Event("scroll",{bubbles:true}));
}
export async function socialList(p,k,{failed=false,target,bookings=false,proof=false,first=false}={}){
  const dy=k==="douyin",cfg=config(k),pages=[],seen=new Set(),rows=[];
  let cursor="0",total,prev,last=false;
  const listen=r=>{
    const u=new URL(r.url());
    if(!owned(u,cfg))return;
    if(dy?!/\/janus\/douyin\/creator\/pc\/work_list\/?$/.test(u.pathname)||u.searchParams.get("count")==="1":
      !u.pathname.endsWith("/api/galaxy/v2/creator/note/user/posted")||u.searchParams.get("tab")!==(failed?"3":"0"))return;
    pages.push(r.text().then(body=>{
      check(r.ok(),"列表请求失败");
      const data=dy?parseDy(body):JSON.parse(body);
      const part=dy?dyPage(data):xhsPage(data,failed);
      if(bookings||proof){
        if(dy&&!part.last&&(!part.cursor||![1,true].includes(data.has_more)))fail("分页无效");
        const source=dy?data.aweme_list:data.data.notes;
        for(const [i,row] of part.rows.entries()){
          const x=source[i],s=x.status;
          if(bookings||row.state==="scheduled"||x.timer)row.at=bookingMinute(x,dy,x.status?.in_reviewing?"scheduled":row.state);
          if(!proof)continue;
          const rejected=dy?s?.is_prohibited||s?.is_delete:statusConflict.test(x.permission_msg);
          const review=dy&&s?.in_reviewing;
          row.duration=dy?x.video?.duration/1000:x.duration;
          row.cover=dy?x.video?.cover?.url_list||[]:[x.cover?.url||x.cover];
          row.status=rejected?"审核未通过":review?"审核中":row.state==="published"?"已发布":
            row.at>cst()&&(dy?x.timer?.status===0:minute(x.schedule_post_time)===row.at&&x.permission_code===0&&x.tab_status===1)?"定时发布":"";
        }
      }
      return {...part,from:u.searchParams.get(dy?"max_cursor":"page")};
    }).catch(e=>bookings||proof?{error:e instanceof SyntaxError?Error("后台排期响应无法解析"):e}:null));
  };
  if(failed)await goto(p,cfg.list);
  p.on("response",listen);
  try{
    if(failed)await visibleText(p,/^未通过(?:\s*\d+)?$/).click();
    else await goto(p,cfg.list);
    for(let i=0;i<80;i++){
      for(let n=0;n<(i?24:50)&&!pages[i];n++){
        if(i&&n%6===0)await p.evaluate(scroll,dy);
        await p.waitForTimeout(200);
      }
      const part=await pages[i];
      if(part?.error)throw part.error;
      if(!part)break;
      if(dy){
        if(part.from!==cursor||total!=null&&part.total!==total)break;
        if(bookings&&!part.last&&String(part.cursor)===cursor)break;
        total=part.total;cursor=String(part.cursor);
      }else{
        if(part.from!==String(prev??0)||!Number.isSafeInteger(part.page)||
           !(part.last&&part.page===-1)&&part.page<=(prev??0))break;
        prev=part.page;
      }
      for(const a of part.rows){
        if(!native(k,a.workId)||seen.has(a.workId))fail("作品编号缺失或重复，停止核对");
        seen.add(a.workId);rows.push(a);
      }
      if(part.last){last=(!dy||rows.length===total)&&(!bookings||pages.length===i+1);break;}
      if(first||target&&seen.has(target))break;
      await p.waitForTimeout(250);
    }
    if(!rows.length&&!last)fail(k+" 未取得有效作品列表");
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
    const link=await exactText(p,"内容分析").locator("xpath=ancestor-or-self::a").first().getAttribute("href");
    const url=new URL(link,mpHome);
    check(url.origin===new URL(mpHome).origin,"公众号分析入口异常");
    await goto(p,url.href);
    await p.getByText(/已通知内容/).first().click();
  }else{
    await exactText(p,"数据看板").first().click();
    await p.locator(".d-menu-item").filter({hasText:/^内容分析$/}).first().click();
    const month=visibleText(p,/^近30[日天]$/).first();
    if(await appears(month,4500))await month.click();
    await visible(p,"table tbody tr, .d-table-tbody tr").first().waitFor({timeout:10000});
  }
  const out=[];
  let prior;
  for(let i=0;i<30;i++){
    await p.waitForTimeout(i?1600:2500);
    const {labels,rows}=await p.evaluate(mp=>{
      const headers=mp?"table.weui-desktop-table thead th":"table thead th, .d-table-thead th";
      const entries=mp?"table.weui-desktop-table tbody tr":"table tbody tr, .d-table-tbody tr";
      return {labels:[...document.querySelectorAll(headers)].map(h=>h.innerText),
        rows:[...document.querySelectorAll(entries)].map(tr=>({
          cells:[...tr.querySelectorAll("td")].map(e=>e.innerText),
          links:[...new Set([...tr.querySelectorAll("td:first-child a[href]")].map(e=>e.href))]
        }))};
    },mp);
    const current=JSON.stringify(rows);
    if(!rows.length||prior===current)break;
    prior=current;
    for(const {cells,links} of rows){
      const first=norm(cells[0]),metric=re=>count(cells[labels.findIndex(l=>re.test(l))]);
      const title=first.split(/(?:发表时间：|发布于\s*)?20\d\d[-/.年]\d\d?[-/.月]\d\d?/)[0].trim();
      const time=minute(first);
      if(!title||!time)continue;
      const permanent=[...new Set(links.map(mpLink).filter(Boolean))];
      out.push({title,time,id:links[0]?.match(/\/(?:explore|discovery\/item)\/([a-f0-9]{24})\b/)?.[1],
        link:permanent[0],conflict:permanent.length>1,
        metrics:mp?{follows:metric(/新增关注/)}:
          {views:metric(/观看|播放|阅读/),likes:metric(/点赞/),follows:metric(/涨粉|转粉|新增关注/)}});
    }
    const next=mp?p.locator(".weui-desktop-pagination__nav a").filter({visible:true,hasText:/下一页/}).first():
      p.locator(".d-pagination-next,button[aria-label*='下']").or(p.locator("a,button").filter({hasText:/^下一页$|^>$/})).filter({visible:true}).first();
    if(!await next.count()||await next.evaluate(el=>el.disabled||/disabled/i.test(el.className)||el.getAttribute("aria-disabled")==="true"))break;
    await next.click();
  }
  return out;
}
async function mpRecords(p,start){
  const url=new URL(p.url()),token=url.searchParams.get("token");
  if(url.origin!==new URL(mpHome).origin||!token)fail("请重新登录公众号");
  const rows=[];
  for(let i=0;i<35;i++){
    const u=new URL("/cgi-bin/appmsgpublish",mpHome);
    u.search=new URLSearchParams({sub:"list",begin:i*10,count:10,token,lang:"zh_CN"});
    await goto(p,u.href);
    await p.locator(".publish_record_history").waitFor();
    await p.waitForTimeout(800);
    const [size,part]=await p.locator(config("mp").broadcast).evaluateAll(list=>{
      const title="a.weui-desktop-mass-appmsg__title";
      return [list.length,list.flatMap(e=>[...e.querySelectorAll(title)].map(a=>{
        // 从标题向上找只含这一篇的子块，整组共享指标不能分摊。
        let box=a.parentElement;
        while(box!==e&&box.parentElement.querySelectorAll(title).length===1)box=box.parentElement;
        const value=q=>{
          const nodes=box.querySelectorAll(q);
          return box.querySelectorAll(title).length===1&&nodes.length===1?nodes[0].innerText:null;
        };
        return {title:a.innerText,href:a.getAttribute("href"),reads:value(".appmsg-view"),likes:value(".appmsg-like"),
          raw:e.querySelector(".weui-desktop-mass__time")?.innerText,status:e.querySelector(".weui-desktop-mass__status_text")?.innerText};
      }))];
    });
    for(const a of part)rows.push({title:norm(a.title),link:mpLink(a.href),time:mpTime(a.raw),media:"photo",
      metrics:{reads:count(a.reads),likes:count(a.likes)},
      temporary:/^https?:\/\/mp\.weixin\.qq\.com\/s\?/.test(a.href)&&/[?&]tempkey=[^&]+/.test(a.href),
      state:/^(已删除|已手动删除|已被删除|已由作者删除)$/.test(norm(a.status))?"deleted":/^(已发表|已群发|群发成功|已发送群发通知)$/.test(norm(a.status))?"published":"pending_verify"});
    if(size<10)return {rows,complete:true};
    if(start&&part.length&&part.every(a=>mpTime(a.raw)&&mpTime(a.raw).slice(0,7)<start)&&
      rows.every((a,i)=>a.time&&(!i||rows[i-1].time>=a.time)))return {rows,complete:true,since:start};
  }
  return {rows,complete:false};
}
export const collect=(keys,span,start,prior=[])=>withBrowser(async ctx=>{
  const output=[];
  for(const k of keys){
    const result={platform:k,rows:[],analysis:[],gaps:[]};
    let page;
    try{
      const target=await verifiedPage(ctx,k);
      page=target.page;result.account=target.account;
      const older=prior.some(a=>a.platform==="mp"&&a.lifecycle==="pending_delete"&&a.time.slice(0,7)<start);
      Object.assign(result,k==="mp"?await mpRecords(page,older?null:start):social(k)?await socialList(page,k):
        await (await import("./video-data.js")).videoData(page,k,target.account,result.gaps,span));
      if(k==="xhs"){
        const failed=await socialList(page,k,{failed:true}).catch(()=>null);
        if(failed)result.rows.push(...failed.rows);
        result.complete&&=!!failed?.complete;
      }
      if(!result.complete)result.gaps.push("作品列表未覆盖全部页");
      if(k==="mp"||k==="xhs"){
        try{
          if(k==="mp")await goto(page,mpHome);
          result.analysis=await analysis(page,k==="mp");
          if(!result.analysis.length)result.gaps.push("内容分析未读到可匹配的指标");
          result.gaps.push("内容分析仅限后台可见时间范围");
        }catch{result.gaps.push("内容分析未核实");}
      }
      await verifiedPage(ctx,k,target.account,false);
    }catch(e){
      result.complete=false;result.rows=[];result.analysis=[];result.gaps.push(e.handoff?.status==="needs_user"?"请先登录":"账号或列表未核实");
    }finally{await page?.close();}
    output.push(result);
  }
  return output;
});

// 发表、查询读同一管理列表。只有全量完成才可据此排除重名历史稿。
export async function works(page,k,uid,first=false){
  if(!social(k))return (await import("./video-data.js")).management(page,k,uid);
  const {rows,complete}=await socialList(page,k,{proof:true,first});
  check(complete||first,"作品列表覆盖不全");
  return rows;
}
function sameTitle(a,r){
  const name=norm(r.title);
  if(r.platform==="douyin"&&r.media==="photo"&&r.includeTitle===false){
    const prefix=norm(r.captionPrefix||name);
    return prefix&&a.caption.startsWith(prefix)&&(!name||a.caption.startsWith(name));
  }
  return name&&(a.title===name||r.platform==="channels"&&a.caption.split(" #")[0]===name);
}
// 老批可能仅有封面键、平台链接或发表时间。不能把旧稿当作新增。
export function match(rows,r){
  const {platform:k,media,scheduleAt:at,baseline=[],key}=r;
  const found=rows.filter(a=>{
    const id=a.workId;
    if(media&&a.media!==media||!native(k,id))return false;
    const keys=[id,"video/"+id,"explore/"+id,"noteId="+id,"note_id="+id,"item_id="+id,"aweme_id="+id,"objectId="+id,"discovery/item/"+id];
    for(const url of a.cover||[]){
      if(typeof url!=="string"||!/^https?:/.test(url))continue;
      const path=new URL(url).pathname;
      keys.push(digest([k,r.title,path]),digest([a.time,path]));
    }
    if(key&&!keys.includes(key)||baseline.some(b=>keys.includes(b)||/^20\d\d[年./-]/.test(b)&&minute(b)===a.time))return false;
    if(!sameTitle(a,r)&&(!key||!native(k,key)||r.includeTitle!=null&&k==="douyin"&&media==="photo"))return false;
    if(at)return !a.at||a.at===at||!!key||a.at<=cst();
    const start=new Date(r.started??r.utc).getTime(),time=minuteEpoch(a.time);
    return key||Number.isFinite(start)&&time>=start-60000&&time<=Date.now()+60000;
  });
  check(found.length<=1,"有多条同题新稿，保留记录核对");
  return found[0];
}
export async function receipt(page,t,r,expected,saveKey){
  const k=r.platform,end=Date.now()+45000,at=r.scheduleAt;
  let hit,first=true;
  do{
    first&&=Date.now()<end-3000;
    const rows=await works(page,k,t.account.selfPath?.slice(1),first);
    const a=match(rows,r);
    if(a){
      hit=a;
      if(!r.key){await saveKey(a.workId);r.key=a.workId;}
      check(!statusConflict.test(a.status),"作品状态异常 "+a.status);
      if(at?a.status==="定时发布"&&a.at===at:a.status==="已发布"||a.status==="审核中"){
        if(!at&&r.media==="video"){
          if(k==="xhs"&&!a.duration){
            const node=await findCard(page,k,a.workId);
            const stamp=(await node.innerText()).match(/^(?:\d\d:)?\d\d:\d\d$/m)?.[0];
            a.duration=stamp?.split(":").reduce((v,n)=>60*v+Number(n),0);
          }
          check(a.duration>0&&(!expected||Math.abs(a.duration-expected)<=1),"视频时长未核实");
        }
        return {verified:true,key:a.workId,keyType:"platform",workId:a.workId,time:a.time,
          status:a.status,scheduledAt:at,duration:a.duration};
      }
    }
    await page.waitForTimeout(1500);
  }while(Date.now()<end);
  fail(hit&&at?"同稿已出现，未核实预约成功状态与目标分钟":"当前列表尚无可核实的新稿，只能续查");
}

export function cardIds(el,dy){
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
export async function findCard(page,k,id){
  const cards=page.locator(config(k).listCard),matches=[];
  await cards.first().waitFor();
  for(const node of await cards.elementHandles()){
    const ids=await node.evaluate(cardIds,k==="douyin");
    if(ids.length===1&&ids[0]===id)matches.push(node);
  }
  check(matches.length===1,"无法唯一定位原生编号卡片");
  return matches[0];
}

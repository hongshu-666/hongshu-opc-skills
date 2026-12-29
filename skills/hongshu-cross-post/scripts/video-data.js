import {check,config,minute,native,norm,cst,statusConflict,validMinute} from "./control.js";
import {goto,visible} from "./page.js";

const count=v=>Number.isSafeInteger(v)&&v>=0?v:null;

// 仅读当前管理页发出的响应，按实际页码、总数和本页长度对账。
async function pageData(p,path,action){
  const wait=p.waitForResponse(r=>{
    const u=new URL(r.url());
    return u.origin==="https://member.bilibili.com"&&u.pathname===path&&
      (path.endsWith("/index")?u.searchParams.get("scene")==="article_analysis":
        u.searchParams.get("status")==="is_pubing,pubed,not_pubed"&&!u.searchParams.get("keyword"));
  },{timeout:12000});
  const [r]=await Promise.all([wait,action()]);
  check(r.ok(),"数据页不可用");
  return r.json();
}
export function biliRow({Archive:a,stat:s},uid,pinned){
  check(String(a.mid)===uid&&native("bilibili",a.bvid)&&Number.isSafeInteger(a.aid)&&a.aid>0&&
    s?.aid===a.aid,"稿件账号、BV 或 aid 不符");
  const time=minute(a.ptime);
  const live=validMinute(time)&&time<=cst()&&a.state===0&&a.state_desc==="开放浏览"&&
    !a.limit_state&&a.is_only_self===0&&a.no_public===0&&a.attrs?.is_owner===1&&
    a.attrs.no_public===0&&!a.attrs.is_coop&&!(minute(a.dtime)>cst());
  const at=minute(a.dtime);
  const status=live?"已发布":statusConflict.test(a.state_desc)?"审核未通过":
    /^定时发布/.test(a.state_desc)&&at>cst()?"定时发布":/^审核中$/.test(a.state_desc)?"审核中":"";
  return {workId:a.bvid,aid:a.aid,time,at,status,duration:a.duration,title:norm(a.title),caption:norm(a.desc),
    media:"video",pinned,state:live?"published":"protected",metrics:{views:count(s.view),likes:count(s.like)}};
}
async function biliPages(p,first,scroll){
  const rows=[],analysis=!!scroll;
  let expected;
  for(let pn=1;pn<=80;pn++){
    const {code,data}=await pageData(p,analysis?"/x/web/data/archive/index":"/x/web/archives",pn===1?first:
      analysis?scroll:()=>visible(p,".bcc-pagination-next").click());
    const page=analysis?data.pager:data.page,part=analysis?data.list:data.arc_audits;
    const size=page.ps,total=analysis?page.total:page.count;
    check(code===0&&page.pn===pn&&Number.isSafeInteger(size)&&size>0&&Number.isSafeInteger(total)&&
      total>=0&&rows.length===(pn-1)*size&&Array.isArray(part)&&
      part.length===Math.min(size,total-rows.length),"稿件分页不完整");
    expected??=total;
    check(expected===total,"稿件总数变化");
    rows.push(...part);
    if(rows.length===total)return rows;
  }
  throw Error("稿件列表超出覆盖范围");
}
export async function management(p,k,uid,pinned=null){
  if(k==="channels"){
    await goto(p,wx);
    return (await posts(p)).map(channelRow);
  }
  const rows=(await biliPages(p,()=>goto(p,config(k).list))).map(x=>biliRow(x,uid,pinned));
  for(const key of ["workId","aid"])check(new Set(rows.map(a=>a[key])).size===rows.length,"重复稿件编号");
  return rows;
}
async function bili(p,uid,gaps){
  const cfg=config("bilibili");
  const top=visible(p,".top-video");
  await top.first().waitFor({timeout:3000}).catch(()=>{});
  const pinned=await top.count()===1&&await visible(p,".top-video--empty").count()===1?false:null;
  const rows=await management(p,"bilibili",uid,pinned);
  // 切换视频列表提供按整稿归因的涨粉数，分 P 不重复计算。
  const sample=rows.find(a=>a.state==="published");
  if(sample)try{
    const first=()=>goto(p,cfg.list+"/data/"+sample.workId);
    const scroll=async()=>{
      const frame=p.frameLocator('iframe[src*="/york/data-center-web/articleAnalysis"]');
      const box=frame.locator(".dialog-main-wrapper:visible");
      if(!await box.count())await frame.locator(".archive-selector").getByText("切换视频",{exact:true}).click();
      await box.waitFor();
      await p.waitForTimeout(650);
      await box.evaluate(e=>{e.scrollTop=e.scrollHeight});
    };
    const list=await biliPages(p,first,scroll);
    const index=new Map(list.map(x=>[x.bvid,x]));
    check(list.length===index.size,"分析页重复作品");
    for(const a of rows){
      const x=index.get(a.workId);
      if(x?.aid===a.aid&&minute(x.pubtime)===a.time&&String(x.stat?.fans)===x.real_stat?.fans)
        a.metrics.follows=count(x.stat.fans);
    }
  }catch{gaps.push("单稿涨粉未核全");}
  const metricsComplete=rows.every(a=>a.state!=="published"||["views","likes","follows"].every(f=>a.metrics[f]!=null));
  if(!metricsComplete)gaps.push("部分指标缺失或非精确整数，不折算约数");
  return {rows,complete:true,managementComplete:true,metricsComplete};
}

export function channelSpan({from,to}={},now=Date.now()){
  const day=n=>cst(now-n*86400000).slice(0,10);
  if(!from&&!to)return [day(29),day(0)];
  check([from,to].every(s=>validMinute(s+" 00:00"))&&from<=to&&from>=day(90)&&to<=day(0)&&
    Date.parse(to)-Date.parse(from)<60*86400000,"视频号请用 --from 与 --to 指定回溯不超过 90 天、单次最多 60 天（YYYY-MM-DD）");
  return [from,to];
}
const wx=config("channels").home;
// 从已验号的首页进菜单。首页“最近视频”也会请求 post_list，不能作为管理列表。
async function menu(p,section,label){
  const item=p.locator(".finder-ui-desktop-menu__sub__wrp:visible").filter({
    has:p.locator(".js_nav_item").getByText(section,{exact:true})
  });
  await item.locator(".js_nav_item").hover();
  await item.getByText(label,{exact:true}).filter({visible:true}).click();
}
export function channelRow(a){
  const time=minute(a.createTime),workId=a.objectId;
  check(native("channels",workId)&&a.exportId===workId,"视频号原生编号缺失或冲突");
  const live=validMinute(time)&&time<=cst()&&a.visibleType===1&&a.status===1&&a.objectType===0&&
    a.permissionFlag===0&&a.desc?.mediaType===4&&a.disableInfo?.isDisabled===false;
  const at=minute(a.publishTime);
  return {workId,time,at,status:live?"已发布":at>cst()&&a.statusDesc==="定时发表"?"定时发布":"",
    duration:a.desc?.media?.[0]?.videoPlayLen,media:"video",title:norm(a.desc?.shortTitle?.[0]?.shortTitle),caption:norm(a.desc?.description),
    state:live?"published":"protected",pinned:a.stickyOpStatus===1?false:null,
    metrics:{views:count(a.readCount),likes:count(a.favCount)}};
}
async function posts(p){
  const rows=[];
  let total;
  for(let n=1;n<=80;n++){
    const response=p.waitForResponse(r=>r.url().split("?")[0]===wx+"micro/content/cgi-bin/mmfinderassistant-bin/post/post_list"&&
      r.request().postDataJSON()?.stickyOrder===true,{timeout:12000});
    const next=()=>frame(p,"content/post/list")?.evaluate(()=>{
      const links=[...document.querySelectorAll(".post-list-footer a")].filter(e=>
        e.innerText.trim()==="下一页"&&e.getClientRects().length&&!e.className.includes("disabled"));
      if(links.length===1)links[0].click();
    });
    const [r]=await Promise.all([response,n===1?menu(p,"内容管理","视频"):next()]);
    const q=r.request().postDataJSON(),{errCode,data:d}=await r.json();
    total??=d.totalCount;
    check(r.ok()&&errCode===0&&q.userpageType===11&&q.currentPage===n&&q.pageSize===20&&
      Number.isSafeInteger(total)&&total===d.totalCount&&Array.isArray(d.list)&&
      d.list.length===Math.min(total-rows.length,q.pageSize),"视频号管理分页不完整");
    rows.push(...d.list);
    if(rows.length===total){
      check(d.continueFlag===false&&new Set(rows.map(a=>a.objectId)).size===total,"视频号末页或编号冲突");
      return rows;
    }
    check(d.continueFlag===true,"视频号非末页停止");
    await p.waitForTimeout(450);
  }
  throw Error("视频号列表超出覆盖范围");
}

// 统计页 objectId 是另一串长编号。用 exportId 和发表秒核对同稿的全量关注，禁用净增、区间值补空。
export function channelMetrics(items,list){
  const index=new Map(list.map(a=>[a.exportId,a]));
  check(index.size===list.length,"单篇统计重复编号");
  for(const {source:a,row} of items){
    const hit=index.get(row.workId);
    if(hit&&hit.createTime===a.createTime&&hit.followCount===a.followCount)
      row.metrics.follows=count(a.followCount);
  }
}
const frame=(p,path)=>p.frames().find(f=>f.url().split("?")[0]===wx+"micro/"+path);
async function periods(p,items,span){
  const path="statistic/post";
  await menu(p,"数据中心","视频数据");
  // 等待统计子页接管，切换期间的同址框架尚未就绪。
  await p.waitForTimeout(4900);
  const f=frame(p,path);
  const click=async (selector,text)=>{
    for(let i=0;i<30;i++){
      await f.waitForTimeout(200);
      if(await f.evaluate(([s,v])=>{
        const els=[...document.querySelectorAll(s)].filter(e=>e.offsetHeight&&e.innerText.trim()===v);
        if(els.length===1){els[0].click();return true;}
      },[selector,text]))return;
    }
    throw Error("单篇统计入口不唯一");
  };
  const period=t=>click(".weui-desktop-form__check-content",t);
  const read=async (action,start,end)=>{
    const [r]=await Promise.all([p.waitForResponse(r=>r.url().split("?")[0]===wx+"micro/statistic/cgi-bin/mmfinderassistant-bin/statistic/post_list",
      {timeout:11000}),action()]);
    const {startTime,endTime,currentPage}=r.request().postDataJSON(),{errCode,data}=await r.json();
    check(r.ok()&&!errCode&&currentPage===1&&Array.isArray(data.list)&&
      cst(startTime*1000).slice(0,10)===start&&cst(endTime*1000).slice(0,10)===end,"单篇统计日期不符");
    return data;
  };
  const [month,today]=channelSpan(),week=cst(Date.now()-6*86400000).slice(0,10);
  const seven=await read(()=>click(".weui-desktop-tab__nav","单篇视频"),week,today);
  async function custom(start,end){
    await period("自定义");
    await f.waitForTimeout(450);
    await f.evaluate(()=>{
      const input=document.querySelector('input[placeholder="开始日期"]');
      input.focus();input.click();
    });
    await f.waitForTimeout(400);
    for(const date of [start,end])for(let i=0;i<5;i++){
      const picked=await f.evaluate(date=>{
        const [y,m,d]=date.split("-");
        const panels=[...document.querySelectorAll(".weui-desktop-picker__panel")].filter(e=>e.offsetHeight);
        const name=y+"年 "+m+"月",label=e=>e.querySelector(".weui-desktop-picker__panel__hd").innerText.trim();
        const panel=panels.find(e=>label(e)===name);
        if(!panel){
          const side=name<label(panels[0])?"left":"right";
          panels[side==="left"?0:1].querySelector("button.weui-desktop-btn__icon__"+side).click();
          return false;
        }
        const cell=[...panel.querySelectorAll("td a")].find(a=>!(/disabled|faded/.test(a.className))&&+a.innerText===+d);
        cell.click();
        return true;
      },date);
      await f.waitForTimeout(300);
      if(picked)break;
    }
  }
  // 按发布日期拆分超过首屏的区间，不猜分页接口。单日仍超出则报告缺口。
  async function collect(start,end,initial){
    const data=initial||await read(()=>custom(start,end),start,end);
    if(data.totalCount===data.list.length)return data.list;
    check(start<end&&data.totalCount>data.list.length,"单篇统计覆盖不足");
    const mid=Math.floor((Date.parse(start)+Date.parse(end))/172800000)*86400000;
    const result=[];
    for(const [lo,hi] of [[start,cst(mid).slice(0,10)],[cst(mid+86400000).slice(0,10),end]]){
      if(!items.some(({row:a})=>a.time.slice(0,10)>=lo&&a.time.slice(0,10)<=hi))continue;
      if(!initial)await read(()=>period("近7天"),week,today);
      initial=null;
      result.push(...await collect(lo,hi));
    }
    return result;
  }
  const [start,end]=span;
  const init=end===today&&(start===week?seven:start===month&&await read(()=>period("近30天"),start,end));
  channelMetrics(items,await collect(start,end,init));
}
export async function videoData(p,k,id,gaps,span=channelSpan()){
  if(k==="bilibili")return bili(p,id,gaps);
  check(k==="channels","未知视频平台");
  const raw=await posts(p),rows=raw.map(channelRow);
  const items=rows.map((row,i)=>({row,source:raw[i]})).filter(({row:a})=>
    a.state==="published"&&a.time.slice(0,10)>=span[0]&&a.time.slice(0,10)<=span[1]);
  let metricsComplete=true;
  try{await periods(p,items,span);}catch{metricsComplete=false;}
  metricsComplete&&=items.every(({row:a})=>["views","likes","follows"].every(f=>a.metrics[f]!=null));
  if(!metricsComplete)gaps.push("单篇指标未核全，约数或未核实的累计关注不入账");
  return {rows,complete:true,managementComplete:true,metricsComplete,span};
}

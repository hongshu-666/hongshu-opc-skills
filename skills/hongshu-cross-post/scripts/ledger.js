import {privateDir,replaceFile,createFile,absent,loadJson,home,slot,groupSettings,registry,read,save,
  replace,digest,flags,taskOf,ledger,batchFiles,fail,check,withProfile,cst,norm,native,minute,platforms,
  config,social,validMedia,join,isAbsolute,readdir,readFile,lstat,randomUUID} from "./control.js";
import {homedir} from "node:os";

export const analytics=join(home,"analytics");
const original=["douyin","xhs","mp"];
const fields=["views","likes","reads","follows"];
export const age=a=>(Date.parse(cst().slice(0,10))-Date.parse(a.time.slice(0,10)))/86400000;
const columns=k=>[k==="mp"?"reads":"views","likes","follows"];
export const values=a=>columns(a.platform).map(f=>a.metrics[f]);
export function totals(rows){
  const live=rows.filter(a=>a.state==="published"&&a.lifecycle!=="pending_delete").map(values);
  return [live.length,...[0,1,2].map(i=>live.reduce((sum,a)=>{
    const n=a[i];
    return n==null?sum:(sum??0)+n;
  },live.length?null:0))];
}
const inSpan=(a,s)=>!s||a.time.slice(0,10)>=s[0]&&a.time.slice(0,10)<=s[1];
const marked=a=>["watch","pending_delete"].includes(a.lifecycle);
const key=a=>JSON.stringify([a.platform,a.account,a.workId||a.link]);
function group(list,fn){
  const rows=new Map();
  for(const r of list){
    const k=fn(r);
    if(!rows.has(k))rows.set(k,[]);
    rows.get(k).push(r);
  }
  return rows;
}
const named=a=>JSON.stringify([a.title,a.time.slice(0,10)]);
function joinMetrics(row,rows,analysis){
  const mp=row.platform==="mp",id=mp?row.link:row.workId;
  const same=a=>named(a)===named(row);
  const linked=analysis.filter(a=>mp?a.link===id:a.id===id);
  const match=linked.length?linked:analysis.filter(same);
  if(!match.length)return {};
  const src=match[0],other=mp?src.link:src.id;
  if(match.length!==1||src.conflict||other&&other!==id||!same(src)&&!(mp&&other===id&&src.time.slice(0,10)===row.time.slice(0,10))||
     !other&&(rows.filter(same).length!==1||!mp&&src.time!==row.time))
    return {pending:true};
  return {metrics:src.metrics};
}
export function reconcile(old,runs,id,media="both",names=[],rules={}){
  const previous=new Map(),pending=[],gaps=[];
  for(const a of old?.rows||[]){
    // 旧台账只在原采集批次和时间均可核对时补入有效观测，跳过平台也不丢失该时间。
    if(a.observations||a.seen!==old.id||!old.observedAt||a.state!=="published"){previous.set(key(a),a);continue;}
    const observations={};
    for(const [k,value] of Object.entries(a.metrics))if(value!=null&&!a.missing?.includes(k))
      observations[k]={at:old.observedAt,value};
    previous.set(key(a),{...a,observations});
  }
  check(previous.size===(old?.rows.length||0),"台账身份重复，待核实");
  const changes=[],observedAt=cst(),selected=runs.map(r=>r.platform);
  const current=a=>!a.time||!(a.time.slice(0,7)<rules.startMonth);
  for(const {platform:k,account,rows,analysis=[],complete,managementComplete,gaps:issues=[]} of runs){
    gaps.push(...issues.map(s=>config(k).label+" · "+s));
    const mp=k==="mp",byId=group(rows,a=>mp?a.link:a.workId);
    let unlinked=0;
    for(const raw of rows){
      const a={...raw,platform:k,account,seen:id},reason=msg=>pending.push({platform:k,account,media:a.media,title:a.title,time:a.time,state:"pending_verify",reason:msg});
      if(!a.time||!account||a.media==="unknown"||a.state==="pending_verify"){reason(a.media==="unknown"?"体裁未核实":"时间或状态不明");continue;}
      let identity=mp?a.link:a.workId;
      if(mp&&a.state==="deleted"&&!identity){
        const same=b=>named(a)===named(b),namedRows=rows.filter(same);
        // 本轮已由唯一永久链接确认在架的同名稿，不能拿来核销临时链接旧稿。
        const matches=[...previous.values()].filter(b=>b.platform===k&&b.account===account&&same(b)&&
          (a.time===b.time||a.time.length===10||b.time.length===10)&&
          !(byId.get(b.link)?.length===1&&namedRows.some(r=>r.link===b.link&&r.state==="published")));
        if(!matches.length){unlinked++;continue;}
        if(a.temporary&&matches.length===1&&!byId.has(matches[0].link)&&namedRows.length===1&&
          !analysis.some(b=>same(b)&&b.link&&b.link!==matches[0].link))identity=a.link=matches[0].link;
      }
      if((mp?!identity:!native(k,identity))||byId.get(identity)?.length>1){reason("编号或链接缺失、冲突");continue;}
      const before=previous.get(key(a));
      if(mp&&before&&a.time.length===10&&before.time.startsWith(a.time))a.time=before.time;
      if(before&&(before.time!==a.time&&(mp||before.state!=="scheduled"||before.title!==a.title)||before.media!==a.media||before.state==="deleted"&&a.state!=="deleted")){
        reason("同编号内容、时间或状态冲突");continue;
      }
      a.lifecycle=before?.lifecycle??null;
      if(before?.watchBase)a.watchBase=before.watchBase;
      if(a.state==="deleted"){
        if(!before)continue;
        if(before.state==="deleted"){
          if(mp)previous.set(key(a),{...before,seen:id,lifecycle:null});
          continue;
        }
        if(!mp){reason("删除状态待核实");continue;}
        a.lifecycle=null;delete a.watchBase;changes.push(key(a));
      }
      if(k==="douyin"&&!a.title&&a.caption){
        if(before?.localTitle)a.localTitle=before.localTitle;
        const candidates=names.filter(b=>b.time===a.time&&b.account===account&&b.prefix&&a.caption.startsWith(b.prefix));
        if(candidates.length===1)a.localTitle=candidates[0].title;
        else if(candidates.length)reason("未唯一匹配本机标题");
      }
      const match=(mp||k==="xhs")&&a.state==="published"?joinMetrics(a,rows,analysis):{};
      if(match.pending){reason("内容分析同名或链接冲突");if(mp)continue;}
      // 缺失指标单独保留前值和观测时间，仅发布态实测才推进双快照。
      const rawMetrics=a.metrics;
      a.metrics={};
      a.missing=[];
      a.previous={...before?.previous};
      a.observations={...before?.observations};
      for(const f of columns(k)){
        const value=rawMetrics?.[f]??match.metrics?.[f];
        a.metrics[f]=value??before?.metrics[f]??null;
        if(value==null)a.missing.push(f);
        else if(a.state==="published"){
          a.previous[f]=a.observations[f]??null;
          a.observations[f]={at:observedAt,value};
        }
      }
      previous.set(key(a),a);
    }
    // 全量覆盖才能按编号消失核销，公众号必须有明确删除记录。
    if(!mp&&complete&&(social(k)||managementComplete)&&rows.every(a=>native(k,a.workId))&&byId.size===rows.length)for(const a of previous.values()){
      if(a.account===account&&a.platform===k&&marked(a)&&native(k,a.workId)&&!byId.has(a.workId)&&current(a)){
        changes.push(key(a));
        previous.set(key(a),{...a,state:"deleted",lifecycle:null,watchBase:undefined,seen:id});
      }
    }
    if(unlinked)gaps.push("公众号历史已删除且无本机对应项 "+unlinked+" 条，未入账");
  }
  const rows=[...previous.values()].sort((a,b)=>b.time.localeCompare(a.time));
  const live=rows.filter(a=>selected.includes(a.platform)&&current(a)&&a.state==="published");
  const missed=live.filter(a=>a.seen!==id).length;
  const carried=live.filter(a=>a.seen===id&&a.missing.some(f=>a.metrics[f]!=null)).length;
  if(missed)gaps.push("漏采 "+missed+" 条，保留上次值");
  if(carried)gaps.push("部分指标沿用前值 "+carried+" 条");
  return {slot,id,observedAt,media:"both",rows,pending:pending.filter(current),missed,carried,gaps,changes};
}
async function localNames(){
  const times=new Map((await ledger()).filter(a=>a.platform==="douyin"&&a.media==="photo"&&a.state==="receipt"&&
    !a.scheduleAt&&a.approval&&a.time).map(a=>[a.approval,[a.account,minute(a.time)]]));
  const dir=join(home,"batches"),result=[];
  for(const sub of await readdir(dir).catch(absent)||[]){
    if(!/^[0-9a-f]{24}$/.test(sub))continue;
    const plan=await read(batchFiles(sub).plan).catch(()=>null);
    for(const a of plan?.rows||[]){
      if(a.platform!=="douyin"||a.type!=="photo")continue;
      const x=taskOf(a,plan),receipt=times.get(x.approval),time=a.at||(receipt?.[0]===a.account&&receipt[1]);
      if(time&&!x.t?.includeTitle&&x.assets?.title)
        result.push({time,account:a.account,title:norm(x.assets.title),prefix:norm(x.assets.body).slice(0,60)});
    }
  }
  return result;
}
export const title=a=>a.title||a.localTitle||a.caption?.slice(0,36)||"（无标题）";
const escape=s=>String(s??"").replace(/[\r\n|<>&\[\]`\\]/g,c=>"&#"+c.charCodeAt(0)+";");
export const status=a=>({watch:"待观察",pending_delete:"待删"}[a.lifecycle]||
  {published:"已发布",scheduled:"预约",failed:"未通过",deleted:"已删除",protected:"保护或待核实"}[a.state]);
export function render(data){
  const lines=["# 发布数据记录",data.observedAt+" · 北京时间","缺失保留前值或留空，汇总只加已知值。",...data.gaps];
  for(const [name,rows] of group(data.rows,a=>config(a.platform).label+" · "+a.time.slice(0,7)+" · "+escape(a.account))){
    lines.push("","## "+name,"在架 / 播放或阅读 / 点赞 / 转粉　"+totals(rows).join(" / "),"",
      "|日期|作品|播放／阅读|点赞|转粉|状态|缺口|编号或链接|","|---|---|---|---|---|---|---|---|");
    for(const a of rows)lines.push("|"+[a.time,title(a),...values(a),status(a),
      a.seen!==data.id?"未刷新":a.missing?.join(" "),a.workId||a.link].map(escape).join("|")+"|");
  }
  lines.push("","## 待核实",...data.pending.map(a=>"- "+[a.platform,a.time,a.title,a.reason].map(escape).join(" · ")));
  return lines.join("\n")+"\n";
}
export async function validateOutput(out){
  if(out?.format==="feishu")return (await import("./feishu.js")).validate(out);
  if(!out||typeof out!=="object"||!["md","csv","external"].includes(out.format)||Object.keys(out).some(k=>!["format","dir"].includes(k))||
    out.dir!=null&&(typeof out.dir!=="string"||!isAbsolute(out.dir)))fail("数据去向需指定 md、csv 或 external，可选绝对目录 dir");
}
function csv(data){
  const meta=["platform","account","workId","link","time","media","title","state","lifecycle"];
  const rows=[[...meta,...fields,"observed","missing"]];
  for(const a of data.rows)rows.push([...meta.map(k=>k==="title"?title(a):a[k]),
    ...fields.map(f=>a.metrics[f]),a.seen===data.id,a.missing?.join(" ")]);
  return "\ufeff"+rows.map(row=>row.map(v=>{
    const s=String(v??"");return '"'+(/^\s*[=+@-]|^\d{15,}$/.test(s)?"'":"")+s.replaceAll('"','""')+'"';
  }).join(",")).join("\r\n")+"\r\n";
}
export const writeLedger=(data,dir=analytics)=>replace(join(dir,"ledger.json"),data);
export async function output(data,out,name,dir=analytics){
  const folder=out.dir||(out.format==="external"?join(dir,"export"):join(homedir(),"Desktop"));
  const stem=join(folder,"发布数据记录"+(name?"-"+name:""));
  await privateDir(folder);
  const files=[],registry=join(dir,"exports.json");
  for(const ext of out.format==="external"?["csv","json"]:[out.format]){
    const file=stem+"."+ext,prior=await read(registry)||{};
    const info=await lstat(file).catch(absent);
    const text=ext==="md"?render(data):ext==="csv"?csv(data):JSON.stringify(data)+"\n";
    if(info){
      if(!info.isFile()||prior[file]!==digest(await readFile(file,"utf8")))fail("同名文件未登记或已修改，请指定其他目录");
      await replaceFile(file,tmp=>createFile(tmp,text));
    }else await createFile(file,text);
    await replace(registry,{...prior,[file]:digest(text)});files.push(file);
  }
  return files;
}
async function defaults(){
  const {accounts}=(await registry())[slot];
  const bound=original.filter(k=>accounts[k]);
  return bound.length?bound:Object.keys(accounts);
}
export async function stats([op,...args],dir=analytics){
  const opts=flags(args,["platform","media","output","from","to"]),g=await groupSettings(),collecting=op==="collect";
  if(g.management==="external")fail("本组数据由外部流程管理，未运行内置统计");
  check(["collect","export"].includes(op),"stats collect | export");
  const out=!opts.output?g.output:opts.output==="desktop"?{format:"md"}:await loadJson(opts.output);
  if(!out)return {needs_destination:true,message:"想把数据记在哪里？未指定时用桌面 Markdown 台账。"};
  await validateOutput(out);
  const cloud=out.format==="feishu";
  check(!cloud||!opts.output,"请先用 config set 确认飞书目标");
  const mapped=g.output?.targets;
  const keys=[...new Set(opts.platform?.split(",")||g.stats?.platforms||(mapped&&Object.keys(mapped))||await defaults())];
  const channels=collecting&&keys.includes("channels");
  if(opts.from||opts.to)check(channels,"自定义日期仅用于采集视频号");
  const span=channels?(await import("./video-data.js")).channelSpan(opts):null;
  const scope=g.stats?.media||g.media||"both",media=opts.media||scope;
  check(!cloud||media===scope,"飞书体裁与配置不符，请单独导出本地");
  if(!keys.length||keys.some(k=>!Object.hasOwn(platforms,k))||!validMedia(media))fail("请核对已绑定平台和体裁 both、photo、video");
  return withProfile(async()=>{
    const {savedRules,qualified,autoList,watchDelta,heal}=await import("./clean.js"),rules=savedRules(g);
    let data=await read(join(dir,"ledger.json"));
    if(data){check(data.slot===slot,"台账归属不符");await heal(data,dir);}
    if(collecting){
      const id=randomUUID();
      await privateDir(join(dir,"snapshots"));
      await replace(join(dir,"current.json"),{id});
      const runs=await (await import("./collect.js")).collect(keys,span,rules.startMonth,data?.rows);
      const oldSpan=data?.coverage?.channels?.span;
      data=reconcile(data,runs,id,media,keys.includes("douyin")?await localNames():[],rules);
      const coverage=runs.filter(r=>!original.includes(r.platform));
      if(coverage.length)data.coverage=Object.fromEntries(coverage.map(r=>[r.platform,{
        management:!!(r.complete&&r.managementComplete),metrics:!!(r.complete&&r.metricsComplete),span:r.span
      }]));
      if(oldSpan&&!keys.includes("channels"))(data.coverage??={}).channels={management:false,metrics:false,span:oldSpan};
      data.covered=runs.filter(r=>r.account&&r.complete).map(r=>r.platform);
      for(const a of data.rows)if(a.seen===id&&a.lifecycle&&qualified(a,rules)){
        a.lifecycle=null;delete a.watchBase;data.changes.push(key(a));
      }
      await save(join(dir,"snapshots",id+".json"),data,{exclusive:true});
      await writeLedger(data,dir);
    }
    if(!data||data.slot!==slot)fail("本组尚无台账");
    const {id,observedAt,gaps,coverage,missed,carried}=data;
    const included=a=>keys.includes(a.platform)&&(a.platform!=="channels"||inSpan(a,coverage?.channels?.span))&&
      (media==="both"||a.media===media)&&!(a.time.slice(0,7)<g.startMonth)&&age(a)>=(g.stats?.minAgeDays??0);
    const rows=data.rows.filter(included),fresh=rows.filter(a=>a.seen===id);
    const pending=data.pending.filter(a=>keys.includes(a.platform)&&(!a.time||!a.media||included(a)));
    const view={slot,coverage,id,observedAt,media,rows,gaps,pending};
    const active=keys.filter(k=>data.covered?.includes(k));
    const summarize=(list,by,fn)=>Object.fromEntries([...group(list,by)].map(([k,v])=>[k,fn(v)]));
    const changed=new Set(collecting?data.changes:[]);
    const changes=data.rows.filter(a=>changed.has(key(a))).map(a=>({platform:a.platform,id:a.workId||a.link,status:status(a)}));
    const result={id,slot,media,coverage,missed,carried,gaps,pending:pending.length,changes,
      watchDelta:watchDelta(data,keys,rules),summary:summarize(rows,a=>a.platform,totals),
      candidates:collecting&&rules.autoListOnStats?autoList(data,active,rules):undefined,
      recent:fresh.filter(a=>!a.lifecycle&&age(a)<=7&&qualified(a,rules)),
      counts:summarize(fresh,a=>[a.platform,a.media,a.state].join("-"),v=>v.length)};
    const groups=await registry(),retry="stats export --platform "+keys.join(",");
    if(!cloud)result.files=await output(view,out,Object.keys(groups).length>1?g.name:"",dir);
    else try{
      check((await read(join(dir,"current.json")))?.id===data.id,"请先完成本组采集");
      const current=groups[slot];
      check(active.length&&keys.every(k=>active.includes(k))&&digest(current.output)===digest(out)&&
        current.management!=="external","目标已变更或覆盖不足，请先核对本组配置与采集结果");
      result.files=await (await import("./feishu.js")).sync(out,view,active,current.accounts,g.startMonth);
      if(result.files.error){
        const {error:reason,missing}=result.files;
        result.error={stage:"preflight",reason,missing};
        result.next="先补建缺失月表并确认映射，再执行 "+retry;
      }
    }catch(e){
      result.error={stage:e.stage||"preflight",reason:e.message,tables:e.tables};
      result.next=active.length===keys.length?retry:"补齐未覆盖平台后同步";
    }
    return result;
  });
}

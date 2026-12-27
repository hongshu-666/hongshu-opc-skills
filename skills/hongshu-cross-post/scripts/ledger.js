import path from "node:path";
import {homedir} from "node:os";
import {mkdir,readdir,readFile,writeFile,lstat,rename} from "node:fs/promises";
import {randomUUID} from "node:crypto";
import {digest} from "./material.js";
import {home,slot} from "./runtime.js";
import {read,save} from "./control.js";
import {withLease} from "./lease.js";
import {groupSettings,profiles} from "./profile.js";
import {collect,cst,norm,native} from "./collect.js";

export const analytics=path.join(home,"analytics");
const platforms={douyin:"抖音",xhs:"小红书",mp:"公众号"};
const fields=["views","likes","reads","shares","follows"];
const labels=["播放/观看","点赞","阅读人数","分享人数","新增关注"];
const key=a=>JSON.stringify([a.platform,a.account,a.workId||a.link]);
const group=(list,fn)=>list.reduce((m,r)=>{const k=fn(r);if(!m.has(k))m.set(k,[]);m.get(k).push(r);return m;},new Map());
const named=a=>JSON.stringify([a.title,a.time.slice(0,10)]);
function joinMetrics(row,rows,analysis){
  const mp=row.platform==="mp",id=mp?row.link:row.workId;
  const same=analysis.filter(a=>named(a)===named(row));
  const linked=analysis.filter(a=>mp?a.link===id:a.id===id);
  const match=linked.length?linked:same;
  if(!match.length)return {};
  const src=match[0],other=mp?src.link:src.id;
  if(match.length!==1||src.conflict||other&&other!==id||named(src)!==named(row)||
     !other&&(rows.filter(a=>named(a)===named(row)).length!==1||!mp&&src.time!==row.time))
    return {pending:true};
  return {metrics:src.metrics};
}
export function reconcile(old,runs,id,media="both",names=[]){
  const previous=new Map((old?.rows||[]).map(a=>[key(a),a])),pending=[],gaps=[];
  for(const {platform:k,account,rows,analysis=[],gaps:issues=[]} of runs){
    gaps.push(...issues.map(s=>platforms[k]+" · "+s));
    const mp=k==="mp",byId=group(rows,a=>mp?a.link:a.workId);
    let unlinked=0;
    for(const raw of rows){
      if(media!=="both"&&raw.media!==media)continue;
      const a={...raw,platform:k,account,seen:id},reason=msg=>pending.push({platform:k,account,title:a.title,time:a.time,state:"pending_verify",reason:msg});
      if(!a.time||!account||a.media==="unknown"||a.state==="pending_verify"){reason(a.media==="unknown"?"体裁未核实":"时间或状态不明");continue;}
      let identity=mp?a.link:a.workId;
      const same=b=>b.platform===k&&b.account===account&&b.title===a.title&&b.time===a.time;
      const matches=[...previous.values()].filter(b=>same(b)||mp&&b.platform===k&&b.account===account&&named(b)===named(a)&&
        (a.time.length===10||b.time.length===10));
      if(mp&&a.state==="deleted"&&!identity){
        if(!matches.length){unlinked++;continue;}
        if(a.temporary&&matches.length===1&&rows.filter(x=>named(x)===named(a)).length===1&&
          !analysis.some(b=>named(b)===named(a)&&b.link&&b.link!==matches[0].link))identity=a.link=matches[0].link;
      }
      if((mp?!identity:!native(k,identity))||byId.get(identity)?.length>1||mp&&matches.some(b=>b.link!==identity)){reason("编号或链接缺失、冲突");continue;}
      if(mp&&rows.filter(b=>named(a)===named(b)&&b.time===a.time).length>1){reason("同名同时间存在多条发表记录");continue;}
      const before=previous.get(key(a));
      if(mp&&before&&a.time.length===10&&before.time.startsWith(a.time))a.time=before.time;
      if(before&&(before.time!==a.time&&before.state!=="scheduled"||before.title!==a.title&&(mp||before.time!==a.time)||before.media!==a.media||before.state==="deleted"&&a.state!=="deleted")){
        reason("同编号内容、时间或状态冲突");continue;
      }
      if(k==="douyin"&&!a.title&&a.caption){
        if(before?.localTitle)a.localTitle=before.localTitle;
        const candidates=names.filter(b=>b.time===a.time&&b.account===account&&b.prefix&&a.caption.startsWith(b.prefix));
        if(candidates.length===1)a.localTitle=candidates[0].title;
        else if(candidates.length)reason("未唯一匹配本机标题");
      }
      const match=k==="douyin"||a.state!=="published"?{}:joinMetrics(a,rows,analysis);
      if(match.pending){reason("内容分析同名或链接冲突");if(mp)continue;}
      const latest={...a.metrics};
      for(const [field,v] of Object.entries(match.metrics||{}))if(v!=null&&latest[field]==null)latest[field]=v;
      const known=mp?["reads","shares","follows"]:["views","likes","follows"];
      a.missing=known.filter(f=>latest[f]==null);
      a.metrics=Object.fromEntries(known.map(f=>[f,latest[f]??before?.metrics[f]??null]));
      previous.set(key(a),a);
    }
    if(unlinked)gaps.push("公众号历史已删除且无本机对应项 "+unlinked+" 条，未入账");
  }
  const rows=[...previous.values()].sort((a,b)=>b.time.localeCompare(a.time));
  const missed=rows.filter(a=>a.seen!==id).length;
  if(missed)gaps.push("本次未更新 "+missed+" 条，保留上次值");
  return {slot,id,observedAt:cst(),media,rows,pending,gaps};
}
async function localNames(){
  const dir=path.join(home,"batches"),result=[];
  for(const sub of await readdir(dir).catch(e=>{if(e.code==="ENOENT")return [];throw e;})){
    if(!/^[0-9a-f]{24}$/.test(sub))continue;
    const plan=await read(path.join(dir,sub,"plan.json")).catch(()=>null);
    for(const a of plan?.rows||[]){
      const x=a.execution?.tasks?.[0];
      if(a.platform==="douyin"&&a.at&&a.type==="photo"&&!x?.t.includeTitle&&x?.assets.title)
        result.push({time:a.at,account:a.account,title:norm(x.assets.title),prefix:norm(x.assets.body).slice(0,60)});
    }
  }
  return result;
}
const title=a=>a.title||a.localTitle||a.caption?.slice(0,36)||"（无标题）";
const escape=s=>String(s??"").replace(/[\r\n|<>&\[\]`\\]/g,c=>"&#"+c.charCodeAt(0)+";");
const state={published:"已发布",scheduled:"预约",failed:"未通过",deleted:"已删除",protected:"保护或待核实"};
export function render(data){
  const lines=["# 发布数据记录","","采集时间（北京时间） "+data.observedAt+" · "+data.id,"","## 覆盖与缺口",...data.gaps.map(g=>"- "+escape(g)),
    "空白表示未知。缺失列若保留上次值会标注，累计指标只取最新可核实值。",""];
  for(const [name,rows] of group(data.rows,a=>platforms[a.platform]+" · "+a.time.slice(0,7)+" · "+escape(a.account))){
    const posts=rows.filter(a=>a.state==="published"),totals=fields.map((f,i)=>{
      const valid=posts.filter(a=>a.metrics[f]!=null&&a.seen===data.id&&!a.missing?.includes(f));
      return valid.length?labels[i]+" "+valid.reduce((n,a)=>n+a.metrics[f],0)+"（"+valid.length+" 篇）":"";
    }).filter(Boolean);
    lines.push("## "+name,"","已发布 "+posts.length+" 篇 · "+totals.join(" · "),"","|时间|体裁|标题|状态|"+labels.join("|")+"|缺口|编号或链接|","|---|---|---|---|---|---|---|---|---|---|---|");
    for(const a of rows)lines.push("|"+[a.time,a.media==="video"?"视频":"图文",title(a),state[a.state],...fields.map(f=>a.metrics[f]),
      a.seen!==data.id?"本轮未覆盖":a.missing?.map(f=>labels[fields.indexOf(f)]).join("、"),a.workId||a.link].map(escape).join("|")+"|");
    lines.push("");
  }
  lines.push("## 待核实",...data.pending.map(a=>"- "+[platforms[a.platform],a.time,a.title,a.reason].map(escape).join(" · ")));
  return lines.join("\n")+"\n";
}
export function validateOutput(out){
  if(!out||typeof out!=="object"||!["md","csv","external"].includes(out.format)||Object.keys(out).some(k=>!["format","dir"].includes(k))||
    out.dir!=null&&(typeof out.dir!=="string"||!path.isAbsolute(out.dir)))throw Error("数据去向需指定 md、csv 或 external，可选绝对目录 dir");
}
function csv(data){
  const rows=[["platform","account","workId","link","time","media","title","state",...fields,"observed","missing"]];
  for(const a of data.rows)rows.push([a.platform,a.account,a.workId,a.link,a.time,a.media,title(a),a.state,...fields.map(f=>a.metrics[f]),a.seen===data.id,a.missing?.join(" ")]);
  return "\ufeff"+rows.map(row=>row.map(v=>{
    const s=String(v??"");return '"'+(/^\s*[=+@-]|^\d{15,}$/.test(s)?"'":"")+s.replaceAll('"','""')+'"';
  }).join(",")).join("\r\n")+"\r\n";
}
async function atomic(file,text){
  const temp=file+"."+randomUUID()+".tmp";
  await writeFile(temp,text,{flag:"wx",mode:0o600});await rename(temp,file);
}
export async function writeLedger(data,dir=analytics){
  await atomic(path.join(dir,"ledger.json"),JSON.stringify(data)+"\n");
}
export async function output(data,out,name,dir=analytics){
  validateOutput(out);
  const folder=out.dir||(out.format==="external"?path.join(dir,"export"):path.join(homedir(),"Desktop"));
  const stem=path.join(folder,"发布数据记录"+(name?"-"+name:""));
  await mkdir(folder,{recursive:true,mode:0o700});
  const files=[];
  for(const ext of out.format==="external"?["csv","json"]:[out.format]){
    const file=stem+"."+ext,prior=await read(path.join(dir,"exports.json"))||{};
    const info=await lstat(file).catch(e=>{if(e.code!=="ENOENT")throw e;});
    const text=ext==="md"?render(data):ext==="csv"?csv(data):JSON.stringify(data)+"\n";
    if(info){
      if(!info.isFile()||prior[file]!==digest(await readFile(file,"utf8")))throw Error("同名文件未登记或已修改，请指定其他目录");
      await atomic(file,text);
    }else await writeFile(file,text,{flag:"wx",mode:0o600});
    await save(path.join(dir,"exports.json"),{...prior,[file]:digest(text)});files.push(file);
  }
  return files;
}
export function flags(args,names){
  const out={};
  for(let i=0;i<args.length;i+=2){
    const k=args[i].slice(2),v=args[i+1];
    if(!args[i].startsWith("--")||!names.includes(k)||Object.hasOwn(out,k)||!v||v.startsWith("--"))throw Error("参数缺失、重复或不支持 "+args[i]);
    out[k]=v;
  }
  return out;
}
export async function stats([op,...args],dir=analytics){
  const opts=flags(args,["platform","media","output"]),g=await groupSettings();
  const out=opts.output==="desktop"?{format:"md"}:opts.output?JSON.parse(await readFile(opts.output,"utf8")):g.output;
  if(!["collect","export"].includes(op))throw Error("stats collect | export");
  if(!out)return {needs_destination:true,message:"想把数据记在哪里？未指定时用桌面 Markdown 台账。"};
  validateOutput(out);
  const configured=g.platforms?.filter(k=>Object.hasOwn(platforms,k));
  const keys=opts.platform?.split(",")||(configured?.length?configured:Object.keys(platforms));
  const media=opts.media||g.media||"both";
  if(!keys.length||keys.some(k=>!Object.hasOwn(platforms,k))||!["both","video","photo"].includes(media))throw Error("数据仅支持 douyin,xhs,mp 和 both、photo、video");
  return withLease("profile",async()=>{
    let data=await read(path.join(dir,"ledger.json"));
    if(op==="collect"){
      const id=randomUUID();
      await mkdir(path.join(dir,"snapshots"),{recursive:true,mode:0o700});
      await save(path.join(dir,"current.json"),{id});
      const runs=await collect([...new Set(keys)]);
      data=reconcile(data,runs,id,media,keys.includes("douyin")?await localNames():[]);
      await save(path.join(dir,"snapshots",id+".json"),data,{exclusive:true});
      await writeLedger(data,dir);
    }
    if(!data||data.slot!==slot)throw Error("本组尚无台账");
    const files=await output(data,out,Object.keys(await profiles(["list"])).length>1?g.name:"",dir);
    return {id:data.id,slot,media:data.media,files,gaps:data.gaps,pending:data.pending.length,
      counts:Object.fromEntries([...group(data.rows.filter(a=>a.seen===data.id),a=>[a.platform,a.media,a.state].join("-"))].map(([k,v])=>[k,v.length]))};
  });
}

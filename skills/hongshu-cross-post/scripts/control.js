import path from "node:path";
import {json} from "node:stream/consumers";
import {link,open,readFile,readdir,stat,lstat} from "node:fs/promises";
import {setTimeout as delay} from "node:timers/promises";
import {withLease} from "./lease.js";

import {absent,base,home,slot,slotDir,activate,loadJson,hashBytes,here} from "./runtime.js";
import {spawn} from "node:child_process";

export const digest=value=>hashBytes(JSON.stringify(value));
export const fail=(message,options)=>{throw Error(message,options);};
export const check=(ok,message)=>{if(!ok)fail(message);};
export const message=e=>String(e?.message||e).split("Call log")[0].trim();
export const accountFile=(k,dir=home)=>path.join(dir,"accounts",k+".json");
export const binding=(k,dir)=>read(accountFile(k,dir));
export function flags(args,names,switches=[],repeat=false){
  const out={};
  for(let i=0;i<args.length;i++){
    const arg=args[i],k=arg.slice(2),v=args[i+1],toggle=switches.includes(k);
    check(arg.startsWith("--")&&(repeat||!(k in out))&&
      (toggle||names.includes(k)&&v&&!v.startsWith("--")),"参数缺失、重复或不支持 "+arg);
    out[k]=toggle||args[++i];
  }
  return out;
}
export async function worker(...args){
  const cli=path.join(here,"publish.js");
  const child=spawn(process.execPath,[cli,...args,"--profile",slot],{stdio:"ignore",detached:true,windowsHide:true});
  await new Promise((ok,bad)=>{child.once("spawn",ok);child.once("error",bad);});
  child.unref();
}
export function batchDir(id,dir=home) {
  if(!/^[0-9a-f]{24}$/.test(id||""))throw Error("批次号无效");
  return path.join(dir,"batches",id);
}
export function batchFiles(id){
  const dir=batchDir(id),file=key=>path.join(dir,key+".json");
  return {dir,file,plan:file("plan"),state:file("state"),input:file("input"),owner:file("owner"),preferences:file("preferences")};
}
// 旧版 execution 仅含一项。
export function taskOf(row){
  if(!row.execution)return row;
  const {tasks,approval}=row.execution;
  check(tasks?.length===1,"批次执行需唯一单项目标");
  const {t,assets}=tasks[0];
  return {t,assets,approval};
}
export async function ledger() {
  const folder=path.join(home,"submissions");
  const files=await readdir(folder).catch(absent)||[];
  const rows=[];
  for(const f of files.filter(f=>f.endsWith(".json"))){
    const value=await read(path.join(folder,f));if(value)rows.push({file:f,...value});
  }
  return rows;
}
export async function save(file, object, {exclusive=false}={}) {
  const fd=await open(file,exclusive?"ax+":"a+",0o600);
  try{
    const {size}=await fd.stat();
    const tail=Buffer.alloc(1);
    if(size)await fd.read(tail,0,1,size-1);
    const prefix=size && tail[0]!==10 ? "\n" : "";
    const bytes=Buffer.from(prefix+JSON.stringify(object)+"\n");
    const {bytesWritten}=await fd.write(bytes);
    if(bytesWritten!==bytes.length)throw Error("状态快照未写完整，请只读核对");
    await fd.sync();
  }finally{await fd.close();}
}
export function normalizeReceipt(value) {
  if (value?.state === "receipt" && value.verified === false)
    return {...value,state:"uncertain",next:"recover"};
  if(value?.state==="receipt"&&(value.next==="recover"||value.reason)){
    const {reason,...receipt}=value;
    if(value.next==="recover")delete receipt.next;
    return receipt;
  }
  return value;
}
export async function read(file) {
  for(let attempt=0;;attempt++){
    try{return lastSnapshot(await readFile(file,"utf8"));}
    catch(e){
      if(e.code==="ENOENT")return null;
      if(!(e instanceof SyntaxError)||attempt===3)throw e;
      await delay(30);
    }
  }
}
function lastSnapshot(text) {
  let end=text.trimEnd().length;
  while(end>0){
    const start=text.lastIndexOf("\n",end-1)+1;
    const line=text.slice(start,end);
    if(start===0 || line.startsWith("{") || line.startsWith("[")){
      try{return normalizeReceipt(JSON.parse(line));}catch{}
    }
    if(/[}\]]\s*$/.test(line)){
      try{return normalizeReceipt(JSON.parse(text.slice(0,end)));}catch{}
    }
    end=start-1;
  }
  throw new SyntaxError("状态文件没有完整 JSON 快照，请只读核对");
}
// 仅核销后换会话或已取消才可复用。
export function availableSubmission(record, session) {
  return !record || record.state === "needs_user" || (record.state === "removed" && record.session !== session);
}
export async function reserveSubmission(marker, session, observed, pending) {
  const lock = marker + ".reserve";
  await withLease("submission:"+path.basename(marker),async owner=>{
    const stamp=marker+"."+owner.token+".claim";
    let prior=await read(lock).catch(e=>{if(e instanceof SyntaxError)return {};throw e;});
    if(!prior){
      await save(stamp,{kind:"crosspost-submission-v2",token:owner.token});
      try{await link(stamp,lock);}catch(e){if(e.code!=="EEXIST")throw e;}
      prior=await read(lock);
    }
    if(!["crosspost-submission-v1","crosspost-submission-v2"].includes(prior?.kind))
      throw Error("旧进程正在登记本次提交，保留现场只读核对");
    const current=await read(marker);
    if(!availableSubmission(current,session)||JSON.stringify(current)!==JSON.stringify(observed))
      throw Error("该素材的提交记录发生变化，请续查原稿");
    await save(marker,{...pending,session});
  });
}

// 启动时只解析批次归属及账号组路径，写配置时才加载配置模块。
export const registryFile=path.join(base,"profiles.json");
export const platforms=["douyin","xhs","mp","bilibili","channels"];
export const preferencesFile=(dir=home)=>path.join(dir,"preferences.json");
async function registered(){
  const groups=await read(registryFile)??{default:{name:"默认"}};
  if(!Object.hasOwn(groups,"default")||!Object.hasOwn(groups,slot))fail("账号组登记损坏");
  return groups;
}
async function settings(id,g){
  const dir=slotDir(id);
  if(id!=="default"){
    const info=await lstat(path.join(dir,"profile")).catch(absent);
    if(!(await lstat(dir)).isDirectory() || (await lstat(path.dirname(dir))).isSymbolicLink()||info?.isSymbolicLink())fail("账号组目录异常");
  }
  const doc=await read(preferencesFile(dir));
  Object.assign(g,doc?.$group);
  return {dir,doc};
}
// 现读组策略，登记摘要不作验号依据。
export async function groupSettings(){
  const g=(await registered())[slot];
  await settings(slot,g);
  delete g.accounts;
  return g;
}
export async function livePolicy(platform){
  check(platforms.includes(platform),"未知平台");
  const {gates,schedule}=await groupSettings();
  return {gates,schedule,binding:await binding(platform)};
}
// 绑定快照不跨事务。
export async function registry(capture){
  const groups=await registered();
  for(const [id,g] of Object.entries(groups)){
    const {dir,doc}=await settings(id,g),accounts={};
    g.accounts={};
    for(const k of platforms){
      const a=await binding(k,dir);
      if(a?.display){
        g.accounts[k]=a.uid||a.display;
        accounts[k]=a;
      }
    }
    if(capture)capture[id]={doc,accounts};
  }
  return groups;
}
export const canonical=s=>String(s).normalize("NFKC").trim().toLowerCase().replace(/\s+/g,"");
export function unique(groups,id,k,value){
  for(const [other,g] of Object.entries(groups))if(other!==id && g.accounts[k] && canonical(g.accounts[k])===canonical(value))
    fail(k+" 已绑定在另一账号组 "+other+"，禁止跨组复用");
}
export function runOptions(args){
  const options=[...args],at=options.indexOf("--wait");
  let seconds=55;
  if(at!==-1){
    const word=options[at+1];seconds=Number(word);
    if(!/^\d+$/.test(word||"")||seconds>60)fail("--wait 接受 0 至 60 秒");
    options.splice(at,2);
  }
  const flag=options.indexOf("--compact");
  if(flag!==-1)options.splice(flag,1);
  if(options.includes("--compact"))fail("请勿重复指定 --compact");
  return {options,seconds,compact:flag!==-1};
}
// 加载组内路径前先定组。
export function profileOption(args){
  const i=args.indexOf("--profile"),specified=i<0?undefined:args.splice(i,2)[1];
  if(i>=0&&(!specified||args.includes("--profile")))fail("请指定一个账号组");
  return specified;
}
export async function route(cmd,args,groups,specified=profileOption(args)){
  if(cmd==="setup" || cmd==="profile"&&["list","add"].includes(args[0]))return;
  if(cmd==="config"&&args[0]==="import"&&!specified)fail("恢复须明确指定 --profile 目标组");
  groups??=await registry();
  const ids=Object.keys(groups);
  const opt=cmd==="run"?runOptions(args).options:args;
  const batch=cmd==="query"?opt.indexOf("--batch"):cmd==="run"&&["--status","--resume"].includes(opt[0])?0:cmd==="batch-worker"?-2:-1;
  const input=cmd==="run"&&batch===-1&&(opt[0]==="--preview"?opt[1]:opt[0]==="-"||opt[0]&&!opt[0].startsWith("-")?opt[0]:null);
  const doc=input==="-"?await json(process.stdin):input?await loadJson(input):undefined;
  const resolve=value=>{
    if(typeof value==="string" && value.trim())return ids.find(id=>id===value||groups[id].name===value)??fail("未找到该账号组");
    fail("账号组不能为空");
  };
  let id=specified?resolve(specified):undefined;
  if(doc && Object.hasOwn(doc,"profile")){
    const requested=resolve(doc.profile);
    if(id&&id!==requested)fail("命令与清单的账号组冲突");
    id=requested;
  }
  if(batch!==-1){
    const key=opt[batch===-2?0:batch+1],owners=[];
    for(const candidate of ids)if(await stat(path.join(batchDir(key,slotDir(candidate)),"input.json")).catch(absent))owners.push(candidate);
    if(owners.length!==1 || id&&id!==owners[0])fail("原批次不存在或账号组归属冲突");
    id=owners[0];
  }
  if(!id&&ids.length>1)fail("有多个账号组，请明确 --profile 或清单顶层 profile");
  id??="default";
  for(const [k,v] of Object.entries(groups[id].accounts))unique(groups,id,k,v);
  activate(id);
  return doc;
}

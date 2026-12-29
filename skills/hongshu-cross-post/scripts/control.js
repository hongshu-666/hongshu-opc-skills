import {platformNames as platforms} from "./platforms.js";
import {json} from "node:stream/consumers";
import {link,open} from "node:fs/promises";
import {setTimeout as delay} from "node:timers/promises";
import {withLease} from "./lease.js";

import {replaceFile,absent,base,home,slot,slotDir,activate,loadJson,hashBytes,here,
  join,basename,dirname,readFile,readdir,stat,lstat} from "./runtime.js";
import {spawn} from "node:child_process";
import {once} from "node:events";

export const uint=n=>Number.isSafeInteger(n)&&n>=0;
export const object=v=>v&&typeof v==="object"&&!Array.isArray(v);
export const validMedia=v=>["both","photo","video"].includes(v);
export const digest=value=>hashBytes(JSON.stringify(value));
export const fail=(message,options)=>{throw Error(message,options);};
export const check=(ok,message)=>{if(!ok)fail(message);};
export const message=e=>String(e?.message||e).split("Call log")[0].trim();
export const accountFile=(k,dir=home)=>join(dir,"accounts",k+".json");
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
  const child=spawn(process.execPath,[join(here,"publish.js"),...args,"--profile",slot],{stdio:"ignore",detached:true,windowsHide:true});
  await once(child,"spawn");
  child.unref();
}
export function batchDir(id,dir=home) {
  if(!/^[0-9a-f]{24}$/.test(id||""))throw Error("批次号无效");
  return join(dir,"batches",id);
}
export function batchFiles(id){
  const dir=batchDir(id),file=key=>join(dir,key+".json");
  return {dir,file,plan:file("plan"),state:file("state"),input:file("input"),owner:file("owner"),preferences:file("preferences")};
}
// 旧版 execution 仅含一项。
export function taskOf(row,plan){
  if(row.asset!=null&&plan)return {...row,assets:plan.assets[row.asset]};
  if(!row.execution)return row;
  const {tasks,approval}=row.execution;
  check(tasks?.length===1,"批次执行需唯一单项目标");
  const [{t,assets}]=tasks;
  return {t,assets,approval};
}
// 按真实文件名寻址。旧记录中的 file 可能是素材名，同一 session 可有多项。
export async function submissionIndex(){
  const dir=join(home,"submissions"),files=new Map(),sessions=new Map();
  async function refresh(marker){
    const file=basename(marker),prev=files.get(file),value=await read(marker);
    if(prev)sessions.get(prev.session).delete(prev);
    if(!value)return files.delete(file);
    const row={file,...value};
    files.set(file,row);
    if(!sessions.has(row.session))sessions.set(row.session,new Set());
    sessions.get(row.session).add(row);
  }
  for(const f of await readdir(dir).catch(absent)||[])if(f.endsWith(".json"))await refresh(join(dir,f));
  return {
    refresh,
    get rows(){return [...files.values()];},
    latest(id){
      const all=[...sessions.get(id)||[]];
      return all.find(r=>!["removed","receipt","needs_user"].includes(r.state))||all.find(r=>r.state==="receipt")||all[0];
    }
  };
}
export const ledger=async()=>(await submissionIndex()).rows;
export const replace=(file,value)=>replaceFile(file,tmp=>save(tmp,value,{exclusive:true}));
export async function save(file, object, {exclusive=false}={}) {
  const fd=await open(file,exclusive?"ax+":"a+",0o600);
  try{
    const size=exclusive?0:(await fd.stat()).size;
    const prefix=size&&(await fd.read(Buffer.alloc(1),0,1,size-1)).buffer[0]!==10?"\n":"";
    const bytes=Buffer.from(prefix+JSON.stringify(object)+"\n");
    const {bytesWritten}=await fd.write(bytes);
    if(bytesWritten!==bytes.length)throw Error("状态快照未写完整，请只读核对");
    await fd.sync();
  }finally{await fd.close();}
}
export function normalizeReceipt(value){
  if(value?.state!=="receipt")return value;
  if(value.verified===false)return {...value,state:"uncertain",next:"recover"};
  const {reason,...receipt}=value;
  if(receipt.next==="recover")delete receipt.next;
  return receipt;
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
function lastSnapshot(text){
  // 新文件为单 JSON。旧追加快照逐条回退，首条可跨行，断尾不可见。
  try{return normalizeReceipt(JSON.parse(text));}catch{}
  const rows=text.trimEnd().split("\n");
  while(rows.length){
    const last=rows.pop();
    if(last.startsWith("{"))try{return normalizeReceipt(JSON.parse(last));}catch{}
    if(last==="}")try{return normalizeReceipt(JSON.parse([...rows,last].join("\n")));}catch{}
  }
  throw new SyntaxError("状态文件没有完整 JSON 快照，请只读核对");
}
// 仅核销后换会话或已取消才可复用。
export function availableSubmission(record, session) {
  return !record || record.state === "needs_user" || (record.state === "removed" && record.session !== session);
}
export async function reserveSubmission(marker, session, observed, pending) {
  const lock = marker + ".reserve";
  await withLease("submission:"+basename(marker),async owner=>{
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
export const registryFile=join(base,"profiles.json");
// 固定加载的存储、平台契约与锁统一从此导入，业务模块仍按需加载。
export * from "./platforms.js";
export * from "./lease.js";
export {delay};
export const withProfile=fn=>withLease("profile",fn);
export * from "./runtime.js";
export const preferencesFile=(dir=home)=>join(dir,"preferences.json");
// 验策略只读当前组；路由与写配置才遍历全部绑定。登记摘要不可代替验号。
export async function registry(capture,local=false){
  const groups=await read(registryFile)??{default:{name:"默认"}};
  for(const k of ["default",slot])check(Object.hasOwn(groups,k),"账号组登记损坏");
  for(const id of local?[slot]:Object.keys(groups)){
    const dir=slotDir(id),g=groups[id];
    if(id!=="default"){
      const info=await lstat(join(dir,"profile")).catch(absent);
      check((await lstat(dir)).isDirectory()&&!(await lstat(dirname(dir))).isSymbolicLink()&&!info?.isSymbolicLink(),"账号组目录异常");
    }
    const doc=await read(preferencesFile(dir)),accounts={};
    Object.assign(g,doc?.$group);
    if(local){delete g.accounts;return g;}
    g.accounts={};
    for(const k of platforms){
      const a=await binding(k,dir);
      if(!a?.display)continue;
      g.accounts[k]=a.uid||a.display;
      accounts[k]=a;
    }
    if(capture)capture[id]={doc,accounts};
  }
  return groups;
}
export const groupSettings=()=>registry(null,true);
export async function livePolicy(k){
  check(platforms.includes(k),"未知平台");
  const {gates,schedule}=await groupSettings();
  return {gates,schedule,binding:await binding(k)};
}
export const canonical=s=>String(s).normalize("NFKC").trim().toLowerCase().replace(/\s+/g,"");
export function unique(groups,id,k,value){
  for(const [other,g] of Object.entries(groups))if(other!==id && g.accounts[k] && canonical(g.accounts[k])===canonical(value))
    fail(k+" 已绑定在另一账号组 "+other+"，禁止跨组复用");
}
// 提取全局选项，保留剩余命令参数的相对顺序。
function take(args,key,size=2){
  const i=args.indexOf(key);
  if(i<0)return;
  const value=args.splice(i,size)[size-1];
  check(value&&!args.includes(key),key+" 缺值或重复");
  return value;
}
export const profileOption=args=>take(args,"--profile");
export function runOptions(args){
  const options=args.slice(),word=take(options,"--wait")??"55";
  check(/^\d+$/.test(word)&&+word<=60,"--wait 接受 0 至 60 秒");
  const compact=!!take(options,"--compact",1),[op,arg]=options;
  const single=op==="-"||op&&!op.startsWith("-");
  check(single?options.length===1:options.length===2&&["--status","--resume","--preview"].includes(op),
    "run 任务.json | run --preview 任务.json | run --status / --resume 批次号");
  return {op,arg,seconds:+word,compact,input:single?op:op==="--preview"?arg:null};
}
export async function route(cmd,args,groups,specified=profileOption(args)){
  if(cmd==="setup" || cmd==="profile"&&["list","add"].includes(args[0]))return;
  if(cmd==="config"&&args[0]==="import"&&!specified)fail("恢复须明确指定 --profile 目标组");
  groups??=await registry();
  const ids=Object.keys(groups),{arg,input}=cmd==="run"?runOptions(args):{};
  const index=cmd==="query"?args.indexOf("--batch"):-1;
  const doc=input==="-"?await json(process.stdin):input?await loadJson(input):undefined;
  let id;
  for(const name of [specified,doc?.profile]){
    if(name===undefined)continue;
    check(typeof name==="string"&&name.trim(),"账号组不能为空");
    const target=ids.find(k=>k===name||groups[k].name===name);
    check(target,"未找到该账号组");
    check(!id||id===target,"命令与清单的账号组冲突");
    id=target;
  }
  if(cmd==="run"&&input===null||index>=0||cmd==="batch-worker"){
    const key=cmd==="run"?arg:args[index+1],owners=[];
    for(const k of ids)if(await stat(join(batchDir(key,slotDir(k)),"input.json")).catch(absent))owners.push(k);
    check(owners.length===1&&(!id||id===owners[0]),"原批次不存在或账号组归属冲突");
    id=owners[0];
  }
  id??=ids.length===1?"default":fail("有多个账号组，请明确 --profile 或清单顶层 profile");
  for(const [k,v] of Object.entries(groups[id].accounts))unique(groups,id,k,v);
  activate(id);
  return doc;
}

import path from "node:path";
import {randomBytes} from "node:crypto";
import {mkdir,readFile,stat,lstat} from "node:fs/promises";
import {base,home,slot,slotDir,activate} from "./runtime.js";
import {read,save} from "./control.js";
import {withLease} from "./lease.js";

const file=path.join(base,"profiles.json");
const platforms=["douyin","xhs","mp","bilibili","channels"];
const err=msg=>{throw Error(msg);};
async function registry(){
  const groups=await read(file)??{default:{name:"默认"}};
  if(!Object.hasOwn(groups,"default"))err("账号组登记损坏");
  for(const [id,g] of Object.entries(groups)){
    const dir=slotDir(id);
    if(id!=="default"){
      const info=await lstat(path.join(dir,"profile")).catch(e=>{if(e.code!=="ENOENT")throw e;});
      if(!(await lstat(dir)).isDirectory() || (await lstat(path.dirname(dir))).isSymbolicLink()||info?.isSymbolicLink())err("账号组目录异常");
    }
    g.accounts={};
    for(const k of platforms){
      const a=await read(path.join(dir,"accounts",k+".json"));
      if(a?.display)g.accounts[k]=a.uid||a.display;
    }
  }
  return groups;
}
const canonical=s=>String(s).normalize("NFKC").trim().toLowerCase().replace(/\s+/g,"");
function unique(groups,id,k,value){
  for(const [other,g] of Object.entries(groups))if(other!==id && g.accounts[k] && canonical(g.accounts[k])===canonical(value))
    err(k+" 已绑定在另一账号组 "+other+"，禁止跨组复用");
}
export async function register(discovered){
  await withLease("groups",async()=>{
    const groups=await registry(),g=groups[slot];
    for(const [k,a] of discovered){
      const value=a.uid||a.display;
      unique(groups,slot,k,value);
      if(g.accounts[k] && canonical(g.accounts[k])!==canonical(value))err(k+" 与原绑定不同，请另建账号组");
      g.accounts[k]=value;
    }
    await mkdir(path.join(home,"accounts"),{recursive:true,mode:0o700});
    for(const [k,a] of discovered)await save(path.join(home,"accounts",k+".json"),a);
    await save(file,groups);
  },base);
}
export async function groupSettings(){return (await registry())[slot];}
function validName(groups,id,name){
  if(typeof name!=="string"||!/^[\p{L}\p{N} _-]{1,40}$/u.test(name)||name.trim()!==name||name.startsWith("-")||/^[a-f0-9]{16}$/i.test(name)||
     canonical(name)==="default"||Object.entries(groups).some(([key,g])=>key!==id&&canonical(g.name)===canonical(name)))err("请使用唯一、非空的账号组备注名");
  return name;
}
export async function profiles([op,arg,...rest]){
  if(op==="list"&&!arg)return registry();
  if(!arg||rest.length||!["add","set"].includes(op))err("profile list | add 备注 | set 配置文件");
  return withLease("groups",async()=>{
    const groups=await registry(),id=op==="add"?randomBytes(8).toString("hex"):slot;
    if(op==="add"){
      const name=validName(groups,id,arg);
      await mkdir(path.dirname(slotDir(id)),{recursive:true,mode:0o700});
      if((await lstat(path.dirname(slotDir(id)))).isSymbolicLink())err("账号组目录异常");
      await mkdir(slotDir(id),{mode:0o700});
      groups[id]={name,accounts:{}};
    }else{
      const change=JSON.parse(await readFile(arg,"utf8"));
      for(const [key,v] of Object.entries(change)){
        if(key==="name")validName(groups,id,v);
        else if(key==="rules"){if(v!==null)(await import("./clean.js")).validateRules(v);}
        else if(key==="output"){if(v!==null)(await import("./ledger.js")).validateOutput(v);}
        else if(key==="media"){if(!["photo","video","both"].includes(v))err("体裁无效");}
        else if(key==="platforms"){if(!Array.isArray(v)||!v.length||v.some(k=>!platforms.includes(k)))err("平台无效");}
        else err("不支持的配置项 "+key);
      }
      Object.assign(groups[id],change);
    }
    await save(file,groups);return {id,...groups[id]};
  },base);
}
// Resolve the group once, before importing any module with group-local path constants.
export async function route(cmd,args){
  const i=args.indexOf("--profile"),specified=i<0?undefined:args.splice(i,2)[1];
  if(i>=0&&(!specified||args.includes("--profile")))err("请指定一个账号组");
  if(cmd==="setup" || cmd==="profile"&&["list","add"].includes(args[0]))return;
  const groups=await registry(),ids=Object.keys(groups);
  const opt=[...args],wait=opt.indexOf("--wait");
  if(cmd==="run"&&wait>=0)opt.splice(wait,2);
  const batch=cmd==="query"?opt.indexOf("--batch"):cmd==="run"&&["--status","--resume"].includes(opt[0])?0:cmd==="batch-worker"?-2:-1;
  const input=cmd==="run"&&batch===-1&&(opt[0]==="--preview"?opt[1]:opt[0]&&!opt[0].startsWith("-")?opt[0]:null);
  const doc=input?JSON.parse(await readFile(input,"utf8")):undefined;
  const resolve=value=>{
    if(typeof value==="string" && value.trim())return ids.find(id=>id===value||groups[id].name===value)??err("未找到该账号组");
    err("账号组不能为空");
  };
  let id=specified?resolve(specified):undefined;
  if(doc && Object.hasOwn(doc,"profile")){
    const requested=resolve(doc.profile);
    if(id&&id!==requested)err("命令与清单的账号组冲突");
    id=requested;
  }
  if(batch!==-1){
    const key=opt[batch===-2?0:batch+1],owners=[];
    if(!/^[0-9a-f]{24}$/.test(key||""))err("批次号无效");
    for(const candidate of ids)if(await stat(path.join(slotDir(candidate),"batches",key,"input.json")).catch(e=>{if(e.code!=="ENOENT")throw e;}))owners.push(candidate);
    if(owners.length!==1 || id&&id!==owners[0])err("原批次不存在或账号组归属冲突");
    id=owners[0];
  }
  if(!id&&ids.length>1)err("有多个账号组，请明确 --profile 或清单顶层 profile");
  id??="default";
  for(const [k,v] of Object.entries(groups[id].accounts))unique(groups,id,k,v);
  activate(id);
  return doc;
}

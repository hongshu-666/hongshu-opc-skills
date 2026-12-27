import path from "node:path";
import {randomUUID,createHash} from "node:crypto";
import {link,mkdir,readdir,readFile,realpath,stat,utimes,writeFile} from "node:fs/promises";
import {execFile} from "node:child_process";
import {promisify} from "node:util";
import {home} from "./runtime.js";

const denied=e=>e?.code==="EPERM" || e?.code==="EACCES";
const busy=()=>Object.assign(Error("已有任务持有此锁，稍后续接"),{code:"BUSY"});
const run=promisify(execFile);

function pidExists(pid){
  if(!Number.isSafeInteger(pid) || pid<=0)return false;
  try{process.kill(pid,0);return true;}
  catch(e){if(e.code==="ESRCH")return false;if(denied(e))return true;throw e;}
}
// Only consult OS creation time for a stale pulse and still-live PID.
async function startedAfter(pid,mtime){
  try{
    const win=process.platform==="win32";
    const args=win?["-NoProfile","-NonInteractive","-Command",
      "([DateTimeOffset](Get-Process -Id "+pid+").StartTime).ToUnixTimeMilliseconds()"]:
      ["-p",String(pid),"-o","lstart="];
    const {stdout}=await run(win?"powershell.exe":"ps",args,{timeout:2000,windowsHide:true,env:{...process.env,LC_ALL:"C"}});
    const started=win?Number(stdout.trim()):Date.parse(stdout.trim());
    return started>mtime+2000;
  }catch{return false;}
}
export async function alive(owner,dir=home){
  if(!owner?.token || owner.released || !/^[a-f0-9]{64}$/.test(owner.key||"") || !/^[a-f0-9-]{36}$/.test(owner.token) || !Number.isSafeInteger(owner.epoch) || owner.epoch<1 || !pidExists(owner.pid))return false;
  const file=path.join(dir,"locks",owner.key,"epochs",String(owner.epoch));
  try{
    const holder=JSON.parse(await readFile(file,"utf8"));
    if(holder.token!==owner.token || holder.pid!==owner.pid || !pidExists(holder.pid))return false;
    if(await stat(file+".released").then(()=>true,e=>{if(e.code==="ENOENT")return false;throw e;}))return false;
    const pulse=Math.max(holder.heartbeat,(await stat(file)).mtimeMs);
    return Date.now()-pulse<15000 || !await startedAfter(holder.pid,pulse);
  }catch(e){if(e.code==="ENOENT")return false;throw e;}
}
export async function withLease(name,fn,dir=home){
  const locks=path.join(dir,"locks");
  await mkdir(locks,{recursive:true,mode:0o700});
  const key=createHash("sha256").update(await realpath(dir)+"\0"+name).digest("hex");
  const epochs=path.join(locks,key,"epochs");
  await mkdir(epochs,{recursive:true,mode:0o700});
  const last=(await readdir(epochs)).reduce((n,k)=>/^[1-9]\d*$/.test(k)?Math.max(n,Number(k)):n,0);
  if(last){
    const previous=JSON.parse(await readFile(path.join(epochs,String(last)),"utf8"));
    if(previous.epoch!==last || previous.key!==key || await alive(previous,dir))throw busy();
  }
  const owner={key,epoch:last+1,pid:process.pid,token:randomUUID(),heartbeat:Date.now()};
  const file=path.join(epochs,String(owner.epoch)),ticket=path.join(epochs,owner.token+".owner");
  await writeFile(ticket,JSON.stringify(owner),{flag:"wx",mode:0o600});
  try{await link(ticket,file);}catch(e){if(e.code==="EEXIST")throw busy();throw e;}
  const pulse=setInterval(()=>{const now=new Date();utimes(file,now,now).catch(()=>{});},2000);
  pulse.unref();
  try{return await fn(owner);}
  finally{clearInterval(pulse);await writeFile(file+".released",owner.token,{flag:"wx",mode:0o600});}
}

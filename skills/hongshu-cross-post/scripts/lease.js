import path from "node:path";
import {randomUUID} from "node:crypto";
import {link,readdir,realpath,stat,utimes} from "node:fs/promises";
import {execFile} from "node:child_process";
import {promisify} from "node:util";
import {privateDir,createFile,absent,loadJson,home,hashBytes} from "./runtime.js";

const denied=e=>e?.code==="EPERM" || e?.code==="EACCES";
const busy=()=>Object.assign(Error("已有任务持有此锁，稍后续接"),{code:"BUSY"});
const run=promisify(execFile);

function pidExists(pid){
  if(!Number.isSafeInteger(pid) || pid<=0)return false;
  try{process.kill(pid,0);return true;}
  catch(e){if(e.code==="ESRCH")return false;if(denied(e))return true;throw e;}
}
// PID 仍在但心跳过期，核启动时间。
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
    const holder=await loadJson(file);
    if(holder.token!==owner.token || holder.pid!==owner.pid || !pidExists(holder.pid))return false;
    if(await stat(file+".released").catch(absent))return false;
    const pulse=Math.max(holder.heartbeat,(await stat(file)).mtimeMs);
    return Date.now()-pulse<15000 || !await startedAfter(holder.pid,pulse);
  }catch(e){if(e.code==="ENOENT")return false;throw e;}
}
export async function withLease(name,fn,dir=home){
  const locks=path.join(dir,"locks");
  await privateDir(locks);
  const key=hashBytes(await realpath(dir)+"\0"+name);
  const epochs=path.join(locks,key,"epochs");
  await privateDir(epochs);
  const last=(await readdir(epochs)).reduce((n,k)=>/^[1-9]\d*$/.test(k)?Math.max(n,Number(k)):n,0);
  if(last){
    const previous=await loadJson(path.join(epochs,String(last)));
    if(previous.epoch!==last || previous.key!==key || await alive(previous,dir))throw busy();
  }
  const owner={key,epoch:last+1,pid:process.pid,token:randomUUID(),heartbeat:Date.now()};
  const file=path.join(epochs,String(owner.epoch)),ticket=path.join(epochs,owner.token+".owner");
  await createFile(ticket,JSON.stringify(owner));
  try{await link(ticket,file);}catch(e){if(e.code==="EEXIST")throw busy();throw e;}
  const pulse=setInterval(()=>{const now=new Date();utimes(file,now,now).catch(()=>{});},2000);
  pulse.unref();
  try{return await fn(owner);}
  finally{clearInterval(pulse);await createFile(file+".released",owner.token);}
}

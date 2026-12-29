import {link,readdir,realpath,stat,utimes,unlink,readFile} from "node:fs/promises";
import {execFile} from "node:child_process";
import {promisify} from "node:util";
import {join,randomUUID,privateDir,createFile,absent,loadJson,home,hashBytes} from "./runtime.js";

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
  const file=join(dir,"locks",owner.key,"epochs",String(owner.epoch));
  try{
    const holder=await loadJson(file);
    if(holder.token!==owner.token || holder.pid!==owner.pid || !pidExists(holder.pid))return false;
    if(await stat(file+".released").catch(absent))return false;
    const pulse=Math.max(holder.heartbeat,(await stat(file)).mtimeMs);
    return Date.now()-pulse<15000 || !await startedAfter(holder.pid,pulse);
  }catch(e){if(e.code==="ENOENT")return false;throw e;}
}
export async function withLease(name,fn,dir=home){
  const locks=join(dir,"locks");
  await privateDir(locks);
  const key=hashBytes(await realpath(dir)+"\0"+name);
  const epochs=join(locks,key,"epochs");
  await privateDir(epochs);
  const last=(await readdir(epochs)).reduce((n,k)=>/^[1-9]\d*$/.test(k)?Math.max(n,Number(k)):n,0);
  if(last){
    const previous=await loadJson(join(epochs,String(last))).catch(absent);
    if(!previous || previous.epoch!==last || previous.key!==key || await alive(previous,dir))throw busy();
  }
  const owner={key,epoch:last+1,pid:process.pid,token:randomUUID(),heartbeat:Date.now()};
  const file=join(epochs,String(owner.epoch)),ticket=join(epochs,owner.token+".owner");
  await createFile(ticket,JSON.stringify(owner));
  try{await link(ticket,file);}catch(e){await unlink(ticket);if(e.code==="EEXIST")throw busy();throw e;}
  // 冻结过的竞争进程可能在旧代已回收后才完成 link，不得倒退。
  if((await readdir(epochs)).some(n=>Number(n)>owner.epoch)){
    await unlink(file);await unlink(ticket);throw busy();
  }
  const pulse=setInterval(()=>{const now=new Date();utimes(file,now,now).catch(()=>{});},2000);
  pulse.unref();
  try{return await fn(owner);}
  finally{
    clearInterval(pulse);
    await createFile(file+".released",owner.token);
    // 保留最新一代作高水位。只回收有匹配释放凭据的旧代，竞争者只清自己的票。
    await unlink(ticket).catch(absent);
    for(const n of await readdir(epochs)){
      if(!/^[1-9]\d*$/.test(n)||+n>last)continue;
      const f=join(epochs,n);
      try{
        const o=await loadJson(f);
        if(o.key!==key||o.epoch!==+n||!/^[a-f0-9-]{36}$/.test(o.token)||await readFile(f+".released","utf8")!==o.token)continue;
        await unlink(f);
        await unlink(join(epochs,o.token+".owner")).catch(absent);
        await unlink(f+".released");
      }catch(e){absent(e);}
    }
  }
}

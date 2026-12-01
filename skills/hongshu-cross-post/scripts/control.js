import path from "node:path";
import {link, open, readFile} from "node:fs/promises";
import {setTimeout as delay} from "node:timers/promises";
import {withLease} from "./lease.js";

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
  if (value?.state === "receipt" && value.next === "recover") {
    const {next, reason, ...receipt} = value;
    return receipt;
  }
  if (value?.state === "receipt" && value.reason) {
    const {reason, ...receipt} = value;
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
// Only a new session may reuse a removed receipt; needs_user was canceled before send.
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

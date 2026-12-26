import path from "node:path";
import {mkdir} from "node:fs/promises";
import {home,root} from "./runtime.js";
import {accountVerifier} from "./account.js";
import {config} from "./platforms.js";
import {assetHash,readAssets} from "./plan.js";
import {runVideo} from "./video-worker.js";
import {runPhotoTarget,verifyPhotoHome} from "./photo-worker.js";
import {bookingTime,runScheduled} from "./schedule.js";
import {validateChoices} from "./original.js";
import {receiptDirectory} from "./evidence.js";

export function verifyIdentity(ctx,s,scheduled){
  const {photo,t}=s;
  return photo && (!scheduled || t.platform==="mp")
    ? verifyPhotoHome(ctx,t,s)
    : accountVerifier(ctx).verify(config(t.platform),t.account);
}

export async function executeJob(id,job,shared) {
  const {tasks,approval}=shared.execution;
  const scheduled=job.mode==="scheduled",first=tasks[0];
  if(tasks.length!==1)throw Error("批次执行需唯一单项目标");
  if(shared.assets)first.assets=shared.assets;
  if(!shared.recover)validateChoices(first.t,first.photo);
  const dir=path.join(root,"runs",id),out=job.receiptDir??dir;
  if(job.receiptDir!=null)await receiptDirectory(out);
  await Promise.all([dir,path.join(home,"submissions")].map(d=>mkdir(d,{recursive:true,mode:0o700})));
  const session={id,job,dir,out,ctx:shared.context,onQr:shared.onQr,onWarning:shared.onWarning};
  async function act(s,cmd){
    const {t,photo,assets}=s,k=t.platform;
    s.identity=await verifyIdentity(session.ctx,s,scheduled);
    if(cmd.op==="prepare" && scheduled && k!=="mp")bookingTime(t.scheduleAt,k);
    if(cmd.op==="submit"){
      const source=scheduled?job.items[s.index]:job;
      if(assetHash(await readAssets({...source,type:photo?"photo":"video"}))!==assetHash(assets))
        throw Error("上传后素材或文案已变化，停止提交");
      if(job.receiptDir!=null)await receiptDirectory(out);
      await shared.beforeSubmit();
    }
    s.approval=approval;
    if(scheduled && k!=="mp")return runScheduled(session,s,cmd);
    return photo?runPhotoTarget(session,s,cmd):runVideo(session,s,cmd);
  }
  if(shared.recover)return act(first,{op:"recover"});
  const ready=await act(first,{op:"prepare"});
  if(shared.preview)return ready;
  const hash=ready.prepared||ready.proof?.sha256;
  if(!hash)throw Error("未能核实成稿");
  return act(first,{op:"submit",approval,seen:{[first.key]:hash}});
}

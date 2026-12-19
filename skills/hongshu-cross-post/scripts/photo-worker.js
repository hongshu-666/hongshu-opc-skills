import path from "node:path";
import {mkdir} from "node:fs/promises";
import {home,backgroundTab} from "./runtime.js";
import {save,read,availableSubmission,reserveSubmission} from "./control.js";
import {photoEntry,photoIdentity} from "./photo-entry.js";
import {actualTitle,preparePhoto,verifyCopy,checkImages} from "./photo-form.js";
import {openList,keys,rowKey,newRow,submitButton,socialReceipt,mpReceipt,xhsDraftBaseline,saveXhsDraft,xhsDraftReceipt} from "./photo-receipt.js";
import {assetHash} from "./plan.js";
import {digest} from "./material.js";
import {capture} from "./evidence.js";

export async function verifyPhotoHome(ctx,t,s){
  const saved=await read(path.join(home,"accounts",t.platform+".json"));
  if(!s.home || s.home.isClosed())s.home=await backgroundTab(ctx);
  const value=await photoIdentity(s.home,t.platform,t.account?.value||saved?.display);
  if(saved?.display!==value){
    const dir=path.join(home,"accounts");await mkdir(dir,{recursive:true,mode:0o700});
    await save(path.join(dir,t.platform+".json"),{display:value});
  }
  return value;
}

export async function runPhotoTarget({ctx,id,job,out,onQr,onWarning},s,cmd){
  const {key,t,assets:m,approval}=s,k=t.platform;
  s.list??=await backgroundTab(ctx);
  const xhsDraft=k==="xhs" && t.action==="draft";
  const fingerprint=xhsDraft?["photo-draft",k,s.identity,assetHash(m)]:["photo",k,s.identity,m.signature];
  const marker=path.join(home,"submissions",digest(fingerprint)+".json");
  let record=await read(marker);
  const eligible=r=>availableSubmission(r,id);
  if(cmd.op==="prepare"){
    if(!eligible(record))throw Error("该素材已有提交记录，先查原回执");
    if(s.edit)await s.edit.close();s.prepared=null;
    if(xhsDraft)s.baseline=await xhsDraftBaseline(s.list,m,onWarning);
    else {await openList(s.list,t);s.baseline=await keys(s.list,t,m);}
    s.edit=await photoEntry(ctx,k,s.identity,s.home);s.home=null;
    const images=await preparePhoto(s.edit,t,m);
    s.images=images;s.previous=record;s.prepared=digest([approval,key,images]);return {prepared:s.prepared,account:s.identity,title:actualTitle(t,m),images};
  }
  if(cmd.op==="submit"){
    if(!s.prepared||cmd.approval!==approval||cmd.seen?.[key]!==s.prepared||!eligible(record))throw Error("成稿核对值不匹配或已经尝试提交");
    await verifyCopy(s.edit,t,m,s.images);await checkImages(s.edit,k,m,"提交前核对");
    const reserve=async(act=t.action)=>{
      const originalNote=s.images?.skipped;
      const note=xhsDraft?originalNote?.replace("已按普通笔记发出","已按普通笔记存草稿"):originalNote;
      record={state:"uncertain",platform:k,action:act,account:s.identity,title:actualTitle(t,m),media:"photo",session:id,approval,testBatch:job.testBatch,started:Date.now(),baseline:act===t.action?s.baseline:[],...(note?{note}:{})};
      await reserveSubmission(marker,id,s.previous,record);
    };
    if(xhsDraft)await saveXhsDraft(s.edit,reserve);
    else {
      const out0=await submitButton(s.edit,t,reserve,onQr);
      if(out0?.needsQr){
        if(out0.cancelled && record?.session===id && record.state==="uncertain"){record={...record,state:"needs_user"};await save(marker,record);}
        const e=Error(out0.message);e.handoff={status:"needs_user",kind:out0.kind,message:out0.message,requiresVisibleLogin:true,pageKept:false};throw e;
      }
      if(out0?.fallback){record={...record,fallback:out0.fallback,fallbackAppmsgid:out0.appmsgid};await save(marker,record);}
      await s.edit.waitForTimeout(1200);
    }
  }else if(cmd.op!=="recover")throw Error("未知图文动作");
  if(!record||record.approval!==approval)throw Error("没有本批提交记录");
  if(record.state!=="uncertain" && !(cmd.op==="recover"&&record.state==="receipt"&&cmd.refreshProof===true))return record;
  const action=record.action||t.action, target={...t,action};
  if(xhsDraft){
    const proof=await xhsDraftReceipt(s.list,target,m,record,out,id);
    await save(marker,{...record,...proof,state:"receipt"});return proof;
  }
  await openList(s.list,target);
  const fb=k==="mp"&&action==="draft"&&record.fallbackAppmsgid?s.list.locator(`.weui-desktop-card[data-appid="${record.fallbackAppmsgid}"]`):null;
  const row=fb&&await fb.waitFor({timeout:15000}).then(()=>true,()=>false)?fb.getByText(actualTitle(t,m),{exact:true}).filter({visible:true}).first():await newRow(s.list,target,m,record);
  let proof;
  if(k==="mp"&&action==="draft"){
    proof=await mpReceipt(s.list,target,m,row,out,id);
    if(record.fallback)proof.status=record.fallback+"（已重开核对）";
  }else if(k==="mp"){
    const status=(await row.innerText()).match(/已发表|已群发|群发成功|已发送群发通知/)?.[0];
    if(!status)throw Error("发表记录中尚未核实已发表，只可续查");
    proof={key:await rowKey(row,k,action),status,desktop:[await capture(s.list,row,path.join(out,id+"-mp-broadcast.png"))]};
  }else proof=await socialReceipt(s.list,target,row,out,id);
  if(record.state==="receipt"&&record.key!==proof.key)throw Error("新回执的作品编号与已有记录不同");
  record={...record,...proof,state:"receipt"};await save(marker,record);return proof;
}

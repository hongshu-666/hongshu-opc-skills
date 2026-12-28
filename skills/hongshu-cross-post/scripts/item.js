import path from "node:path";
import {privateDir,home,root,backgroundTab} from "./runtime.js";
import {check,taskOf,digest,ledger,normalizeReceipt,save,read,availableSubmission,reserveSubmission} from "./control.js";
import {verify} from "./account.js";
import {config,actualTitle,bookingTime} from "./platforms.js";
import {guard} from "./plan.js";
import {assetHash,readAssets} from "./material.js";
import {validateChoices} from "./config.js";
import {receiptDirectory} from "./evidence.js";
import {editorStep,submitControl} from "./page.js";
import {photoBaseline,submitButton,photoReceipt,xhsDraftBaseline,saveXhsDraft} from "./photo-receipt.js";

// 兼容四类旧键。
function markerFor(k,t,media,m,at,draft){
  const account=t.account.selfPath||t.account.value,video=m.video?.sha256;
  const key=at?["scheduled",k+"-"+media,account,video||m.signature,at]:
    draft?["photo-draft",k,account,assetHash(m)]:video?[k,account,video]:["photo",k,account,m.signature];
  return path.join(home,"submissions",digest(key)+".json");
}
export async function execute(row,input,plan,{id,context,preview,recover,warn,onQr,onSubmit}){
  const {platform:k,type:media,at,account}=row,{t,assets,approval}=taskOf(row);
  const photo=media==="photo",draft=k==="xhs"&&t.action==="draft";
  const job=row.job||input,{receiptDir,testBatch}=job;
  const item=row.job?job.items?.[0]||job:input.items?.[parseInt(row.key)-1]||input;
  const scope=k+"-"+media,dir=path.join(root,"runs",id,at?scope:""),out=receiptDir??dir;
  const recheck=async refresh=>guard(row,input,plan,at?await ledger():[],
    async()=>(await import("./query.js")).backendSlots(await context(),row,refresh),warn);
  async function material(){
    const fresh=await readAssets({...item,type:media,targets:[t],video:item.video??assets.video?.name});
    check(assetHash(fresh)===row.signature,"素材或文案已变化，请核对该项");
    return fresh;
  }
  if(!recover){
    await recheck(false);
    validateChoices(t,photo);
  }
  const m=recover?assets:await material(),marker=markerFor(k,t,media,m,at,draft);
  const previous=await read(marker);
  let record=previous;
  if(recover)check(record?.approval===approval&&record?.session===id,"没有本批提交记录");
  else check(availableSubmission(previous,id),"该素材已有提交记录，先查原回执");
  if(receiptDir!=null)await receiptDirectory(out);
  for(const d of [dir,path.dirname(marker)])await privateDir(d);
  const ctx=await context();
  const {page}=await verify(ctx,k,t.account,{photo,keep:photo&&!recover});
  const list=await backgroundTab(ctx);
  const booking=at&&await import("./scheduled-receipt.js");
  if(!recover){
    const noteWarning=msg=>warn(row.key+" "+msg,true);
    if(at)bookingTime(at,k);
    const form=photo?await import("./photo-form.js"):await import("./workflow.js");
    const old=at?await booking.beforeSubmission(list,t):!photo?await form.baseline(list,t):
      draft?await xhsDraftBaseline(list,m,noteWarning):await photoBaseline(list,t,m);
    check(!at||!testBatch||!old.length,"后台已有同名稿，请给测试稿使用可区分的名称");
    const edit=await form.entry(photo?page:await backgroundTab(ctx),k);
    const ready=await form.prepare(edit,t,m,dir);
    check(photo?ready.count===m.photos.length:ready.proof?.sha256,"未能核实成稿");
    if(ready.silent)await noteWarning("未找到合规版本，已按授权不配乐");
    const schedule=at&&await import("./schedule.js");
    const label=at&&config(k).label+(photo?"图文":"视频");
    const scheduledAt=at?await editorStep("设置预约时间",()=>schedule.setSchedule(edit,t),label):undefined;
    const title=photo&&!at?actualTitle(t,m):t.title;
    await verify(ctx,k,t.account,{photo});
    await material();
    if(receiptDir!=null)await receiptDirectory(out);
    await recheck(true);
    if(preview)return {title,scheduledAt,images:photo&&!at?ready:undefined,proof:at?undefined:ready.proof?.file};
    await onSubmit();
    if(photo){
      await form.verifyCopy(edit,t,m,ready);
      await form.checkImages(edit,k,m,"提交前核对");
    }else{
      check(edit.url()===ready.url,"编辑页面已切换");
      await form.verifyText(edit,t);
      if(at&&k==="bilibili")await form.declaration(edit,t,false);
    }
    // 不可逆点击前排他占位。
    const reserve=async(action=t.action)=>{
      const note=draft?ready.skipped?.replace("已按普通笔记发出","已按普通笔记存草稿"):ready.skipped;
      record={state:"uncertain",session:id,approval,platform:k,media,account,title,baseline:action===t.action?old:[]};
      if(note)record.note=note;
      if(at){
        record.scheduleAt=at;record.started=new Date().toISOString();
        if(photo&&k==="douyin"){
          record.includeTitle=Boolean(t.includeTitle);
          if(t.captionPrefix?.trim())record.captionPrefix=t.captionPrefix;
        }
      }else{
        record.testBatch=testBatch;
        if(photo){record.action=action;record.started=Date.now();}
        else record.utc=new Date().toISOString();
      }
      await reserveSubmission(marker,id,previous,record);
    };
    if(at||!photo){
      const {btn,pos}=await submitControl(edit,k,at?"schedule":undefined);
      if(at){
        await btn.click({...pos,trial:true,timeout:5000});
        await editorStep("回读预约时间",()=>schedule.verifySchedule(edit,t),label);
      }else if(k==="bilibili")await form.declaration(edit,t,false);
      await reserve();
      await btn.click(pos);
      await edit.waitForTimeout(at?2800:3000);
    }else if(draft)await saveXhsDraft(edit,reserve);
    else{
      const result=await submitButton(edit,t,reserve,onQr);
      if(result.needsQr){
        if(result.cancelled&&record?.session===id&&record.state==="uncertain")await save(marker,{...record,state:"needs_user"});
        throw Object.assign(Error(result.message),{handoff:{...result,status:"needs_user",requiresVisibleLogin:true,pageKept:false}});
      }
      if(result.fallback){
        Object.assign(record,{fallback:result.fallback,fallbackAppmsgid:result.appmsgid});
        await save(marker,record);
      }
      await edit.waitForTimeout(1200);
    }
  }
  if(record.state==="removed"||record.state==="receipt"&&(!at||record.verified))return record;
  if(at){
    const proof=await booking.bookedReceipt(list,t,record,out,id+"-"+scope);
    const verified=proof.verified===true&&proof.scheduledAt===record.scheduleAt;
    record=normalizeReceipt({...record,...proof,verified,state:verified?"receipt":"uncertain"});
    if(!verified){delete record.scheduledAt;record.next="recover";}
  }else{
    const proof=photo?await photoReceipt(list,t,m,record,out,id):await (await import("./workflow.js")).videoReceipt(list,t,record,dir,out,id,item.durationSeconds);
    record={...record,...proof,state:"receipt"};
  }
  await save(marker,record);
  return record;
}
